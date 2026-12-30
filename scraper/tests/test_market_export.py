"""market-os export: symbol mapping, point-in-time honesty, and the write scope."""
import datetime as dt
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

import market_export as M  # noqa: E402


def _series(n=40, start=100.0, step=0.5, level=200, end=dt.date(2026, 10, 15), **last):
    out = []
    for i in range(n):
        d = end - dt.timedelta(days=n - 1 - i)
        out.append({"d": d.isoformat(), "index": round(start + step * i, 2), "level": level,
                    "opened": 3, "closed": 2, "new_boards": 0, "coverage_steps": 0})
    out[-1].update(last)
    return out


class FakeCursor:
    rowcount = 0

    def __init__(self, log):
        self.log = log

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, sql, params=None):
        self.log.append((" ".join(sql.split()), params))

    def fetchall(self):
        return []


class FakeConn:
    def __init__(self):
        self.log = []

    def cursor(self):
        return FakeCursor(self.log)


class TestSymbols(unittest.TestCase):
    def test_us_suffix_is_mapped_back(self):
        self.assertEqual(M.to_market_symbol("HAL.US"), "HAL")

    def test_bare_symbols_pass(self):
        self.assertEqual(M.to_market_symbol("nvda"), "NVDA")

    def test_other_exchanges_are_skipped(self):
        for s in ("SIE.DE", "BA.L", "0700.HK", "", None):
            self.assertIsNone(M.to_market_symbol(s))


class TestFeatureRow(unittest.TestCase):
    def test_changes_use_the_chained_index(self):
        f = M.build_feature_row(_series(), n_companies=2)
        self.assertEqual(f["idx_same_store"], 119.5)
        self.assertEqual(f["chg_7d_pct"], round(100 * (119.5 / 116.0 - 1), 2))
        self.assertEqual(f["chg_28d_pct"], round(100 * (119.5 / 105.5 - 1), 2))
        self.assertEqual(f["opened_7d"], 21)
        self.assertEqual(f["n_companies"], 2)

    def test_small_entities_are_dropped(self):
        self.assertIsNone(M.build_feature_row(_series(level=M.MIN_ROLES - 1)))
        self.assertIsNone(M.build_feature_row([]))

    def test_short_history_gives_no_change_not_zero(self):
        f = M.build_feature_row(_series(n=3))
        self.assertIsNone(f["chg_7d_pct"])
        self.assertIsNone(f["chg_28d_pct"])

    def test_flags_are_booleans(self):
        f = M.build_feature_row(_series(coverage_steps=2, new_boards=1))
        self.assertIs(f["coverage_step_today"], True)
        self.assertIs(f["first_seen_today"], True)

    def test_function_shares(self):
        s = M.function_shares({"eng": 60, "sales": 30, "ops": 10, "zero": 0}, 100)
        self.assertEqual(s, {"eng": 60.0, "sales": 30.0, "ops": 10.0})
        self.assertEqual(M.function_shares({"eng": 5}, 0), {})
        f = M.build_feature_row(_series(), {"eng": 60.0})
        self.assertEqual(f["share_eng"], 60.0)


class TestPointInTime(unittest.TestCase):
    def test_knowledge_ts_is_not_the_asof_day(self):
        now = dt.datetime(2026, 10, 16, 6, 40, tzinfo=dt.timezone.utc)
        r = M.to_rows("NVDA", dt.date(2026, 10, 15), {"open_roles": 5}, now)
        self.assertEqual(r["knowledge_ts"], now)
        self.assertGreater(r["knowledge_ts"], r["asof_ts"])
        self.assertTrue(r["features"]["backfilled"])

    def test_same_day_row_is_not_flagged(self):
        now = dt.datetime(2026, 10, 15, 6, 40, tzinfo=dt.timezone.utc)
        r = M.to_rows("NVDA", dt.date(2026, 10, 15), {"open_roles": 5}, now)
        self.assertNotIn("backfilled", r["features"])
        self.assertEqual(r["family"], "employed_hiring")


class TestWriter(unittest.TestCase):
    def _row(self, family="employed_hiring"):
        now = dt.datetime(2026, 10, 15, 6, tzinfo=dt.timezone.utc)
        r = M.to_rows("AMD", dt.date(2026, 10, 15), {"open_roles": 12}, now)
        r["family"] = family
        return r

    def test_upsert_touches_only_our_family(self):
        c = FakeConn()
        self.assertEqual(M.write_features(c, [self._row()]), 1)
        sql, params = c.log[1]
        self.assertIn("ON CONFLICT (symbol, asof_ts, family) DO UPDATE", sql)
        self.assertEqual(params[3], "employed_hiring")
        self.assertEqual(params[-1], "employed_hiring")

    def test_other_families_are_refused(self):
        c = FakeConn()
        with self.assertRaises(ValueError):
            M.write_features(c, [self._row("ohlcv")])
        self.assertEqual(len(c.log), 1)  # only the search_path statement ran


class TestUrl(unittest.TestCase):
    def test_same_instance_marketos_db(self):
        u = M.marketos_url("postgresql://admin:pw@localhost:5432/job_alerts?sslmode=disable")
        self.assertEqual(u, "postgresql://admin:pw@localhost:5432/marketos?sslmode=disable")

    def test_explicit_wins(self):
        self.assertEqual(M.marketos_url("postgresql://a@h/x", "postgresql://b@h2/m"), "postgresql://b@h2/m")


class TestQuality(unittest.TestCase):
    def test_collapsed_chain_is_not_exported(self):
        self.assertIsNone(M.build_feature_row(_series(start=0.0, step=0.0)))

    def test_coverage_events_suppress_the_28d_change(self):
        s = _series()
        s[-10]["coverage_steps"] = 1
        f = M.build_feature_row(s)
        self.assertIsNone(f["chg_28d_pct"])
        self.assertEqual(f["coverage_events_28d"], 1)
        self.assertIsNotNone(f["chg_7d_pct"])

    def test_stale_delete_is_family_scoped(self):
        c = FakeConn()
        M.delete_stale(c, dt.datetime(2026, 10, 14, tzinfo=dt.timezone.utc), ["AMD"])
        sql, params = c.log[1]
        self.assertIn("family = %s", sql)
        self.assertEqual(params[0], "employed_hiring")


class TestUnobservedTail(unittest.TestCase):
    def test_features_use_the_last_observed_day(self):
        s = _series()
        s.append({"d": "2026-10-16", "index": 119.5, "level": None, "opened": None,
                  "closed": None, "new_boards": 0, "coverage_steps": 0})
        f = M.build_feature_row(s)
        self.assertIsNotNone(f)
        self.assertEqual(f["open_roles"], 200)

    def test_nothing_observed_gives_nothing(self):
        self.assertIsNone(M.build_feature_row([{"d": "2026-10-15", "index": 100, "level": None}]))


class TestCleanCloses(unittest.TestCase):
    def test_weekend_carry_and_spikes_are_dropped(self):
        d = [dt.date(2026, 10, 1) + dt.timedelta(days=i) for i in range(8)]
        raw = {d[0]: (100.0, 10), d[1]: (101.0, 11), d[2]: (101.0, 11),  # carried
               d[3]: (102.0, 12), d[4]: (219.0, 5),                       # spike
               d[5]: (103.0, 13), d[6]: (104.0, 14), d[7]: (105.0, 15)}
        out, why = M.clean_closes(raw)
        self.assertEqual(why, {"carry": 1, "spike": 1})
        self.assertNotIn(d[2], out)
        self.assertNotIn(d[4], out)
        self.assertEqual(out[d[3]], 102.0)

    def test_clean_series_is_untouched(self):
        d = [dt.date(2026, 10, 1) + dt.timedelta(days=i) for i in range(6)]
        raw = {x: (100.0 + i, 10 + i) for i, x in enumerate(d)}
        out, why = M.clean_closes(raw)
        self.assertEqual(len(out), 6)
        self.assertEqual(why, {"carry": 0, "spike": 0})


class TestBroadcast(unittest.TestCase):
    def test_flat_keys_per_slice(self):
        f = M.broadcast_features({"all": _series(), "in": _series(level=5)})
        self.assertEqual(f["all_open_roles"], 200)
        self.assertIn("all_chg_7d_pct", f)
        self.assertNotIn("in_idx", f)        # too small: left out, not zero

    def test_nothing_buildable_is_none(self):
        self.assertIsNone(M.broadcast_features({"all": []}))


class TestStaleScope(unittest.TestCase):
    def test_slice_keys_are_the_panels_lowercase_vocabulary(self):
        keys = {k for _n, _d, k in M.BROADCAST_SLICES}
        self.assertTrue({"us", "india", "engineering"} <= keys)
        self.assertFalse({"US", "IN"} & keys)

    def test_only_the_newest_day_is_pruned(self):
        import intel
        calls = []

        class Src:
            pass
        import hiring_signals
        orig = (intel.tickers, intel.resolve_entity, intel.series, intel.mix, intel.load_panel, intel.shared_moves)
        intel.shared_moves = lambda c, d, n: {"ratios": {}}
        intel.load_panel = lambda c, cos, n, d: hiring_signals.Panel([])
        days = {"AAA": ["2026-10-13", "2026-10-14"], "BBB": ["2026-10-12", "2026-10-13"]}
        cur = {}

        intel.tickers = lambda c, n: {"tickers": [{"ticker": t, "companies": 1} for t in days]}
        intel.resolve_entity = lambda c, k: (cur.__setitem__("t", k[2:]) or {"companies": [k]})
        intel.mix = lambda c, cos: {"open_roles": 100, "function": {}}

        def series(c, cos, n, d=None, k=""):
            t = cos[0][2:] if cos and cos[0].startswith("T:") else "AAA"
            return {"series": [{**r, "d": day} for day in days.get(t, days["AAA"])
                               for r in _series(n=1, level=100)]}
        intel.series = series
        try:
            dst = FakeConn()
            M.export_all(Src(), dst, dry_run=False)
        finally:
            intel.tickers, intel.resolve_entity, intel.series, intel.mix, intel.load_panel, intel.shared_moves = orig
        deletes = [p for sql, p in dst.log if sql.startswith("DELETE")]
        self.assertEqual(len(deletes), 1)                      # one day pruned, not two
        self.assertEqual(deletes[0][1].date().isoformat(), "2026-10-14")


class TestUpcomingReports(unittest.TestCase):
    def test_join_shape_and_days_to_report(self):
        class Cur(FakeCursor):
            def execute(self, sql, params=None):
                super().execute(sql, params)
                self.params = params

            def fetchall(self):
                return [("MSFT", "2026-10-28", "4.71", dt.date(2026, 10, 14),
                         {"open_roles": 900, "chg_7d_pct": 4.2, "chg_28d_pct": None,
                          "coverage_events_28d": 1}),
                        ("COIN", "2026-10-29", None, None, None)]

        class Conn(FakeConn):
            def cursor(self):
                return Cur(self.log)
        out = M.upcoming_reports(Conn(), today=dt.date(2026, 10, 15), within_days=30)
        self.assertEqual(out[0]["days_to_report"], 13)
        self.assertEqual(out[0]["eps_estimated"], 4.71)
        self.assertEqual(out[0]["chg_7d_pct"], 4.2)
        self.assertIsNone(out[1]["open_roles"])       # no hiring row yet: kept, not hidden
        self.assertIsNone(out[1]["eps_estimated"])


D = dt.date


class TestEarningsStudy(unittest.TestCase):
    def test_moved_report_date_is_one_event_newest_snapshot_wins(self):
        cal = [("LMT", D(2026, 9, 27), D(2026, 10, 20)), ("LMT", D(2026, 10, 19), D(2026, 10, 22)),
               ("LMT", D(2026, 11, 8), D(2027, 1, 26)), ("X", D(2026, 1, 1), None)]
        self.assertEqual(M.report_events(cal), {"LMT": [D(2026, 10, 22), D(2027, 1, 26)]})

    def test_pre_report_reads_the_row_not_index_differences(self):
        rows = {"AAA": {D(2026, 10, 27): {"chg_7d_pct": 5.0, "chg_28d_pct": None,
                                          "idx_same_store": 9999.0, "open_roles": 300,
                                          "coverage_events_28d": 2}},
                "BBB": {D(2026, 10, 27): {"chg_7d_pct": 1.0, "chg_28d_pct": 2.0}},
                "CCC": {D(2026, 10, 26): {"chg_7d_pct": 3.0, "chg_28d_pct": 4.0}},
                "OLD": {D(2026, 10, 1): {"chg_7d_pct": 90.0}},          # outside the slack
                "_employed": {D(2026, 10, 27): {"chg_7d_pct": 50.0}}}   # never a peer
        p = M.pre_report_hiring("AAA", D(2026, 10, 27), rows)
        self.assertEqual(p["chg_7d_pct"], {"own": 5.0, "panel_median": 2.0, "n_peers": 2, "abnormal": 3.0})
        self.assertIsNone(p["chg_28d_pct"]["abnormal"])     # suppressed 28d stays suppressed
        self.assertEqual(p["coverage_events_28d"], 2)

    def test_missing_ticker_row_gives_nones(self):
        p = M.pre_report_hiring("ZZZ", D(2026, 10, 27), {"BBB": {D(2026, 10, 27): {"chg_7d_pct": 1.0}}})
        self.assertIsNone(p["chg_7d_pct"]["own"])
        self.assertEqual(p["chg_7d_pct"]["panel_median"], 1.0)

    def test_price_reaction_spans_the_report_day(self):
        closes = {D(2026, 10, 27): 100.0, D(2026, 10, 28): 104.0, D(2026, 10, 29): 110.0,
                  D(2026, 10, 30): 1, D(2026, 10, 31): 1, D(2026, 11, 3): 1, D(2026, 11, 4): 90.0}
        r = M.price_reaction(closes, D(2026, 10, 28))
        self.assertEqual(r["px_reaction_pct"], 10.0)      # close before -> first close after
        self.assertEqual(r["px_5d_pct"], -10.0)
        self.assertIsNone(M.price_reaction({}, D(2026, 10, 28))["px_reaction_pct"])


class TestIndexLinking(unittest.TestCase):
    def _ser(self, pairs):
        return [{"d": d.isoformat(), "index": v} for d, v in pairs]

    def test_index_continues_from_the_stored_row(self):
        ser = self._ser([(D(2026, 11, 8), 100.0), (D(2026, 11, 9), 110.0)])   # fresh window base
        self.assertEqual(M.link_index(250.0, D(2026, 11, 8), ser, D(2026, 11, 9)), 275.0)

    def test_no_overlap_keeps_the_raw_value(self):
        ser = self._ser([(D(2026, 11, 9), 110.0)])
        self.assertIsNone(M.link_index(250.0, D(2026, 11, 8), ser, D(2026, 11, 9)))
        self.assertIsNone(M.link_index(None, D(2026, 11, 9), ser, D(2026, 11, 9)))

    def test_link_rows_uses_the_newest_earlier_row(self):
        now = dt.datetime(2026, 11, 10, 1, tzinfo=dt.timezone.utc)
        row = M.to_rows("AMD", D(2026, 11, 9), {"idx_same_store": 127.5}, now)
        ser = self._ser([(D(2026, 11, 6), 90.0), (D(2026, 11, 8), 100.0), (D(2026, 11, 9), 100.0)])
        prev = {"AMD": {D(2026, 11, 6): {"idx_same_store": 1.0},
                        D(2026, 11, 8): {"idx_same_store": 100.3},
                        D(2026, 11, 9): {"idx_same_store": 5.0}}}       # same day: ignored
        self.assertEqual(M.link_rows([row], {"AMD": {"idx_same_store": ser}}, prev), 1)
        self.assertEqual(row["features"]["idx_same_store"], 100.3)     # flat roles stay flat


def _world(seed, names=300, weeks=26, ic=0.0, leak=False):
    """Weekly signal rows known on Thursday 07:15 UTC for Wednesday, and daily bars.

    With `ic` the return from the first tradable open is correlated with the signal; with `leak`
    the signal IS the return between the as-of close and that open, and nothing afterwards."""
    import random
    r = random.Random(seed)
    start = dt.date(2026, 6, 3)                       # a Wednesday
    rows, bars = [], {f"S{k}": {} for k in range(names)}
    px = {s: 100.0 for s in bars}
    load = ic * 0.02 * 5 ** 0.5                       # five sessions of 2% noise
    for w in range(weeks + 2):
        wed = start + dt.timedelta(days=7 * w)
        for s in bars:
            jump, z = r.gauss(0, 0.03), r.gauss(0, 1)
            bars[s][wed] = (px[s], px[s])
            sig = jump if leak else z
            p = px[s] * (1 + jump if leak else 1)
            for k, off in enumerate((1, 2, 5, 6)):    # Thu, Fri, Mon, Tue
                o = p
                p *= 1 + r.gauss(0, 0.02) + (load * z / 4 if not leak else 0)
                bars[s][wed + dt.timedelta(days=off)] = (o, p)
            px[s] = p
            if w < weeks:
                rows.append({"symbol": s, "asof": wed, "value": sig,
                             "known": dt.datetime.combine(wed + dt.timedelta(days=1), dt.time(7, 15), tzinfo=dt.timezone.utc)})
    return rows, bars


class TestPriceTests(unittest.TestCase):
    """The method we ask a buyer to trust (#870)."""

    def test_entry_is_the_first_price_after_the_row_existed(self):
        d = [dt.date(2026, 12, 21) + dt.timedelta(days=i) for i in range(5)]
        bars = {x: (100.0 + i, 101.0 + i) for i, x in enumerate(d)}
        at = lambda day, h, m=0: dt.datetime(2026, 12, day, h, m, tzinfo=dt.timezone.utc)       # noqa: E731
        ret = lambda out, into: out / into - 1       # noqa: E731
        self.assertAlmostEqual(M.forward_return(bars, at(22, 7, 15), 1), ret(102, 101))        # that day's open
        self.assertAlmostEqual(M.forward_return(bars, at(22, 15), 1), ret(103, 102))           # open gone: that close
        self.assertAlmostEqual(M.forward_return(bars, at(22, 22), 1), ret(103, 102))           # closed: next open
        self.assertAlmostEqual(M.forward_return(bars, at(22, 7, 15), 1, "IN"), ret(103, 102))  # Mumbai opened at 03:45
        self.assertAlmostEqual(M.forward_return(bars, at(22, 7, 15), 3), ret(104, 101))
        self.assertIsNone(M.forward_return(bars, at(25, 7), 2))

    def test_daylight_saving_moves_the_open(self):
        bars = {dt.date(2026, 7, 1): (100.0, 110.0), dt.date(2026, 7, 2): (120.0, 130.0)}
        known = dt.datetime(2026, 7, 1, 14, 0, tzinfo=dt.timezone.utc)        # New York opened at 13:30 UTC in July
        self.assertAlmostEqual(M.forward_return(bars, known, 1), 130 / 110 - 1)

    def test_dates_are_weekly_and_windows_do_not_overlap(self):
        rows = [{"symbol": "A", "asof": dt.date(2026, 12, 1) + dt.timedelta(days=i), "value": i} for i in range(23)]
        wk = M.signal_weeks(rows, 5)
        self.assertEqual([v["A"]["asof"].isoformat() for v in wk.values()], ["2026-12-02", "2026-12-09", "2026-12-16", "2026-12-23"])
        self.assertEqual(len(M.signal_weeks(rows, 10)), 2)

    def test_a_planted_leak_scores_zero(self):
        rows, bars = _world(1, names=120, leak=True)
        out = M.price_tests({"s": rows}, bars, horizons=(1, 4))
        self.assertEqual(out["effects"], 0)
        self.assertLess(abs(out["tests"][0]["effect"]), 0.06)
        # The old method, entering on the as-of day, would have called it nearly perfect.
        early = [dict(r, known=r["known"] - dt.timedelta(hours=12)) for r in rows]
        self.assertGreater(M.price_tests({"s": early}, bars, horizons=(1,))["tests"][0]["effect"], 0.5)

    def test_a_planted_signal_is_found(self):
        rows, bars = _world(2, names=300, weeks=26, ic=0.10)
        out = M.price_tests({"s": rows}, bars, horizons=(4,))
        t = out["tests"][0]
        self.assertEqual(out["effects"], 1, t)
        self.assertEqual((t["dates"], t["names_per_date"]), (26, 300.0))
        self.assertTrue(0.06 < t["effect"] < 0.14)
        self.assertEqual(t["detectable"], 0.032)

    def test_a_few_dates_give_no_interval(self):
        self.assertEqual(M.block_bootstrap([-0.42, -0.41, -0.43])["ci95"], [None, None])
        import random
        r = random.Random(1)
        lo, hi = M.block_bootstrap([r.gauss(0, 0.3) for _ in range(26)])["ci95"]
        self.assertTrue(-1 < lo < hi < 1)

    def test_noise_rarely_reports_an_effect(self):
        """1,000 runs of two signals and two horizons on names that go nowhere."""
        import random
        hits = 0
        for seed in range(1000):
            r = random.Random(seed)
            ps = [M.block_bootstrap([r.gauss(0, 0.3) for _ in range(26)], n_boot=400, seed=seed)["p"] for _ in range(4)]
            hits += min(M_bh(ps)) <= M.ALPHA
        self.assertLessEqual(hits / 1000, 0.07)

    def test_backfilled_rows_are_left_out_and_counted(self):
        rows, bars = _world(3, names=20, weeks=8)
        for r in rows[:60]:
            r["backfilled"] = True
        out = M.price_tests({"s": rows}, bars, horizons=(1,))
        self.assertEqual((out["backfilled_rows_left_out"], out["tests"][0]["dates"]), (60, 5))
        self.assertIn("20 needed", out["tests"][0]["verdict"])

    def test_events_are_averaged_by_week_and_corrected_with_the_rest(self):
        rows, bars = _world(4, names=30, weeks=26)
        ev = [{"symbol": r["symbol"], "asof": r["asof"], "known": r["known"], "type": "rise_20"} for r in rows if r["symbol"] in ("S1", "S2")]
        out = M.price_tests({"s": rows}, bars, ev, horizons=(1,))
        t = out["tests"][-1]
        self.assertEqual((t["test"], t["events"], t["dates"]), ("event:rise_20", 52, 26))
        self.assertEqual(out["n_tests"], 2)
        self.assertGreaterEqual(t["q"], t["p"])
        few = M.price_tests({}, bars, ev[:4], horizons=(1,))["tests"][0]
        self.assertEqual((few["p"], few["verdict"]), (None, "not enough data"))


def M_bh(ps):
    from hiring_signals import bh_q
    return bh_q(ps)


if __name__ == "__main__":
    unittest.main()
