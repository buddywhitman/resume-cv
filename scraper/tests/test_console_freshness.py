"""The admin console's freshness panel measures confirmation, not first insert."""
import re
import unittest
from pathlib import Path

SRC = (Path(__file__).resolve().parent.parent / "dashboard.py").read_text()


class TestConsoleFreshness(unittest.TestCase):
    def _block(self):
        i = SRC.index('out["freshness"] = [')
        return SRC[i:i + 2400]

    def test_buckets_use_last_seen_not_scraped_at(self):
        b = self._block()
        self.assertIn("COALESCE(last_seen_at, scraped_at) AS seen", b)
        self.assertNotRegex(b.split('out["unconfirmed"]')[0], r"WHEN scraped_at >")

    def test_unconfirmed_panel_splits_by_target_health(self):
        b = self._block()
        self.assertIn('out["unconfirmed"]', b)
        for label in ("orphaned", "healthy", "failing"):
            self.assertIn(label, b)

    def test_panel_is_rendered(self):
        self.assertIn("bars(D.unconfirmed)", SRC)
        self.assertTrue(re.search(r"Index freshness \(last confirmed", SRC))


if __name__ == "__main__":
    unittest.main()
