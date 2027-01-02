"""A board that could not be read to its end keeps what was read, and closes nothing.

Measured 26 Dec 2026 to 1 Jan 2027: about 25 large boards (Cisco, RBC, DHL, Bosch, Dollar General, NHS
Jobs) reached their time limit in most runs and every role already read was dropped. And a board cut at
the 5,000-role cap, or whose tenth page failed, was recorded as a complete read, so the roles nobody had
looked at were marked closed.
"""
import asyncio
import datetime
import email.utils
import os
import re
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import httpx

import scraper as S
import verify_targets as V

ROOT = Path(HERE).parent


def phenom(request, total=1000):
    start = __import__("json").loads(request.content)["from"]
    return httpx.Response(200, json={"refineSearch": {"totalHits": total, "data": {"jobs": [
        {"title": f"Staff Nurse {i}", "cityStateCountry": "Leeds, United Kingdom",
         "applyUrl": f"https://careers.acme.com/job/{i}/apply", "jobId": str(i)}
        for i in range(start, min(start + 100, total))]}}})


def smart(request, total=1000):
    start = int(request.url.params["offset"])
    return httpx.Response(200, json={"totalFound": total, "content": [
        {"id": str(i), "name": f"Staff Nurse {i}", "company": {"identifier": "Acme"},
         "location": {"fullLocation": "Leeds, United Kingdom"}} for i in range(start, min(start + 100, total))]})


def oracle(request, total=1000):
    start = int(re.search(r"offset=(\d+)", str(request.url)).group(1))
    return httpx.Response(200, json={"items": [{"TotalJobsCount": total, "requisitionList": [
        {"Id": i, "Title": f"Staff Nurse {i}", "PrimaryLocation": "Leeds, United Kingdom"}
        for i in range(start, min(start + 100, total))]}]})


READERS = {
    "phenom": (S.PhenomPeopleScraper, phenom,
               {"id": "t", "name": "Acme", "scrape_url": "https://careers.acme.com/widgets", "ref_num": "A"}),
    "smartrecruiters": (S.SmartRecruitersScraper, smart, {"id": "t", "name": "Acme", "smartrecruiters_id": "Acme"}),
    "oracle": (S.OracleCloudHCMScraper, oracle,
               {"id": "t", "name": "Acme", "scrape_url": "https://x.fa.oraclecloud.com/jobs?finder=f;siteNumber=CX_1"}),
}


def read(name, handler=None, pages_until_time_is_up=None, **patches):
    """(roles, reasons the read is incomplete)."""
    cls, default, target = READERS[name]
    asked = []

    def counted(request):
        asked.append(1)
        return (handler or default)(request)

    async def go():
        sink = []
        S.read_incomplete_ctx.set(sink)
        if pages_until_time_is_up:
            S.read_clock_ctx.set((0.0, S.LoopLag.blocked, 100.0))
            clock = mock.Mock(wraps=S.time)
            clock.monotonic.side_effect = lambda: 90.0 if len(asked) >= pages_until_time_is_up else 1.0
        else:
            clock = S.time
        async with httpx.AsyncClient(transport=httpx.MockTransport(counted)) as client:
            with mock.patch.object(S, "time", clock), mock.patch.multiple(S, **patches) if patches \
                    else mock.patch.object(S, "time", clock):
                return await cls(client).scrape(target), sink

    with mock.patch.object(S.asyncio, "sleep", mock.AsyncMock()), \
            mock.patch.object(S.AdaptivePacer, "wait", mock.AsyncMock(return_value=True)):
        return asyncio.run(go())


class TimeIsUp(unittest.TestCase):
    def test_a_slow_board_keeps_the_pages_it_read(self):
        for name in READERS:
            with self.subTest(name):
                jobs, why = read(name, pages_until_time_is_up=3)
                self.assertEqual(len(jobs), 300)
                self.assertIn("time limit near", why[0])

    def test_a_board_read_in_time_is_complete(self):
        for name in READERS:
            with self.subTest(name):
                jobs, why = read(name)
                self.assertEqual((len(jobs), why), (1000, []))

    def test_time_the_process_was_blocked_is_not_the_boards(self):
        sink = []
        S.read_incomplete_ctx.set(sink)
        now = S.time.monotonic()
        token = S.read_clock_ctx.set((now - 90, S.LoopLag.blocked - 60, 100.0))
        self.assertFalse(S.read_time_up("x"))
        S.read_clock_ctx.reset(token)
        token = S.read_clock_ctx.set((now - 90, S.LoopLag.blocked, 100.0))
        self.assertTrue(S.read_time_up("x"))
        S.read_clock_ctx.reset(token)
        self.assertFalse(S.read_time_up("x"), "no clock: a script or a test reading one board")


class CutShort(unittest.TestCase):
    def test_a_board_past_the_cap_is_not_a_complete_read(self):
        for name in READERS:
            with self.subTest(name):
                jobs, why = read(name, MAX_JOBS_PER_TARGET=200)
                self.assertEqual(len(jobs), 200)
                self.assertTrue(any("capped" in w for w in why), why)

    def test_a_later_page_that_fails_is_not_a_complete_read(self):
        for name in READERS:
            with self.subTest(name):
                good = READERS[name][1]
                seen = []

                def handler(request):
                    seen.append(1)
                    return good(request) if len(seen) <= 2 else httpx.Response(429)

                jobs, why = read(name, handler)
                self.assertEqual(len(jobs), 200)
                self.assertTrue(why)

    def test_every_cap_goes_through_one_function(self):
        src = Path(HERE, "scraper.py").read_text(encoding="utf-8")
        self.assertEqual(len(re.findall(r"roles \(per-target cap\)", src)), 2, "stopped_at_cap, and Workday's own")
        self.assertGreaterEqual(src.count("stopped_at_cap("), 9)


class RetryAfter(unittest.TestCase):
    def test_seconds_and_dates_are_both_understood(self):
        later = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(seconds=12)
        for value in ("12", email.utils.format_datetime(later, usegmt=True)):
            wait = S.retry_wait(httpx.Headers({"retry-after": value}), 2.0, 60.0)
            self.assertTrue(10.5 <= wait <= 15.1, (value, wait))

    def test_boards_refused_together_do_not_return_together(self):
        waits = {S.retry_wait({}, 4.0, 60.0) for _ in range(20)}
        self.assertGreater(len(waits), 10)
        self.assertTrue(all(4.0 <= w <= 5.0 for w in waits))

    def test_the_cap_holds(self):
        self.assertEqual(S.retry_wait({"Retry-After": "9999"}, 2.0, 20.0), 20.0)


class MonthlyJobs(unittest.TestCase):
    def test_a_time_budget_stops_the_probing_and_keeps_the_answers(self):
        clock = mock.Mock()
        clock.monotonic.side_effect = [0, 1, 1, 61]
        with mock.patch.object(V, "time", clock):
            got = list(V.probe_within(lambda x: x * 2, range(100), workers=2, minutes=1))
        self.assertEqual(len(got), 16)
        self.assertTrue(all(b == a * 2 for a, b in got))

    def test_without_a_budget_everything_is_probed_in_order(self):
        self.assertEqual([a for a, _ in V.probe_within(str, range(50), workers=3)], list(range(50)))


@unittest.skipUnless((ROOT / "ops").exists(), "the ops tree is in the full checkout only")
class TheScheduleFitsTheMachine(unittest.TestCase):
    CRON = (ROOT / "ops/edge-node/crontab").read_text() if (ROOT / "ops").exists() else ""

    def test_the_full_run_starts_with_the_fast_hours_and_waits_for_the_lock(self):
        line = next(x for x in self.CRON.splitlines() if x.startswith("5   3 ") and "scraper.py" in x)
        self.assertIn("SCRAPE_SHARDS=2", line)
        self.assertIn("flock -w 5400", line)

    def test_the_evening_run_is_small_and_ends_before_it(self):
        line = next(x for x in self.CRON.splitlines() if x.startswith("30  20 ") and "scraper.py" in x)
        self.assertIn("SCRAPE_SHARDS=1", line)
        self.assertIn("PLAYWRIGHT_CONCURRENCY=1", line)
        hours = float(re.search(r"RUN_DEADLINE_HOURS=([\d.]+)", line).group(1))
        self.assertLessEqual(20.5 + hours, 24 + 2)

    def test_a_maintenance_limit_stops_the_program_in_the_container(self):
        text = (ROOT / "ops/edge-node/bin/maintenance.sh").read_text()
        self.assertRegex(text, r'docker exec "\$RUN_C" timeout -k 30 "\$\{mins\}m" nice')


class LinksLeadToTheEmployer(unittest.TestCase):
    def test_a_phenom_board_without_apply_links_gets_its_own_site(self):
        for careers, want in (("https://careers.quest-global.com/global/en/search-results", "https://careers.quest-global.com/global/en/job/P-1"),
                              ("https://careers.conduent.com/us/en/search-results", "https://careers.conduent.com/us/en/job/P-1"),
                              ("https://careers.titan.in/in/en/search-results", "https://careers.titan.in/in/en/job/P-1"),
                              ("https://careers.ucb.com/search-results", "https://careers.ucb.com/global/en/job/P-1"),
                              ("https://careers.merckgroup.com/global/en", "https://careers.merckgroup.com/global/en/job/P-1"), ("", "")):
            self.assertEqual(S.phenom_job_url(careers, "P-1"), want)
        self.assertEqual(S.phenom_job_url("https://careers.ucb.com/search-results", None), "")

        def no_apply(request):
            body = phenom(request, 3).json()
            for j in body["refineSearch"]["data"]["jobs"]:
                j.pop("applyUrl")
            return httpx.Response(200, json=body)
        jobs, _ = read("phenom", no_apply)
        self.assertEqual({j.url for j in jobs}, {f"https://careers.acme.com/global/en/job/{i}" for i in range(3)})


class AJibeRoleOpensOnItsOwnEmployersSite(unittest.TestCase):
    """The fallback link was written for the first employer on Jibe and sent every other one's applicants to Atlassian."""
    def test_a_role_without_a_link_gets_the_boards_own(self):
        import asyncio
        import scraper as S

        class Page:
            status_code = 200
            def __init__(self, jobs): self.jobs = jobs
            def raise_for_status(self): pass
            def json(self): return {"jobs": self.jobs}

        class Client:
            async def get(self, url, params=None, **kw):
                role = {"title": "Software Engineer", "slug": "77", "city": "Pune", "country": "India", "description": "Build."}
                return Page([{"data": role}] if params["page"] == 1 else [])
        out = asyncio.run(S.JibeScraper(Client()).scrape(
            {"id": "acme", "name": "Acme", "scrape_url": "https://careers.acme.test/api/jobs", "relax_location": True}))
        self.assertEqual([j.url for j in out], ["https://careers.acme.test/jobs/77"])


if __name__ == "__main__":
    unittest.main()
