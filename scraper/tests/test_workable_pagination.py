"""A Workable board is paged at 10, and the vendor directory brings boards far past that.

WorkableScraper deliberately shipped without pagination and with a warning that would
fire "the day it matters" - the day arrived when discover_ats_tenants started resolving
employers out of Workable's own directory. Measured on that day against a real board,
serenity-mental-health-centers: total 227, 10 results a page, 23 pages, and the walk ends
on its own.

Two measured facts about the cursor that a rewrite would silently lose:

  * it comes back as `nextPage` and goes back out as `token`. Sending it under its own
    name is a 400 - the same trap Workable's directory sets with `nextPageToken` vs
    `pageToken`;
  * `total` is the board's real size, so it bounds the walk. A cursor that keeps
    advancing past it is the failure that reads as a working crawl.

No network: the client is a stub, which is also what pins the request shape.
"""
import asyncio
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import scraper as S

TARGET = {
    "id": "serenity",
    "name": "Serenity",
    "scrape_url": "https://apply.workable.com/api/v3/accounts/serenity/jobs",
    "careers_url": "https://apply.workable.com/serenity/",
}


def _job(n):
    return {"shortcode": f"SC{n:04d}", "title": f"Therapist {n}",
            "location": {"city": "Provo", "country": "United States"},
            "published": "2026-09-01"}


class _Resp:
    def __init__(self, payload, status=200):
        self.status_code, self._payload, self.headers = status, payload, {}

    def json(self):
        return self._payload


class _Client:
    """Serves `pages` in order, recording the body it was asked with each time."""

    def __init__(self, pages):
        self.pages, self.bodies = list(pages), []

    async def post(self, url, json=None, headers=None, timeout=None):
        self.bodies.append(json)
        page = self.pages[min(len(self.bodies) - 1, len(self.pages) - 1)]
        return page if isinstance(page, _Resp) else _Resp(page)


def _scrape(pages):
    client = _Client(pages)
    with mock.patch.object(S.asyncio, "sleep", mock.AsyncMock()):   # 429 retries must not really wait
        jobs = asyncio.run(S.WorkableScraper(client).scrape(TARGET))
    return jobs, client


class TestTheWholeBoardIsRead(unittest.TestCase):

    def test_a_board_larger_than_a_page_is_read_to_the_end(self):
        pages = [{"total": 25, "results": [_job(i) for i in range(10)], "nextPage": "c1"},
                 {"total": 25, "results": [_job(i) for i in range(10, 20)],
                  "nextPage": "c2"},
                 {"total": 25, "results": [_job(i) for i in range(20, 25)]}]
        jobs, client = _scrape(pages)
        self.assertEqual(len(jobs), 25)
        self.assertEqual(len(client.bodies), 3)

    def test_the_cursor_goes_back_as_token_not_under_its_own_name(self):
        """`{"nextPage": ...}` is a 400 from the real endpoint, measured."""
        pages = [{"total": 12, "results": [_job(i) for i in range(10)], "nextPage": "c1"},
                 {"total": 12, "results": [_job(10), _job(11)]}]
        _, client = _scrape(pages)
        self.assertNotIn("token", client.bodies[0], "page one must not carry a cursor")
        self.assertEqual(client.bodies[1].get("token"), "c1")
        self.assertNotIn("nextPage", client.bodies[1])
        # And the filters the board expects still travel on every page.
        for body in client.bodies:
            self.assertEqual(body["query"], "")
            self.assertEqual(body["department"], [])

    def test_a_single_page_board_asks_once(self):
        jobs, client = _scrape([{"total": 8, "results": [_job(i) for i in range(8)]}])
        self.assertEqual(len(jobs), 8)
        self.assertEqual(len(client.bodies), 1)


class TestTheWalkStopsRatherThanRunningForEver(unittest.TestCase):
    """A loop that keeps being handed a cursor is indistinguishable from a working
    crawl until it has made thousands of requests against one employer."""

    def test_a_cursor_that_never_clears_is_bounded_by_the_boards_own_total(self):
        page = {"total": 20, "results": [_job(i) for i in range(10)], "nextPage": "same"}
        jobs, client = _scrape([page])
        self.assertEqual(len(client.bodies), 2, "total says 20; two pages of 10 is all")
        self.assertEqual(len(jobs), 20)

    def test_an_empty_page_ends_the_walk_even_with_a_cursor(self):
        pages = [{"total": 999, "results": [_job(i) for i in range(10)], "nextPage": "c1"},
                 {"total": 999, "results": [], "nextPage": "c2"}]
        jobs, client = _scrape(pages)
        self.assertEqual(len(client.bodies), 2)
        self.assertEqual(len(jobs), 10)


class TestAFailureMidWalkKeepsWhatWasRead(unittest.TestCase):

    def test_a_first_page_failure_is_still_a_failed_scrape(self):
        """None, not [] - an empty list would read as "this employer has no roles" and
        let the caller retire live postings."""
        client = _Client([_Resp({}, status=429)])
        with mock.patch.object(S.asyncio, "sleep", mock.AsyncMock()):
            self.assertIsNone(asyncio.run(S.WorkableScraper(client).scrape(TARGET)))

    def test_a_later_page_failure_keeps_the_pages_already_in_hand(self):
        pages = [{"total": 30, "results": [_job(i) for i in range(10)], "nextPage": "c1"},
                 _Resp({}, status=429)]
        jobs, _ = _scrape(pages)
        self.assertEqual(len(jobs), 10)


class Places(unittest.TestCase):
    def test_every_place_and_nothing_invented(self):
        pin = lambda city, country, hidden=False: {"city": city, "country": country, "hidden": hidden}
        jobs, _ = _scrape([{"total": 4, "results": [
            dict(_job(1), location=pin("Denton", "United States"), locations=[pin("Denton", "United States"), pin("Bengaluru", "India"), pin("Kyiv", "Ukraine", True)], published="2026-12-10T00:00:00.000Z"),
            dict(_job(2), location=pin("", "United States"), locations=[], remote=True),
            dict(_job(3), location={}, locations=[], remote=False, published=None),
            dict(_job(4), location=None, remote=True)]}])
        self.assertEqual([j.location for j in jobs], ["Denton, United States; Bengaluru, India", "United States (Remote)", "", "Remote"])
        self.assertEqual(jobs[0].location_scopes, ["india", "us"])
        self.assertEqual(str(jobs[0].posted_at), "2026-12-10")
        self.assertFalse(jobs[2].posted_at, "a board without a date is not posted today")


if __name__ == "__main__":
    unittest.main()
