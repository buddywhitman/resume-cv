"""A board that really shrank stops being `degraded` once its count holds steady for two runs.
DB-free: record_target_health is driven with a fake cursor."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import scraper as S


def record(prev, kept, found=None):
    """prev = (jobs_found_max, apply_host, jobs_kept, degraded_reason). Returns the INSERT params."""
    cur = mock.MagicMock()
    cur.fetchone.return_value = prev
    db = mock.MagicMock()
    db.conn.cursor.return_value.__enter__.return_value = cur
    S.DB.record_target_health(db, {"id": "t", "name": "T", "scrape_method": "greenhouse_api"},
                              "ok", found or kept, 0, "", jobs_kept=kept, apply_host="h.com")
    return cur.execute.call_args_list[-1][0][1]


class Rebaseline(unittest.TestCase):
    def test_first_collapse_is_degraded(self):
        p = record((243, "h.com", 243, ""), 88)
        self.assertEqual(p[4], "degraded")

    def test_steady_low_count_settles(self):
        p = record((243, "h.com", 90, "jobs_kept 90 is under 40% of historical max 243"), 88)
        self.assertEqual(p[4], "ok")
        self.assertEqual(p[10], 88)  # new baseline = current count

    def test_tiny_board_still_flagged(self):
        p = record((243, "h.com", 1, "jobs_kept 1 is under 40% of historical max 243"), 1)
        self.assertEqual(p[4], "degraded")

    def test_still_falling_not_settled(self):
        p = record((243, "h.com", 120, "jobs_kept 120 is under 40% of historical max 243"), 60)
        self.assertEqual(p[4], "degraded")


if __name__ == "__main__":
    unittest.main()
