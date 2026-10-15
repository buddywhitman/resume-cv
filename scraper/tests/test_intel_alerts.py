"""Surge classification: same-store basis, coverage events hold an alert back, no delivery."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

import intel_alerts as A  # noqa: E402


def _ser(vals, level=200, **last):
    out = [{"d": f"2026-10-{i + 1:02d}", "index": v, "level": level, "opened": 1, "closed": 1,
            "new_boards": 0, "coverage_steps": 0} for i, v in enumerate(vals)]
    out[-1].update(last)
    return out


class TestClassify(unittest.TestCase):
    def test_a_surge_over_the_threshold(self):
        v = A.classify(_ser([100, 100, 100, 100, 100, 100, 100, 100, 130]), 15)
        self.assertEqual(v["status"], "surge")
        self.assertEqual(v["direction"], "up")

    def test_a_drop_is_reported_as_down(self):
        v = A.classify(_ser([100] * 8 + [70]), 15)
        self.assertEqual((v["status"], v["direction"]), ("surge", "down"))

    def test_below_threshold_is_silent(self):
        self.assertIsNone(A.classify(_ser([100] * 8 + [105]), 15))

    def test_coverage_event_suppresses_instead_of_alerting(self):
        v = A.classify(_ser([100] * 8 + [130], new_boards=1), 15)
        self.assertEqual(v["status"], "suppressed")
        self.assertEqual(v["coverage_events_7d"], 1)

    def test_tiny_entities_are_ignored(self):
        self.assertIsNone(A.classify(_ser([100] * 8 + [200], level=3), 15))


class TestNoDelivery(unittest.TestCase):
    def test_sending_is_refused(self):
        with self.assertRaises(NotImplementedError):
            A.run(object(), dry_run=False)


if __name__ == "__main__":
    unittest.main()
