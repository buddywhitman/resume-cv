"""A posting listed months ago must not lead Best match (owner, 24 Dec 2026)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import feed_index


class StaleListings(unittest.TestCase):
    def test_the_page_re_sort_uses_the_same_cut_off(self):
        here = os.path.dirname(os.path.abspath(__file__))
        dash = open(os.path.join(here, "..", "dashboard.py"), encoding="utf-8").read()
        self.assertIn("feed_index.STALE_LISTING_DAYS * 1440", dash)
        self.assertEqual(feed_index.STALE_LISTING_DAYS, 60)


class StaleListingsInTheEngine(unittest.TestCase):
    def test_a_better_matched_old_posting_comes_after_a_current_one(self):
        import tests.test_feed_index as t
        old = t._row(1, "Data Scientist", "data_ai/data", "Bengaluru, India", "in", rt="new_grad",
                     posted_days=140, skills=("python", "patent", "premiere pro"))
        current = t._row(2, "Data Science Associate", "data_ai/data", "Bengaluru, India", "in", rt="new_grad",
                         posted_days=20)
        engine = feed_index.Engine({"bengaluru": ["bengaluru"]}, lambda: t._Companies(), min_rows=1)
        r = engine.run(t._index([old, current]), t.STUDENT, {})
        ix = t._index([old, current])
        self.assertEqual([int(ix.id[p]) for p in r.order], [2, 1])
