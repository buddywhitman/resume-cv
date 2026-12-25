"""The placement office's employer list: fit that small numbers cannot fake, and what may be written."""
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import account_deletion  # noqa: E402
import campus  # noqa: E402
import edu_employers as E  # noqa: E402
import labour_market as lm  # noqa: E402
from tests.test_labour_market import build, job  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = open(os.path.join(HERE, "..", "dashboard.py"), encoding="utf-8").read()


def index():
    r, i = [], 0

    def add(co, n, skills, cat="healthcare/nursing", **k):
        nonlocal i
        for _ in range(n):
            i += 1
            r.append(job(i, co, title="Staff Nurse", cat=cat, rt="junior", yoe=0, skills=skills, **k))
    add("Big Match", 30, ["patient care", "nursing care"])
    add("One Match", 1, ["patient care", "nursing care"])
    add("Two Match", 2, ["patient care"])
    add("Half", 12, ["patient care", "icu"])
    add("Other", 20, ["icu", "dialysis"])
    add("Small Off", 4, ["dialysis"])
    add("Soft Co", 9, ["python"], cat="engineering/software")
    add("Abroad Trust", 5, ["patient care"], scope="uk", loc="london", visa=True)
    add("Abroad Quiet", 5, ["patient care"], scope="uk", loc="london")
    return build(r)


class Fit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ctx = index()

    def call(self, ep="lm_programme", **kw):
        return lm.ENDPOINTS[ep](self.ctx, None, {k: [v] for k, v in dict({"programme": "nursing_prog", "taught": "patient care,nursing care", "country": "india"}, **kw).items()})

    def test_bands_and_too_few_roles(self):
        by = {e["company"]: e["fit"] for e in self.call()["employers"]}
        self.assertEqual((by["Big Match"]["band"], by["Half"]["band"], by["Other"]["band"]), ("High", "Medium", "Low"))
        for few in ("One Match", "Two Match"):
            self.assertEqual((by[few]["band"], by[few]["reason"], by[few]["score"]), (None, "Too few roles", None))
        self.assertEqual((by["Half"]["taught"], by["Half"]["missing"]), (["patient care"], ["icu"]))

    def test_one_lucky_role_never_outranks_thirty(self):
        import labour_market_edu as edu
        import numpy as np
        rows = np.flatnonzero(self.ctx.live())
        old, edu.FIT_MIN_ROLES = edu.FIT_MIN_ROLES, 1        # even if one role were banded, shrinkage keeps it below
        try:
            fit = edu.employer_fit(self.ctx, rows, ["patient care", "nursing care"])
        finally:
            edu.FIT_MIN_ROLES = old
        code = self.ctx.ix.v_company.codes
        self.assertLess(fit[code["One Match"]]["score"], fit[code["Big Match"]]["score"])
        self.assertGreater(fit[code["Small Off"]]["score"], fit[code["Other"]]["score"])      # four bad roles are weaker evidence than twenty

    def test_a_programme_lists_only_its_own_employers_and_counts_match(self):
        d = self.call()
        names = [e["company"] for e in d["employers"]]
        self.assertNotIn("Soft Co", names)
        self.assertEqual(sum(e["programme_roles"] for e in d["employers"]), d["entry_roles"])
        self.assertEqual(len(names), d["employers_count"])

    def test_abroad_view_lists_only_stated_sponsorship(self):
        d = self.call(pool="abroad")
        self.assertEqual([(e["company"], e["programme_roles"]) for e in d["employers"]], [("Abroad Trust", 5)])
        self.assertEqual(d["entry_roles"], self.call()["entry_roles"])
        with self.assertRaises(ValueError):
            self.call(pool="moon")


class Rules(unittest.TestCase):
    def test_scope_comes_from_the_seat(self):
        d = E.desk({"org_id": 7, "role": "viewer", "email": "A@X.edu"}, "user_1")
        self.assertEqual((d["scope"], d["can_write"], d["shared"], d["me"]), ("org:7", False, True, "a@x.edu"))
        self.assertTrue(E.desk({"org_id": 7, "role": "analyst"}, "u")["can_write"])
        self.assertEqual(E.desk(None, "user_1")["scope"], "user:user_1")

    def test_clean_keeps_only_what_was_sent(self):
        self.assertEqual(E.clean({"stage": "Contacted"}, []), {"stage": "Contacted"})
        self.assertEqual(E.clean({"next_step_on": "", "note": "  hi\x00 ", "owner": "B@x.edu"}, ["b@x.edu"]),
                         {"next_step_on": None, "note": "hi", "owner": "b@x.edu"})
        for bad in ({"stage": "Won"}, {"next_step_on": "31/12/2026"}, {"owner": "stranger@y.edu"}):
            with self.assertRaises(ValueError):
                E.clean(bad, ["b@x.edu"])

    def test_stages_hold_the_public_sample_ones(self):
        self.assertLessEqual(set(campus.STAGES), set(E.STAGES))

    def test_wiring(self):
        get = SRC[SRC.index('elif path == "/api/edu/employers":'):][:1400]
        post = SRC[SRC.index('        if path == "/api/edu/employers":'):][:1800]
        self.assertIn("self.edu_desk(", get)
        self.assertIn("refuse_anonymous_write", post)
        self.assertRegex(post, r'not desk\["can_write"\]')
        self.assertIn("edu_employers.SCHEMA_SQL", SRC[SRC.index("parts = [inspect.getsource(init_db_schema)"):][:1000])
        self.assertIn("edu_employers.forget", open(account_deletion.__file__, encoding="utf-8").read())
        self.assertIn("edu_employers.export", open(os.path.join(HERE, "..", "data_export.py"), encoding="utf-8").read())
        self.assertTrue(re.search(r"PRIMARY KEY \(scope, company\)", E.SCHEMA_SQL))


if __name__ == "__main__":
    unittest.main()
