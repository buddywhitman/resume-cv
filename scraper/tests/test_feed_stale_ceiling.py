"""A row nobody has re-seen for FEED_STALE_DAYS is not shown as a live role (Citi Workday, 2026-12-11)."""
import re
import time
import unittest
from pathlib import Path

SRC = (Path(__file__).resolve().parent.parent / "feed_index.py").read_text()
WF = (Path(__file__).resolve().parent.parent.parent / ".github/workflows/liveness-sweep.yml").read_text()


class StaleCeiling(unittest.TestCase):
    def test_ceiling_applies_to_every_row(self):
        self.assertRegex(SRC, r"STALE_ROW_S\s*=\s*int\(float\(os\.environ\.get\(\"FEED_STALE_DAYS\", \"6\"\)\)")

    def test_a_role_unseen_for_longer_is_not_in_the_feed(self):
        import feed_index as fi
        from tests.test_feed_index import STUDENT, _Companies, _index
        ix = _index()
        feed = lambda: [int(ix.id[p]) for p in fi.Engine({}, _Companies, min_rows=1).run(ix, STUDENT, {}).order]  # noqa: E731
        ids = feed()
        gone, kept = (int((ix.id == i).nonzero()[0][0]) for i in ids[:2])
        ix.seen[gone] = time.time() - fi.STALE_ROW_S - 1800
        ix.seen[kept] = time.time() - fi.STALE_ROW_S + 1800
        ix._cache.clear()
        self.assertEqual(sorted(feed()), sorted(set(ids) - {ids[0]}))

    def test_ceiling_not_wider_than_aggregator_window(self):
        days = float(re.search(r'"FEED_STALE_DAYS", "([\d.]+)"', SRC).group(1))
        self.assertLessEqual(days, 7)

    def test_sweep_trims_candidates_inside_the_container(self):
        # the runner user cannot write the relay dir; a host-side cp failed two runs in a row
        self.assertNotIn('cp liveness-candidates.jsonl "$RELAY/liveness-candidates.jsonl"', WF)
        self.assertIn("docker exec job-scraper-worker sh -c 'head -n 1500", WF)


if __name__ == "__main__":
    unittest.main()
