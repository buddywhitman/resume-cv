"""Categories: title -> path table, and parent / related / far ordering of the similar section."""
import unittest

import numpy as np

import feed_index as fi
import taxonomy
from tests.test_feed_index import _row, _index, _Companies

# (title, expected path prefix). A prefix because the tagger may legitimately go one level deeper.
CLASSIFY = [
    ("Mechanical Engineer", "engineering/core_eng/mechanical"),
    ("Mechanical Engineering Intern", "engineering/core_eng/mechanical"),
    ("Mechanical Engineering Technologist", "engineering/core_eng/mechanical"),
    ("Hydromechanical Engineer (Hydropower)", "engineering/core_eng/mechanical"),
    ("Engineer, Mechanical Engineering", "engineering/core_eng/mechanical"),
    ("Civil Engineering Graduate", "engineering/core_eng/civil"),
    ("Draftsperson - Hydropower Projects", "engineering/core_eng/civil"),
    ("BIM Modeler", "engineering/core_eng/civil"),
    ("Chemical Engineering Associate", "engineering/core_eng/chemical"),
    ("Process Engineer", "engineering/core_eng/chemical"),
    ("Electrical Engineering Intern", "engineering/hardware"),
    ("Electrical Design Engineer", "engineering/hardware"),
    ("Backend Software Engineer", "engineering/software/backend"),
    ("Data Analyst", "data_ai/data/analytics"),
    ("Machine Learning Engineer", "data_ai"),
    ("Product Designer", "design/product_design"),
    ("Product Manager", "product/pm"),
    ("Account Executive", "business/sales/ae"),
    ("Customer Success Manager", "business/customer/cs"),
    ("Staff Nurse", "healthcare/nursing"),
    ("Registered Nurse", "healthcare/nursing"),
    ("Physical Therapist", "healthcare/allied_health/physio"),
    ("Staff Accountant", "finance/accounting/accountants"),
    ("Electrician", "trades/electrical_trade/electricians"),
    ("Software Engineer", "engineering/software"),
]


class CategoryTable(unittest.TestCase):
    def test_table(self):
        bad = []
        for title, want in CLASSIFY:
            got = taxonomy.classify_category(title, "")
            if not got.startswith(want):
                bad.append(f"{title!r} -> {got!r} (want {want}*)")
        self.assertFalse(bad, "\n".join(bad))

    def test_ancestors(self):
        self.assertEqual(taxonomy.category_ancestors("engineering/core_eng/mechanical")[0], "engineering")


IN = "Bengaluru, India"
CITY = {"bengaluru": ["bengaluru", "bangalore"]}


class SimilarOrdering(unittest.TestCase):
    """exact > parent category / sibling > rest of the field > related field > far field."""
    ROWS = [
        (1, "Design Engineer", "engineering/core_eng/mechanical", dict(rt="junior")),
        (2, "Project Engineer", "engineering", dict(rt="junior")),                       # parent
        (3, "Civil Engineer", "engineering/core_eng/civil", dict(rt="junior")),            # sibling
        (4, "Software Engineer", "engineering/software/backend", dict(rt="junior")),       # same field
        (5, "Production Associate", "operations/manufacturing", dict(rt="junior")),        # related field
        (6, "Barista", "hospitality/fnb/barista", dict(rt="junior")),                              # far
        (7, "Retail Associate", "hospitality/retail_ops/store_associates", dict(rt="junior")),              # far
    ]

    @classmethod
    def setUpClass(cls):
        cls.ix = _index([_row(i, t, c, IN, "india", **kw) for i, t, c, kw in cls.ROWS])
        cls.eng = fi.Engine(CITY, lambda: _Companies(), min_rows=1)
        p = {"categories": ["engineering/core_eng/mechanical"], "cities": ["bengaluru"],
             "location_countries": ["in"], "work_auth": {"in": ["citizen"]}, "education": "bachelors",
             "education_status": "completed", "stage": "professional", "exp": [0, 1],
             "employment_types": ["full_time"]}
        r = cls.eng.run(cls.ix, p, {})
        cls.pos = {int(i): k for k, i in enumerate(cls.ix.id[r.order])}
        cls.exact = {int(i) for i in cls.ix.id[r.order[r.exact]]}

    def test_exact_first_and_only_the_pick(self):
        # Sibling leaves under the same parent count as exact by design (taxonomy.widen_leaves).
        self.assertIn(1, self.exact)
        self.assertFalse(self.exact & {4, 5, 6, 7})
        self.assertLessEqual(self.pos[1], min(self.pos[i] for i in (2, 4, 5, 6, 7)))

    def test_parent_before_rest_of_field_before_related_before_far(self):
        p = self.pos
        self.assertLess(p[2], p[4])
        self.assertLess(p[3], p[4])
        self.assertLess(p[4], p[6])
        self.assertLess(p[5], p[6])

    def test_nothing_is_hidden(self):
        self.assertEqual(set(self.pos), {1, 2, 3, 4, 5, 6, 7})


class RecruitersAreRecruiters(unittest.TestCase):
    """Titles from the live index, 2 January 2027: filed under nursing, factory safety, sales and AI before."""

    def test_whoever_they_recruit(self):
        for title in ("Travel Nurse Recruiter", "Locum Tenens Physician Recruiter", "Sr. Sales & Marketing Recruiter", "Recruiting Coordinator",
                      "Education and Recruiting Coordinator", "Fleet Recruiting Manager", "Manager, Recruiting Operations",
                      "Manager, Business Recruiting - Enterprise Sales", "Sr. Recruiting Business Partner", "Provider Recruiting Associate - Therapy"):
            self.assertTrue(taxonomy.classify_category(title, "nursing physician sales machine learning safety").startswith("people/recruiting"), title)

    def test_a_hiring_event_or_bonus_is_not_the_job(self):
        for title, want in (("[Recruitment Drive ] Associate Engineer , Sr Associate Engineer", "engineering"),
                            ("Cabin Crew Recruitment Day - Dublin", "operations/maritime_aviation/aviation_crew"),
                            ("Physician (Gastroenterologist w/Recruitment/Relocation Incentive-EDRP)", "healthcare/physician")):
            self.assertTrue(taxonomy.classify_category(title).startswith(want), title)

    def test_building_or_selling_recruiting_software_is_not_recruiting(self):
        for title, want in (("Software Engineer, Recruiting Products", "engineering"), ("Product Manager, Talent Acquisition", "product"),
                            ("Account Executive, Talent Acquisition Software", "business/sales")):
            self.assertTrue(taxonomy.classify_category(title).startswith(want), title)

if __name__ == "__main__":
    unittest.main()
