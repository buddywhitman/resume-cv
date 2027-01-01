"""LinkedIn guest search shares one IP across every LinkedIn target: targets take turns, a
429 is retried with backoff, and a target that stays limited stops instead of hammering
the endpoint once per remaining keyword."""
import asyncio
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent.parent))

import scraper as S  # noqa: E402

CARD = ('<div class="job-search-card" data-entity-urn="urn:li:jobPosting:42">'
        '<a class="base-card__full-link" href="https://in.linkedin.com/jobs/view/42?x=1"></a>'
        '<h3 class="base-search-card__title">Staff Nurse</h3>'
        '<h4 class="base-search-card__subtitle">Apollo</h4>'
        '<span class="job-search-card__location">Chennai, India</span></div>')


class Resp:
    def __init__(self, code, text="", headers=None):
        self.status_code, self.text, self.headers = code, text, headers or {}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)


class FakeClient:
    def __init__(self, script):
        self.script, self.urls = list(script), []

    async def get(self, url, **kw):
        self.urls.append(url)
        return self.script.pop(0) if self.script else Resp(200, "")


T = {"id": "li-test", "linkedin_keywords": "Staff Nurse,Pharmacist", "linkedin_depth": 0}


def run(client):
    async def go():
        with mock.patch.object(S.asyncio, "sleep", new=mock.AsyncMock()) as sl:
            jobs = await S.LinkedInJobsIndiaScraper(client).scrape(T)
            return jobs, sl
    return asyncio.run(go())


class TestLinkedInRateLimit(unittest.TestCase):
    def test_retries_after_429_then_reads(self):
        c = FakeClient([Resp(429, headers={"Retry-After": "90"}), Resp(200, CARD), Resp(200, "")])
        jobs, sl = run(c)
        self.assertEqual([j.title for j in jobs], ["Staff Nurse"])
        # Up to a quarter more, at random: everyone refused at once does not return at once.
        self.assertTrue(any(90 <= c.args[0] <= 113 for c in sl.await_args_list), sl.await_args_list)

    def test_gives_up_on_the_whole_target_when_limited_throughout(self):
        c = FakeClient([Resp(429)] * 10)
        jobs, _ = run(c)
        self.assertEqual(jobs, [])
        self.assertEqual(len(c.urls), 4)  # first try + 3 retries, no second keyword

    def test_queue_wait_fits_inside_the_target_timeout(self):
        self.assertGreaterEqual(S.target_timeout({"scrape_method": "linkedin_jobs_api"}), 3600)
        self.assertEqual(S.target_timeout({"scrape_method": "greenhouse_api"}), S.TARGET_TIMEOUT_SECONDS)

    def test_filters_are_whitelisted_into_the_url(self):
        c = FakeClient([Resp(200, "")])
        t = dict(T, linkedin_keywords="Nurse", linkedin_filters={"f_E": "2", "f_WT": 2, "evil": "x"})

        async def go():
            return await S.LinkedInJobsIndiaScraper(c).scrape(t)
        asyncio.run(go())
        self.assertIn("&f_E=2&f_WT=2", c.urls[0])
        self.assertNotIn("evil", c.urls[0])


if __name__ == "__main__":
    unittest.main()
