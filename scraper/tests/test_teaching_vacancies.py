"""GOV.UK Teaching Vacancies feed: each posting keeps its own school as employer, lands in the
UK and gets an education field from school titles."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import scraper  # noqa: E402
import taxonomy  # noqa: E402

PAYLOAD = {"meta": {"totalPages": 72, "count": 7127}, "data": [
    {"title": "Teacher of Maths", "datePosted": "2026-10-10", "employmentType": ["FULL_TIME"],
     "occupationalCategory": "teacher", "description": "<p>Join our maths team.</p>",
     "jobLocation": {"address": {"addressLocality": "Cambridge", "addressRegion": "East of England"}},
     "url": "https://teaching-vacancies.service.gov.uk/jobs/teacher-of-maths-55f9",
     "hiringOrganization": {"name": "Chesterton Community College"}},
    {"title": "Teaching Assistant", "datePosted": "2026-10-09", "employmentType": ["PART_TIME"],
     "description": "Support pupils.", "jobLocation": {"address": {}},
     "url": "https://teaching-vacancies.service.gov.uk/jobs/ta-1",
     "hiringOrganization": {"name": "Oak Primary School"}},
    {"title": "", "url": "https://teaching-vacancies.service.gov.uk/jobs/none"}]}


class TestTeachingVacancies(unittest.TestCase):
    def setUp(self):
        self.jobs, self.pages = scraper.TeachingVacanciesScraper.parse(PAYLOAD, {"id": "teaching-vacancies"})

    def test_rows_and_pages(self):
        self.assertEqual((len(self.jobs), self.pages), (2, 72))

    def test_employer_is_the_school(self):
        self.assertEqual(self.jobs[0].company, "Chesterton Community College")

    def test_uk_scope_and_education_field(self):
        for j in self.jobs:
            self.assertEqual(j.location_scope, "uk")
            self.assertTrue(j.category_path.startswith("education"), j.category_path)

    def test_stated_contract(self):
        self.assertEqual(self.jobs[0].employment_type, "permanent")
        self.assertEqual(self.jobs[1].employment_type, "part_time")

    def test_school_titles(self):
        for title in ("Head of Year", "SENCo", "Teaching Assistant", "Teacher of Geography",
                      "Cover Supervisor", "Learning Support Assistant", "Deputy Headteacher",
                      "School Business Manager", "Exams Officer"):
            self.assertTrue(taxonomy.classify_category(title).startswith("education"), title)

    def test_teaching_assistant_in_a_school_feed_is_not_higher_ed(self):
        self.assertEqual(self.jobs[1].category_path, "education/school_teaching/teaching_assistant")

    def test_legal_and_journalism_titles(self):
        want = {"Staff Attorney": "legal/litigation/general_attorney", "Barrister": "legal/litigation/general_attorney",
                "Law Clerk": "legal/paralegal", "Legal Secretary": "legal/paralegal/legal_secretary",
                "Patent Examiner": "legal/counsel/ip", "Investigative Reporter": "media/journalism/reporters",
                "Broadcast Journalist": "media/journalism/producers", "Features Editor": "media/journalism/editors"}
        for title, path in want.items():
            self.assertEqual(taxonomy.classify_category(title), path, title)
        self.assertFalse(taxonomy.classify_category("Senior Editor, Marketing").startswith("media"))


if __name__ == "__main__":
    unittest.main()
