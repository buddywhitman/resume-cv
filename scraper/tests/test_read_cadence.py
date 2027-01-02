"""Every live board is read at least daily; priority boards go first; runs end in their slot."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import scraper as S


def t(i, m="jazzhr_api", **kw):
    return {"id": i, "scrape_method": m, **kw}


class EmptyBoards(unittest.TestCase):
    def test_empty_board_is_read_daily_not_weekly(self):
        for fails in (3, 8, 40):
            self.assertEqual(S.backoff_hours(fails, "empty"), S.MAX_READ_INTERVAL_HOURS)

    def test_a_board_we_ran_out_of_time_on_is_read_daily_too(self):
        for fails in (3, 8, 40):
            self.assertEqual(S.backoff_hours(fails, "timeout"), S.MAX_READ_INTERVAL_HOURS)

    def test_transient_still_runs_every_time(self):
        self.assertEqual(S.backoff_hours(2, "empty"), 0.0)

    def test_dead_sources_keep_the_weekly_backoff(self):
        self.assertEqual(S.backoff_hours(40, "error"), 168.0)
        self.assertEqual(S.backoff_hours(40), 168.0)

    def test_daily_cap_is_daily(self):
        self.assertLessEqual(S.MAX_READ_INTERVAL_HOURS, 24.0)


class Priority(unittest.TestCase):
    def test_flags(self):
        self.assertTrue(S.is_priority_target(t("a", tier=1)))
        self.assertTrue(S.is_priority_target(t("a", tier=2)))
        self.assertTrue(S.is_priority_target(t("a", tier=3, india_offices=["Bengaluru"])))
        self.assertTrue(S.is_priority_target(t("a", tier=3, region="india_conglomerates_nifty")))
        self.assertFalse(S.is_priority_target(t("a", tier=3)))

    def test_priority_first_and_nothing_lost(self):
        ts = [t(f"j{i}", tier=3) for i in range(6)] + [t("x", "lever_api", tier=3, market="India"),
                                                       t("y", "greenhouse_api", tier=1)]
        out = S.interleave_by_priority(ts)
        self.assertEqual(sorted(x["id"] for x in out), sorted(x["id"] for x in ts))
        self.assertEqual({out[0]["id"], out[1]["id"]}, {"x", "y"})


class Deadline(unittest.TestCase):
    def test_deadline_ends_before_the_next_slot(self):
        self.assertLess(S.RUN_DEADLINE_HOURS, 8.0)


if __name__ == "__main__":
    unittest.main()
