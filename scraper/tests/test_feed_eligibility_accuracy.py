"""Who sees what, per persona: levels, similar-section reach and ordering (engine on synthetic rows).

The product rule: exact matches first, then "similar jobs" that are VERY relaxed. Nothing is
hidden unless a hard criterion disqualifies the person (a level or years they clearly lack, an
internship for an experienced professional, a field that needs a licence, a country they cannot
work in). Similar roles are ordered by distance from what the person picked.
"""
import os
import unittest

import numpy as np

import feed_index as fi
from tests.test_feed_index import _row, _index, _Companies

CITY = {"bengaluru": ["bengaluru", "bangalore"], "hyderabad": ["hyderabad"]}
IN = "Bengaluru, India"
MECH = ["engineering/core_eng/mechanical", "engineering/hardware/robotics", "engineering/core_eng/energy"]

# The real user who motivated this: working, 0-1 YOE, mechanical graduate in India.
SOORYA = {"categories": MECH, "cities": ["bengaluru", "hyderabad"], "location_countries": ["in"],
          "work_auth": {"in": ["authorised", "citizen"]}, "employment_types": ["full_time"],
          "education": "bachelors", "education_status": "completed", "stage": "professional",
          "exp": [0, 1], "skills": ["autocad", "solidworks", "excel"],
          "requires_sponsorship": False, "open_to_relocation": False}

ROWS = [
    # exact: his own field, entry level
    (1, "Design Engineer (Mechanical)", "engineering/core_eng/mechanical", IN, "india", dict(rt="junior", yoe=1)),
    (2, "Graduate Engineer Trainee - Mechanical", "engineering/core_eng/mechanical", IN, "india", dict(rt="new_grad")),
    # similar, entry level, other fields: all must be reachable
    (10, "Graduate Engineer Trainee - Civil", "engineering/core_eng/civil", IN, "india", dict(rt="new_grad")),
    (11, "Graduate Engineer Trainee - Electrical", "engineering/core_eng/electrical", IN, "india", dict(rt="new_grad")),
    (12, "Production Trainee", "operations/manufacturing", IN, "india", dict(rt="new_grad")),
    (13, "Quality Associate", "operations/manufacturing/quality", IN, "india", dict(rt="junior", yoe=1)),
    (14, "Supply Chain Associate", "operations/supply_chain", IN, "india", dict(rt="junior", yoe=0)),
    (15, "Procurement Trainee", "operations/supply_chain/procurement", IN, "india", dict(rt="new_grad")),
    (16, "Technical Sales Engineer (Fresher)", "business/sales", IN, "india", dict(rt="new_grad")),
    (17, "Business Analyst Trainee", "data_ai/data/analytics", IN, "india", dict(rt="new_grad", skills=["excel"])),
    (18, "Technical Support Associate", "business/customer/support", IN, "india", dict(rt="junior", yoe=0)),
    (19, "Project Coordinator", "product/program", IN, "india", dict(rt="junior", yoe=1)),
    (20, "Management Trainee", "business", IN, "india", dict(rt="new_grad")),
    (21, "CAD Drafter", "engineering/core_eng/civil", IN, "india", dict(rt="junior", yoe=0, skills=["autocad"])),
    (22, "Field Service Engineer", "trades", IN, "india", dict(rt="junior", yoe=1)),
    # a placeholder "mid" guess: stays reachable, below the stated entry roles
    (30, "Operations Executive", "operations", IN, "india", dict(rt="mid", yoe=2, inferred=("seniority", "experience"))),
    # hard disqualifiers
    (40, "Senior Mechanical Engineer", "engineering/core_eng/mechanical", IN, "india", dict(rt="senior", yoe=6)),
    (41, "Lead Design Engineer", "engineering/core_eng/mechanical", IN, "india", dict(rt="senior", yoe=5, inferred=("seniority", "experience"))),
    (42, "District Manager", "operations", IN, "india", dict(rt="mid", yoe=2, inferred=("seniority", "experience"))),
    (43, "Mechanical Engineer", "engineering/core_eng/mechanical", IN, "india", dict(rt="mid", yoe=8)),
    (44, "Graduate Engineer Trainee", "engineering/core_eng/mechanical", "Austin, TX", "us", dict(rt="new_grad", visa=False)),
    (45, "Staff Nurse", "healthcare/nursing", IN, "india", dict(rt="junior", yoe=1)),
    (46, "Junior Associate, Litigation", "legal/litigation", IN, "india", dict(rt="junior", yoe=1)),
]


def _rows():
    out = []
    for i, title, cat, loc, scope, kw in ROWS:
        out.append(_row(i, title, cat, loc, scope, **kw))
    return out


class SooryaFeed(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ix = _index(_rows())
        cls.eng = fi.Engine(CITY, lambda: _Companies(), min_rows=1)
        cls.r = cls.eng.run(cls.ix, dict(SOORYA), {})
        ids = cls.ix.id[cls.r.order]
        cls.pos = {int(i): k for k, i in enumerate(ids)}
        cls.exact = {int(i) for i in ids[cls.r.exact]}

    def test_both_sections_are_non_empty_with_work_auth_set(self):
        # Regression: on 7 Oct this profile saw an empty feed whenever work authorisation was set.
        self.assertGreater(self.r.total, 0)
        self.assertGreater(len(self.exact), 0)
        self.assertGreater(self.r.total - len(self.exact), 0)

    def test_own_field_is_exact(self):
        self.assertTrue({1, 2} <= self.exact, self.exact)

    def test_entry_roles_in_other_fields_are_all_similar_not_hidden(self):
        for i in (10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22):
            self.assertIn(i, self.pos, f"row {i} hidden")
        # Neighbouring engineering disciplines may count as exact (widen_leaves); the rest are similar.
        for i in (12, 13, 14, 15, 16, 17, 18, 19, 20, 22):
            self.assertNotIn(i, self.exact, f"row {i} should be a similar role")

    def test_hard_disqualifiers_are_hidden(self):
        for i, why in ((40, "senior"), (41, "lead title"), (42, "manager with reports"),
                       (43, "8 years stated"), (44, "wrong country, no sponsorship wanted")):
            self.assertNotIn(i, self.pos, why)

    def test_placeholder_mid_ranks_below_stated_entry_roles_in_far_fields(self):
        mid = self.pos[30]
        for i in (12, 15, 20):
            self.assertLess(self.pos[i], mid, f"row {i} should come before the guessed-mid row")

    def test_exact_first(self):
        self.assertLess(max(self.pos[1], self.pos[2]), min(self.pos[i] for i in (10, 12, 30)))

    def test_closer_field_comes_first(self):
        # civil engineering sits next to mechanical; supply chain and sales are further out.
        self.assertLess(self.pos[10], self.pos[16])


class StudentAndSenior(unittest.TestCase):
    ROWS = [
        (1, "Software Engineering Intern", "engineering/software", IN, "india", dict(rt="internship", emp="internship")),
        (2, "Software Engineer I", "engineering/software", IN, "india", dict(rt="junior", yoe=0)),
        (3, "Graduate Software Engineer", "engineering/software", IN, "india", dict(rt="new_grad")),
        (4, "Senior Software Engineer", "engineering/software", IN, "india", dict(rt="senior", yoe=6)),
        (5, "Staff Software Engineer", "engineering/software", IN, "india", dict(rt="senior", yoe=8, inferred=("seniority", "experience"))),
        (6, "Engineering Manager", "engineering/software", IN, "india", dict(rt="mid", yoe=2, inferred=("seniority", "experience"))),
        (7, "Software Engineer III", "engineering/software", IN, "india", dict(rt="senior", yoe=0)),
        (8, "Engineering Director", "engineering/software", IN, "india", dict(rt="lead_exec", yoe=10)),
        (9, "Junior Art Director", "design", IN, "india", dict(rt="junior", yoe=0)),
        (10, "Lead Generation Associate", "business/sales", IN, "india", dict(rt="junior", yoe=0)),
        (11, "Staff Nurse", "business/customer", IN, "india", dict(rt="junior", yoe=0)),
        (12, "Principal Software Engineer", "engineering/software", IN, "india", dict(rt="lead_exec", yoe=12)),
        (13, "Associate Software Engineer", "engineering/software", IN, "india", dict(rt="junior", yoe=1)),
        (14, "Software Engineer", "engineering/software", IN, "india", dict(rt="mid", yoe=3)),
    ]

    @classmethod
    def setUpClass(cls):
        cls.ix = _index([_row(i, t, c, l, s, **kw) for i, t, c, l, s, kw in cls.ROWS])
        cls.eng = fi.Engine(CITY, lambda: _Companies(), min_rows=1)

    def ids(self, p):
        r = self.eng.run(self.ix, p, {})
        return {int(i) for i in self.ix.id[r.order]}

    base = {"categories": ["engineering/software"], "cities": ["bengaluru"], "location_countries": ["in"],
            "work_auth": {"in": ["citizen"]}, "education": "bachelors"}

    def test_student_sees_entry_and_not_senior(self):
        p = dict(self.base, education_status="pursuing", stage="in_college", exp=[0, 1],
                 employment_types=["internship", "full_time"])
        got = self.ids(p)
        self.assertTrue({1, 2, 3, 9, 10, 11, 13} <= got, got)
        self.assertFalse({4, 5, 6, 7, 8, 12, 14} & got, got)

    def test_senior_profile_sees_senior_not_interns(self):
        p = dict(self.base, education_status="completed", stage="professional", exp=[8, 12],
                 employment_types=["full_time"])
        got = self.ids(p)
        self.assertTrue({4, 5, 6, 8, 12} <= got, got)
        self.assertNotIn(1, got)     # internship
        self.assertNotIn(3, got)     # new grad programme

    def test_mid_profile_reaches_a_year_above_its_range(self):
        p = dict(self.base, education_status="completed", stage="professional", exp=[1, 2],
                 employment_types=["full_time"])
        self.assertIn(14, self.ids(p))       # asks 3 years, person has up to 2
        p["exp"] = [0, 1]
        self.assertNotIn(5, self.ids(p))


@unittest.skipUnless(os.environ.get("FEED_SQL_REGRESSION_DSN"), "needs a populated jobs table (set FEED_SQL_REGRESSION_DSN)")
class SooryaSqlFallback(unittest.TestCase):
    """The SQL feed (?engine=sql) must give the same real user non-empty exact and similar sections."""

    def test_work_auth_set_is_not_empty(self):
        import json
        import psycopg2
        import dashboard
        conn = psycopg2.connect(os.environ["FEED_SQL_REGRESSION_DSN"])
        conn.set_session(readonly=True)
        prof = {"education_level": "bachelors", "education_status": "completed", "status": "Already working",
                "exp_min": 0, "exp_max": 1, "skills": ["autocad", "solidworks"], "cities": ["bengaluru"],
                "stage": "professional", "categories": MECH, "work_auth": {"in": ["authorised", "citizen"]},
                "location_countries": ["in"], "employment_types": ["full_time"]}
        with conn.cursor() as cur:
            r = dashboard.build_feed_relaxed(cur, {"search_query": "", "resume_text": "",
                                                   "user_prefs_str": json.dumps(prof), "page_size": 50})
        self.assertGreater(r.match_total, 0)
        self.assertGreater(getattr(r, "exact_total", 0) or 0, 0)
        self.assertGreater(r.match_total, r.exact_total)


if __name__ == "__main__":
    unittest.main()
