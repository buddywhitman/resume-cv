"""Visa structural-break statistics (#78 item 6): pure functions, no database."""
import os
import random
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ.setdefault("DATABASE_URL", "postgresql://localhost/none")
import intel  # noqa: E402


def ar1(n, rho=0.8, sd=0.3, seed=7):
    r, x, out = random.Random(seed), 0.0, []
    for _ in range(n):
        x = rho * x + r.gauss(0, sd)
        out.append(x)
    return out


class MeanShiftBreak(unittest.TestCase):
    def test_finds_a_real_shift_and_its_date(self):
        y = [12.0 + e + (2.0 if i >= 25 else 0.0) for i, e in enumerate(ar1(45))]
        b = intel.mean_shift_break(y)
        self.assertLessEqual(abs(b["index"] - 25), 2)
        self.assertGreater(b["shift_pp"], 1.0)
        self.assertIn(b["significance"], ("1%", "5%"))

    def test_autocorrelated_noise_is_not_a_break(self):
        # Persistent wiggles are what an iid test mistakes for breaks; HAC must not.
        hits = sum(1 for s in range(20)
                   if intel.mean_shift_break([10 + e for e in ar1(45, seed=s)])["significance"]
                   in ("1%", "5%"))
        self.assertLessEqual(hits, 4)

    def test_chow_at_a_known_date(self):
        y = [5.0 + e + (1.5 if i >= 20 else 0.0) for i, e in enumerate(ar1(42, sd=0.2))]
        b = intel.mean_shift_break(y, at=20)
        self.assertEqual(b["index"], 20)
        self.assertIsNotNone(b["significance"])

    def test_too_short_or_date_at_the_edge(self):
        self.assertIsNone(intel.mean_shift_break([1.0] * 10))
        self.assertIsNone(intel.mean_shift_break([1.0, 2.0] * 15, at=2))


if __name__ == "__main__":
    unittest.main()
