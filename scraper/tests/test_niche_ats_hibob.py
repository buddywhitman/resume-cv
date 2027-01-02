"""niche_ats hibob reader (added 2027-01-03). Fixture: Volocopter's real /api/job-ad response trimmed to its
5 smallest ads (tests/fixtures/niche_ats/hibob.json). No network."""
import asyncio
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import niche_ats  # noqa: E402

try:
    import httpx  # noqa: F401
    HAVE_HTTPX = True
except ImportError:
    HAVE_HTTPX = False

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "niche_ats" / "hibob.json"
KEYS = {"title", "url", "location", "posted_at", "description", "job_id", "company"}
parse_hibob = niche_ats.parse_hibob


class Feed(unittest.TestCase):
    def setUp(self):
        self.text = FIXTURE.read_text(encoding="utf-8")
        self.recs = parse_hibob(self.text, "volocopter")

    def test_count_and_titles(self):
        self.assertEqual(len(self.recs), 5)
        self.assertEqual(self.recs[0]["title"], "Prospective application & stay connected (m/f/d)")
        self.assertEqual(self.recs[2]["title"], "Accountant / Buchhalter (m/w/d)")

    def test_fields(self):
        r = self.recs[0]
        self.assertEqual(set(r), KEYS)
        self.assertEqual(r["url"], "https://volocopter.careers.hibob.com/jobs/382d66f4-42c2-4363-b319-1b17652e1707")
        self.assertEqual(r["job_id"], "382d66f4-42c2-4363-b319-1b17652e1707")
        self.assertEqual(r["posted_at"], "2026-01-07T09:57:37.167959Z")
        self.assertEqual(r["location"], "Germany")           # no postingLocations -> the ad's country
        self.assertEqual(self.recs[2]["location"], "Bruchsal, Germany")
        self.assertEqual(r["company"], "")                  # not in the feed: never invented
        self.assertIn("Volocopter", r["description"])

    def test_urls_absolute_and_own(self):
        for r in self.recs:
            self.assertRegex(r["url"], r"^https://volocopter\.careers\.hibob\.com/jobs/[0-9a-f-]{36}$")
            self.assertTrue(r["url"].endswith(r["job_id"]))
        self.assertEqual(len({r["url"] for r in self.recs}), 5)

    def test_through_registry(self):
        self.assertEqual(niche_ats.parse("hibob", self.text, "volocopter"), self.recs)

    def test_no_slug_no_urls(self):
        self.assertEqual(parse_hibob(self.text, ""), [])
        self.assertEqual(parse_hibob(self.text, "evil.com/x"), [])

    def test_skips_bad_items_and_hidden_location(self):
        d = json.loads(self.text)
        ad = dict(d["jobAdDetails"][2], hideLocationInformation=True)
        d["jobAdDetails"] = [{"id": "x", "title": "No id"}, {"id": ad["id"], "title": " "}, ad, "junk"]
        recs = parse_hibob(json.dumps(d), "volocopter")
        self.assertEqual(len(recs), 1)
        self.assertEqual(recs[0]["location"], "")

    def test_empty_and_garbage(self):
        for t in ("", "null", "[]", "{}", '{"jobAdDetails": null}', "<html>401</html>", None):
            self.assertEqual(parse_hibob(t, "volocopter"), [])


class Registry(unittest.TestCase):
    def test_detect_feed_board_headers(self):
        self.assertEqual(niche_ats.detect_vendor("https://volocopter.careers.hibob.com/"), ("hibob", "volocopter"))
        self.assertEqual(niche_ats.detect_vendor("https://Uala.careers.hibob.com/jobs"), ("hibob", "uala"))
        for url in ("https://www.hibob.com/careers/", "https://www.careers.hibob.com/", "https://app.hibob.com/"):
            self.assertIsNone(niche_ats.detect_vendor(url), url)
        self.assertEqual(niche_ats.feed_url("hibob", "uala"), "https://uala.careers.hibob.com/api/job-ad")
        self.assertEqual(niche_ats.board_url("hibob", "uala"), "https://uala.careers.hibob.com/")
        self.assertEqual(niche_ats.feed_headers("hibob", "uala"),
                         {"companyIdentifier": "uala", "Accept": "application/json"})
        self.assertEqual(niche_ats.feed_headers("gem", "modular"), {})


@unittest.skipUnless(HAVE_HTTPX, "httpx not installed")
class PoliteGetHeaders(unittest.TestCase):
    def test_extra_headers_sent_user_agent_kept(self):
        import httpx
        import custom_site
        seen = []

        def handler(request):
            seen.append(request.headers)
            return httpx.Response(200, text="{}")

        async def go():
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler),
                                         headers={"User-Agent": "EmployedBot/1.0"}) as c:
                with mock.patch.object(custom_site, "MIN_HOST_GAP", 0.0):
                    url = "https://uala.careers.hibob.com/api/job-ad"
                    await custom_site.polite_get(c, url, site={"url": url},
                                                 headers={**niche_ats.feed_headers("hibob", "uala"),
                                                          "User-Agent": "Mozilla/5.0"})
        asyncio.run(go())
        h = seen[0]
        self.assertEqual(h["companyIdentifier"], "uala")
        self.assertEqual(h["Accept"], "application/json")
        self.assertEqual(h["User-Agent"], "EmployedBot/1.0")


def _scraper_module():
    try:
        import scraper
        return scraper
    except ImportError as e:   # httpx, psycopg2, playwright ... absent outside the scraper image
        raise unittest.SkipTest(f"scraper.py not importable here: {e}")


@unittest.skipUnless(HAVE_HTTPX, "httpx not installed")
class ScraperPassesHeader(unittest.TestCase):
    def test_niche_ats_scraper_sends_company_identifier(self):
        scraper = _scraper_module()
        calls = []
        body = FIXTURE.read_text(encoding="utf-8")

        async def fake_get(client, url, validators=None, accept="*/*", timeout=20.0, site=None, headers=None):
            calls.append((url, site, headers))
            return 200, body, {}

        with mock.patch.object(scraper.custom_site_reader, "polite_get", fake_get), \
                mock.patch.object(scraper, "is_eligible", lambda *a, **k: True):
            jobs = asyncio.run(scraper.NicheAtsScraper(None).scrape(
                {"id": "volocopter", "name": "Volocopter", "board": {"vendor": "hibob", "slug": "volocopter"}}))
        self.assertEqual(len(calls), 1)
        url, site, headers = calls[0]
        self.assertEqual(url, "https://volocopter.careers.hibob.com/api/job-ad")
        self.assertEqual(site, {"url": url})
        self.assertEqual(headers["companyIdentifier"], "volocopter")
        self.assertEqual(len(jobs), 5)
        self.assertEqual(jobs[0].company, "Volocopter")   # the target's name, since the feed names none


if __name__ == "__main__":
    unittest.main()
