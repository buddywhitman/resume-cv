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


import datetime as _dt


def _long(levels, closed=None):
    d0 = _dt.date(2026, 6, 1)
    return [{"d": (d0 + _dt.timedelta(days=i)).isoformat(), "level": lv, "index": 100.0 * lv / levels[0],
             "opened": 0, "closed": (closed or [0] * len(levels))[i], "new_boards": 0, "coverage_steps": 0}
            for i, lv in enumerate(levels)]


class TestEvents(unittest.TestCase):
    ENT = {"key": "T:ACME", "label": "ACME"}

    def test_mass_removal_becomes_an_event_item(self):
        n = 40
        ser = _long([200] * n + [200, 190, 170, 150, 140, 130, 120],
                    closed=[0] * n + [0, 10, 20, 20, 10, 10, 10])
        it = A.event_items(ser, self.ENT, "wl")
        self.assertEqual([i["event"] for i in it], ["mass_removal"])
        self.assertEqual(it[0]["entity"], "T:ACME#mass_removal")
        self.assertEqual(it[0]["status"], "event")

    def test_stale_or_quiet_series_gives_no_event(self):
        self.assertEqual(A.event_items(_long([100 + i % 3 for i in range(80)]), self.ENT, None), [])

    def test_old_event_is_not_mailed(self):
        n = 40
        lv = [200] * n + [200, 190, 170, 150, 140, 130, 120] + [120] * 12
        cl = [0] * n + [0, 10, 20, 20, 10, 10, 10] + [0] * 12
        self.assertEqual(A.event_items(_long(lv, cl), self.ENT, None), [])

    def test_event_renders_without_a_percent_and_says_not_a_forecast(self):
        it = [{"entity": "T:ACME#freeze", "label": "ACME <i>", "watchlist": "w", "status": "event",
               "event": "freeze", "date": "2026-07-01", "magnitude": -90.0, "confidence": "medium",
               "open_roles": 300}]
        subj, text, body, _h = A.render(it, "a@b.co")
        self.assertIn("hiring freeze on 2026-07-01", subj)
        self.assertIn("not a forecast", text)
        self.assertIn("ACME &lt;i&gt;", body)
        for x in (subj, text, body):
            self.assertNotIn("—", x)
