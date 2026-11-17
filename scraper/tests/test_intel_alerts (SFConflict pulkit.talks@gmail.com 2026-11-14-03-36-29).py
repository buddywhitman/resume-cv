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


class TestRender(unittest.TestCase):
    ITEMS = [{"entity": "T:NVDA", "label": "NVDA <b>", "watchlist": "AI", "chg_7d_pct": 23.4,
              "open_roles": 2100, "direction": "up", "status": "surge"},
             {"entity": "T:AMD", "label": "AMD", "watchlist": "AI", "chg_7d_pct": -18.0,
              "open_roles": 900, "direction": "down", "status": "surge"}]

    def test_subject_text_and_headers(self):
        subj, text, body, headers = A.render(self.ITEMS, "a@b.co")
        self.assertIn("up +23% in 7 days and 1 more", subj)
        self.assertIn("-18.0%", text)
        self.assertIn("List-Unsubscribe", headers)
        self.assertIn("intel_alerts", headers["List-Unsubscribe"])
        for s in (subj, text, body):
            self.assertNotIn("—", s)

    def test_values_are_escaped(self):
        _s, _t, body, _h = A.render(self.ITEMS, "a@b.co")
        self.assertIn("NVDA &lt;b&gt;", body)


class TestGuards(unittest.TestCase):
    def test_run_refuses_to_be_a_sender(self):
        with self.assertRaises(ValueError):
            A.run(object(), dry_run=False)

    def test_suppressed_entities_are_not_surges(self):
        v = A.classify(_ser([100] * 8 + [130], coverage_steps=1), 15)
        self.assertEqual(v["status"], "suppressed")

    def test_the_category_is_registered_everywhere_it_must_be(self):
        import notification_prefs
        self.assertIn("intel_alerts", notification_prefs.CATEGORIES)
        src = (ROOT / "dashboard.py").read_text(encoding="utf-8")
        self.assertIn('"role_alerts", "intel_alerts")', src)


if __name__ == "__main__":
    unittest.main()
