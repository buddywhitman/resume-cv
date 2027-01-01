"""NHS Jobs feed: each posting keeps its own trust as employer, lands in the UK, and gets a
clinical field from UK titles. Before this the index held 17 UK nursing roles."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import scraper  # noqa: E402
import taxonomy  # noqa: E402

FEED = """<?xml version='1.0' encoding='UTF-8'?><nhsJobs>
<vacancyDetails><id>1</id><reference>C9333-26-1317</reference><title>Nursing Associate - School Nursing</title>
<description>Join our School Nursing Team.</description><employer>Central and North West London NHS Foundation Trust</employer>
<type>Permanent</type><salary>£28392.00 to £31157.00</salary><closeDate>2026-10-21</closeDate>
<postDate>2026-10-07T15:51:20.574658483</postDate><url>https://beta.jobs.nhs.uk/candidate/jobadvert/C9333-26-1317</url>
<locations><location>Newport Pagnell, MK16 8EA</location></locations></vacancyDetails>
<vacancyDetails><id>2</id><reference>A1-26-2</reference><title>Salaried GP</title><description>Practice in Leeds.</description>
<employer>Hartwood Healthcare</employer><type>Fixed-Term</type><salary>Negotiable</salary>
<postDate>2026-10-05T09:08:02.845221592</postDate><url>https://beta.jobs.nhs.uk/candidate/jobadvert/A1-26-2</url>
<locations><location>Leeds, LS1 4AP</location><location>Bradford, BD1 1AA</location></locations></vacancyDetails>
<totalPages>125</totalPages></nhsJobs>"""


class TestNhsJobsFeed(unittest.TestCase):
    def setUp(self):
        self.jobs, self.pages = scraper.NhsJobsScraper.parse(FEED, {"id": "nhs-jobs"})

    def test_pages_and_rows(self):
        self.assertEqual(self.pages, 125)
        self.assertEqual(len(self.jobs), 2)

    def test_employer_is_the_trust(self):
        self.assertEqual(self.jobs[0].company, "Central and North West London NHS Foundation Trust")

    def test_uk_scope_and_fields(self):
        nurse, gp = self.jobs
        self.assertEqual(nurse.location_scope, "uk")
        self.assertEqual(gp.location_scopes, ["uk"])
        self.assertTrue(nurse.category_path.startswith("healthcare/nursing"))
        self.assertTrue(gp.category_path.startswith("healthcare/physician"))

    def test_stated_salary_is_read_not_invented(self):
        nurse, gp = self.jobs
        self.assertEqual((nurse.salary_min, nurse.salary_max, nurse.salary_currency), (28392.0, 31157.0, "GBP"))
        self.assertIsNone(gp.salary_min)

    def test_contract_comes_from_the_stated_field(self):
        nurse, gp = self.jobs
        self.assertEqual(nurse.employment_type, "permanent")
        self.assertEqual(gp.employment_type, "contract")

    def test_uk_titles(self):
        for title, want in {"Speech and Language Therapist": "healthcare/allied_health/speech",
                            "Healthcare Support Worker": "healthcare/nursing/care_assistant",
                            "Psychological Wellbeing Practitioner": "healthcare/physician/psych",
                            "Food & Beverage Assistant - Bank": "hospitality/fnb"}.items():
            self.assertEqual(taxonomy.classify_category(title), want, title)
        self.assertFalse(taxonomy.classify_category("GP Strategy Lead").startswith("healthcare"))


if __name__ == "__main__":
    unittest.main()


class TestPerTargetTimeout(unittest.TestCase):
    def test_a_sector_feed_can_raise_its_own_limit(self):
        self.assertEqual(scraper.target_timeout({"timeout_seconds": 1200}), 1200.0)
        self.assertEqual(scraper.target_timeout({}), scraper.TARGET_TIMEOUT_SECONDS)
        self.assertEqual(scraper.target_timeout({"timeout_seconds": "junk"}), scraper.TARGET_TIMEOUT_SECONDS)
