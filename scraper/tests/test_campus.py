"""Campus pilot kit (BL-22): the /campus demo and pilot requests (campus.py).

The acceptance tests in master plan section 3.1 that apply to slice 1: the demo shows only
labelled sample data, never real student data; eligibility uses batch year, degree and branch
only; no institution is named anywhere; and the routes are wired.
"""
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import campus  # noqa: E402

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DASH = open(os.path.join(HERE, "dashboard.py"), encoding="utf-8").read()


class SampleTests(unittest.TestCase):
    def test_sample_is_labelled_and_deterministic(self):
        a = campus.sample(2027, "engineering", "cse", 120)
        b = campus.sample(2027, "engineering", "cse", 120)
        self.assertTrue(a["sample"])
        self.assertEqual(a, b)

    def test_numbers_are_consistent(self):
        for field in campus.DISCIPLINES:
            for spec in campus.specialisations(field):
                d = campus.sample(2027, field, spec, 300)
                self.assertLessEqual(d["joined"], d["students"])
                self.assertLessEqual(d["active"], d["joined"])
                self.assertEqual(sum(c["applications"] for c in d["by_category"]), d["applications"])

    def test_bad_input_is_clamped_not_echoed(self):
        d = campus.sample("<script>", "nope", "x' OR 1=1", "abc")
        self.assertEqual(d["field"], "engineering")
        self.assertEqual(d["spec"], "cse")
        self.assertEqual(d["students"], 120)
        self.assertNotIn("<script>", str(d))
        self.assertEqual(campus.sample(2027, "btech", "cse", 99999)["students"], 1000)
        self.assertEqual(campus.sample(2027, "btech", "cse", -5)["students"], 10)

    def test_never_cgpa_or_backlogs(self):
        text = (campus.page_body() + str(campus.sample())).lower()
        for banned in ("cgpa", "gpa", "backlog", "percentage"):
            self.assertNotIn(banned, text.replace("no cgpa or backlog filter", ""))


class PageTests(unittest.TestCase):
    def test_page_says_sample_and_has_pilot_form(self):
        body = campus.page_body()
        self.assertIn("Sample data.", body)
        self.assertIn("Close the gap between what you teach and who is hiring.", body)
        self.assertIn("Start a 15-day pilot", body)
        self.assertIn("/api/campus/pilot-request", body)
        self.assertIn("/api/campus/sample", body)
        self.assertIn('name="_honey"', body)

    def test_no_price_on_the_public_page(self):
        # The pilot fee is an assumption until tested in the first meetings (master plan 3.1).
        self.assertNotRegex(campus.page_body(), r"₹\s*\d|Rs\.?\s*\d|INR\s*\d|\$\s*\d")

    def test_no_institution_named(self):
        src = open(os.path.join(HERE, "campus.py"), encoding="utf-8").read().lower()
        # Whole words: "unit testing" is not NIT.
        for name in ("manipal", "mahe", "amity", "iit", "nit", "vit", "bits pilani"):
            self.assertNotRegex(src, r"\b" + re.escape(name) + r"\b")


class GapTests(unittest.TestCase):
    def test_three_way_gap_and_actions(self):
        d = campus.sample(2027, "engineering", "cse", 120)
        g = d["skill_gap"]
        self.assertGreaterEqual(len(g), 6)
        self.assertEqual([x["demand"] for x in g], sorted((x["demand"] for x in g), reverse=True))
        for x in g:
            self.assertIn(x["taught"], ("taught", "elective", "not taught"))
            self.assertTrue(0 <= x["resumes"] <= 100 and 0 <= x["demand"] <= 100)
            if x["taught"] == "not taught" and x["demand"] >= 30:
                self.assertEqual(x["owner"], "hod")

    def test_every_specialisation_has_new_asks_nobody_teaches(self):
        for field in campus.DISCIPLINES:
            for spec in campus.specialisations(field):
                new = [g for g in campus.sample(2027, field, spec)["skill_gap"] if g["emerging"]]
                self.assertEqual(len(new), 2, (field, spec))
                self.assertTrue(all(g["taught"] == "not taught" for g in new))

    def test_specialisations_follow_the_discipline(self):
        d = campus.sample(2027, "nursing", "cse")
        self.assertIn(d["spec"], campus.specialisations("nursing"))
        for name in ("engineering", "medicine", "hospitality", "management", "commerce", "nursing", "health",
                     "architecture", "physical_sci", "humanities", "media", "design"):
            self.assertIn(name, campus.DISCIPLINES)

    def test_the_sample_holds_no_market_figure(self):
        # Open roles, skill demand and trend are live or absent, never made up.
        d = campus.sample()
        for k in ("open_roles", "market", "trend", "not_eligible", "outcomes", "placed", "prep"):
            self.assertNotIn(k, d)
        self.assertNotIn("asked", d["courses"][0])
        self.assertNotIn("Open roles", d["email"]["body"])
        for e in d["employers"]:
            self.assertTrue(e["name"].startswith("Sample employer "), e["name"])
            self.assertNotIn("contact", e)       # we never suggest a person

    def test_live_block_is_real_or_hidden(self):
        prog = {"as_of": "2026-12-25T04:00:00+00:00", "programme": {"name": "Civil"}, "entry_roles": 41, "employers_count": 12, "new_30d": 9,
                "widening": {"widened": True, "used": "parent functions"}, "trend": {"weeks": ["2026-12-14"], "values": [3]},
                "skills": {"top": [{"skill": "autocad", "share": .4}], "enough": False, "roles_with_skills": 11}}
        calls = []

        def fetch(sub, query):
            calls.append((sub, query))
            return (200, prog) if sub == "lm_programme" else (200, {"programmes_rows": [{"id": "cse", "entry_roles": 5, "employers": 2, "new_30d": 1}]})
        d = campus.live(fetch, "engineering", "civil")
        self.assertEqual((d["entry_roles"], d["employers"], d["new_30d"], d["as_of"], d["wider"]), (41, 12, 9, "2026-12-25", "parent functions"))
        self.assertEqual((d["skills"], d["trend"]), ([], None))          # too few roles name a skill; too few weeks
        self.assertEqual([m["field"] for m in d["market"]], ["engineering"])
        self.assertEqual(calls[0][1]["programme"], ["civil_eng"])
        campus.live(fetch, "<script>", "x")                               # free text never reaches the index
        self.assertEqual(calls[2][1]["programme"], ["cse"])
        self.assertIsNone(campus.live(lambda *a: (503, {})))
        self.assertIsNone(campus.live(lambda *a: 1 / 0))
        body = campus.page_body()
        self.assertRegex(body, r'<section id="cpLive"[^>]* hidden>')
        self.assertIn("$('cpLive').hidden=!L", body)

    def test_every_specialisation_has_a_catalogue_programme(self):
        import programmes
        for f in campus.DISCIPLINES:
            for k in campus.specialisations(f):
                self.assertIsNotNone(programmes.get(campus.PROGRAMME_FOR[(f, k)]), (f, k))

    def test_the_page_promises_only_what_the_workspace_does(self):
        body = campus.page_body()
        for gone in ("placements page", "Why a role was out of reach", "Outcomes students logged", "Your logo", "eligible roles per branch", "opt in"):
            self.assertNotIn(gone, body)
        import b2b_pages
        cases = " ".join(" ".join(c) for c in b2b_pages.AUDIENCES["universities"]["cases"])
        self.assertNotIn("scorecard", cases.lower())
        self.assertNotIn("live demo", open(b2b_pages.__file__, encoding="utf-8").read())
        self.assertIn(".cp-stack td[data-l]::before", campus.PAGE_CSS)    # a phone labels every column instead of cutting one off

    def test_choices_apply_without_a_button(self):
        body = campus.page_body()
        self.assertNotIn(">Update</button>", body)
        for name in ("field", "spec", "batch", "students"):
            self.assertIn(f'name="{name}"', body)

    def test_page_has_role_views_and_first_render(self):
        body = campus.page_body()
        for v in ("placement", "hod", "provost"):
            self.assertIn(f'data-cpview="{v}"', body)
        # Owner, 2026-12-24: the page opens on the HoD or dean view.
        self.assertIn('data-cpview="hod" aria-pressed="true"', body)
        self.assertIn('data-view="hod"', body)
        self.assertIn("window.CP_FIRST=", body)
        self.assertNotIn("</script><", body.split("window.CP_FIRST=")[1].split(";(function")[0])


class RequestTests(unittest.TestCase):
    def test_valid_request(self):
        req, bad = campus.normalise_request({"name": " Asha  Rao ", "college": "A College",
                                             "phone": "+91 98765 43210", "email": "Asha@Example.edu",
                                             "batch": "2027", "degree": "btech", "branch": "cse",
                                             "students": "150"})
        self.assertEqual(bad, [])
        self.assertEqual(req["name"], "Asha Rao")
        self.assertEqual(req["email"], "asha@example.edu")
        self.assertEqual(req["students"], 150)

    def test_errors_name_the_field(self):
        _, bad = campus.normalise_request({"name": "", "college": "x", "phone": "12ab", "email": "nope"})
        self.assertEqual(set(bad), {"name", "college", "phone", "email"})
        _, bad = campus.normalise_request(None)
        self.assertIn("phone", bad)

    def test_optional_fields_stay_empty(self):
        req, bad = campus.normalise_request({"name": "Asha", "college": "A College", "phone": "9876543210"})
        self.assertEqual(bad, [])
        self.assertIsNone(req["batch"])
        self.assertIsNone(req["degree"])
        self.assertIsNone(req["students"])


class WiringTests(unittest.TestCase):
    def test_routes(self):
        self.assertIn('elif path in ("/campus", "/campus/"):', DASH)
        self.assertIn('event="campus_demo_viewed"', DASH)
        self.assertIn('elif path == "/api/campus/sample":', DASH)
        self.assertIn('if path == "/api/campus/pilot-request":', DASH)
        self.assertIn('elif path == "/api/admin/campus-pilots":', DASH)
        self.assertIn("cur.execute(campus.SCHEMA_SQL)", DASH)
        self.assertIn("campus.SCHEMA_SQL", DASH[DASH.index("parts = [inspect.getsource(init_db_schema)"):][:900])

    def test_admin_list_is_admin_only(self):
        i = DASH.index('elif path == "/api/admin/campus-pilots":')
        self.assertIn("self.require_admin_auth()", DASH[i:i + 300])

    def test_analytics_carry_no_contact_details(self):
        i = DASH.index('analytics.capture("pilot_requested"')
        call = DASH[i:i + 400]
        for pii in ("name=", "phone=", "email=", "college="):
            self.assertIsNone(re.search(r"\b" + pii, call), pii)

    def test_public_and_indexed(self):
        self.assertIn('"/campus"', DASH[DASH.index("_ROBOTS_ALLOW = "):][:200])
        self.assertIn("/campus</loc>", DASH)


if __name__ == "__main__":
    unittest.main()
