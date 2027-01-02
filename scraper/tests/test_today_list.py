"""BL-15: Today's list, the why-this-role line and the odds proxy."""
import re
import unittest
from pathlib import Path

import apply_tracking

ROOT = Path(__file__).resolve().parent.parent
APP = (ROOT / "src" / "app.js").read_text(encoding="utf-8")
SHELL = (ROOT / "src" / "shell.html").read_text(encoding="utf-8")
DASH = (ROOT / "dashboard.py").read_text(encoding="utf-8")


class Cur:
    def __init__(self, rows):
        self.rows, self.sql = rows, None

    def execute(self, sql, params=None):
        self.sql, self.params = sql, params

    def fetchall(self):
        return self.rows


class OpenCounts(unittest.TestCase):
    def test_refresh_and_get(self):
        oc = apply_tracking.OpenCounts(interval=600)
        self.assertTrue(oc.due())
        self.assertEqual(oc.get(5), 0)
        cur = Cur([(5, 3), ("7", 1)])
        self.assertEqual(oc.refresh(cur), 2)
        self.assertEqual((oc.get(5), oc.get("7"), oc.get(None), oc.get(99)), (3, 1, 0, 0))
        self.assertFalse(oc.due())
        self.assertIn("COUNT(DISTINCT", cur.sql)
        self.assertIn("dev_admin", cur.sql)
        self.assertNotIn("anon:", cur.sql)      # an anonymous open is not a person
        self.assertEqual(cur.params, (apply_tracking.OpenCounts.WINDOW_DAYS,))

    def test_served_on_every_card_and_refreshed_off_the_request_path(self):
        self.assertIn('"opened": apply_tracking.OPENS.get(job_id)', DASH)
        loop = DASH[DASH.index("def _flush_feed_daily_forever"):]
        self.assertIn("apply_tracking.OPENS.refresh(ocur)", loop[:4000])


class Client(unittest.TestCase):
    def fn(self, name):
        i = APP.index(f"function {name}(")
        return APP[i:APP.index("\n}\n", i)]

    def test_today_list_is_drawn_from_the_visible_rows(self):
        self.assertIn("renderToday(list, view);", APP)
        body = self.fn("todayRoles")
        for cond in ("j.exact !== false", "j.mins <= TODAY_MINS", "!apps[j.id]", "!state.saved[j.id]", "!skipped.has(j.id)"):
            self.assertIn(cond, body)
        self.assertIn("var TODAY_N = 5", APP)
        self.assertIn('id="todayList"', SHELL)

    def test_not_on_the_map_and_folded_over_the_swipe_deck(self):
        self.assertIn('(view === "cards" || view === "table" || view === "swipe")', self.fn("renderToday"))
        self.assertIn('view === "swipe" ? lsJSON("guaq.todayOpen", "") !== day', self.fn("todayFolded"))

    def test_the_interest_chip_says_what_it_rests_on_in_plain_words(self):
        self.assertIn("How many applied is not public.", self.fn("oddsProxy"))
        self.assertIn('title="\' + esc(o.detail)', self.fn("oddsBadge"))
        self.assertNotIn('tl("Odds proxy")', APP)

    def test_strongest_term_uses_word_boundaries(self):
        self.assertIn("[^a-z0-9+#]", self.fn("strongestTerm"))

    def test_events(self):
        for ev in ("todays_list_viewed", "why_this_role_expanded", "today_role_opened"):
            self.assertIn(f'track("{ev}"', APP)
        self.assertTrue(re.search(r"days_seen: seen\.length", APP))


if __name__ == "__main__":
    unittest.main()
