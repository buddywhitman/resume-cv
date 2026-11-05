"""SpeedyApplyScraper must return what it parsed.

Its closing log line was copied from the Unstop scraper and named that scraper's `page`
counter, which does not exist here, so every run ended in NameError after parsing and the
target fell back to the slower Playwright path (Cloudflare-blocked on 2026-11-05)."""
import asyncio
import os
import sys
import unittest

os.environ.setdefault("SKIP_DB_POOL", "true")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import scraper  # noqa: E402

TABLE = """
| Company | Role | Location | Application Link | Date Posted |
|---|---|---|---|---|
| <a href="https://acme.example"><strong>Acme Robotics</strong></a> | Software Engineer, New Grad | Bangalore, India | <a href="https://boards.greenhouse.io/acme/jobs/123"><img src="x" alt="Apply"/></a> | 3d |
| [Beta Labs](https://beta.example) | Software Engineering Intern | Remote | [Apply](https://jobs.lever.co/beta/abc) | 1d |
"""


class _Resp:
    text = TABLE

    def raise_for_status(self):
        return None


class _Client:
    def __init__(self):
        self.urls = []

    async def get(self, url, timeout=None):
        self.urls.append(url)
        return _Resp()


class SpeedyApply(unittest.TestCase):
    def test_scrape_returns_parsed_roles_instead_of_raising(self):
        client = _Client()
        jobs = asyncio.run(scraper.SpeedyApplyScraper(client).scrape({"id": "speedyapply"}))
        self.assertEqual(len(client.urls), 2)
        # Both lists return the same rows; fingerprints dedupe them.
        self.assertEqual(len({j.fingerprint for j in jobs}), len(jobs))
        self.assertTrue(jobs, "nothing parsed")
        self.assertIn("Acme Robotics", {j.company for j in jobs})
        self.assertTrue(all(j.url.startswith("https://") for j in jobs))


if __name__ == "__main__":
    unittest.main()
