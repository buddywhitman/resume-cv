"""A jobsyn read with missing pages must never look like the whole board: the run loop
purges unseen listings after an `ok` read. Found 2026-12-03: thousands of 429s a week on
jacobs/aecom/usbank, pages dropped silently, live listings retired."""
import asyncio
import os
import sys
import unittest
from unittest import mock

import httpx

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import scraper as S

SITE = {"id": "jacobs", "name": "Jacobs", "scrape_url": "https://jacobs.jobs/"}


def run(handler, target=SITE):
    async def go():
        notes = []
        token = S.read_incomplete_ctx.set(notes)
        try:
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
                await S.JobsynScraper(c).scrape(target)
        finally:
            S.read_incomplete_ctx.reset(token)
        return notes

    with mock.patch.object(S.asyncio, "sleep", mock.AsyncMock()):
        return asyncio.run(go())


def page(total):
    return httpx.Response(200, json={"pagination": {"total": total}, "jobs": []})


class JobsynPartialReads(unittest.TestCase):
    def test_a_429_is_retried_and_the_read_stays_complete(self):
        seen = {}

        def handler(request):
            offset = request.url.params["offset"]
            seen[offset] = seen.get(offset, 0) + 1
            if offset == "10" and seen[offset] < 3:
                return httpx.Response(429, headers={"Retry-After": "1"})
            return page(30)

        self.assertEqual(run(handler), [])
        self.assertEqual(seen["10"], 3)

    def test_a_page_that_stays_limited_marks_the_read_incomplete(self):
        def handler(request):
            return httpx.Response(429) if request.url.params["offset"] == "20" else page(30)

        self.assertTrue(run(handler))

    def test_a_capped_read_is_incomplete(self):
        self.assertTrue(run(lambda r: page(40), dict(SITE, max_jobs=20)))

    def test_a_target_may_raise_the_cap(self):
        offsets = []

        def handler(request):
            offsets.append(int(request.url.params["offset"]))
            return page(S.MAX_JOBS_PER_TARGET + 20)

        self.assertEqual(run(handler, dict(SITE, max_jobs=S.MAX_JOBS_PER_TARGET + 20)), [])
        self.assertEqual(max(offsets), S.MAX_JOBS_PER_TARGET + 10)

    def test_running_out_of_time_marks_the_read_incomplete(self):
        clock = mock.Mock(wraps=S.time)
        clock.monotonic.side_effect = [0, 86]
        with mock.patch.object(S, "time", clock):
            self.assertTrue(run(lambda r: page(100), dict(SITE, timeout_seconds=100)))


if __name__ == "__main__":
    unittest.main()
