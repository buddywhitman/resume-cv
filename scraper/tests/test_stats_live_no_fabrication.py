"""`/api/stats/live` feeds the landing page's public jobcount/targetcount/dailycount
ticker. It used to fall back to a hardcoded snapshot (92408/4962/40217) on any DB
hiccup -- the same "fabricated metadata" class of bug this codebase has already had to
fix once for the landing page's static copy, just moved one layer down into the API
that copy now reads from. A query failure must read as absent (0), never as a
specific, confident, wrong number.
"""
import os
import sys
import re
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

DASHBOARD_PY = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "dashboard.py")


class TestStatsLiveHasNoHardcodedFallback(unittest.TestCase):
    def setUp(self):
        with open(DASHBOARD_PY, encoding="utf-8") as f:
            src = f.read()
        start = src.index('path == "/api/stats/live"')
        # The handler plus _build_stats_live (the payload moved there so a background warmer
        # can rebuild it; the honesty rules apply to both).
        builder = src.index("def _build_stats_live")
        block = src[start:start + 3000] + " " + src[builder:builder + 2000]
        # Code only -- the fix's own explanatory comment names the old values, which
        # would otherwise defeat the very check it's describing.
        self.handler_src = "\n".join(
            line for line in block.splitlines() if not line.strip().startswith("#"))

    def test_no_stale_numeric_fallback(self):
        # The exact values that were once hardcoded here -- if any reappear as an
        # assignment in this handler's actual code, the fabrication regressed.
        for stale in ("92408", "4962", "40217"):
            self.assertNotIn(f"= {stale}", self.handler_src,
                              f"stale hardcoded fallback {stale!r} back in /api/stats/live")

    def test_defaults_are_honestly_zero_not_a_guess(self):
        self.assertIn("total_jobs = total_targets = scraped_24h = 0", self.handler_src)

    def test_response_is_cached(self):
        """Three uncached full-table scans (COUNT DISTINCT company especially) on
        every landing-page load is real load for no reason -- these numbers don't need
        to be fresher than a minute for a marketing ticker."""
        self.assertIn('_kept_public("stats_live"', self.handler_src)

    def test_nobody_waits_for_a_new_count_and_a_failed_one_is_not_kept(self):
        import time
        from unittest import mock
        import dashboard as d
        good = ({"total_jobs": 7}, True)
        with mock.patch.dict(d._SWR, clear=True):
            with mock.patch.object(d, "_build_stats_live", return_value=(d.STATS_ABSENT, False)):
                self.assertIsNone(d._kept_public("stats_live"))
            with mock.patch.object(d, "_build_stats_live", return_value=good):
                self.assertEqual(d._kept_public("stats_live"), good[0])
            d._SWR["stats_live"]["at"] = 1.0                 # long expired
            slow = lambda: (time.sleep(0.5), ({"total_jobs": 8}, True))[1]   # noqa: E731
            with mock.patch.object(d, "_build_stats_live", side_effect=slow):
                t0 = time.time()
                self.assertEqual(d._kept_public("stats_live"), good[0])
                self.assertLess(time.time() - t0, 0.3)
                time.sleep(0.8)
                self.assertEqual(d._kept_public("stats_live"), {"total_jobs": 8})


if __name__ == "__main__":
    unittest.main()
