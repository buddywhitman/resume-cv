"""D1 (#443): a job-board re-post yields to the employer's own posting; a re-post with no direct
twin stays in the feed, labelled. Built through the real loader with a fake cursor."""
import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import feed_index as fi  # noqa: E402
from tests.test_feed_index import _Conn, _parse, _row  # noqa: E402

LI = "https://www.linkedin.com/jobs/view/{}"
CAT = "data_ai/data/data_eng"
ROWS = [
    _row(1, "Data Engineer", CAT, "Bengaluru, India", "india", company="Acme Technologies Pvt Ltd"),
    # The same role re-posted on a job board: spelling of the employer and title noise differ.
    _row(2, "Data Engineer (Hybrid) - Req #R-1234", CAT, "Bangalore", "india", company="ACME TECHNOLOGIES",
         agg=True, url=LI.format(2)),
    # Re-post with no location scope of its own: matched on employer and title alone.
    _row(3, "Data Engineer", CAT, "", None, company="Acme Technologies", agg=True, url=LI.format(3)),
    # Same employer and title in another country: a different role, kept.
    _row(4, "Data Engineer", CAT, "London, UK", "uk", company="Acme Technologies", agg=True, url=LI.format(4)),
    # An employer we cannot read directly: its re-post is the only copy, kept.
    _row(5, "Graduate Engineer Trainee", CAT, "Pune, India", "india", company="Tata Motors", agg=True,
         url=LI.format(5)),
    # Same employer, different title: kept.
    _row(6, "Analytics Engineer", CAT, "Bengaluru, India", "india", company="Acme", agg=True, url=LI.format(6)),
]


class AggregatorTwins(unittest.TestCase):
    def setUp(self):
        self.ix = fi.FeedIndex.load(_Conn(ROWS), _parse, yield_s=0)

    def hidden(self):
        m = self.ix.agg_twin_mask()
        return sorted(int(i) for i in self.ix.id[m])

    def test_re_posts_with_a_direct_twin_are_dropped(self):
        self.assertEqual(self.hidden(), [2, 3])

    def test_a_closed_twin_lets_its_re_post_back(self):
        self.ix.sync_alive(np.array([2, 3, 4, 5, 6]))     # the employer's own posting closed
        self.assertEqual(self.hidden(), [])

    def test_eligibility_applies_it(self):
        self.assertIn("m &= ~ix.agg_twin_mask()", open(fi.__file__).read())

    def test_no_aggregators_costs_nothing(self):
        ix = fi.FeedIndex.load(_Conn(ROWS[:1]), _parse, yield_s=0)
        self.assertFalse(ix.agg_twin_mask().any())

    def test_normalisers(self):
        self.assertEqual(fi._norm_company("Acme Technologies Pvt. Ltd."), fi._norm_company("ACME TECHNOLOGIES"))
        self.assertEqual(fi._norm_title("Data Engineer (Remote) - Req #R-12345"), "data engineer")
        self.assertEqual(fi._norm_title("Software Engineer 2"), "software engineer 2")
        self.assertNotEqual(fi._norm_title("Engineer II"), fi._norm_title("Engineer III"))


if __name__ == "__main__":
    unittest.main()
