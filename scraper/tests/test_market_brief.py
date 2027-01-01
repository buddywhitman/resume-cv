"""The public-markets Brief (#871): one number per name, a quiet week that says so, a drawer whose postings add
up to the change or say by how much they do not, and lists only their own organisation can open. Real SQL."""
import datetime as dt
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))

import psycopg2

import intel
import market_brief as B
from panel_fixture import Market

CO = "Demo 01 Holdings"


class Base(unittest.TestCase):
    def setUp(self):
        self.conn = psycopg2.connect(os.environ["DATABASE_URL"])
        self.addCleanup(self.conn.close)
        self.m = Market(self.conn)
        self.addCleanup(self.m.drop)
        self.day = intel.latest_day(self.conn)

    def at(self, back, hour=9):
        return dt.datetime.combine(self.day - dt.timedelta(days=back), dt.time(hour), tzinfo=dt.timezone.utc)

    def post(self, i, first, closed=None, reason=None, co=CO):
        self.m.run("INSERT INTO jobs (fingerprint, target_id, company, title, url, scraped_at, is_active, last_seen_at, closed_at, closed_reason) "
                   "VALUES (%s, 'fx-1', %s, %s, %s, %s, %s, %s, %s, %s)", f"p{co}{i}", co, f"Fitter {i}", f"https://example.com/p{i}", self.at(first),
                   closed is None, self.at(closed or 0), self.at(closed) if closed is not None else None, reason)

    def level(self, last_week, opened):
        """The employer's week as its board had it: `last_week` roles, then `opened` new ones and the rest closed."""
        self.m.run("UPDATE company_daily SET observed = TRUE, read_state = 'complete', opened = 0 WHERE company = %s AND snapshot_date > %s", CO, self.day - dt.timedelta(days=9))
        self.m.run("UPDATE company_daily SET open_roles = %s WHERE company = %s AND snapshot_date BETWEEN %s AND %s", last_week[0], CO, self.day - dt.timedelta(days=9), self.day - dt.timedelta(days=4))
        self.m.run("UPDATE company_daily SET open_roles = %s WHERE company = %s AND snapshot_date > %s", last_week[1], CO, self.day - dt.timedelta(days=4))
        self.m.run("UPDATE company_daily SET opened = %s WHERE company = %s AND snapshot_date = %s", opened, CO, self.day - dt.timedelta(days=3))


class Brief(Base):
    def test_a_name_has_the_number_the_screen_gives_it(self):
        keys = [f"T:DEMO{i:02d}" for i in range(24)]
        b = B.build(self.conn, keys)
        screen = {r["ticker"]: r for r in intel.screener(self.conn, limit=500, min_roles=0)["rows"]}
        self.assertEqual(len(b["rows"]), 24)
        for r in b["rows"]:
            s = screen[r["ticker"]]
            self.assertEqual((r["chg_pct"], r["q"], r["unusual"], r["spark"], r["open_roles"]),
                             (s["chg_7_pct"], s["q"], s["unusual"], s["spark"], s["open_roles"]), r["ticker"])
        self.assertEqual(b["numbers"]["open_roles"], sum(s["open_roles"] for s in screen.values()))
        self.assertEqual([r["ticker"] for r in B.build(self.conn, keys, days=28)["rows"]], [r["ticker"] for r in b["rows"]])

    def test_a_quiet_week_says_so_and_names_what_was_not_measured(self):
        self.m.run("UPDATE company_daily SET read_state = 'partial' WHERE company = 'Demo 04 Holdings' AND snapshot_date > %s", self.day - dt.timedelta(days=4))
        for t in ("DEMO01", "DEMO04", "DEMO07"):         # flat, so nothing can be unusual or new
            self.m.run("UPDATE company_daily SET open_roles = 200, opened = 0, by_seniority = '{\"mid\": 200}' WHERE company = %s", f"Demo {t[4:]} Holdings")
        b = B.build(self.conn, ["T:DEMO01", "T:DEMO04", "T:DEMO07", "T:NOPE", "Nobody Ltd"])
        self.assertTrue(b["quiet"], b["events"])
        self.assertEqual({(x["name"], x["mark"]) for x in b["not_measured"]}, {("DEMO04", "partial"), ("NOPE", "unknown"), ("Nobody Ltd", "unknown")})
        self.assertTrue(all(x["why"] for x in b["not_measured"]))
        self.assertEqual((b["numbers"]["measured"], b["names"]), (2, 5))
        self.assertEqual(b["numbers"]["change"]["employers"], 2)

    def test_an_unlisted_employer_is_measured_and_not_tested(self):
        self.m.run("UPDATE company_entities SET ticker = NULL WHERE raw_company = %s", CO)
        r = B.build(self.conn, [CO, "T:DEMO04"])["rows"]
        mine = next(x for x in r if x["ticker"] is None)
        self.assertIsNotNone(mine["change"]["before"])
        self.assertEqual((mine["q"], mine["untested"]), (None, B.NOT_LISTED))

    def test_a_new_city_is_an_event(self):
        self.m.run("UPDATE company_daily SET by_city = by_city || '{\"bengaluru\": 6}' WHERE company = %s AND snapshot_date = %s", CO, self.day)
        for i in range(4):
            self.m.run("INSERT INTO jobs (fingerprint, target_id, company, title, location, location_scope, url, scraped_at, is_active, last_seen_at) VALUES "
                       "(%s, 'fx-1', %s, %s, 'Bengaluru, India', 'india', %s, %s, TRUE, NOW())", f"b{i}", CO, f"Role {i}", f"https://example.com/b{i}", self.at(0))
        b = B.build(self.conn, ["T:DEMO01"])
        self.assertIn(("new_geography", "T:DEMO01"), [(e["type"], e["key"]) for e in b["events"]])
        self.assertFalse(b["quiet"])

    def test_limits(self):
        for bad in ([], [f"T:X{i}" for i in range(51)]):
            with self.assertRaises(ValueError):
                B.build(self.conn, bad)
        b = B.build(self.conn, ["T:DEMO01"], days=90, history_days=30)       # a trial's window
        self.assertEqual(b["days"], 28)
        self.assertLessEqual(len(b["rows"][0]["spark"]), 5)

    def test_a_calendar_that_cannot_be_read_is_said(self):
        self.assertFalse(B.build(self.conn, ["T:DEMO01"], reports=lambda s: None)["reports_available"])
        self.assertEqual(B.build(self.conn, ["T:DEMO01"], reports=lambda s: [{"symbol": s[0]}])["reports"], [{"symbol": "DEMO01"}])


class Drawer(Base):
    def test_the_postings_add_up_to_the_change(self):
        self.level((200, 203), 5)
        for i in range(5):
            self.post(i, 3)
        self.post(10, 40, closed=4, reason="board_diff")
        self.post(11, 40, closed=4, reason="http_404_confirmed")
        row = B.build(self.conn, ["T:DEMO01"])["rows"][0]
        d = B.postings(self.conn, "T:DEMO01", state="closed")
        self.assertEqual(row["change"]["net"], 3)
        self.assertEqual((d["counts"]["opened"], d["counts"]["closed"], d["tie"]["gap"], d["total"]), (5, 2, 0, 2))
        self.assertEqual({r["reason"] for r in d["roles"]}, {"gone from the employer's board", "its page is gone"})
        self.assertTrue(all(r["closed_on"] and r["first_seen"] and r["last_seen"] and r["url"] for r in d["roles"]))
        self.assertIn("the change shown", d["tie"]["text"])
        self.assertEqual(len(d["reads"]), 8)

    def test_a_gap_is_stated_and_our_own_removals_are_apart(self):
        self.level((200, 210), 12)
        for i in range(12):
            self.post(i, 3)
        self.post(20, 40, closed=4, reason="cleanup:duplicate")
        d = B.postings(self.conn, "T:DEMO01")
        self.assertEqual((d["counts"]["ours"], d["counts"]["closed"], d["tie"]["listed"], d["tie"]["gap"]), (1, 0, 11, -1))
        self.assertIn("1 is not in the list", d["tie"]["text"])
        self.assertEqual((len(d["roles"]), d["total"], d["has_more"]), (12, 12, False))
        self.assertTrue(B.postings(self.conn, "T:DEMO01", limit=5)["has_more"])

    def test_a_withheld_change_still_opens(self):
        self.m.run("UPDATE company_daily SET read_state = 'partial' WHERE company = %s AND snapshot_date > %s", CO, self.day - dt.timedelta(days=4))
        self.post(1, 2)
        d = B.postings(self.conn, "T:DEMO01")
        self.assertIsNone(d["tie"]["net"])
        self.assertIn("not read completely", d["tie"]["text"])
        self.assertEqual(d["total"], 1)

    def test_the_role_list_takes_a_state_and_dates(self):
        self.post(1, 3), self.post(2, 30), self.post(3, 30, closed=2, reason="board_diff"), self.post(4, 30, closed=2, reason="cleanup:junk")
        def titles(**k):
            return {r["title"] for r in intel.roles(self.conn, {"company": [CO], **{a: [str(b)] for a, b in k.items()}})["rows"]}
        since = self.day - dt.timedelta(days=5)
        self.assertEqual(titles(state="opened", since=since), {"Fitter 1"})
        self.assertEqual(titles(state="closed", since=since, until=self.day), {"Fitter 3"})
        self.assertEqual(titles(state="closed", since=self.day), set())
        self.assertIn("Fitter 2", titles())
        for bad in ({"state": "gone"}, {"state": "closed"}, {"state": "opened", "since": "soon"}):
            with self.assertRaises(ValueError):
                titles(**bad)


class Lists(Base):
    def setUp(self):
        super().setUp()
        self.m.run(B.LISTS_SCHEMA_SQL)

    def test_another_organisation_cannot_open_change_or_remove_it(self):
        with self.conn.cursor() as cur:
            made = B.save_list(cur, "org:1", "user_a", "Core", ["T:DEMO01", "T:DEMO01", "T:DEMO04"])
            self.assertEqual(made["entities"], ["T:DEMO01", "T:DEMO04"])
            self.assertEqual([x["id"] for x in B.lists(cur, "org:1")], [made["id"]])
            self.assertEqual(B.lists(cur, "org:2"), [])
            with self.assertRaises(LookupError):
                B.save_list(cur, "org:2", "user_b", "Mine", ["T:DEMO07"], made["id"])
            self.assertFalse(B.remove_list(cur, "org:2", made["id"]))
            self.assertEqual(B.save_list(cur, "org:1", "user_c", "Core 2", ["T:DEMO07"], made["id"])["name"], "Core 2")
            self.assertEqual(B.forget(cur, "user_a"), 1)                    # the list stays with the organisation
            self.assertEqual(len(B.lists(cur, "org:1")), 1)
            self.assertTrue(B.remove_list(cur, "org:1", made["id"]))
            for bad in (("", ["T:A"]), ("x", []), ("x", [3])):
                with self.assertRaises(ValueError):
                    B.save_list(cur, "org:1", "user_a", *bad)


if __name__ == "__main__":
    unittest.main()
