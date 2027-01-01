"""One definition of change, end to end: the Screener, Signals, the watchlist, Movers, the watchlist
mail and the market-os export give the same number for the same name and dates, and none of them
gives one across a change of ours. Real SQL, in a schema of its own."""
import datetime as dt
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))

import psycopg2

import intel
import intel_alerts
import market_export
from panel_fixture import Market


class OneChange(unittest.TestCase):
    def setUp(self):
        self.conn = psycopg2.connect(os.environ["DATABASE_URL"])
        self.addCleanup(self.conn.close)
        self.m = Market(self.conn)
        self.addCleanup(self.m.drop)

    def everywhere(self, ticker, days=7):
        """{surface: change over `days` for one ticker}, None when the surface withholds it."""
        key = {7: "7", 28: "28"}[days]
        ent = intel.resolve_entity(self.conn, "T:" + ticker)
        screen = {r["ticker"]: r for r in intel.screener(self.conn, days=28, limit=500)["rows"]}[ticker]
        sig = intel.signals(self.conn, ent["companies"], ticker=ticker)["momentum"]
        mv = intel.movers(self.conn, days=days, group="ticker", limit=200)
        got = {"screener": screen[f"chg_{key}_pct"], "signals": sig[f"chg_{key}d_pct"],
               "watchlist": intel.series(self.conn, ent["companies"], 28)["change"][key]["chg_pct"],
               "movers": next((r["pct"] for r in mv["surges"] + mv["declines"] if r["group"] == ticker), None)}
        rows = []
        orig = market_export.write_features
        market_export.write_features = lambda conn, out, **k: rows.extend(out) or len(rows)
        self.addCleanup(setattr, market_export, "write_features", orig)
        prev, stale = market_export.previous_rows, market_export.delete_stale
        known = market_export.published_symbols
        market_export.published_symbols = lambda *a, **k: set()
        self.addCleanup(setattr, market_export, "published_symbols", known)
        market_export.previous_rows, market_export.delete_stale = (lambda *a, **k: {}), (lambda *a, **k: 0)
        try:
            market_export.export_all(self.conn, object(), dry_run=False)
        finally:
            market_export.write_features, market_export.previous_rows, market_export.delete_stale = orig, prev, stale
        feat = next(r for r in rows if r["symbol"] == ticker)
        self.assertEqual(feat["asof_ts"].date(), intel.latest_day(self.conn))
        got["export"] = feat["features"][f"chg_{key}d_pct"]
        return got

    def test_five_surfaces_one_number(self):
        for ticker in ("DEMO00", "DEMO01", "DEMO07"):       # two employers, one, one
            for days in (7, 28):
                got = self.everywhere(ticker, days)
                with self.subTest(ticker=ticker, days=days, got=got):
                    self.assertIsNotNone(got["screener"])
                    if got["movers"] is None:               # a net change of zero is not a mover
                        self.assertEqual(got["screener"], 0.0)
                        got.pop("movers")
                    self.assertEqual(len(set(got.values())), 1)

    def test_a_board_of_ours_blanks_all_of_them(self):
        self.m.run("INSERT INTO jobs (fingerprint, target_id, company, title, url, scraped_at, is_active, last_seen_at) "
                   "VALUES ('fx-new', 'fx-new', 'Demo 01 Holdings', 'Welder', 'https://example.com/n', NOW() - INTERVAL '3 days', TRUE, NOW())")
        self.assertEqual(set(self.everywhere("DEMO01").values()), {None})
        rows = {r["ticker"]: r for r in intel.tickers(self.conn, 28)["tickers"]}
        self.assertEqual(rows["DEMO01"]["mark"], "our_change")
        self.assertIsNone(rows["DEMO04"]["mark"])

    def test_the_two_sums_are_in_the_panel(self):
        r = next(x for x in intel.tickers(self.conn, 28)["tickers"] if x["ticker"] == "DEMO01")
        c = r["change_7"]
        for end, want in ((c["end"], c["after"]), (c["base"], c["before"])):
            n = self.m.run("SELECT open_roles FROM company_daily WHERE company = 'Demo 01 Holdings' AND observed "
                           "AND snapshot_date <= %s ORDER BY snapshot_date DESC LIMIT 1", dt.date.fromisoformat(end))[0][0]
            self.assertEqual(n, want)

    def rise(self, co, factor, over=5):
        """A real push: the count climbs to `factor` times itself over the last days, no step."""
        for k in range(over):
            back, f = over - 1 - k, 1 + (factor - 1) * (k + 1) / over
            self.m.run("UPDATE company_daily SET open_roles = open_roles * %s, opened = opened + open_roles * %s, observed = TRUE "
                       "WHERE company = %s AND snapshot_date = %s",
                       f, (factor - 1) / over, co, intel.latest_day(self.conn) - dt.timedelta(days=back))

    def test_an_unusual_week_reaches_the_screener_and_the_mail(self):
        self.rise("Demo 01 Holdings", 1.8)
        s = intel.screener(self.conn, limit=500)
        row = next(r for r in s["rows"] if r["ticker"] == "DEMO01")
        self.assertTrue(row["unusual"], row)
        self.assertLessEqual(row["q"], 0.10)
        self.assertEqual(s["n_flagged"], sum(r["unusual"] or r["openings_stopped"] for r in s["rows"]))
        self.assertGreater(s["n_tested"], 20)
        # Filtering the list does not change what was tested.
        f = intel.screener(self.conn, sector=row["sector"], limit=500)
        self.assertEqual((f["n_tested"], next(r["q"] for r in f["rows"] if r["ticker"] == "DEMO01")), (s["n_tested"], row["q"]))
        d = intel_alerts.user_digest(self.conn, {"watchlists": [{"name": "w", "entities": ["T:DEMO01", "T:DEMO04"]}]})
        self.assertEqual([(i["entity"], i["status"]) for i in d["items"]], [("T:DEMO01", "surge")])
        self.assertEqual(d["items"][0]["chg_7d_pct"], row["chg_7_pct"])

    def test_index_coverage_equals_a_count_from_the_registry_and_the_panel(self):
        import json
        import entities as E
        with open(os.path.join(HERE, "..", "data", "listed_issuers.json"), encoding="utf-8") as f:
            sp = [r for r in json.load(f)["issuers"] if r.get("ticker") and str(r.get("source")).startswith("S&P 500, ")]
        syms = sorted({E.symbol(r["ticker"], r["exchange"]) for r in sp})
        for i, s in enumerate(syms[:5]):            # five members get an employer we read
            self.m.run("UPDATE company_entities SET ticker = %s WHERE ticker = %s", s, f"DEMO{i:02d}")
        self.m.run("UPDATE company_daily SET open_roles = 0 WHERE company = 'Demo 01 Holdings'")
        self.m.run("UPDATE company_daily SET read_state = 'partial' WHERE company LIKE 'Demo 02 %%' AND snapshot_date > %s",
                   intel.latest_day(self.conn) - dt.timedelta(days=4))
        c = next(x for x in intel.screener(self.conn)["coverage"] if x["index"] == "S&P 500")
        read = self.m.run("SELECT COUNT(DISTINCT e.ticker) FROM company_entities e JOIN company_daily n ON n.company = e.raw_company "
                          "WHERE e.ticker = ANY(%s) AND n.snapshot_date = %s AND n.observed AND COALESCE(n.read_state, 'complete') = 'complete'",
                          syms, intel.latest_day(self.conn))[0][0]
        self.assertEqual((c["listed"], c["mapped"], c["with_roles"], c["read"]), (len(syms), 5, 4, read))
        self.assertEqual((c["size"], c["as_of"]), (500, "2026-10-14"))
        only = intel.screener(self.conn, index="S&P 500", min_roles=0, limit=500)["rows"]
        self.assertEqual({r["ticker"] for r in only}, set(syms[:5]))

    def test_no_small_name_shows_a_percent_or_sits_above_a_flag(self):
        self.rise("Demo 01 Holdings", 1.8)
        self.m.run("UPDATE company_daily SET open_roles = 12 + (snapshot_date - %s) WHERE company = 'Demo 04 Holdings' AND snapshot_date > %s",
                   intel.latest_day(self.conn) - dt.timedelta(days=9), intel.latest_day(self.conn) - dt.timedelta(days=9))
        rows = intel.screener(self.conn, limit=500)["rows"]
        order = [r["ticker"] for r in rows]
        small = next(r for r in rows if r["ticker"] == "DEMO04")
        self.assertEqual((small["chg_7_pct"], small["mark"]), (None, "small"))
        self.assertIsNotNone(small["change_7"]["before"])
        self.assertLess(order.index("DEMO01"), order.index("DEMO04"))

    def test_a_new_place_needs_three_different_titles(self):
        day = intel.latest_day(self.conn)
        self.m.run("UPDATE company_daily SET by_city = '{\"new york\": 90, \"pune\": 4, \"2 locations\": 9}' "
                   "WHERE company = 'Demo 04 Holdings' AND snapshot_date = %s", day)

        def events():
            return [e["basis"]["place"] for e in intel.signals(self.conn, ["Demo 04 Holdings"], ticker="DEMO04")["events"]
                    if e["type"] == "new_geography"]

        def add(k, title):
            self.m.run("INSERT INTO jobs (fingerprint, target_id, company, title, url, location, scraped_at, is_active, last_seen_at) "
                       "VALUES (%s, 'fx-4', 'Demo 04 Holdings', %s, %s, 'Pune, India', NOW(), TRUE, NOW())",
                       f"fx-pune-{k}", title, f"https://example.com/pune/{k}")
        for k in range(4):
            add(k, "Site Engineer")
        self.assertEqual(events(), [])                    # one role posted four times
        add(5, "Plant Manager"), add(6, "Buyer")
        self.assertEqual([p.lower() for p in events()], ["pune"])

    def test_no_mix_event_across_a_change_of_ours(self):
        self.m.run("INSERT INTO jobs (fingerprint, target_id, company, title, url, location, scraped_at, is_active, last_seen_at) "
                   "SELECT 'fx-p' || g, 'fx-pune', 'Demo 04 Holdings', 'Title ' || g, 'https://example.com/p' || g, 'Pune, India', "
                   "NOW() - INTERVAL '9 days', TRUE, NOW() FROM generate_series(1, 5) g")
        self.m.run("UPDATE company_daily SET by_city = '{\"new york\": 90, \"pune\": 5}', by_seniority = '{\"lead_exec\": 60, \"mid\": 60}' "
                   "WHERE company = 'Demo 04 Holdings' AND snapshot_date > %s", intel.latest_day(self.conn) - dt.timedelta(days=5))
        out = intel.signals(self.conn, ["Demo 04 Holdings"], ticker="DEMO04")
        self.assertEqual([e for e in out["events"] if e["type"] in ("new_geography", "leadership_hiring")], [])
        self.assertTrue(out["mix_shift"]["by_function"]["reason"].startswith("source_change"))


if __name__ == "__main__":
    unittest.main()
