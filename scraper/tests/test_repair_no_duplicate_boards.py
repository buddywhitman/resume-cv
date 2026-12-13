"""repair_targets must not move a target onto a board another target already reads.

2026-12-13: the weekly maintenance run repaired `amplitude` (a dead Greenhouse board) onto
Ashby's `amplitude` board, which `amplitude-ashby` already scraped. Every Amplitude posting
would have been stored twice, and the catalogue test failed on main, blocking the deploy.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import repair_targets as R  # noqa: E402

ASHBY = "https://api.ashbyhq.com/posting-api/job-board/amplitude"
GH = "https://boards-api.greenhouse.io/v1/boards/amplitude/jobs?content=true"


class DropAlreadyScraped(unittest.TestCase):
    def test_a_board_another_target_reads_is_held_back(self):
        broken = {"id": "amplitude", "scrape_url": GH, "scrape_method": "greenhouse_api"}
        sibling = {"id": "amplitude-ashby", "scrape_url": ASHBY, "scrape_method": "ashby_api"}
        repair = {"scrape_url": ASHBY, "scrape_method": "ashby_api", "slug": "amplitude"}
        kept, covered = R.drop_already_scraped([(broken, repair)], [broken, sibling])
        self.assertEqual(kept, [])
        self.assertEqual([(t["id"], other) for t, _, other in covered], [("amplitude", "amplitude-ashby")])

    def test_a_new_board_is_kept(self):
        broken = {"id": "amplitude", "scrape_url": GH, "scrape_method": "greenhouse_api"}
        repair = {"scrape_url": ASHBY, "scrape_method": "ashby_api", "slug": "amplitude"}
        kept, covered = R.drop_already_scraped([(broken, repair)], [broken])
        self.assertEqual(len(kept), 1)
        self.assertEqual(covered, [])

    def test_two_repairs_onto_one_board_keep_only_the_first(self):
        a = {"id": "a", "scrape_url": "https://a.example/careers"}
        b = {"id": "b", "scrape_url": "https://b.example/careers"}
        repair = {"scrape_url": ASHBY, "scrape_method": "ashby_api"}
        kept, covered = R.drop_already_scraped([(a, dict(repair)), (b, dict(repair))], [a, b])
        self.assertEqual([t["id"] for t, _ in kept], ["a"])
        self.assertEqual([(t["id"], o) for t, _, o in covered], [("b", "a")])


if __name__ == "__main__":
    unittest.main()
