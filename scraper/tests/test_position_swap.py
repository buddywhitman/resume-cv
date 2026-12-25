import os
import unittest
from datetime import date

import position_swap as ps
import apply_tracking


def _jobs(n, exact_n=None):
    return [{"id": i + 1, "exact": (exact_n is None or i < exact_n)} for i in range(n)]


class PositionSwapTest(unittest.TestCase):
    def test_off_by_default(self):
        os.environ.pop("POSITION_SWAP_RATE", None)
        self.assertIsNone(ps.choose("user_a", date(2026, 12, 14)))

    def test_never_for_dev_admin_or_anonymous(self):
        self.assertIsNone(ps.choose("dev_admin", date(2026, 12, 14), 1.0))
        self.assertIsNone(ps.choose("", date(2026, 12, 14), 1.0))

    def test_rate_is_respected_and_stable(self):
        d = date(2026, 12, 14)
        picks = [ps.choose(f"u{i}", d, 0.1) for i in range(4000)]
        share = sum(p is not None for p in picks) / len(picks)
        self.assertTrue(0.07 < share < 0.13, share)
        self.assertEqual(picks, [ps.choose(f"u{i}", d, 0.1) for i in range(4000)])
        self.assertTrue(all(p is None or 2 <= p <= ps.MAX_K for p in picks))
        self.assertEqual({p for p in picks if p}, {2, 3, 4, 5})

    def test_rate_is_capped(self):
        os.environ["POSITION_SWAP_RATE"] = "0.9"
        try:
            self.assertEqual(ps.rate(), 0.5)
            os.environ["POSITION_SWAP_RATE"] = "junk"
            self.assertEqual(ps.rate(), 0.0)
        finally:
            os.environ.pop("POSITION_SWAP_RATE", None)

    def test_apply_swaps_first_and_kth(self):
        jobs = _jobs(10)
        self.assertTrue(ps.apply(jobs, 3))
        self.assertEqual([j["id"] for j in jobs[:4]], [3, 2, 1, 4])

    def test_apply_never_crosses_into_similar(self):
        jobs = _jobs(10, exact_n=2)
        self.assertFalse(ps.apply(jobs, 4, exact_total=2))
        self.assertFalse(ps.apply(jobs, 4))
        self.assertEqual(jobs[0]["id"], 1)

    def test_apply_short_list(self):
        jobs = _jobs(2)
        self.assertFalse(ps.apply(jobs, 4))
        self.assertFalse(ps.apply(jobs, None))

    def test_views_take_and_restore(self):
        v = ps.Views()
        d = date(2026, 12, 14)
        v.note(d, 3)
        v.note(d, 3)
        rows = v.take()
        self.assertEqual(rows, {(d, 3): 2})
        self.assertEqual(v.take(), {})
        v.restore(rows)
        self.assertEqual(v.take(), {(d, 3): 2})

    def test_beacon_carries_arm(self):
        self.assertEqual(apply_tracking.normalise({"job_id": 5, "swap_k": 3})["swap_k"], 3)
        self.assertIsNone(apply_tracking.normalise({"job_id": 5, "swap_k": 9})["swap_k"])
        self.assertIsNone(apply_tracking.normalise({"job_id": 5})["swap_k"])


if __name__ == "__main__":
    unittest.main()
