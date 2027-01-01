"""A board's known postings are confirmed, not tagged again, and a board is not charged for time the
event loop was blocked (scraper.known_fingerprints_ctx, LoopLag, wait_for_hard)."""
import asyncio
import hashlib
import os
import sys
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import scraper  # noqa: E402

URL = "https://boards.greenhouse.io/acme/jobs/%d"
TEXT = "You will write Python and SQL. Requires 5+ years of experience with Kubernetes."


def fp(n):
    return hashlib.sha1((URL % n).encode()).hexdigest()


class _Resp:
    def __init__(self, data):
        self.data = data

    def raise_for_status(self):
        pass

    def json(self):
        return self.data


class _Client:
    def __init__(self, n):
        self.jobs = [{"id": i, "title": "Senior Data Engineer", "absolute_url": URL % i,
                      "location": {"name": "Pune, India"}, "content": TEXT} for i in range(n)]

    async def get(self, *a, **k):
        return _Resp({"jobs": self.jobs})


class KnownPostings(unittest.TestCase):
    def setUp(self):
        self.token = scraper.known_fingerprints_ctx.set(frozenset({fp(0), fp(1)}))
        self.addCleanup(scraper.known_fingerprints_ctx.reset, self.token)

    def read(self, n):
        board = scraper.GreenhouseScraper(_Client(n))
        return asyncio.run(board.scrape({"id": "acme", "name": "Acme", "greenhouse_id": "acme"}))

    def test_only_new_postings_are_tagged(self):
        with mock.patch.object(scraper, "tag_job_hierarchical", wraps=scraper.tag_job_hierarchical) as tag:
            jobs = self.read(3)
        self.assertEqual([j.already_held for j in jobs], [True, True, False])
        self.assertEqual(tag.call_count, 1)
        self.assertEqual([j.fingerprint for j in jobs], [fp(0), fp(1), fp(2)])
        self.assertIn("python", [t.lower() for t in jobs[2].tech_stack])
        self.assertEqual(jobs[2].role_type, "senior")

    def test_known_postings_still_count_towards_skill_demand(self):
        with mock.patch.object(scraper, "note_description") as note:
            self.read(3)
        self.assertEqual(note.call_count, 3)

    def test_a_new_posting_is_tagged_the_same_with_or_without_known_ones(self):
        new = self.read(3)[2]
        scraper.known_fingerprints_ctx.set(None)
        self.assertEqual(new, self.read(3)[2])

    def test_a_held_posting_can_be_tagged_later(self):
        job = self.read(1)[0]
        self.assertEqual(job.tech_stack, [])
        job.enrich()
        self.assertIn("python", [t.lower() for t in job.tech_stack])


class BlockedTime(unittest.TestCase):
    def setUp(self):
        scraper.LoopLag.blocked = scraper.LoopLag.last_turn = 0.0

    def run_with_watch(self, coro_fn):
        async def main():
            watch = asyncio.ensure_future(scraper.LoopLag.watch())
            await asyncio.sleep(0)
            try:
                return await coro_fn()
            finally:
                watch.cancel()
        return asyncio.run(main())

    def test_another_boards_blocking_work_does_not_time_this_one_out(self):
        async def small():
            await asyncio.sleep(0.3)
            await asyncio.sleep(0.3)
            return "read"

        async def big():
            await asyncio.sleep(0.05)
            time.sleep(1.5)

        async def both():
            other = asyncio.ensure_future(big())
            got = await scraper.wait_for_hard(small(), 1.0)
            await other
            return got
        self.assertEqual(self.run_with_watch(both), "read")

    def test_a_board_that_never_answers_still_ends_at_its_limit(self):
        async def hung():
            await scraper.wait_for_hard(asyncio.sleep(30), 0.4)
        t = time.monotonic()
        with self.assertRaises(asyncio.TimeoutError):
            self.run_with_watch(hung)
        self.assertLess(time.monotonic() - t, 2)

    def test_credit_is_capped(self):
        async def busy():
            while True:
                time.sleep(0.3)
                await asyncio.sleep(0)
        t = time.monotonic()
        with mock.patch.object(scraper, "LAG_CREDIT_MAX", 0.6), self.assertRaises(asyncio.TimeoutError):
            self.run_with_watch(lambda: scraper.wait_for_hard(busy(), 0.4))
        self.assertLess(time.monotonic() - t, 4)

    def test_a_large_board_lets_others_run(self):
        def slow(self):
            time.sleep(0.25)
        turns = []

        async def other():
            while True:
                turns.append(1)
                await asyncio.sleep(0)

        async def both():
            task = asyncio.ensure_future(other())
            board = scraper.GreenhouseScraper(_Client(12))
            jobs = await board.scrape({"id": "acme", "name": "Acme", "greenhouse_id": "acme"})
            task.cancel()
            return jobs
        with mock.patch.object(scraper.JobPosting, "enrich", slow):
            self.assertEqual(len(asyncio.run(both())), 12)
        self.assertGreaterEqual(len(turns), 3)


if __name__ == "__main__":
    unittest.main()
