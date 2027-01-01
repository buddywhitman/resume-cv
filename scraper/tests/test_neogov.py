"""NEOGOV agency boards: rows come from the server-rendered listing, carry the agency's own
location (the listing has none), and legal / school titles land in their fields."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import scraper  # noqa: E402
import taxonomy  # noqa: E402

ROW = """<li class="list-item" data-job-id="{id}">
<h3 class="job-item-link-container"><a aria-label="x" class="item-details-link" data-department-name="{dept}" href="/careers/lacounty/jobs/{id}/slug" rel="">{title}</a></h3>
<ul class="list-meta"><li>Full time <span>-</span> $113,576.40 Annually</li><li class="categories-list">Category: Law</li><li>Department: {dept}</li></ul>
<div class="list-entry">Apply now for this role.</div>
<div class="list-published"><span class="list-entry-starts"><span>Posted 3 days ago</span></span></div>
</li>"""
HTML = "<ul class=\"job-listing-container\">" + ROW.format(id=1, dept="DISTRICT ATTORNEY", title="DEPUTY DISTRICT ATTORNEY II") \
    + ROW.format(id=2, dept="PUBLIC DEFENDER", title="LEGAL SECRETARY") + "</ul>"
TARGET = {"id": "lacounty-gov", "name": "County of Los Angeles", "location": "Los Angeles County, CA, United States",
          "scrape_url": "https://www.governmentjobs.com/careers/lacounty"}


class TestNeogov(unittest.TestCase):
    def setUp(self):
        self.jobs = scraper.NeogovScraper.parse(HTML, TARGET)

    def test_rows_url_and_employer(self):
        self.assertEqual(len(self.jobs), 2)
        self.assertEqual(self.jobs[0].url, "https://www.governmentjobs.com/careers/lacounty/jobs/1/slug")
        self.assertEqual(self.jobs[0].company, "County of Los Angeles")

    def test_location_is_the_agencys_own(self):
        self.assertEqual(self.jobs[0].location, "Los Angeles County, CA, United States")
        self.assertEqual(self.jobs[0].location_scope, "us")

    def test_legal_titles(self):
        self.assertTrue(self.jobs[0].category_path.startswith("legal"), self.jobs[0].category_path)
        self.assertEqual(self.jobs[1].category_path, "legal/paralegal/legal_secretary")
        self.assertTrue(taxonomy.classify_category("Deputy Public Defender").startswith("legal"))


if __name__ == "__main__":
    unittest.main()
