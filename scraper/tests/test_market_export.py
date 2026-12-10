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


class TestForwardSpread(unittest.TestCase):
    def _data(self, sign):
        d0 = dt.date(2026, 10, 1)
        days = [d0 + dt.timedelta(days=i) for i in range(12)]
        closes, sig = {}, {days[0]: {}}
        for n in range(9):
            sym = f"S{n}"
            drift = sign * (n - 4) * 0.002          # higher signal -> higher return (sign=+1)
            closes[sym] = {d: 100 * (1 + drift) ** i for i, d in enumerate(days)}
            sig[days[0]][sym] = float(n)
        return sig, closes

    def test_a_working_signal_has_positive_spread(self):
        r = M.forward_spread(*self._data(+1), horizon=5)
        self.assertGreater(r["mean_spread_pct"], 0)
        self.assertEqual(r["dates"], 1)

    def test_an_inverted_signal_is_negative(self):
        self.assertLess(M.forward_spread(*self._data(-1), horizon=5)["mean_spread_pct"], 0)

    def test_too_few_names_or_no_later_price_gives_nothing(self):
        sig, closes = self._data(+1)
        self.assertEqual(M.forward_spread(sig, closes, horizon=50)["dates"], 0)
        self.assertEqual(M.forward_spread(sig, closes, min_names=20)["dates"], 0)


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
        orig = (intel.tickers, intel.resolve_entity, intel.series, intel.mix)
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
            intel.tickers, intel.resolve_entity, intel.series, intel.mix = orig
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


if __name__ == "__main__":
    unittest.main()


class TestEvidence(unittest.TestCase):
    """information_coefficient / event_study: pure, synthetic prices."""

    @staticmethod
    def _world(n_days=60, n_names=10, signal_works=True):
        import datetime as dt
        d0 = dt.date(2026, 1, 1)
        dates = [d0 + dt.timedelta(days=i) for i in range(n_days)]
        closes, sig = {}, {d: {} for d in dates}
        for k in range(n_names):
            px, c = 100.0, {}
            for i, d in enumerate(dates):
                c[d] = px
                drift = (0.002 * (k - n_names / 2)) if signal_works else 0.0
                px *= 1.0 + drift + (0.0005 if (i * 7 + k * 3) % 5 == 0 else -0.0003)
            closes[f"S{k}"] = c
            for d in dates:
                sig[d][f"S{k}"] = float(k)
        return dates, closes, sig

    def test_ic_positive_when_signal_ranks_returns(self):
        _d, closes, sig = self._world()
        r = M.information_coefficient(sig, closes, horizon=5)
        self.assertGreater(r["mean_ic"], 0.9)
        self.assertTrue(r["verdict"].startswith("positive"))
        self.assertGreaterEqual(r["ci95"][0], 0)

    def test_ic_is_not_called_with_few_dates(self):
        d, closes, sig = self._world(n_days=18)
        r = M.information_coefficient(sig, closes, horizon=5)
        self.assertIn("not distinguishable", r["verdict"])

    def test_ic_zero_signal_no_claim(self):
        _d, closes, sig = self._world(signal_works=False)
        for dd in sig:                      # constant signal: no ranking information at all
            for s in sig[dd]:
                sig[dd][s] = 1.0
        r = M.information_coefficient(sig, closes, horizon=5)
        self.assertIsNone(r["mean_ic"])

    def test_event_study_needs_enough_events(self):
        dates, closes, _s = self._world()
        ev = [{"symbol": "S9", "date": dates[i], "type": "surge"} for i in range(3)]
        r = M.event_study(ev, closes, 5)
        self.assertIsNone(r["by_type"]["surge"]["mean_abnormal_pct"])
        self.assertIn("too few", r["by_type"]["surge"]["verdict"])

    def test_event_study_detects_outperformer(self):
        dates, closes, _s = self._world()
        ev = [{"symbol": "S9", "date": dates[i], "type": "surge"} for i in range(0, 30)]
        r = M.event_study(ev, closes, 5)["by_type"]["surge"]
        self.assertEqual(r["n"], 30)
        self.assertGreater(r["mean_abnormal_pct"], 0)
        self.assertTrue(r["verdict"].startswith("positive"))
