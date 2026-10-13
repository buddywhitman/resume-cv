"""Naukri rows come from the JSON its own search page receives: the listed hiring company,
place, experience, disclosed salary and Naukri's job URL -- never an invented employer."""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import scraper  # noqa: E402

TARGETS = {t["id"]: t for t in json.loads((Path(__file__).parent.parent / "targets.json").read_text(encoding="utf-8"))}
N = scraper.NaukriScraper

# Shape of a real jobapi/v3/search response (trimmed), 2026-10-09.
DATA = {"noOfJobs": 2960, "jobDetails": [
    {"title": "Staff Nurse", "jobId": "070526019727", "companyName": "Apollo Health and Lifestyle (AHLL)",
     "placeholders": [{"type": "experience", "label": "1-6 Yrs"}, {"type": "salary", "label": "Not disclosed"},
                      {"type": "location", "label": "Mumbai(Kanjurmarg), Mumbai Suburban"}],
     "jdURL": "/job-listings-staff-nurse-apollo-health-and-lifestyle-ahll-mumbai-mumbai-suburban-1-to-6-years-070526019727",
     "jobDescription": "Administering prescribed medications<br><br>Minimum 1 Year experience",
     "createdDate": 1791347874854, "minimumExperience": "1", "maximumExperience": "6",
     "salaryDetail": {"minimumSalary": 0, "maximumSalary": 0, "currency": "INR", "hideSalary": True}},
    {"title": "Area Sales Manager - Paints", "jobId": "1", "companyName": "Berger Paints",
     "placeholders": [{"type": "location", "label": "Lucknow"}], "jdURL": "/job-listings-asm-1",
     "createdDate": 1791399631451, "minimumExperience": "3",
     "salaryDetail": {"minimumSalary": 600000, "maximumSalary": 900000, "currency": "INR", "hideSalary": False}},
    {"title": "Staff Nurse", "jobId": "2", "companyName": "", "jdURL": "/job-listings-2"},
    {"title": "Graphic Designer", "jobId": "3", "companyName": "Some Studio"},
]}


class TestNaukriReader(unittest.TestCase):
    def setUp(self):
        self.rows = {j.company: j for j in N.parse(DATA, TARGETS["naukri"])}

    def test_rows_need_an_employer_and_a_job_url(self):
        self.assertEqual(sorted(self.rows), ["Apollo Health and Lifestyle (AHLL)", "Berger Paints"])

    def test_fields(self):
        nurse = self.rows["Apollo Health and Lifestyle (AHLL)"]
        self.assertEqual(nurse.url, "https://www.naukri.com/job-listings-staff-nurse-apollo-health-and-"
                                    "lifestyle-ahll-mumbai-mumbai-suburban-1-to-6-years-070526019727")
        self.assertEqual(nurse.location, "Mumbai(Kanjurmarg), Mumbai Suburban")
        self.assertEqual(nurse.yoe_min, 1)
        self.assertEqual(nurse.posted_at, "2026-10-07")  # Naukri: "2 Days Ago" on 10-09
        self.assertIsNone(nurse.salary_min)
        self.assertTrue(nurse.is_aggregator)
        asm = self.rows["Berger Paints"]
        self.assertEqual((asm.salary_min, asm.salary_max, asm.salary_currency, asm.salary_period),
                         (600000.0, 900000.0, "INR", "year"))

    def test_search_urls(self):
        self.assertEqual(N.search_url("staff nurse", "india", 1), "https://www.naukri.com/staff-nurse-jobs-in-india")
        self.assertEqual(N.search_url("UI/UX Designer", "india", 2), "https://www.naukri.com/ui-ux-designer-jobs-in-india-2")

    def test_target_uses_this_reader_inside_its_window(self):
        t = TARGETS["naukri"]
        self.assertEqual(t["scrape_method"], "naukri_api")
        self.assertFalse(t.get("unresolvable"))
        self.assertEqual((t["min_interval_hours"], t["rate_window"]), (8, "naukri"))
        self.assertGreaterEqual(t.get("timeout_seconds", 0), 1800)


if __name__ == "__main__":
    unittest.main()
