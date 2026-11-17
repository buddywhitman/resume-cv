"""Kula boards (careers.kula.ai): one JSON endpoint per account; postings carry their own
description, offices and launch date, and live at careers.kula.ai/<account>/<id>."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import scraper  # noqa: E402

TARGET = {"id": "acko", "name": "Acko", "scrape_url": "https://careers.kula.ai/acko"}

# Shape of a real response (trimmed), 2026-10-09.
ROWS = [
    {"id": 28858, "title": "Manager- Group Health & Personal Accident", "listed": True,
     "is_confidential": False, "launch_at": "2026-09-24T04:53:51.000Z",
     "ats_job": {"job_description": "<h3>About Job</h3><p>4+ years of Group Underwriting.</p>",
                 "offices": [{"name": "New Delhi", "city": None, "state": None, "country": None,
                              "remote": True, "workplace": "remote"}]}},
    {"id": 35084, "title": "Product Designer", "listed": True, "is_confidential": False,
     "launch_at": "2026-10-01T00:00:00.000Z",
     "ats_job": {"job_description": "<p>Figma.</p>",
                 "offices": [{"name": "Bengaluru HQ", "city": "Bengaluru", "state": "Karnataka",
                              "country": "India", "remote": False, "workplace": "office"}]}},
    {"id": 1, "title": "Confidential Search", "listed": True, "is_confidential": True, "ats_job": {}},
    {"id": 2, "title": "Unlisted Role", "listed": False, "ats_job": {}},
]


class TestKula(unittest.TestCase):
    def test_account_comes_from_the_board_url(self):
        self.assertEqual(scraper.KulaScraper.account(TARGET), "acko")

    def test_parse(self):
        jobs = {j.title: j for j in scraper.KulaScraper.parse(ROWS, TARGET, "acko")}
        self.assertEqual(sorted(jobs), ["Manager- Group Health & Personal Accident", "Product Designer"])
        m = jobs["Manager- Group Health & Personal Accident"]
        self.assertEqual(m.url, "https://careers.kula.ai/acko/28858")
        self.assertEqual(m.location, "Remote (New Delhi)")
        self.assertEqual(m.posted_at, "2026-09-24")
        self.assertIn("Group Underwriting", m.description)
        self.assertEqual(jobs["Product Designer"].location, "Bengaluru, Karnataka, India")

    def test_kula_is_dispatched(self):
        import inspect
        self.assertIn('"kula_api": kula_scraper', inspect.getsource(scraper.scrape_target))


if __name__ == "__main__":
    unittest.main()
