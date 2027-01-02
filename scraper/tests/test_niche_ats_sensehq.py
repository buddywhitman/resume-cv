"""niche_ats sensehq reader (added 2027-01-03); fixture is a trimmed real response, see tests/fixtures/niche_ats/."""
import json
import re
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent / 'fixtures' / 'niche_ats'

import niche_ats  # noqa: E402
parse_sensehq = niche_ats.parse_sensehq
ENTRY = {'detect': niche_ats.VENDORS['sensehq']['detect'].pattern, 'feed_url': niche_ats.VENDORS['sensehq']['feed_url'],
         'board': niche_ats._BOARD['sensehq']}

FIXTURE = (HERE / "sensehq.html").read_text(encoding="utf-8")
KEYS = {"title", "url", "location", "posted_at", "description", "job_id", "company"}


def _rows():
    blob = re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', FIXTURE, re.S).group(1)
    return json.loads(blob)["props"]["pageProps"]["jobsData"]["rows"]


class SenseReaderTest(unittest.TestCase):
    def setUp(self):
        self.recs = parse_sensehq(FIXTURE, "zetwerk")

    def test_counts_and_titles(self):
        self.assertEqual(len(self.recs), 5)
        self.assertEqual([r["title"] for r in self.recs],
                         [" ".join(r["title"].split()) for r in _rows()])
        self.assertEqual(self.recs[0]["title"], "Assistant Manager - Hedging")

    def test_urls_are_absolute_job_pages(self):
        for r, row in zip(self.recs, _rows()):
            self.assertEqual(r["url"], f"https://zetwerk.sensehq.com/careers/jobs/{row['id']}")
            self.assertEqual(r["job_id"], str(row["id"]))

    def test_fields_come_from_the_feed(self):
        for r, row in zip(self.recs, _rows()):
            self.assertEqual(set(r), KEYS)
            self.assertEqual(r["location"], " ".join(row["location"].split()))
            self.assertEqual(r["description"], row["description_external"])
            self.assertEqual(r["company"], "Zetwerk Manufacturing Businesses Ltd")
            self.assertRegex(r["posted_at"], r"^20\d\d-\d\d-\d\dT\d\d:\d\d:\d\dZ$")

    def test_slug_falls_back_to_page_subdomain(self):
        self.assertEqual([r["url"] for r in parse_sensehq(FIXTURE)], [r["url"] for r in self.recs])

    def test_skips_rows_without_title_or_id(self):
        blob = json.loads(re.search(r'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', FIXTURE, re.S).group(1))
        rows = blob["props"]["pageProps"]["jobsData"]["rows"]
        rows[0]["title"] = "  "
        rows[1]["id"] = None
        rows[2]["job_status"] = "CLOSED"
        self.assertEqual(len(parse_sensehq(json.dumps(blob), "zetwerk")), 2)

    def test_empty_and_garbage(self):
        for bad in ("", "   ", "<html></html>", "not json", "[]", "{}", "null",
                    '<script id="__NEXT_DATA__">{oops</script>', '{"props":{"pageProps":{"jobsData":{"rows":"x"}}}}'):
            self.assertEqual(parse_sensehq(bad, "zetwerk"), [])
        self.assertEqual(parse_sensehq(None), [])
        self.assertEqual(parse_sensehq(FIXTURE, "bad host/x"), [])

    def test_entry(self):
        m = re.search(ENTRY["detect"], "https://ltts.sensehq.com/careers/jobs/43679")
        self.assertEqual(m.group(1), "ltts")
        self.assertEqual(ENTRY["feed_url"].format(slug="ltts"), "https://ltts.sensehq.com/careers?pageSize=1000")
        self.assertNotIn(":", ENTRY["feed_url"].split("://", 1)[1])


if __name__ == "__main__":
    unittest.main()
