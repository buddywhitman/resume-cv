"""BL-20: the exit and price questions and the fake doors (surveys.py)."""
import json
import re
import unittest
from datetime import date
from pathlib import Path

import surveys

ROOT = Path(__file__).resolve().parent.parent
APP = (ROOT / "src" / "app.js").read_text(encoding="utf-8")
SHELL = (ROOT / "src" / "shell.html").read_text(encoding="utf-8")
DASH = (ROOT / "dashboard.py").read_text(encoding="utf-8")


class FakeCursor:
    def __init__(self):
        self.calls = []

    def execute(self, sql, params=None):
        self.calls.append((sql, params))


class Normalise(unittest.TestCase):
    def test_exit_answer(self):
        s, a, err = surveys.normalise({"survey": "exit", "reason": "price", "trigger": "first_apply",
                                       "segment": "in"})
        self.assertIsNone(err)
        self.assertEqual(s, "exit")
        self.assertEqual(a, {"reason": "price", "trigger": "first_apply", "segment": "in"})

    def test_other_keeps_short_text_only(self):
        _, a, _ = surveys.normalise({"survey": "exit", "reason": "other", "text": "x" * 900})
        self.assertEqual(len(a["text"]), 300)
        _, a, _ = surveys.normalise({"survey": "exit", "reason": "price", "text": "ignored"})
        self.assertNotIn("text", a)

    def test_unknown_reason_and_survey_refused(self):
        self.assertIsNotNone(surveys.normalise({"survey": "exit", "reason": "free"})[2])
        self.assertIsNotNone(surveys.normalise({"survey": "nps"})[2])

    def test_price_answers(self):
        _, a, err = surveys.normalise({"survey": "price", "too_cheap": 49, "cheap": "149",
                                       "expensive": 499, "too_expensive": 999, "currency": "inr"})
        self.assertIsNone(err)
        self.assertEqual((a["too_cheap"], a["cheap"], a["too_expensive"]), (49.0, 149.0, 999.0))
        self.assertTrue(a["consistent"])
        self.assertEqual(a["currency"], "INR")

    def test_price_out_of_order_or_partial_is_kept_but_flagged(self):
        _, a, _ = surveys.normalise({"survey": "price", "too_cheap": 500, "cheap": 100})
        self.assertFalse(a["consistent"])
        self.assertIsNone(a["expensive"])
        _, a, _ = surveys.normalise({"survey": "price", "cheap": -3, "expensive": "abc", "too_expensive": 20})
        self.assertIsNone(a["cheap"])
        self.assertIsNone(a["expensive"])

    def test_price_needs_one_number(self):
        self.assertIsNotNone(surveys.normalise({"survey": "price"})[2])


class FakeDoors(unittest.TestCase):
    def test_window_is_three_weeks_from_start(self):
        self.assertFalse(surveys.fake_door_open(date(2027, 1, 10), "2027-01-11", 21))
        self.assertTrue(surveys.fake_door_open(date(2027, 1, 11), "2027-01-11", 21))
        self.assertTrue(surveys.fake_door_open(date(2027, 1, 31), "2027-01-11", 21))
        self.assertFalse(surveys.fake_door_open(date(2027, 2, 1), "2027-01-11", 21))
        self.assertFalse(surveys.fake_door_open(date(2027, 1, 20), "not-a-date", 21))

    def test_price_cell_is_stable_and_from_the_grid(self):
        for f, (_, _, cells) in surveys.FAKE_DOORS.items():
            seen = {surveys.price_cell(f"user_{i}", f) for i in range(200)}
            self.assertEqual(seen, set(cells))
            self.assertEqual(surveys.price_cell("user_7", f), surveys.price_cell("user_7", f))

    def test_spec_prices(self):
        self.assertEqual(surveys.FAKE_DOORS["sponsor_history"], ("us", "USD", (19, 29, 39)))
        self.assertEqual(surveys.FAKE_DOORS["introductions"], ("in_professional", "INR", (399, 499)))

    def test_config_closed_outside_the_run(self):
        self.assertEqual(surveys.fake_door_config("u", date(2026, 12, 16)), {"open": False})

    def test_config_inside_the_run(self):
        start = date.fromisoformat(surveys.FAKE_DOOR_START)
        cfg = surveys.fake_door_config("u", start)
        self.assertTrue(cfg["open"])
        self.assertEqual(set(cfg["features"]), set(surveys.FAKE_DOORS))
        self.assertEqual(cfg["features"]["introductions"]["price"], surveys.price_cell("u", "introductions"))


class Storage(unittest.TestCase):
    def test_record_and_waitlist(self):
        cur = FakeCursor()
        surveys.record(cur, "u1", "exit", {"reason": "price", "segment": "in"})
        sql, params = cur.calls[0]
        self.assertIn("INSERT INTO user_surveys", sql)
        self.assertEqual(json.loads(params[2])["reason"], "price")
        price, currency = surveys.join_waitlist(cur, "u1", "introductions")
        self.assertEqual(currency, "INR")
        self.assertIn("ON CONFLICT (clerk_id, feature) DO NOTHING", cur.calls[1][0])
        self.assertEqual(cur.calls[1][1][2], price)
        with self.assertRaises(ValueError):
            surveys.join_waitlist(cur, "u1", "teleport")


class Wiring(unittest.TestCase):
    def test_reasons_match_the_client(self):
        block = re.search(r"var EXIT_OPTS = (\[.*?\]);", APP, re.S).group(1)
        self.assertEqual(tuple(re.findall(r'\["(\w+)",', block)), surveys.EXIT_REASONS)
        block = re.search(r"var VW_QS = (\[.*?\]);", APP, re.S).group(1)
        self.assertEqual(tuple(re.findall(r'\["(\w+)",', block)), surveys.PRICE_KEYS)

    def test_maybe_later_asks(self):
        self.assertIn('id="payLater"', SHELL)
        self.assertIn('id="shAsk"', SHELL)
        self.assertIn('b.id === "payLater"', APP)
        self.assertIn("askAfterMaybeLater(pwTrig)", APP)

    def test_fake_door_copy_says_nothing_was_charged(self):
        self.assertIn("You have not been charged and no card is needed.", SHELL)
        self.assertIn('state.planTier === "ultimate"', APP[APP.index("function fakeDoorPick"):])

    def test_events(self):
        for ev in ("survey_shown", "survey_dismissed", "survey_sent", "fake_door_clicked"):
            self.assertIn(f'track("{ev}"', APP)

    def test_routes_and_schema(self):
        self.assertIn('path == "/api/user/fake-door"', DASH)
        self.assertIn('path in ("/api/user/survey", "/api/user/waitlist")', DASH)
        self.assertIn("cur.execute(surveys.SCHEMA_SQL)", DASH)


if __name__ == "__main__":
    unittest.main()
