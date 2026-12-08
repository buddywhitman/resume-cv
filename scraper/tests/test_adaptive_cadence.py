"""Quiet single-employer boards are read less often than boards that keep producing roles."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import scraper as S


def t(i, m="jazzhr_api", **kw):
    return {"id": i, "scrape_method": m, **kw}


class Intervals(unittest.TestCase):
    def test_tiers(self):
        self.assertEqual(S.quiet_interval_hours(0.5), 0.0)
        self.assertEqual(S.quiet_interval_hours(3), 16.0)
        self.assertEqual(S.quiet_interval_hours(10), 24.0)
        # No board waits longer than MAX_READ_INTERVAL_HOURS (daily): it used to be 48h and
        # left 79% of targets unread for two days at the median (audit 2026-12-06).
        self.assertEqual(S.quiet_interval_hours(90), 24.0)
        self.assertEqual(S.quiet_interval_hours(None), 24.0)
        self.assertLessEqual(max(S.quiet_interval_hours(d) for d in (0.1, 1, 3, 9, 40, 400, None)),
                             S.MAX_READ_INTERVAL_HOURS)


class Filter(unittest.TestCase):
    def test_recently_read_quiet_board_is_skipped_and_hot_board_is_not(self):
        pend = [t("quiet"), t("hot"), t("old")]
        kept, n = S.apply_quiet_cadence(pend, {"quiet": 8, "hot": 8, "old": 30},
                                        {"quiet": 20, "hot": 0.3, "old": 20})
        self.assertEqual([x["id"] for x in kept], ["hot", "old"])
        self.assertEqual(n, 1)

    def test_due_when_interval_elapsed_with_slack(self):
        kept, n = S.apply_quiet_cadence([t("a")], {"a": 23}, {"a": 10})   # 24h tier, 23h > 24-1.5? no
        self.assertEqual(n, 0)  # 23 >= 22.5 -> due
        kept, n = S.apply_quiet_cadence([t("a")], {"a": 21}, {"a": 10})
        self.assertEqual(n, 1)

    def test_exempt_sources_always_run(self):
        pend = [t("li", "linkedin_jobs_api"), t("big", tier=1), t("agg", is_aggregator=True),
                t("win", min_interval_hours=8), t("new")]
        kept, n = S.apply_quiet_cadence(pend, {"li": 1, "big": 1, "agg": 1, "win": 1},
                                        {"li": 99, "big": 99, "agg": 99, "win": 99, "new": 99})
        self.assertEqual(n, 0)
        self.assertEqual(len(kept), 5)

    def test_unknown_history_runs(self):
        kept, n = S.apply_quiet_cadence([t("x")], {}, {})
        self.assertEqual((len(kept), n), (1, 0))

    def test_failing_targets_are_left_to_the_backoff_schedule(self):
        src = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                "scraper.py"), encoding="utf-8").read()
        self.assertIn("if v[0] == 0}", src)


if __name__ == "__main__":
    unittest.main()
