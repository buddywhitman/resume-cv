"""Map roles panel (skeleton, report/share, cache) and the swipe stamps."""
import os
import unittest
from unittest import mock

import map_pins

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TPL = open(os.path.join(HERE, "dashboard_template.html"), encoding="utf-8").read()
JM = open(os.path.join(HERE, "jobmap.js"), encoding="utf-8").read()


class MapPanel(unittest.TestCase):
    def test_skeleton_and_actions(self):
        self.assertIn("jm-sk", JM)
        self.assertIn('aria-busy', JM)
        self.assertIn("data-jmshare", JM)
        self.assertIn("data-jmreport", JM)
        self.assertIn("grid-template-areas", JM)

    def test_pins_fetched_before_map_load_and_no_per_frame_refresh(self):
        self.assertIn("var pinsP = cachedJSON", JM)
        self.assertNotIn('map.on("render", refresh)', JM)

    def test_app_wires_report_and_share(self):
        self.assertIn("report: function(id){ openReportRole(id); }", TPL)

    def test_jobs_cached_and_single_query(self):
        map_pins._JOBS_CACHE.clear()
        with mock.patch.object(map_pins, "_jobs_uncached", return_value=[{"id": 1}]) as q:
            a = map_pins.jobs(None, {}, "k", "Acme", 20, 0, None)
            b = map_pins.jobs(None, {}, "k", "Acme", 20, 0, None)
            map_pins.jobs(None, {}, "k", "Acme", 20, 20, None)
        self.assertEqual(a, b)
        self.assertEqual(q.call_count, 2)       # offset 0 once, offset 20 once


class SwipeTags(unittest.TestCase):
    def test_apply_at_bottom_referrals_at_top(self):
        self.assertIn(".swipe-card .sw-tag.like{top:auto;bottom:16px}", TPL)
        self.assertIn('class="sw-tag refs"', TPL)
        self.assertIn("tagR.style.opacity = dy > 0 ? kv : 0", TPL)
        self.assertNotIn("\\u2605 ' + esc(t(\"swipe_super\"))", TPL)


if __name__ == "__main__":
    unittest.main()
