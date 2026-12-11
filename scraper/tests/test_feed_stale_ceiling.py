"""A row nobody has re-seen for FEED_STALE_DAYS is not shown as a live role (Citi Workday, 2026-12-11)."""
import re
import unittest
from pathlib import Path

SRC = (Path(__file__).resolve().parent.parent / "feed_index.py").read_text()
WF = (Path(__file__).resolve().parent.parent.parent / ".github/workflows/liveness-sweep.yml").read_text()


class StaleCeiling(unittest.TestCase):
    def test_ceiling_applies_to_every_row(self):
        self.assertRegex(SRC, r"STALE_ROW_S\s*=\s*int\(float\(os\.environ\.get\(\"FEED_STALE_DAYS\", \"6\"\)\)")
        self.assertIn("m &= ~((ix.seen > 0) & (ix.seen < now - STALE_ROW_S))", SRC)

    def test_ceiling_not_wider_than_aggregator_window(self):
        days = float(re.search(r'"FEED_STALE_DAYS", "([\d.]+)"', SRC).group(1))
        self.assertLessEqual(days, 7)

    def test_sweep_trims_candidates_inside_the_container(self):
        # the runner user cannot write the relay dir; a host-side cp failed two runs in a row
        self.assertNotIn('cp liveness-candidates.jsonl "$RELAY/liveness-candidates.jsonl"', WF)
        self.assertIn("docker exec job-scraper-worker sh -c 'head -n 1500", WF)


if __name__ == "__main__":
    unittest.main()
