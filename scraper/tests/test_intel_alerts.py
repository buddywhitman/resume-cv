"""Surge classification: same-store basis, coverage events hold an alert back, no delivery."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

import intel_alerts as A  # noqa: E402


def _chg(before, after, opened=None, mark=None):
    """A 7-day change (hiring_signals.change) with ordinary turnover unless given."""
    net = after - before
    opened = max(net, 0) + round(before * 0.1) if opened is None else opened
    held = mark not in (None, "small")
    return {"before": None if held else before, "after": None if held else after, "net": None if held else net,
            "chg_pct": None if mark else round(100.0 * net / before, 2), "opened": opened, "closed": max(0, opened - net), "mark": mark}


class TestClassify(unittest.TestCase):
    def test_a_surge_over_the_threshold(self):
        v = A.classify(_chg(200, 260), 15)
        self.assertEqual((v["status"], v["direction"], v["chg_7d_pct"]), ("surge", "up", 30.0))

    def test_a_drop_is_reported_as_down(self):
        v = A.classify(_chg(200, 130), 15)
        self.assertEqual((v["status"], v["direction"]), ("surge", "down"))

    def test_below_threshold_is_silent(self):
        self.assertIsNone(A.classify(_chg(200, 210), 15))

    def test_ordinary_turnover_is_silent_however_large_the_percent(self):
        """40 roles, 30 of them replaced in the week: 7 more is 17%, and it is noise."""
        self.assertIsNone(A.classify(_chg(40, 47, opened=37), 15))

    def test_a_change_of_ours_suppresses_instead_of_alerting(self):
        for mark in ("our_change", "checking", "partial"):
            v = A.classify(_chg(200, 260, mark=mark), 15)
            self.assertEqual((v["status"], v["mark"], v["chg_7d_pct"]), ("suppressed", mark, None))

    def test_tiny_entities_are_ignored(self):
        self.assertIsNone(A.classify(_chg(10, 20, mark="small"), 15))
        self.assertIsNone(A.classify(None, 15))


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

    def test_the_category_is_registered_everywhere_it_must_be(self):
        import email_unsubscribe
        import notification_prefs
        self.assertIn("intel_alerts", notification_prefs.CATEGORIES)
        for category in notification_prefs.CATEGORIES:      # a category missing here has an off link that is refused
            self.assertIn(category, email_unsubscribe.SCOPES)


class TestEvents(unittest.TestCase):
    ENT = {"key": "T:ACME", "label": "ACME"}

    def items(self, kind, date):
        ev = {"type": kind, "date": date, "magnitude": -31.0, "q": 0.03, "basis": {"before": 200, "after": 138}}
        return A.event_items([ev], "2026-12-25", 138, self.ENT, "wl")

    def test_a_removal_becomes_an_event_item(self):
        it = self.items("mass_removal", "2026-12-23")
        self.assertEqual([(i["entity"], i["status"], i["q"]) for i in it], [("T:ACME#mass_removal", "event", 0.03)])

    def test_last_weeks_event_and_a_rise_are_not_event_items(self):
        self.assertEqual(self.items("mass_removal", "2026-12-16"), [])
        self.assertEqual(self.items("surge", "2026-12-23"), [])       # rises follow the reader's threshold

    def test_event_renders_without_a_percent_and_says_not_a_forecast(self):
        it = [{"entity": "T:ACME#freeze", "label": "ACME <i>", "watchlist": "w", "status": "event",
               "event": "freeze", "date": "2026-07-01", "magnitude": -90.0, "q": 0.02, "open_roles": 300}]
        subj, text, body, _h = A.render(it, "a@b.co")
        self.assertIn("new openings stopped on 2026-07-01", subj)
        self.assertIn("not a forecast", text)
        self.assertIn("ACME &lt;i&gt;", body)
        for x in (subj, text, body):
            self.assertNotIn("—", x)


if __name__ == "__main__":
    unittest.main()
