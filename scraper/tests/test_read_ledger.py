"""Was that change the employer, or our reader? The read history, the marks and the guards built on
it (#868), against a real Postgres in a schema of its own."""
import datetime as dt
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))

import psycopg2

import hiring_index
import hiring_signals as hs
import intel
import market_panel
import scraper as S
from panel_fixture import SCHEMA, Market


class Base(unittest.TestCase):
    names = 24

    def setUp(self):
        self.conn = psycopg2.connect(os.environ["DATABASE_URL"])
        self.addCleanup(self.conn.close)
        self.m = Market(self.conn, names=self.names)
        self.addCleanup(self.m.drop)
        self.past = dict(intel._past_reader_changes())
        intel._READER_CHANGES.clear()
        intel._READER_CHANGES.update(methods={}, targets={})
        self.addCleanup(lambda: (intel._READER_CHANGES.clear(), intel._READER_CHANGES.update(self.past)))
        self.day = intel.latest_day(self.conn)

    def back(self, n):
        return self.day - dt.timedelta(days=n)

    def one(self, sql, *args):
        return self.m.run(sql, *args)[0]


class Ledger(Base):
    names = 2

    def db(self):
        db = S.DB.__new__(S.DB)
        db.conn, db.refresh_failed = self.conn, False
        return db

    def read(self, target, status="ok", found=50, **read):
        self.db().record_target_health(target, status, found, 0, jobs_kept=found, read=read)

    def test_every_read_adds_a_row_and_none_is_overwritten(self):
        t = {"id": "fx-1", "name": "Demo 01", "scrape_method": "workday_api", "max_jobs": 100}
        self.read(t, reader_hash="aaa", reported_total=50, fetched=50, duration_s=3.2)
        self.read(t, "timeout", 0)
        rows = self.m.run("SELECT status, jobs_found, fetched, reported_total, capped, source_group, reader_hash "
                          "FROM target_reads WHERE target_id = 'fx-1' ORDER BY run_at")
        self.assertEqual(rows, [("ok", 50, 50, 50, False, "workday_api", "aaa"), ("timeout", 0, None, None, False, "workday_api", None)])

    def test_two_runs_of_the_catalogue_stay_under_the_daily_budget(self):
        import json
        with open(os.path.join(HERE, "..", "targets.json"), encoding="utf-8") as f:
            t = json.load(f)
        self.assertLess(2 * len(t if isinstance(t, list) else t["targets"]), 40000)

    def test_the_hash_moves_with_config_and_code_only(self):
        t = {"id": "x", "name": "X", "scrape_method": "workday_api", "max_jobs": 100, "notes": "a"}
        h = S.reader_hash(t, S.WorkdayScraper)
        self.assertEqual(h, S.reader_hash({**t, "notes": "b", "name": "X Inc"}, S.WorkdayScraper))
        self.assertNotEqual(h, S.reader_hash({**t, "max_jobs": 20000}, S.WorkdayScraper))
        self.assertNotEqual(h, S.reader_hash(t, S.LeverScraper))
        # Boards whose roles the quality gate used to refuse read as changed by us; the others do not.
        import hashlib, json as J
        def before(x, cls):
            cfg = J.dumps({k: v for k, v in x.items() if k not in S._NOT_READER_CONFIG}, sort_keys=True, default=str)
            return hashlib.sha1((cfg + S.reader_code(cls)).encode()).hexdigest()[:16]
        for method, changed in (("workday_api", False), ("playwright_html", False), ("jazzhr_api", True), ("successfactors_api", True)):
            x = {**t, "scrape_method": method}
            self.assertEqual(S.reader_hash(x, S.LeverScraper) != before(x, S.LeverScraper), changed, method)

    def snapshot(self):
        self.conn.commit()
        market_panel.write_daily_snapshot(self.conn)
        return self.one("SELECT read_state, reader_changed, observed FROM company_daily WHERE company = 'Demo 01 Holdings' "
                        "AND snapshot_date = CURRENT_DATE")

    def test_a_capped_or_short_read_is_partial_whatever_the_reader_said(self):
        t = {"id": "fx-1", "name": "Demo 01", "scrape_method": "workday_api"}
        for read, want in ((dict(reported_total=1000, fetched=1000), "complete"), (dict(reported_total=1000, fetched=985), "complete"),
                           (dict(reported_total=1000, fetched=700), "partial"), (dict(reported_total=1000, fetched=1000, capped=True), "partial")):
            self.m.run("DELETE FROM company_daily WHERE snapshot_date = CURRENT_DATE")
            self.read(t, **read)
            with self.subTest(read):
                self.assertEqual(self.snapshot()[0], want)

    def test_a_changed_reader_marks_the_day(self):
        t = {"id": "fx-1", "name": "Demo 01", "scrape_method": "workday_api"}
        self.m.run("INSERT INTO target_reads (target_id, run_at, day, status, reader_hash) VALUES ('fx-1', NOW() - INTERVAL '30 hours', "
                   "CURRENT_DATE - 1, 'ok', 'old')")
        self.read(t, reader_hash="old")
        self.assertEqual(self.snapshot()[1], False)
        self.read(t, reader_hash="new")
        self.assertEqual(self.snapshot()[1], True)

    def test_old_reads_roll_up_to_the_best_of_the_day(self):
        for d, h, st in ((70, 1, "ok"), (70, 9, "error"), (70, 15, "degraded"), (10, 1, "ok"), (10, 9, "error")):
            self.m.run("INSERT INTO target_reads (target_id, run_at, day, status) VALUES ('fx-1', %s::date + %s * INTERVAL '1 hour', %s, %s)",
                       self.back(d), h, self.back(d), st)
        self.assertEqual(market_panel.roll_up_reads(self.conn, self.day), 2)
        self.assertEqual(self.m.run("SELECT status FROM target_reads ORDER BY run_at"), [("ok",), ("ok",), ("error",)])

    def test_days_before_the_history_are_unknown(self):
        import datasets
        self.m.run("UPDATE company_daily SET read_state = 'complete' WHERE snapshot_date = %s", self.day)
        for d, want in ((self.day, "complete"), (self.back(3), "unknown")):
            cols, rows = datasets.build_company_daily(self.conn, d)
            self.assertEqual({r[cols.index("read_state")] for r in rows}, {want})


class Guards(Base):
    names = 30

    def set_levels(self, co, levels, **cols):
        """The last len(levels) days of one employer, oldest first."""
        extra = "".join(f", {k} = %s" for k in cols)
        for i, n in enumerate(levels):
            self.m.run(f"UPDATE company_daily SET open_roles = %s, observed = TRUE{extra} WHERE company = %s AND snapshot_date = %s",
                       n, *cols.values(), co, self.back(len(levels) - 1 - i))

    def ticker(self, t):
        return next(r for r in intel.tickers(self.conn, 28)["tickers"] if r["ticker"] == t)

    def test_a_lifted_cap_that_fills_in_at_3_percent_a_day_is_no_surge(self):
        up = [round(1000 * 1.03 ** i) for i in range(20)]
        self.set_levels("Demo 01 Holdings", up)                                     # as we saw it until now
        self.assertGreater(self.ticker("DEMO01")["chg_7_pct"], 15)
        self.set_levels("Demo 01 Holdings", up, read_state="partial")               # as the ledger sees it
        r = self.ticker("DEMO01")
        self.assertEqual((r["chg_7_pct"], r["mark"]), (None, "partial"))
        ev = intel.signals(self.conn, ["Demo 01 Holdings"], ticker="DEMO01")["events"]
        self.assertEqual([e for e in ev if e["date"] > self.back(20).isoformat()], [])
        mv = intel.movers(self.conn, days=7, limit=200)
        self.assertNotIn("Demo 01 Holdings", [x["group"] for x in mv["surges"]])
        # And the market index does not move with it either.
        ser = intel.series(self.conn, None, 28)["series"]
        self.assertLess(abs(ser[-1]["index"] - ser[-8]["index"]), 5)

    def test_a_changed_reader_holds_the_window_back(self):
        self.m.run("UPDATE company_daily SET reader_changed = TRUE WHERE company = 'Demo 01 Holdings' AND snapshot_date = %s", self.back(10))
        self.m.run("UPDATE panel_coverage SET read_states = '{}' WHERE snapshot_date >= %s", self.back(40))
        r = self.ticker("DEMO01")
        self.assertIsNotNone(r["chg_7_pct"])                                        # the change was before this week
        self.assertEqual((r["chg_28_pct"], r["change_28"]["mark"]), (None, "our_change"))

    def test_before_the_ledger_git_says_when_we_changed_a_board(self):
        self.m.run("UPDATE target_health SET scrape_method = 'workday_api' WHERE target_id = 'fx-1'")
        day = self.back(3).isoformat()
        for change in ({"methods": {"workday_api": [day]}, "targets": {}}, {"methods": {}, "targets": {"fx-1": [day]}}):
            intel._READER_CHANGES.update(change)
            self.m.clear()
            self.assertEqual(self.ticker("DEMO01")["mark"], "our_change")
            mv = intel.movers(self.conn, days=7, limit=200)
            self.assertNotIn("Demo 01 Holdings", [x["group"] for x in mv["surges"] + mv["declines"]])
            self.assertGreaterEqual(mv["held_back"]["our_change"], 1)
        self.assertIsNone(self.ticker("DEMO04")["mark"])

    def feed(self, n=40):
        """`n` employers filed under one public feed, steady at 100 roles."""
        for k in range(n):
            self.m.run("INSERT INTO jobs (fingerprint, target_id, company, title, url, scraped_at, is_active, last_seen_at) VALUES "
                       "(%s, 'one-feed', %s, 'Nurse', %s, %s, TRUE, NOW())", f"ff{k}", f"Trust {k}", f"https://example.com/f{k}", self.m.at(170))
            self.m.run("INSERT INTO company_daily (snapshot_date, company, open_roles, opened, observed) "
                       "SELECT d::date, %s, 100 + %s, 3, TRUE FROM generate_series(%s::date, %s::date, '1 day') d", f"Trust {k}", k % 3, self.back(60), self.day)
        self.m.run("INSERT INTO target_health (target_id, name, scrape_method) VALUES ('one-feed', 'Health Jobs', 'nhs_jobs_api')")

    def test_forty_employers_on_one_feed_falling_together_are_one_mark(self):
        self.feed()
        self.m.run("UPDATE company_daily SET open_roles = round(open_roles * (1 - 0.04 * (snapshot_date - %s))) "
                   "WHERE company LIKE 'Trust %%' AND snapshot_date > %s", self.back(5), self.back(5))
        self.m.run("UPDATE company_daily SET open_roles = 40 WHERE company = 'Trust 7' AND snapshot_date > %s", self.back(1))
        mv = intel.movers(self.conn, days=7, limit=200)
        self.assertEqual([(g["source"], g["employers"], g["median_pct"]) for g in mv["shared_moves"]], [("Health Jobs", 40, -19.8)])
        trusts = [r for r in mv["declines"] if r["group"].startswith("Trust")]
        self.assertEqual([r["group"] for r in trusts], ["Trust 7"])                 # it fell twice as far as the feed did
        self.assertGreaterEqual(mv["held_back"]["shared_move"], 30)
        text = hiring_index.held_back_text({"companies_movers": {"7": mv}}, 7)
        self.assertIn("40 employers read from one source (Health Jobs) moved together by -19.8%", text)

    def test_one_of_them_moving_further_is_shown_net_of_the_feed(self):
        self.feed()
        self.m.run("UPDATE company_daily SET open_roles = round(open_roles * (1 - 0.04 * (snapshot_date - %s))) "
                   "WHERE company LIKE 'Trust %%' AND snapshot_date > %s", self.back(5), self.back(5))
        self.set_levels("Trust 7", [101, 90, 80, 70, 60, 50])
        r = next(x for x in intel.movers(self.conn, days=7, limit=200)["declines"] if x["group"] == "Trust 7")
        self.assertEqual((r["before"], r["after"], r["mark"]), (101, 50, "shared_move"))
        self.assertAlmostEqual(r["pct"], -30.5, delta=1.5)                          # -50% less the feed's -20%

    def cut(self, state):
        """A real 60% overnight cut, five days ago: 600 roles to 240, 360 postings closed."""
        self.set_levels("Demo 01 Holdings", [600] * 20 + [240] * 6)
        self.m.run("INSERT INTO jobs (fingerprint, target_id, company, title, url, scraped_at, is_active, last_seen_at, closed_at, closed_reason) "
                   "SELECT 'cut' || g, 'fx-1', 'Demo 01 Holdings', 'Role ' || g, 'https://example.com/cut/' || g, %s, FALSE, %s, "
                   "%s::date + INTERVAL '9 hours', 'board_diff' FROM generate_series(1, 360) g", self.m.at(150), self.m.at(7), self.back(5))
        with self.conn.cursor() as cur:
            self.assertEqual(market_panel.queue_steps(cur, self.back(5)), 1)
        self.conn.commit()
        self.m.clear()
        asked = []

        def probe(rows):
            asked.extend(rows)
            return [{**r, "state": state(i)} for i, r in enumerate(rows)]
        out = market_panel.adjudicate_steps(self.conn, probe)
        self.m.clear()
        self.assertEqual(len(asked), market_panel.STEP_URLS)
        return out

    def test_a_confirmed_cut_becomes_an_event_dated_on_the_cut_and_known_when_confirmed(self):
        self.assertEqual(self.cut(lambda i: "closed" if i % 10 else "unknown")["employer"], 1)
        c = hs.change(intel.load_panel(self.conn, ["Demo 01 Holdings"], 30, self.day), ["Demo 01 Holdings"], self.day, 7)
        self.assertEqual((c["before"], c["after"], c["chg_pct"], c["known"]), (600, 240, -60.0, self.m.today.isoformat()))
        rows = intel.universe(self.conn)["weekly"]["weeks"]
        end = next((w for w in sorted(rows) if w >= self.back(5).isoformat()), None)
        if end:                       # the week holding the cut may not have ended yet
            ev = [e for e in intel.universe(self.conn)["weekly"]["events"]["DEMO01"] if e["type"] == "mass_removal"]
            self.assertEqual([(e["date"], e["basis"]["known"]) for e in ev], [(end, self.m.today.isoformat())])
        self.assertTrue(intel.universe(self.conn)["now"]["rows"][1]["unusual"])
        ser = intel.series(self.conn, ["Demo 01 Holdings"], 30)["series"]
        self.assertAlmostEqual(ser[-1]["index"] / ser[-8]["index"], 0.4, places=2)
        self.assertEqual(intel.series(self.conn, None, 30)["series"], intel.series(self.conn, None, 30, direct=True)["series"])

    def test_pages_that_still_answer_make_it_ours(self):
        self.assertEqual(self.cut(lambda i: "open")["ours"], 1)
        self.assertEqual((self.ticker("DEMO01")["chg_7_pct"], self.ticker("DEMO01")["mark"]), (None, "checking"))

    def test_a_split_answer_keeps_it_withheld(self):
        self.assertEqual(self.cut(lambda i: "open" if i % 2 else "closed")["checking"], 1)
        self.assertEqual(self.ticker("DEMO01")["mark"], "checking")

    def test_a_rise_is_decided_by_the_vendors_own_count(self):
        v = market_panel._rise_verdict
        self.assertEqual(v(100, 300, True, (100, 300)), "ours")          # we changed the reader
        self.assertEqual(v(100, 300, False, (300, 300)), "ours")         # they were always there
        self.assertEqual(v(100, 300, False, (100, 300)), "employer")
        self.assertEqual(v(100, 300, False, (None, 300)), "checking")

    def test_wilson(self):
        lo, hi = market_panel.wilson(36, 40)
        self.assertTrue(0.76 < lo < 0.78 and 0.95 < hi < 0.97)
        self.assertEqual(market_panel.wilson(0, 0), (0.0, 1.0))


if __name__ == "__main__":
    unittest.main()
