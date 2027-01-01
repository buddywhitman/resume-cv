"""The Name page (#873): a chart with a hole where a day was not read, a card that counts the same postings its
drawer lists, a proxy that shows both counts, and a flag when the roles are not the issuer's. Real SQL."""
import datetime as dt
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))

import psycopg2

import datasets
import entities
import intel
import market_brief as B
import market_evidence as V
import market_name as N
from panel_fixture import Market

CO, KEY = "Demo 01 Holdings", "T:DEMO01"


class Base(unittest.TestCase):
    def setUp(self):
        self.conn = psycopg2.connect(os.environ["DATABASE_URL"])
        self.addCleanup(self.conn.close)
        self.m = Market(self.conn)
        self.addCleanup(self.m.drop)
        self.day = intel.latest_day(self.conn)
        N._LINES.clear()

    def at(self, back, hour=9):
        return dt.datetime.combine(self.day - dt.timedelta(days=back), dt.time(hour), tzinfo=dt.timezone.utc)

    def post(self, i, first, closed=None, reason=None, co=CO, title=None, where="Pune, India", cat="engineering/software", skills=("sap",)):
        self.m.run("INSERT INTO jobs (fingerprint, target_id, company, title, location, location_scope, category_path, tech_stack, url, scraped_at, is_active, "
                   "last_seen_at, closed_at, closed_reason) VALUES (%s, 'fx-1', %s, %s, %s, 'india', %s, %s, %s, %s, %s, %s, %s, %s)",
                   f"n{co}{i}", co, title or f"Fitter {i}", where, cat, list(skills), f"https://example.com/n{i}", self.at(first),
                   closed is None, self.at(closed or 0), self.at(closed) if closed is not None else None, reason)


class Name(Base):
    def test_the_line_has_every_day_and_a_hole_where_none_was_read(self):
        gone = self.day - dt.timedelta(days=11)
        self.m.run("UPDATE company_daily SET observed = FALSE, read_state = 'failed' WHERE company = %s AND snapshot_date = %s", CO, gone)
        d = N.build(self.conn, KEY)
        self.assertEqual([p["d"] for p in d["line"]], [(self.day - dt.timedelta(days=b)).isoformat() for b in range(len(d["line"]) - 1, -1, -1)])
        hole = next(p for p in d["line"] if p["d"] == gone.isoformat())
        self.assertEqual((hole["index"], hole["level"], hole["read"]), (None, None, "none"))
        self.assertEqual(d["unread_days"], sum(p["read"] != "all" for p in d["line"]))
        self.assertGreaterEqual(d["sector_line"]["names"], N.MIN_PEERS)
        self.assertEqual(d["line"][0]["median"], 100)
        self.assertEqual(d["changes"]["7"], N.hs.change(intel.universe(self.conn)["panel"], [CO], self.day, 7, shared=B._shared(self.conn)(self.day, 7)))

    def test_the_line_is_the_one_every_other_page_draws(self):
        """The median uses the panel in memory; for one name the two ways of chaining must agree."""
        u = intel.universe(self.conn)
        rows = intel.series(self.conn, [CO], 60)["series"]
        mine = N.chained(u["panel"], [CO], [dt.date.fromisoformat(r["d"]).toordinal() for r in rows])
        for r, v in zip(rows, mine):
            if v is not None:
                self.assertAlmostEqual(r["index"], v, delta=0.05, msg=r["d"])

    def test_every_dated_change_of_ours_is_on_the_chart_and_in_the_dataset(self):
        self.m.run("UPDATE panel_coverage SET read_states = '{\"complete\": 24}' WHERE snapshot_date >= %s", self.day - dt.timedelta(days=20))
        self.m.run("INSERT INTO schema_migrations (step, name, applied_at) VALUES (2, 'every place read', %s) ON CONFLICT (step) DO UPDATE SET applied_at = EXCLUDED.applied_at", self.day - dt.timedelta(days=3))
        self.addCleanup(self.m.run, "DELETE FROM schema_migrations WHERE step = 2")
        d = N.build(self.conn, KEY)
        cols, rows = datasets.build_method_changes(self.conn, self.day)
        log = {(c["date"], c["kind"], c["affects"], c["what"]) for c in d["change_log"]}
        self.assertEqual(log, {(r[0].isoformat(), *r[1:]) for r in rows})
        self.assertLessEqual({"read_state", "places"}, {c["kind"] for c in d["change_log"] if c["in_window"]})
        self.assertTrue(d["countries"]["why"], "country shares moved because of us")
        self.assertEqual({(c["date"], c["kind"]) for c in V.build(self.conn)["changes"]}, {x[:2] for x in log})

    def test_a_word_the_tagger_learned_is_not_demand(self):
        """sglang is new to every employer on the same day, vllm only to this one: the first is ours, the second is hiring."""
        recent = self.day - dt.timedelta(days=10)
        self.m.run("UPDATE company_daily SET by_skill = '{\"python\": 10}' WHERE company = %s", CO)
        self.m.run("UPDATE company_daily SET by_skill = '{\"python\": 10, \"vllm\": 5}' WHERE company <> %s", CO)
        self.m.run("UPDATE company_daily SET by_skill = by_skill || '{\"vllm\": 5, \"sglang\": 5}' WHERE snapshot_date > %s", recent)
        shift = {x["key"]: x["shift_pp"] for x in N.hs.mix_shift(intel.mix_rows(self.conn, [CO], 60), "by_skill")["shifts"]}
        self.assertNotIn("sglang", shift)
        self.assertGreater(shift["vllm"], 20)
        self.assertLess(shift["python"], -20)

    def test_a_card_counts_the_postings_its_drawer_lists(self):
        for i in range(9):
            self.post(i, 40 - i, cat="engineering/software" if i % 3 else "finance/audit", where="Bengaluru, India" if i % 2 else "Bangalore, India", skills=("sap", "excel") if i % 2 else ("sap",))
        d = N.build(self.conn, KEY)
        seen = 0
        for card, field in (("functions", "function"), ("countries", "country"), ("cities", "city"), ("skills", "skill")):
            for r in d[card]["rows"]:
                p = B.postings(self.conn, KEY, state="open", only={field: r["key"]})
                self.assertEqual(p["total"], r["roles"], (field, r["key"]))
                self.assertEqual(p["ticker"], "DEMO01")
                seen += 1
        self.assertGreater(seen, 5)
        self.assertEqual({r["key"]: r["roles"] for r in d["cities"]["rows"]}, {"bengaluru": 9})   # two spellings, one city

    def test_growth_against_replacement(self):
        self.post(1, 50, closed=20, title="Nurse")
        self.post(2, 10, title="Nurse")                                     # same title and place, closed ten days before
        self.post(3, 9, title="Nurse", where="Delhi, India")                # another place: a new seat
        self.post(4, 8, title="Welder")
        self.post(5, 50, closed=9, title="Clerk", reason="cleanup:duplicate")
        self.post(6, 7, title="Clerk")                                      # the first was a copy we removed, so nothing was replaced
        self.post(7, 6, closed=2, title="Copy", reason="cleanup:duplicate")   # ours, in neither count
        g = N.build(self.conn, KEY)["growth"]
        self.assertTrue(g["proxy"])
        self.assertIn(str(B.AGAIN_DAYS), g["rule"])
        self.assertEqual((g["replacement"], g["growth"], g["why"]), (1, 3, None))
        for kind, n in (("replacement", 1), ("growth", 3)):
            p = B.postings(self.conn, KEY, days=g["days"], only={"kind": kind})
            self.assertEqual((p["total"], p["state"]), (n, "opened"))
            self.assertIn("proxy", p["tie"]["text"])

    def test_no_split_without_the_history_or_on_a_feed_that_rotates(self):
        self.m.run("DELETE FROM company_daily WHERE company = %s AND snapshot_date < %s", CO, self.day - dt.timedelta(days=60))
        g = N.build(self.conn, KEY)["growth"]
        self.assertIsNone(g["growth"])
        self.assertIn("possible from", g["why"])
        for i in range(12):
            self.post(i, 20, closed=20, co="Demo 02 Holdings")
        self.assertIn("feed", N.build(self.conn, "T:DEMO02")["growth"]["why"])

    def test_who_is_behind_the_ticker(self):
        self.assertFalse(N.build(self.conn, "T:DEMO03")["entities"]["mostly_not_issuer"])
        self.m.run("UPDATE company_entities SET parent = 'demo 03' WHERE raw_company = 'Demo 03 Services'")
        for i in range(5):
            self.post(i, 5, co="Demo 03 Services")
        e = N.build(self.conn, "T:DEMO03")["entities"]
        self.assertEqual([(r["company"], r["issuer"]) for r in e["rows"]], [("Demo 03 Services", False), ("Demo 03 Holdings", True)])
        self.assertTrue(e["mostly_not_issuer"])
        self.assertAlmostEqual(sum(r["share"] for r in e["rows"]), 1, places=2)

    def test_reports_and_bad_input(self):
        d = N.build(self.conn, KEY, reports=lambda s: [(self.day - dt.timedelta(days=5)).isoformat(), (self.day + dt.timedelta(days=9)).isoformat(), "2001-01-01"])
        self.assertEqual([r["past"] for r in d["reports"]], [True, False])
        self.assertFalse(N.build(self.conn, KEY, reports=lambda s: None)["reports_available"])
        self.assertLessEqual(len(N.build(self.conn, KEY, days=365, history_days=30)["line"]), 30)
        with self.assertRaises(LookupError):
            N.build(self.conn, "T:NOSUCH")
        with self.assertRaises(ValueError):
            B.postings(self.conn, KEY, only={"kind": "other"})


class Universe(Base):
    def test_a_verdict_for_each_of_500_lines(self):
        self.m.run("UPDATE company_daily SET observed = FALSE, read_state = 'partial' WHERE company = 'Demo 03 Services' AND snapshot_date > %s", self.day - dt.timedelta(days=9))
        both = next(s for s in sorted(entities.SYMBOLS) if s + ".US" in entities.SYMBOLS)
        real = [s for s in sorted(entities.SYMBOLS) if not s.endswith(".US") and s + ".US" not in entities.SYMBOLS][:490]
        lines = real + [both, both + " US", both + " IN", "Nobody Knows Ltd"]
        d = V.check(self.conn, lines + ["x"] * 6)
        self.assertEqual((d["names"], sum(d["counts"].values())), (len(lines) + 1, len(lines) + 1))
        by = {r["input"]: r for r in d["rows"]}
        self.assertEqual(by[real[0]]["verdict"], "no_board")
        self.assertEqual((by[both]["verdict"], by[both + " US"]["ticker"], by[both + " IN"]["ticker"]), ("ambiguous", both + ".US", both))
        self.assertEqual(by["Nobody Knows Ltd"]["verdict"], "not_listed")
        self.assertTrue(all(r["detail"] for r in d["rows"] if r["verdict"] != "complete"))

    def test_read_completely_and_partly(self):
        names = {"DEMO01": "NYSE", "DEMO03": "NYSE"}
        for s, ex in names.items():
            entities.SYMBOLS.add(s), V._EXCHANGE.update({s: ex}), V._LOCAL.update({s: [s]})
            self.addCleanup(lambda s=s: (entities.SYMBOLS.discard(s), V._EXCHANGE.pop(s), V._LOCAL.pop(s)))
        self.m.run("UPDATE company_daily SET observed = TRUE, read_state = 'complete' WHERE snapshot_date > %s", self.day - dt.timedelta(days=9))
        self.m.run("UPDATE company_daily SET observed = FALSE, read_state = 'partial' WHERE company = 'Demo 03 Services' AND snapshot_date > %s", self.day - dt.timedelta(days=9))
        got = {r["input"]: r for r in V.check(self.conn, ["DEMO01", "demo03 us", "Demo 05 Holdings"])["rows"]}
        self.assertEqual({k: v["verdict"] for k, v in got.items()}, {"DEMO01": "complete", "demo03 us": "partial", "Demo 05 Holdings": "not_listed"})
        self.assertIn("1 of 2", got["demo03 us"]["detail"])
        with self.assertRaises(ValueError):
            V.check(self.conn, [f"N{i}" for i in range(V.MAX_CHECK + 1)])


class Evidence(Base):
    def test_the_page_and_every_test_run(self):
        d = V.build(self.conn)
        self.assertEqual(d["price_tests"]["runs"], [])
        self.assertEqual({x["name"] for x in d["datasets"]}, set(datasets.DATASETS))
        self.assertTrue(d["read"] and d["indices"] and d["provenance"]["statements"])
        self.m.run("DELETE FROM research_ledger WHERE kind = 'price_test'")
        for day, n in ((8, 0), (1, 1)):
            self.m.run("INSERT INTO research_ledger (at, kind, payload) VALUES (%s, 'price_test', %s::jsonb)", self.at(day),
                       '{"payload": {"n_tests": 2, "effects": %d, "tests": [{"signal": "chg_7", "horizon": 5, "p": 0.4, "verdict": "no effect"}], "stop": "x"}}' % n)
        p = V.build(self.conn)["price_tests"]
        self.assertEqual([r["effects"] for r in p["runs"]], [1, 0])
        self.assertEqual(p["latest"][0]["verdict"], "no effect")


if __name__ == "__main__":
    unittest.main()
