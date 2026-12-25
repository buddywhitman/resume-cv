"""The campus batch report: aggregates only, small counts hidden, email matches the page."""
import datetime
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import campus_report as R

NOW = datetime.datetime(2026, 12, 21, 4, 10, tzinfo=datetime.timezone.utc)


def report(**over):
    base = {"name": "Demo <College>", "joined": 42, "seat_limit": 300, "active": 12, "applications_week": 31,
            "applications_by_type": [], "open_roles": [{"branch": "cse", "open": 800, "students": None}],
            "skills": [{"skill": "python", "demand": 60, "resumes": None, "taught": False,
                        "action": "Add to a course or lab"}],
            "postings_read": 900, "resumes": None, "has_syllabus": True,
            "ends_on": datetime.date(2027, 2, 1), "as_of": NOW}
    base.update(over)
    return base


class SmallCounts(unittest.TestCase):
    def test_under_five_is_never_a_number(self):
        self.assertIsNone(R.cell(4))
        self.assertIsNone(R.cell(0))
        self.assertEqual(R.cell(5), 5)
        self.assertEqual(R.shown(None), "fewer than 5")

    def test_the_page_hides_them_and_escapes_the_name(self):
        body = R.render(report(active=None, applications_week=None), "tok")["body"]
        self.assertIn("fewer than 5", body)
        self.assertIn("not shown below 5 active", body)
        self.assertIn("Demo &lt;College&gt;", body)
        self.assertNotIn("<College>", body)
        self.assertIn("too few resumes", body)
        few = R.render(report(resumes=12), "tok")["body"]
        self.assertIn("fewer than 5 students", few)


    def test_a_hidden_branch_cannot_be_subtracted_from_the_total(self):
        # 37 and 3: showing 37 beside "40 joined" gives the 3 away, so neither is shown.
        self.assertIsNone(R.branch_cells({"cse": 37, "ece": 3}))
        # A third branch goes with it only as far as needed; the largest can still be shown.
        self.assertEqual(R.branch_cells({"cse": 37, "ece": 3, "it": 9}), {"cse": 37, "ece": None, "it": None})
        # Two hidden branches that together are still under five would name a tiny group.
        self.assertEqual(R.branch_cells({"cse": 37, "ece": 1, "it": 1, "mech": 9}),
                         {"cse": 37, "ece": None, "it": None, "mech": None})
        self.assertEqual(R.branch_cells({"cse": 37, "ece": 8, "it": 0}), {"cse": 37, "ece": 8, "it": 0})
        self.assertEqual(R.branch_cells({"cse": 0}), {"cse": 0})

    def test_neither_count_is_on_the_page_or_in_the_email(self):
        r = report(joined=40, by_branch=False, open_roles=[{"branch": "cse", "open": 800, "students": None},
                                                           {"branch": "ece", "open": 90, "students": None}])
        subject, text, page = R.email_text(r, "u")
        for out in (R.render(r, "tok")["body"], text, page, subject):
            self.assertNotRegex(out, r"\b(37|3)\b(?!\d| Feb|px)(?! students with a resume)")
        self.assertNotIn("Students joined</th>", R.render(r, "tok")["body"])


class Email(unittest.TestCase):
    def test_numbers_match_the_report(self):
        subject, text, page = R.email_text(report(), "https://x.test/campus/report/tok")
        self.assertEqual(subject, "Your college: 12 students active, 31 applications this week")
        self.assertIn("42 of 300 students have joined.", text)
        self.assertIn("800", text)
        self.assertIn("https://x.test/campus/report/tok", page)

    def test_a_tiny_batch_gets_no_activity_numbers(self):
        subject, text, _ = R.email_text(report(joined=3, active=None, applications_week=None), "u")
        self.assertEqual(subject, "Your college: 3 students joined so far")
        self.assertNotIn("Applications", text)


class Wiring(unittest.TestCase):
    def test_branches_map_to_categories_and_other_reads_everything(self):
        import taxonomy
        import campus
        for branch in campus.BRANCHES:
            self.assertIn(branch, R.BRANCH_CATEGORIES)
            for c in R.BRANCH_CATEGORIES[branch]:
                self.assertTrue(any(p == c or p.startswith(c + "/") for p in taxonomy.CATEGORY_INDEX), c)
        self.assertEqual(R._categories(["cse", "other"]), [])

    def test_cron_runs_it(self):
        cron = open(os.path.join(os.path.dirname(__file__), "..", "..", "ops", "edge-node", "crontab")).read()
        self.assertIn("/app/campus_report.py", cron)


if __name__ == "__main__":
    unittest.main()
