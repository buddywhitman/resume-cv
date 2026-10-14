"""Live-progress tracker behind the ops console's "Live ops" view."""
import json
import os
import unittest
from unittest import mock

import ops_progress
from db_schema import JOBS_FULL_SCHEMA_SQL

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class FakeConn:
    def __init__(self, fail=False):
        self.calls, self.fail = [], fail

    def cursor(self):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, sql, params=None):
        if self.fail:
            raise RuntimeError("db down")
        self.calls.append((sql, params))


class EtaTests(unittest.TestCase):
    def test_extrapolates_from_pace(self):
        self.assertEqual(ops_progress.eta_seconds(25, 100, 100), 300)

    def test_nothing_to_extrapolate(self):
        self.assertIsNone(ops_progress.eta_seconds(0, 100, 10))
        self.assertIsNone(ops_progress.eta_seconds(100, 100, 10))
        self.assertIsNone(ops_progress.eta_seconds(5, 100, 0))


class TrackerTests(unittest.TestCase):
    def tracker(self, conn=None):
        return ops_progress.RunTracker(conn or FakeConn(), "scrape", "full scrape", 10, "r1", 6)

    def test_counts_and_detail(self):
        t = self.tracker()
        t.begin("a", "greenhouse")
        self.assertEqual(t.detail()["in_flight"][0]["id"], "a")
        t.note("a", "greenhouse", "ok", 2.0, 5)
        t.note("b", "workday", "timeout", 90.0, 0)
        t.add_inserted(3)
        t.end("a")
        d = t.detail()
        self.assertEqual(t.done, 1)
        self.assertEqual(d["in_flight"], [])
        self.assertEqual(d["statuses"], {"ok": 1, "timeout": 1})
        self.assertEqual(d["jobs_found"], 5)
        self.assertEqual(d["inserted"], 3)
        self.assertEqual(d["methods"]["workday"]["bad"], 1)
        self.assertEqual(d["slowest"][0]["id"], "b")

    def test_flush_is_throttled_but_finish_always_writes(self):
        conn = FakeConn()
        t = self.tracker(conn)
        t.flush(force=True)
        for i in range(20):
            t.begin(f"x{i}")
            t.end(f"x{i}")
        self.assertEqual(len(conn.calls), 1)
        t.finish()
        self.assertEqual(len(conn.calls), 2)
        params = conn.calls[-1][1]
        self.assertEqual(params[3], "finished")
        self.assertEqual(params[5], 20)
        json.loads(params[6])

    def test_database_failure_never_raises(self):
        t = self.tracker(FakeConn(fail=True))
        t.begin("a")
        t.end("a")
        t.finish("failed")

    def test_close_orphans_only_touches_silent_runs_of_this_kind(self):
        conn = FakeConn()
        t = self.tracker(conn)
        t.close_orphans()
        sql, params = conn.calls[-1]
        self.assertIn("status = 'failed'", sql)
        self.assertIn("status = 'running'", sql)
        self.assertIn("run_id <> %s", sql)
        self.assertEqual(params[0], t.kind)
        self.assertEqual(params[1], t.run_id)
        FakeConn(fail=True).calls  # a failing database must not raise
        self.tracker(FakeConn(fail=True)).close_orphans()

    def test_targets_are_in_flight_only_after_taking_a_slot(self):
        here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        src = open(os.path.join(here, "scraper.py"), encoding="utf-8").read()
        i = src.index("async def _process_target_in_slot(target):")
        j = src.index("tracker.begin(", i)
        self.assertIn("async with sem:", src[i:j])
        self.assertEqual(src.count("tracker.begin("), 1)

    def test_memory_in_detail_and_guard_waits_only_under_pressure(self):
        import asyncio
        with mock.patch.object(ops_progress, "cgroup_mem", return_value=(600 << 20, 1000 << 20)):
            d = self.tracker().detail()
            self.assertEqual(d["mem"]["anon_mb"], 600)
            self.assertEqual(d["mem"]["peak_mb"], 600)
            self.assertEqual(asyncio.run(ops_progress.wait_for_memory()), 0)
        with mock.patch.object(ops_progress, "cgroup_mem", return_value=(950 << 20, 1000 << 20)):
            self.assertEqual(asyncio.run(ops_progress.wait_for_memory(max_wait=2, step=1)), 2)
        with mock.patch.object(ops_progress, "cgroup_mem", return_value=None):
            self.assertIsNone(self.tracker().detail()["mem"])
            self.assertEqual(asyncio.run(ops_progress.wait_for_memory()), 0)

    def test_linkedin_turn_is_taken_before_a_slot_and_is_reentrant(self):
        import asyncio
        import scraper
        L = scraper.LinkedInJobsIndiaScraper
        here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        src = open(os.path.join(here, "scraper.py"), encoding="utf-8").read()
        i = src.index("async def _process_target(target):")
        j = src.index("async def _process_target_in_slot(target):")
        self.assertIn("LinkedInJobsIndiaScraper.turn()", src[i:j])

        async def run():
            sc = L(None)
            calls = []

            async def fake(target):
                calls.append(target["id"])
                return []
            sc._scrape = fake
            async with L.turn():
                tok = L.turn_held.set(True)
                try:
                    # would deadlock if scrape() tried to take the turn again
                    await asyncio.wait_for(sc.scrape({"id": "a"}), 1)
                finally:
                    L.turn_held.reset(tok)
            await asyncio.wait_for(sc.scrape({"id": "b"}), 1)
            return calls
        L._turn = None
        self.assertEqual(asyncio.run(run()), ["a", "b"])
        L._turn = None

    def test_linkedin_budget_stops_a_target_and_repeated_limits_pause_the_rest(self):
        import asyncio
        import time as _t
        import scraper
        L = scraper.LinkedInJobsIndiaScraper
        sink = []
        tok = scraper.read_incomplete_ctx.set(sink)
        saved = (L.TARGET_BUDGET_SECONDS, L._limited_streak, L._cooldown_until)
        try:
            L.TARGET_BUDGET_SECONDS, L._limited_streak, L._cooldown_until = -1.0, 0, 0.0
            sc = L(None)
            t = {"id": "x", "linkedin_keywords": "Nurse"}
            self.assertEqual(asyncio.run(sc._scrape(t)), [])
            self.assertEqual(L._limited_streak, 1)
            self.assertIn("linkedin time budget reached", sink)
            asyncio.run(sc._scrape(t))  # second in a row: pause the rest
            self.assertGreater(L._cooldown_until, _t.monotonic())
            sink.clear()
            L._turn = None
            self.assertEqual(asyncio.run(sc.scrape(t)), [])  # skipped without a request
            self.assertEqual(sink, ["linkedin rate limited, target skipped"])
        finally:
            L.TARGET_BUDGET_SECONDS, L._limited_streak, L._cooldown_until = saved
            L._turn = None
            scraper.read_incomplete_ctx.reset(tok)

    def test_slowest_and_in_flight_are_capped(self):
        t = self.tracker()
        for i in range(30):
            t.note(f"t{i}", "m", "ok", float(i), 0)
            t.in_flight[f"f{i}"] = (0.0, "m")
        d = t.detail()
        self.assertEqual(len(d["slowest"]), ops_progress.SLOWEST_CAP)
        self.assertEqual(len(d["in_flight"]), ops_progress.IN_FLIGHT_CAP)


class WiringTests(unittest.TestCase):
    def test_schema_creates_ops_tables(self):
        self.assertIn("CREATE TABLE IF NOT EXISTS ops_runs", JOBS_FULL_SCHEMA_SQL)
        self.assertIn("CREATE TABLE IF NOT EXISTS ops_resources", JOBS_FULL_SCHEMA_SQL)

    def test_new_module_ships_with_deploys(self):
        for rel in ("deploy.ps1", ".github/workflows/scraper-ci.yml"):
            with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
                self.assertIn("ops_progress.py", f.read(), rel)

    def test_scraper_reports_progress_and_dashboard_serves_it(self):
        here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        scraper = open(os.path.join(here, "scraper.py"), encoding="utf-8").read()
        self.assertIn("ops_progress.RunTracker", scraper)
        self.assertIn("tracker.end(target[", scraper)
        dash = open(os.path.join(here, "dashboard.py"), encoding="utf-8").read()
        i = dash.index('path == "/api/admin/ops/live"')
        self.assertIn("require_admin_auth()", dash[i:i + 300])


if __name__ == "__main__":
    unittest.main()


class HardTimeoutTests(unittest.TestCase):
    def test_caller_is_released_at_the_deadline_even_if_cancel_is_slow(self):
        import asyncio
        import time
        import scraper

        async def stubborn():
            try:
                await asyncio.sleep(30)
            except asyncio.CancelledError:
                await asyncio.sleep(2)   # slow cleanup, like a browser context close
                raise

        async def run():
            t0 = time.monotonic()
            with self.assertRaises(asyncio.TimeoutError):
                await scraper.wait_for_hard(stubborn(), 0.2)
            return time.monotonic() - t0

        self.assertLess(asyncio.run(run()), 1.0)

    def test_returns_result_and_propagates_errors(self):
        import asyncio
        import scraper

        async def ok():
            return 7

        async def boom():
            raise ValueError("x")

        self.assertEqual(asyncio.run(scraper.wait_for_hard(ok(), 1)), 7)
        with self.assertRaises(ValueError):
            asyncio.run(scraper.wait_for_hard(boom(), 1))
