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


class TestZappyhire(unittest.TestCase):
    T = {"id": "hdb-financial", "name": "HDB Financial Services",
         "zappyhire": {"api": "https://x", "base": "https://careers.hdbfs.com"}}

    def test_parse(self):
        hits = [{"_source": {"client": "hdbfs", "job": 12126, "title": "Hub Credit Relationship Manager",
                             "location": "Kanchipuram", "department": "Credit Hub"}},
                {"_source": {"title": "No id"}}]
        jobs = S.ZappyhireScraper.parse(hits, self.T)
        self.assertEqual(len(jobs), 1)
        self.assertEqual((jobs[0].url, jobs[0].location, jobs[0].job_id),
                         ("https://careers.hdbfs.com/apply?job=12126", "Kanchipuram", "12126"))


class TestZohoRecruit(unittest.TestCase):
    T = {"id": "zoho-corp-recruit", "name": "Zoho Corporation"}

    def test_parse(self):
        data = {"code": "success", "data": [
            {"Posting_Title": "Technical Support Engineers", "Country1": "India", "City": "Chennai",
             "$url": "https://careers.zohocorp.com/jobs/Careers/1/Technical-Support-Engineers",
             "id": "1", "Job_Description": "<p>Voice support</p>", "Work_Experience": "2 years", "Publish": True},
            {"Posting_Title": "Locked", "id": "2", "Is_Locked": True}]}
        jobs = S.ZohoRecruitScraper.parse(data, self.T, "https://careers.zohocorp.com")
        self.assertEqual(len(jobs), 1)
        j = jobs[0]
        self.assertEqual((j.location, j.yoe_min, j.description), ("Chennai, India", 2, "Voice support"))
        self.assertTrue(j.url.endswith("/Technical-Support-Engineers"))


class TestJobsyn(unittest.TestCase):
    T = {"id": "jacobs", "name": "Jacobs"}

    def test_parse(self):
        rows = [{"guid": "037022400E8445EFA7BACC6A745A6711", "title_exact": "Software Engineer", "city_exact": "Portland",
                 "state_short": "OR", "location_exact": "Portland, OR", "title_slug": "software-engineer",
                 "reqid": "48355", "date_new": "2026-11-13T03:45:07Z", "description": "Build things"},
                {"guid": "037022400E8445EFA7BACC6A745A6711", "title_exact": "Software Engineer"},
                {"title_exact": "No guid"}]
        jobs = S.JobsynScraper.parse(rows, self.T, "jacobs.jobs")
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0].url, "https://jacobs.jobs/portland-or/software-engineer/037022400E8445EFA7BACC6A745A6711/job/")
        self.assertEqual((jobs[0].job_id, jobs[0].posted_at), ("48355", "2026-11-13"))


class TestRippleHire(unittest.TestCase):
    T = {"id": "hdfc-bank", "name": "HDFC Bank",
         "scrape_url": "https://hdfcbank.ripplehire.com/candidate/?token=abc&source=CAREERSITE"}

    def test_parse(self):
        rows = [{"jobSeq": "101936", "jobTitle": "Customer Care Executive", "locations": "Kolkata", "jobMinExp": 2},
                {"jobSeq": "", "jobTitle": "No id", "locations": "Pune"},
                {"jobSeq": "5", "jobTitle": "", "locations": "Pune"}]
        jobs = S.RippleHireScraper.parse(rows, self.T)
        self.assertEqual(len(jobs), 1)
        j = jobs[0]
        self.assertEqual(j.url, "https://hdfcbank.ripplehire.com/candidate/?token=abc&source=CAREERSITE#detail/job/101936")
        self.assertEqual((j.job_id, j.location, j.yoe_min, j.description), ("101936", "Kolkata", 2, ""))
        self.assertFalse(j.posted_at)


class TestDispatch(unittest.TestCase):
    def test_methods_are_dispatched(self):
        import inspect
        src = inspect.getsource(S.scrape_target)
        for m in ("peoplestrong_api", "zwayam_api", "keka_api", "recruitee_api",
                  "zappyhire_api", "zoho_recruit_api", "jobsyn_api", "ripplehire_api"):
            self.assertIn(f'"{m}":', src)


if __name__ == "__main__":
    unittest.main()
