import datetime as dt
import unittest

import hiring_signals as H

D0 = dt.date(2026, 6, 1)


def mk(levels, opened=None, closed=None, patch=None):
    """Series from daily levels; the index follows the level (no source events unless set)."""
    out = []
    for i, lv in enumerate(levels):
        r = {"d": (D0 + dt.timedelta(days=i)).isoformat(), "level": lv, "index": 100.0 * lv / levels[0],
             "opened": (opened or [0] * len(levels))[i], "closed": (closed or [0] * len(levels))[i],
             "new_boards": 0, "coverage_steps": 0}
        out.append(r)
    for i, kv in (patch or {}).items():
        out[i].update(kv)
    return out


def noisy(n, base=100):
    return [base + (i % 3) for i in range(n)]       # small stable wobble


class Momentum(unittest.TestCase):
    def test_short_history_has_no_z_and_says_why(self):
        m = H.momentum(mk(noisy(20)))
        self.assertIsNone(m["z_7d"])
        self.assertTrue(m["z_blank_reason"].startswith("history_short"))
        self.assertIsNone(m["chg_90d_pct"])

    def test_z_and_90d_with_history(self):
        lv = noisy(100) + [100, 101, 102, 103, 104, 105, 130]
        m = H.momentum(mk(lv))
        self.assertGreater(m["z_7d"], 3)
        self.assertIsNotNone(m["chg_90d_pct"])

    def test_source_event_blanks_change(self):
        s = mk(noisy(40), patch={38: {"new_boards": 1}})
        m = H.momentum(s)
        self.assertIsNone(m["chg_7d_pct"])
        self.assertIsNone(m["chg_28d_pct"])
        self.assertEqual(m["source_events_28d"], 1)

    def test_small_entity_none(self):
        self.assertIsNone(H.momentum(mk([5] * 30)))

    def test_unscraped_trailing_day_ignored(self):
        s = mk(noisy(30)) + [{"d": (D0 + dt.timedelta(days=30)).isoformat(), "level": None, "index": 100}]
        self.assertEqual(H.momentum(s)["as_of"], (D0 + dt.timedelta(days=29)).isoformat())

    def test_percentile(self):
        self.assertEqual(H.percentile(5, [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]), 50.0)
        self.assertIsNone(H.percentile(None, [1]))


class Events(unittest.TestCase):
    def test_surge_once_per_cooldown(self):
        lv = noisy(60) + [100, 105, 110, 115, 120, 125, 130, 135, 140]
        ev = [e for e in H.flow_events(mk(lv)) if e["type"] == "surge"]
        self.assertEqual(len(ev), 1)
        self.assertIn(ev[0]["confidence"], ("high", "medium"))

    def test_surge_suppressed_by_source_change(self):
        lv = noisy(60) + [100, 105, 110, 115, 120, 125, 135]
        s = mk(lv, patch={62: {"new_boards": 1}})
        self.assertEqual([e for e in H.flow_events(s) if e["type"] == "surge"], [])

    def test_mass_removal(self):
        n = 40
        lv = [200] * n + [200, 190, 170, 150, 140, 130, 120]
        closed = [0] * n + [0, 10, 20, 20, 10, 10, 10]
        ev = [e for e in H.flow_events(mk(lv, closed=closed)) if e["type"] == "mass_removal"]
        self.assertEqual(len(ev), 1)
        self.assertLess(ev[0]["magnitude"], -29)

    def test_freeze(self):
        n = 40
        opened = [4] * n + [0] * 8
        lv = [100] * (n + 8)
        ev = [e for e in H.flow_events(mk(lv, opened=opened)) if e["type"] == "freeze"]
        self.assertTrue(ev)
        self.assertLessEqual(ev[0]["basis"]["opened_7d"], 5)

    def test_no_events_on_stable_series(self):
        self.assertEqual(H.flow_events(mk(noisy(80))), [])

    def test_new_geography_and_leadership(self):
        def row(i, **kw):
            return {"d": (D0 + dt.timedelta(days=i)).isoformat(), "observed": True,
                    "by_country": {"us": 50}, "by_city": {"austin": 50}, "by_seniority": {LK: 1}, **kw}
        LK = H.LEAD_KEY
        rows = [row(i) for i in range(40)] + [row(40, by_country={"us": 50, "japan": 4},
                                                  by_seniority={LK: 6})]
        ev = H.mix_events(rows)
        kinds = {(e["type"], e["basis"].get("place")) for e in ev}
        self.assertIn(("new_geography", "japan"), kinds)
        self.assertIn(("leadership_hiring", None), kinds)

    def test_mix_needs_prior_window(self):
        rows = [{"d": (D0 + dt.timedelta(days=i)).isoformat(), "observed": True,
                 "by_country": {"us": 5, "japan": 9}, "by_city": {}, "by_seniority": {}} for i in range(5)]
        self.assertEqual(H.mix_events(rows), [])


class Bundle(unittest.TestCase):
    def test_signals_has_note_and_recent_events(self):
        out = H.signals(mk(noisy(60) + [100, 110, 120, 130, 140, 150, 160]))
        self.assertIn("never forecasts", out["note"])
        self.assertTrue(out["momentum"])


if __name__ == "__main__":
    unittest.main()


class IntelWiring(unittest.TestCase):
    def test_intel_signals_sums_mix_and_returns_bundle(self):
        import intel

        class Cur:
            def __enter__(s): return s
            def __exit__(s, *a): return False
            def execute(s, *a): pass
            def fetchall(s):
                return [(D0 + dt.timedelta(days=1), {"us": 2}, {}, {"lead_exec": 1}),
                        (D0 + dt.timedelta(days=1), {"us": 3}, {}, {})]

        class Conn:
            def cursor(s): return Cur()

        orig = intel.series
        intel.series = lambda *a, **k: {"series": mk(noisy(70))}
        try:
            out = intel.signals(Conn(), ["A", "B"], 90)
        finally:
            intel.series = orig
        self.assertEqual(out["companies"], 2)
        self.assertIn("momentum", out)
        self.assertIn("events", out)


class Screen(unittest.TestCase):
    def rows(self):
        out = []
        for i in range(10):
            out.append({"ticker": f"T{i}", "name": f"N{i}", "sector": "Tech", "country": "IN",
                        "open_roles": 50 + i, "chg_7_pct": float(i), "chg_30_pct": float(10 - i)})
        out.append({"ticker": "THIN", "sector": "Tech", "country": "IN", "open_roles": 3,
                    "chg_7_pct": 500.0, "chg_30_pct": 500.0})
        out.append({"ticker": "LONE", "sector": "Rare", "country": "US", "open_roles": 90,
                    "chg_7_pct": 9.0, "chg_30_pct": 1.0})
        return out

    def test_thin_tickers_are_not_ranked_or_counted(self):
        s = H.screen(self.rows(), 30)
        self.assertNotIn("THIN", [r["ticker"] for r in s["rows"]])
        self.assertEqual(s["universe"], 11)

    def test_percentiles_and_small_group_blank(self):
        s = H.screen(self.rows(), 30, sort="chg_7_pct")
        top = s["rows"][0]
        self.assertEqual(top["chg_7_pct"], 9.0)
        by = {r["ticker"]: r for r in s["rows"]}
        self.assertIsNotNone(by["T9"]["universe_pctile_7d"])
        self.assertIsNone(by["LONE"]["sector_pctile_7d"])        # a sector of one gets no percentile
        self.assertIsNotNone(by["T3"]["sector_pctile_7d"])

    def test_filters_and_index_tags(self):
        s = H.screen(self.rows(), 30, country="US")
        self.assertEqual([r["ticker"] for r in s["rows"]], ["LONE"])
        s = H.screen([{**r, "local_ticker": r["ticker"]} for r in self.rows()], 30,
                     index="nifty 50", indices={"T1": ["Nifty 50"], "T2": ["Nifty 500"]})
        self.assertEqual([r["ticker"] for r in s["rows"]], ["T1"])
        self.assertIn("watchlist", s["note"])


class MixShift(unittest.TestCase):
    def rows(self, n=40, flip_at=33):
        out = []
        for i in range(n):
            eng = 50 if i < flip_at else 80
            out.append({"d": (D0 + dt.timedelta(days=i)).isoformat(), "observed": True,
                        "by_function": {"engineering": eng, "sales": 100 - eng, "tiny": 1}})
        return out

    def test_function_shift_found_in_points(self):
        r = H.mix_shift(self.rows(), "by_function")
        top = r["shifts"][0]
        self.assertEqual(top["key"] in ("engineering", "sales"), True)
        self.assertGreater(abs(top["shift_pp"]), 20)
        self.assertNotIn("tiny", [x["key"] for x in r["shifts"]])

    def test_short_history_says_why(self):
        r = H.mix_shift(self.rows(n=5), "by_function")
        self.assertEqual(r["shifts"], [])
        self.assertTrue(r["reason"].startswith("history_short"))

    def test_stable_mix_has_no_big_shift(self):
        r = H.mix_shift(self.rows(flip_at=99), "by_function")
        self.assertTrue(all(abs(x["shift_pp"]) < 1 for x in r["shifts"]))

    def test_signals_bundle_carries_mix_shift(self):
        out = H.signals(mk(noisy(60)), self.rows())
        self.assertIn("by_function", out["mix_shift"])
