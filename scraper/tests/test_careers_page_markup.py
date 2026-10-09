"""Employers' own careers pages: schema.org JobPosting markup becomes rows with the page's
own title, place, date and description; the listing page itself is never an apply link."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import scraper  # noqa: E402

TARGET = {"id": "kims-hospitals", "name": "KIMS Hospitals"}
PAGE = "https://www.kimshospitals.com/careers/"

BLOBS = [
    {"@context": "https://schema.org", "@graph": [
        {"@type": "WebPage", "name": "Careers"},
        {"@type": "ItemList", "itemListElement": [
            {"@type": "ListItem", "item": {
                "@type": "JobPosting", "title": "Staff Nurse - ICU",
                "url": "/careers/staff-nurse-icu-hyderabad",
                "datePosted": "2026-09-30",
                "description": "<p>GNM / B.Sc Nursing, 1-3 years in ICU.</p>",
                "hiringOrganization": {"@type": "Organization", "name": "KIMS Hospitals"},
                "jobLocation": {"@type": "Place", "address": {
                    "@type": "PostalAddress", "addressLocality": "Hyderabad",
                    "addressRegion": "Telangana", "addressCountry": {"name": "India"}}}}}]}]},
    {"@type": "JobPosting", "title": "Medical Coder", "url": "https://www.kimshospitals.com/careers/medical-coder",
     "jobLocationType": "TELECOMMUTE", "identifier": {"@type": "PropertyValue", "value": "MC-12"}},
    # No URL of its own: the listing page is not an apply link.
    {"@type": "JobPosting", "title": "Pharmacist", "url": PAGE},
    {"@type": "JobPosting", "title": "Radiographer"},
]


class TestJsonLdJobPostings(unittest.TestCase):
    def setUp(self):
        self.rows = {j.title: j for j in scraper.jsonld_job_postings(BLOBS, TARGET, PAGE)}

    def test_nested_postings_are_found_and_pageless_ones_skipped(self):
        self.assertEqual(sorted(self.rows), ["Medical Coder", "Staff Nurse - ICU"])

    def test_fields_come_from_the_markup(self):
        nurse = self.rows["Staff Nurse - ICU"]
        self.assertEqual(nurse.url, "https://www.kimshospitals.com/careers/staff-nurse-icu-hyderabad")
        self.assertEqual(nurse.location, "Hyderabad, Telangana, India")
        self.assertEqual(nurse.posted_at, "2026-09-30")
        self.assertIn("ICU", nurse.description)
        self.assertNotIn("<p>", nurse.description)
        self.assertTrue(nurse.from_markup)
        self.assertEqual(self.rows["Medical Coder"].location, "Remote")
        self.assertEqual(self.rows["Medical Coder"].job_id, "MC-12")

    def test_markup_rows_pass_the_job_url_filter(self):
        # A careers-page slug like /careers/medical-coder is not an ATS URL, but the page
        # declared it a posting, so PlaywrightScraper.scrape keeps it.
        kept = [j for j in self.rows.values()
                if getattr(j, "from_markup", False) or scraper.looks_like_a_job_url(j.url)]
        self.assertEqual(len(kept), 2)


if __name__ == "__main__":
    unittest.main()
