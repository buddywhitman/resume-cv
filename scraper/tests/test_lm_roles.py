"""The evidence drawer's endpoint: its total must equal the number that was clicked, for every kind of
card. Each test asks a card for a number, then repeats the card's query with a pick, as the page does."""
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import audience_access  # noqa: E402
import labour_market as lm  # noqa: E402
import labour_market_edu as lm_edu  # noqa: E402
import lm_roles  # noqa: E402
from tests.test_edu_programmes import rows as edu_rows  # noqa: E402
from tests.test_labour_market import ENT, build, job, rows_fixture  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
APP = open(os.path.join(HERE, "..", "src", "app.js"), encoding="utf-8").read()


def many():
    """60 civil entry roles (own field is enough), 5 nursing (too few, so widened), roles abroad."""
    r, i = edu_rows(), 1000
    for co in ("Beam, Slab & Co", "Girder"):
        for n in range(30):
            i += 1
            r.append(job(i, co, title="Site Engineer", cat="engineering/core_eng/civil", rt="junior", yoe=0, age_days=10 if n % 3 == 0 else 120,
                         loc="pune" if n % 2 else "chennai", skills=["autocad"] + (["revit"] if n % 4 == 0 else []), edu=None if n % 5 == 0 else "bachelors"))
    for n in range(4):
        i += 1
        r.append(job(i, "Girder", title="Site Engineer", cat="engineering/core_eng/civil", rt="junior", yoe=0, loc="berlin", scope="de", visa=n < 2, skills=["autocad"]))
    return r


class Parity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ctx = build(many(), ENT)

    def call(self, ep, picks=None, **kw):
        q = {k: [v] for k, v in kw.items()}
        if picks:
            q["pick"] = picks
        return lm.ENDPOINTS[ep](self.ctx, None, q)

    def opened(self, d, picks, **kw):
        """What the page sends for a click on a number of the answer `d`."""
        if (d.get("widening") or {}).get("steps"):
            kw["basis"] = d["widening"]["used"]
        return self.call("lm_roles", picks, **kw)["total"]

    def test_programme_card(self):
        kw = {"programme": "civil_eng", "country": "india"}
        d = self.call("lm_programme", **kw)
        self.assertFalse(d["widening"]["widened"])
        self.assertEqual(self.opened(d, [], **kw), d["entry_roles"])
        self.assertEqual(self.opened(d, ["new"], **kw), d["new_30d"])
        for row, dim, key, n in ((d["skills"]["top"][1], "skill", "skill", "roles"), (d["cities"][0], "city", "key", "roles"),
                                 (d["employers"][0], "company", "company", "programme_roles"), (d["education"][0], "education", "key", "roles"),
                                 (d["role_types"][0], "seniority", "key", "roles"), (d["employment_types"][0], "employment", "key", "roles")):
            self.assertEqual(self.opened(d, [f"{dim}:{row[key]}"], **kw), row[n], (dim, row[key]))
        self.assertEqual(self.opened(d, ["education:unstated"], **kw), d["education_fit"]["unstated"])
        # a company name with a comma, narrowed again
        e = next(x for x in d["employers"] if "," in x["company"])
        self.assertEqual(self.opened(d, ["company:" + e["company"], "new"], **kw), e["new_30d"])

    def test_roles_abroad(self):
        kw = {"programme": "civil_eng", "country": "india"}
        v = self.call("lm_programme", **kw)["visa"]
        self.assertEqual((v["roles_abroad"], v["roles_stating_sponsorship"]), (4, 2))
        self.assertEqual(self.call("lm_roles", ["abroad"], basis=v["basis"], **kw)["total"], 4)
        self.assertEqual(self.call("lm_roles", ["abroad", "visa_stated"], basis=v["basis"], **kw)["total"], 2)

    def test_a_widened_programme_opens_the_same_wider_set(self):
        kw = {"programme": "nursing_prog", "country": "india"}
        d = self.call("lm_programme", **kw)
        self.assertTrue(d["widening"]["widened"])
        for c in d["cities"]:
            self.assertEqual(self.opened(d, ["city:" + c["key"]], **kw), c["roles"])
        r = self.call("lm_roles", ["city:mumbai"], basis=d["widening"]["used"], **kw)
        self.assertTrue(r["widening"]["widened"])
        self.assertTrue(all(x["matched_by"].startswith("wider set: ") for x in r["roles"]))
        with self.assertRaises(ValueError):
            self.call("lm_roles", basis="nonsense", **kw)

    def test_unit_curriculum_snapshot_and_concept_cards(self):
        kw = {"unit": "All~pune~nursing_prog+civil_eng"}
        d = self.call("lm_unit", **kw)
        self.assertEqual(self.opened(d, [], **kw), d["entry_roles"])
        self.assertEqual(self.opened(d, ["skill:autocad"], **kw), next(s["roles"] for s in d["skills"]["top"] if s["skill"] == "autocad"))
        d = self.call("lm_curriculum", programme="civil_eng", taught="autocad")
        self.assertEqual(self.opened(d, ["skill:revit"], programme="civil_eng"), next(s["roles"] for s in d["missing"] if s["skill"] == "revit"))
        for r in self.call("lm_breakdown", by="city", level="entry")["rows"]:
            self.assertEqual(self.call("lm_roles", ["city:" + r["key"]], level="entry")["total"], r["roles"])
        for r in self.call("lm_employers", level="entry", country="india")["employers"]:
            self.assertEqual(self.call("lm_roles", ["company:" + r["company"]], level="entry", country="india")["total"], r["entry_roles"])
        c = self.call("lm_concepts", c="Nurse:nurse|patient care")["concepts"][0]
        got = self.call("lm_roles", kw="nurse,patient care")
        self.assertEqual(got["total"], c["roles"])
        self.assertRegex(got["roles"][0]["matched_by"], r"\((skill|title)\)")

    def test_other_audiences_filters(self):
        """The same drawer behind a region, sector or function number."""
        ctx, self.ctx = self.ctx, build(rows_fixture(), ENT)
        try:
            for dim in ("function", "country", "seniority", "sector", "level"):
                for r in self.call("lm_breakdown", by=dim)["rows"]:
                    if r["key"]:
                        self.assertEqual(self.call("lm_roles", [f"{dim}:{r['key']}"])["total"], r["roles"], (dim, r["key"]))
        finally:
            self.ctx = ctx

    def test_paging_order_and_fields(self):
        a = self.call("lm_roles", programme="civil_eng", country="india", limit="25")
        b = self.call("lm_roles", programme="civil_eng", country="india", limit="25", offset="25")
        self.assertTrue(a["has_more"])
        self.assertFalse({r["id"] for r in a["roles"]} & {r["id"] for r in b["roles"]})
        self.assertEqual([r["first_seen"] for r in a["roles"]], sorted((r["first_seen"] for r in a["roles"]), reverse=True))
        self.assertEqual(set(a["roles"][0]), {"id", "title", "company", "url", "city", "country", "level", "first_seen", "pay", "matched_by"})
        c = self.call("lm_roles", programme="civil_eng", country="india", sort="company", limit="100")
        names = [r["company"].lower() for r in c["roles"]]
        self.assertEqual(names, sorted(names))

    def test_bad_input(self):
        for pick in ("nope:1", "city", "city:"):
            with self.assertRaises(ValueError):
                self.call("lm_roles", [pick])
        with self.assertRaises(ValueError):
            self.call("lm_roles", ["skill:s%d" % i for i in range(9)])
        self.assertEqual(self.call("lm_roles", ["company:No Such Employer"])["total"], 0)

    def test_page_details_come_from_the_posting(self):
        class Cur:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def execute(self, sql, p): self.ids = p[0]
            def fetchall(self): return [(i, "Graduate Site Engineer", "https://acme.example/jobs/1", "Pune", 400000, None, "INR", "year") for i in self.ids]
        class Conn:
            def cursor(self): return Cur()
            def commit(self): pass
        r = lm_roles.lm_roles(self.ctx, Conn(), {"programme": ["civil_eng"], "limit": ["1"]})["roles"][0]
        self.assertEqual((r["title"], r["url"], r["pay"]), ("Graduate Site Engineer", "https://acme.example/jobs/1",
                                                          {"min": 400000.0, "max": None, "currency": "INR", "period": "year"}))


class Shared(unittest.TestCase):
    def test_every_audience_may_open_it(self):
        self.assertIn("lm_roles", audience_access.SHARED)
        for aud in audience_access.BY_AUDIENCE:
            self.assertTrue(audience_access.allowed(aud, "lm_roles"))

    def test_the_page_uses_the_shared_drawer(self):
        self.assertEqual(APP.count("function iaEvOpen("), 1)
        self.assertIn('if (k === "d") out.d = v;', APP.replace("else if", "if"))
        edu = APP[APP.index("// ==== UNIVERSITIES") if "// ==== UNIVERSITIES" in APP else APP.index('iaTab("edu_home"'):APP.index('iaTab("gov_home"')]
        self.assertGreater(len(re.findall(r"iaEvCol\(|iaEvPack\(|eduSkillCols\(", edu)), 20)
        self.assertEqual(set(lm_edu.ENDPOINTS) & {"lm_roles"}, set())


if __name__ == "__main__":
    unittest.main()
