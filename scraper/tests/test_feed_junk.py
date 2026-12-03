import unittest

import feed_index
from scraper import is_valid_job_url
from sector_adapters import classify_market_location_scope as scope


class FeedJunkTest(unittest.TestCase):
    def test_agency_names(self):
        rx = feed_index._COMMISSION_AGENCY_RE
        for name in ("AO Globe Life", "Globe Life AIL - Lisa Russel", "Globe Life AO",
                     "American Income Life: AO - Jillian Getz", "Spade Recruiting"):
            self.assertTrue(rx.search(name), name)
        for name in ("Globe Life", "Life360", "Spade", "MetLife"):
            self.assertFalse(rx.search(name), name)

    def test_remote_strings_that_name_a_country(self):
        self.assertEqual(scope("CAN - ON GTA (Remote)"), "ca")
        self.assertEqual(scope("IRL - Remote"), scope("Ireland"))
        self.assertEqual(scope("North Carolina Remote Work, More..."), "us")
        self.assertEqual(scope("Remote"), "remote")
        self.assertEqual(scope("Can work remote"), "remote")

    def test_directory_pages_are_not_postings(self):
        for url in ("https://wellfound.com/role/r/data-analyst",
                    "https://www.remoterocketship.com/jobs/internship",
                    "https://www.ups.com/us/en/support/contact-us"):
            self.assertFalse(is_valid_job_url(url), url)
        self.assertTrue(is_valid_job_url("https://wellfound.com/jobs/12345-data-analyst"))


if __name__ == "__main__":
    unittest.main()
