"""Security regressions from the 2026-12-08 push review.

1. The POST route for long portfolios (lm_portfolio, lm_resolve, lm_portfolio_skills,
   lm_radar) skipped the audience gate the GET route applies, so a university or
   government seat could reach private-markets endpoints by POSTing to them.
2. lm_jd.ensure held a global lock across SQL scans with a 90 s timeout per chunk, so one
   request with many free-text concepts could block every other caller for minutes.
"""
import re
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import lm_jd

DASH = Path(__file__).resolve().parent.parent / "dashboard.py"


class PostRouteIsGated(unittest.TestCase):
    def setUp(self):
        self.src = DASH.read_text(encoding="utf-8").replace("\r\n", "\n")

    def test_post_portfolio_route_runs_the_shared_checks(self):
        i = self.src.index('"lm_portfolio_skills", "lm_radar", "lm_changes"):')
        block = self.src[i:i + 2500]
        self.assertIn("self.intel_seat_checks(seat_ent, sub, q)", block)
        self.assertLess(block.index("intel_seat_checks"), block.index("intel_cached(conn, sub, q)"))

    def test_memo_route_checks_audience_and_viewer_before_anything_is_made(self):
        i = self.src.index('if path == "/api/intel/memo":')
        block = self.src[i:self.src.index('if path == "/api/intel/coverage-request":', i)]
        gate, seat, viewer, make = (block.index(x) for x in ("self.refuse_anonymous_write(", 'self.intel_seat_checks(seat_ent, "lm_company"',
                                                             'seat.get("role") == "viewer"', "memos.create("))
        self.assertTrue(gate < seat < viewer < make)
        self.assertLess(viewer, block.index("memos.change("))
        self.assertIn("}, 403)", block[viewer:viewer + 260])

    def test_get_route_uses_the_same_helper(self):
        self.assertIn("query, refused = self.intel_seat_checks(seat_ent, sub, query)", self.src)
        # the audience decision lives in one place for the workspace routes
        helper = self.src[self.src.index("def intel_seat_checks"):self.src.index("def intel_gate")]
        self.assertIn("audience_access.decide(", helper)
        self.assertIn("upgrade_required", helper)


class EnsureIsBounded(unittest.TestCase):
    def setUp(self):
        lm_jd.reset()
        self.conn = mock.MagicMock()

    def tearDown(self):
        lm_jd.reset()

    def test_one_call_scans_at_most_the_cap(self):
        seen = []
        with mock.patch.object(lm_jd, "_scan", side_effect=lambda c, t: seen.append(list(t)) or {x: [] for x in t}), \
             mock.patch.object(lm_jd, "_cover"):
            lm_jd.ensure(self.conn, [f"term number {i}" for i in range(200)])
        self.assertEqual(len(seen), 1)
        self.assertLessEqual(len(seen[0]), lm_jd.MAX_NEW_TERMS_PER_CALL)

    def test_a_second_call_does_not_wait_behind_a_running_scan(self):
        started, release = threading.Event(), threading.Event()

        def slow(c, t):
            started.set()
            release.wait(5)
            return {x: [] for x in t}

        with mock.patch.object(lm_jd, "_scan", side_effect=slow), mock.patch.object(lm_jd, "_cover"):
            th = threading.Thread(target=lm_jd.ensure, args=(self.conn, ["alpha term"]))
            th.start()
            self.assertTrue(started.wait(5))
            t0 = time.monotonic()
            lm_jd.ensure(self.conn, ["beta term"])     # slot busy: answers at once
            self.assertLess(time.monotonic() - t0, 1.0)
            with lm_jd._LOCK:                          # lock is free while SQL runs
                pass
            release.set()
            th.join(5)
        self.assertTrue(lm_jd.known("alpha term"))
        self.assertFalse(lm_jd.known("beta term"))


if __name__ == "__main__":
    unittest.main()
