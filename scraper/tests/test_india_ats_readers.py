"""Readers for the job systems Indian employers' careers pages load: PeopleStrong (Max
Healthcare), Zwayam (cult.fit, Hinduja, Motherhood, Nova IVF), Keka (Inc42, Anarock) and
Recruitee (Framestore). Shapes are trimmed from real responses, 2026-10-09."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import scraper as S  # noqa: E402


class TestPeopleStrong(unittest.TestCase):
    T = {"id": "max-healthcare", "name": "Max Healthcare", "scrape_url": "https://maxhealthcarecareers.peoplestrong.com"}

    def test_parse(self):
        items = [{"jobTitle": "Staff Nurse- Ward", "jobCode": "MHC/29994", "jobPostedDate": "2026-10-08",
                  "jobDetailUrl": "https://maxhealthcarecareers.peoplestrong.com/job/detail/MHC_29994",
                  "locationHierarchyComplete": "India>UTTAR PRADESH>Lucknow>New Projects>Lucknow - Max Super Speciality Hospital",
                  "expRange": "1-3 years"},
                 {"jobTitle": "No Link", "jobDetailUrl": None}]
        jobs = S.PeopleStrongScraper.parse(items, self.T)
        self.assertEqual(len(jobs), 1)
        j = jobs[0]
        self.assertEqual(j.location, "Lucknow, UTTAR PRADESH, India")
        self.assertEqual((j.url, j.posted_at, j.yoe_min, j.job_id),
                         ("https://maxhealthcarecareers.peoplestrong.com/job/detail/MHC_29994", "2026-10-08", 1, "MHC/29994"))


class TestZwayam(unittest.TestCase):
    T = {"id": "cult-fit", "name": "cult.fit",
         "zwayam": {"domain": "careers.cult.fit", "company_id": "MTU0NzA=", "base": "https://careers.cult.fit/cult/"}}

    def test_parse(self):
        hits = [{"_id": "1156256", "_source": {
            "id": 1156256, "jobTitle": "Personal Trainer", "jobUrl": "personal-trainer-nagpur-2026080714222524",
            "locationSeparatedbySlash": "Nagpur", "minYearOfExperience": 1, "jobCreatedDate": 1786092745000}},
            {"_source": {"jobTitle": "No slug", "id": 2}}]
        jobs = S.ZwayamScraper.parse(hits, self.T)
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0].url, "https://careers.cult.fit/cult/jobview/personal-trainer-nagpur-2026080714222524?id=1156256")
        self.assertEqual((jobs[0].location, jobs[0].yoe_min, jobs[0].posted_at), ("Nagpur", 1, "2026-08-07"))


class TestKeka(unittest.TestCase):
    T = {"id": "inc42", "name": "Inc42"}

    def test_parse(self):
        rows = [{"id": "164639", "title": "Associate - Client Management", "description": "<p>Key accounts</p>",
                 "jobLocations": '[{"name": "New Delhi, Delhi", "city": "New Delhi", "countryName": "India"}]',
                 "experience": "1-3", "publishedOn": "2026-10-08T07:56:16.91Z"}]
        j = S.KekaScraper.parse(rows, self.T, "https://inc42.keka.com")[0]
        self.assertEqual(j.url, "https://inc42.keka.com/careers/jobdetails/164639")
        self.assertEqual((j.location, j.yoe_min, j.posted_at), ("New Delhi, India", 1, "2026-10-08"))

    def test_portal_id_in_url(self):
        url = "https://inc42.keka.com/careers/api/embedjobs/default/active/5d6ccd68-aea2-4816-988e-e739d1fa1906"
        self.assertEqual(S.KekaScraper.GUID_RE.search(url).group(1), "5d6ccd68-aea2-4816-988e-e739d1fa1906")


class TestRecruitee(unittest.TestCase):
    T = {"id": "framestore", "name": "Framestore"}

    def test_parse(self):
        data = {"offers": [
            {"id": 2775453, "title": "Animator (3 Month Contract)", "status": "published", "remote": True,
             "careers_url": "https://framestore.recruitee.com/o/animator-3-month-contract",
             "city": "Melbourne", "country": "Australia", "published_at": "2026-10-07 23:50:34 UTC"},
            {"id": 1, "title": "Compositor", "status": "closed", "careers_url": "https://x/o/c"}]}
        jobs = S.RecruiteeScraper.parse(data, self.T)
        self.assertEqual([j.location for j in jobs], ["Remote (Melbourne, Australia)"])
        self.assertEqual(jobs[0].posted_at, "2026-10-07")


class TestDispatch(unittest.TestCase):
    def test_methods_are_dispatched(self):
        import inspect
        src = inspect.getsource(S.scrape_target)
        for m in ("peoplestrong_api", "zwayam_api", "keka_api", "recruitee_api"):
            self.assertIn(f'"{m}":', src)


if __name__ == "__main__":
    unittest.main()
