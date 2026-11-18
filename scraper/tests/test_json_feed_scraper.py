"""json_feed: an employer's own JSON job feed, described in targets.json, becomes rows
whose links come from each item's own fields."""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import scraper  # noqa: E402

TARGETS = {t["id"]: t for t in json.loads((Path(__file__).parent.parent / "targets.json").read_text(encoding="utf-8"))}

# Shape of Sahyadri Hospitals' /api/get-career-List (trimmed), 2026-10-09.
ITEMS = [
    {"id": 64, "job_title": "Digital Transformation - Sales", "slug": "digital-transformation-sales",
     "location": 345, "job_description": "<ul><li>Manage CRM for Sales</li></ul>",
     "posted_date": "2026-01-20", "status": 1},
    {"id": 63, "job_title": "Staff Nurse", "slug": "staff-nurse", "location": 345,
     "job_description": "<p>GNM / B.Sc Nursing</p>", "posted_date": "2026-09-30", "status": 1},
    {"id": 12, "job_title": "Closed Role", "slug": "closed-role", "status": 0},
    {"id": 13, "job_title": "No Slug Role", "status": 1},
]


class TestJsonFeed(unittest.TestCase):
    def test_sahyadri(self):
        target = TARGETS["sahyadri-hospitals"]
        jobs = {j.title: j for j in scraper.JsonFeedScraper.parse(ITEMS, target)}
        self.assertEqual(sorted(jobs), ["Digital Transformation - Sales", "Staff Nurse"])
        nurse = jobs["Staff Nurse"]
        self.assertEqual(nurse.url, "https://sahyadrihospital.com/careers/staff-nurse")
        self.assertEqual(nurse.location, "Maharashtra, India")
        self.assertEqual(nurse.posted_at, "2026-09-30")
        self.assertIn("Nursing", nurse.description)
        self.assertEqual(nurse.job_id, "63")

    def test_nested_items_and_location_key(self):
        target = {"id": "x", "name": "X", "feed": {
            "url": "u", "items": "data.jobs", "title": "name", "link": "https://x.in/jobs/{id}",
            "location": "city", "default_location": "India"}}
        data = {"data": {"jobs": [{"id": 1, "name": "Area Sales Manager", "city": "Pune"},
                                  {"id": 2, "name": "Graphic Designer", "city": ""}]}}
        jobs = {j.title: j.location for j in scraper.JsonFeedScraper.parse(data, target)}
        self.assertEqual(jobs, {"Area Sales Manager": "Pune", "Graphic Designer": "India"})

    def test_graphql_goldman_shape(self):
        target = TARGETS["goldman-sachs-higher"]
        data = {"data": {"roleSearch": {"items": [{
            "jobTitle": "Engineering - Associate - Software Engineering",
            "locations": [{"primary": True, "city": "Bengaluru", "state": "Karnataka", "country": "India"}],
            "externalSource": {"sourceId": "124448"}}]}}}
        (job,) = scraper.JsonFeedScraper.parse(data, target)
        self.assertEqual(job.url, "https://higher.gs.com/roles/124448")
        self.assertEqual(job.location, "Bengaluru, Karnataka, India")
        self.assertIn("{page}", target["feed"]["body"])

    def test_icims_classic_rows(self):
        page = ('<div class="row"><div class="col-xs-12 title"> <a href="https://careers-lw.icims.com/jobs/12168/'
                'attorney-support-manager/job?in_iframe=1" class="x"><h3 > Attorney Support Manager</h3></a></div>'
                '<div class="col-xs-12 description"> Supports attorneys.</div><dl><dt><span class="sr-only '
                'field-label">Location : Location</span></dt><dd class="d"><span > US-CA-Redwood City</span></dd></dl>')
        (job,) = scraper.ICIMSScraper.parse_classic(page, {"id": "latham-icims", "name": "Latham & Watkins"})
        self.assertEqual(job.url, "https://careers-lw.icims.com/jobs/12168/attorney-support-manager/job")
        self.assertEqual((job.title, job.location, job.job_id),
                         ("Attorney Support Manager", "Redwood City, CA, US", "12168"))

    def test_json_feed_is_dispatched(self):
        import inspect
        self.assertIn('"json_feed": json_feed_scraper', inspect.getsource(scraper.scrape_target))


if __name__ == "__main__":
    unittest.main()
