import datetime as dt
import math
import random
import unittest

import hiring_signals as H

D0 = dt.date(2026, 6, 1)


def day(i):
    return D0 + dt.timedelta(days=i)


def panel(**cos):
    """Panel from {company: [open roles per day, None = not read]}; `opened` is what the level needs."""
    rows, boards = [], cos.pop("boards", None)
    opened = cos.pop("opened", {})
    for co, lv in cos.items():
        for i, n in enumerate(lv):
            if n is not None:
                o = opened[co][i] if co in opened else 0
                rows.append((co, day(i), n, o))
    return H.Panel(rows, boards)


def flat(n, level=100):
    return panel(A=[level + i % 3 for i in range(n)])


class Change(unittest.TestCase):
    def ch(self, p, end, days=7, cos=("A",)):
        return H.change(p, list(cos), day(end), days)

    def test_it_is_two_sums_anyone_can_add_up(self):
        c = self.ch(panel(A=[100] * 8 + [120], B=[50] * 9), 8, cos=("A", "B"))
        self.assertEqual((c["before"], c["after"], c["net"], c["chg_pct"], c["mark"]), (150, 170, 20, 13.33, None))
        self.assertEqual((c["base"], c["end"]), (day(1).isoformat(), day(8).isoformat()))

    def test_closed_is_what_must_have_closed(self):
        p = panel(A=[100] * 7 + [90], opened={"A": [0] + [2] * 7})
        c = self.ch(p, 7)
        self.assertEqual((c["opened"], c["net"], c["closed"]), (14, -10, 24))

    def test_a_reading_may_stand_in_for_two_days_not_three(self):
        lv = [100, 100, None, None, None, 100, 100, 100, 110, None, None]
        self.assertEqual(self.ch(panel(A=lv), 10)["after"], 110)
        self.assertEqual(self.ch(panel(A=lv), 10)["before"], 100)          # day 3 stands on day 1
        self.assertEqual(self.ch(panel(A=lv), 11)["mark"], "partial")      # base day 4, newest reading day 1

    def test_a_new_board_is_our_change(self):
        c = self.ch(panel(A=[100] * 9 + [140], boards={"A": [day(9)]}), 9)
        self.assertEqual((c["chg_pct"], c["mark"], c["before"]), (None, "our_change", None))
        c = self.ch(panel(A=[100] * 9 + [140], boards={"A": [day(1)]}), 9)
        self.assertEqual(c["chg_pct"], 40.0)                               # it appeared before the window

    def test_an_overnight_halving_is_being_checked(self):
        self.assertEqual(self.ch(panel(A=[500] * 8 + [200, 200]), 9)["mark"], "checking")

    def test_a_small_employer_of_ours_does_not_blank_a_large_name(self):
        big = dict(A=[1000] * 9 + [1050], B=[10] * 9 + [30])
        c = self.ch(panel(**big, boards={"B": [day(9)]}), 9, cos=("A", "B"))
        self.assertEqual((c["chg_pct"], c["employers"], c["left_out"]), (5.0, 1, 1))
        c = self.ch(panel(A=[1000] * 9 + [1050], B=[400] * 10, boards={"B": [day(9)]}), 9, cos=("A", "B"))
        self.assertEqual((c["chg_pct"], c["mark"]), (None, "our_change"))

    def test_a_small_base_has_counts_and_no_percent(self):
        c = self.ch(panel(A=[12] * 9 + [18]), 9)
        self.assertEqual((c["before"], c["after"], c["chg_pct"], c["mark"]), (12, 18, None, "small"))

    def test_no_history_is_said(self):
        self.assertEqual(self.ch(flat(5), 4)["mark"], "no_history")
        self.assertEqual(H.change(flat(5), ["Nobody"], day(4), 7)["mark"], "no_history")

    def test_steps_match_the_series_rule(self):
        import intel
        self.assertEqual((H.STEP_MIN, H.BIG_STEP_MIN), (intel.STEP_MIN, intel.BIG_STEP_MIN))
        for p, c, hit in ((100, 200, True), (40, 80, False), (100, 50, True), (3647, 2099, True), (600, 780, False)):
            self.assertEqual(H.is_step(p, c), hit, (p, c))


class OwnZ(unittest.TestCase):
    def test_blank_until_twelve_weeks_and_says_when(self):
        z = H.own_z(9.0, [1.0] * 9 + [None] * 4, dt.date(2026, 12, 23))
        self.assertEqual((z["z"], z["reason"], z["possible_from"]), (None, "history_short:9_of_12", "2027-01-13"))

    def test_weeks_do_not_overlap(self):
        p = panel(A=[200 + i % 3 for i in range(100)] + [260])
        m = H.momentum(p, ["A"], day(100))
        self.assertEqual(m["z_weeks"], 13)                      # 93 days of history, not 80 samples
        self.assertGreater(m["z_7d"], 3)
        self.assertIsNone(H.momentum(flat(40), ["A"], day(39))["z_7d"])

    def test_unread_entity(self):
        self.assertIsNone(H.momentum(flat(9), ["Nobody"], day(8)))

    def test_percentile(self):
        self.assertEqual(H.percentile(5, [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]), 50.0)
        self.assertIsNone(H.percentile(None, [1]))


def poisson(r, lam):
    if lam > 40:
        return max(0, round(r.gauss(lam, math.sqrt(lam))))
    limit, k, p = math.exp(-lam), 0, 1.0
    while True:
        p *= r.random()
        if p <= limit:
            return k
        k += 1


def simulate(seed, weeks, names=400, jump=0, stop=()):
    """`names` issuers whose hiring does not change: openings and closings at 2 to 4% a day. In the
    last week `jump` of those above 100 roles really move 40%; `stop` indexes open nothing for the
    last two weeks. Returns (panel, groups, sectors, last day, the names that moved)."""
    r = random.Random(seed)
    rows, moved, n_days = [], set(), weeks * 7 + 1
    start = D0 + dt.timedelta(days=(H.WEEKDAY - D0.weekday()) % 7)
    for i in range(names):
        size, turn = math.exp(r.uniform(math.log(14), math.log(6000))), r.uniform(0.02, 0.04)
        level, hit = round(size), False
        for d in range(n_days):
            o = 0 if i in stop and d > n_days - 15 else poisson(r, size * turn)
            c = min(level, poisson(r, level * turn))
            if d == n_days - 6:
                hit = len(moved) < jump and level > 100
                if hit:
                    moved.add(f"C{i}")
                    push = round(0.4 * level / 5)
                    sign = 1 if r.random() < 0.5 else -1
            if hit:                               # spread over the week, as a real push is
                o, c = (o + push, c) if sign > 0 else (o, min(level, c + push))
            level = max(0, level + o - c)
            rows.append((f"C{i}", start + dt.timedelta(days=d), level, o))
    names_ = [f"C{i}" for i in range(names)]
    return H.Panel(rows), {n: [n] for n in names_}, {n: f"S{i % 11}" for i, n in enumerate(names_)}, start + dt.timedelta(days=n_days - 1), moved


class Noise(unittest.TestCase):
    """The simulation behind the thresholds (docs/signals.md holds the wider table)."""

    def test_stationary_hiring_is_quiet_and_real_moves_are_found(self):
        flagged = weeks = 0
        for seed in range(3):
            p, groups, sectors, last, _ = simulate(seed, 26)
            w = H.weekly(p, groups, sectors, last)["weeks"]
            self.assertEqual(len(w), 26)
            flagged += sum(1 for t in w.values() if t["n_flagged"])
            weeks += len(w)
        self.assertLessEqual(flagged / weeks, 0.12)

        found = false = 0
        for seed in range(3):
            p, groups, sectors, last, moved = simulate(100 + seed, 15, jump=10)
            self.assertEqual(len(moved), 10)
            out = H.weekly(p, groups, sectors, last)
            hits = {n for n, evs in out["events"].items() for e in evs if e["date"] == last.isoformat()}
            found += len(hits & moved)
            false += len(hits - moved)
        self.assertGreaterEqual(found / 3, 8)
        self.assertLessEqual(false / 3, 2)

    def test_openings_that_stop_are_found_and_only_those(self):
        p, groups, sectors, last, _ = simulate(7, 15, stop=set(range(0, 400, 50)))
        freezes = {n for n, evs in H.weekly(p, groups, sectors, last)["events"].items() for e in evs
                   if e["type"] == "freeze" and e["date"] >= (last - dt.timedelta(days=7)).isoformat()}
        # A name must have opened five roles a week before; most of the eight have.
        self.assertGreaterEqual(len(freezes), 4)
        self.assertLessEqual(freezes, {f"C{i}" for i in range(0, 400, 50)})

    def test_a_slowdown_is_not_a_stop(self):
        week = lambda n, k, o: {"name": n, "sector": "S", "end": f"w{k}", "mark": None, "before": 900, "after": 900, "net": 0,     # noqa: E731
                                "opened": o, "closed": o, "days_read": 7}
        for recent, want in ((60, []), (5, ["N0"])):            # 100 a week until now
            hist = {f"N{i}": [week(f"N{i}", k, 100) for k in range(6)] + [week(f"N{i}", 6, recent if i == 0 else 100)] for i in range(20)}
            t = H.test_week([week(n, 7, recent if n == "N0" else 100) for n in hist], hist)
            self.assertEqual(list(t["stopped"]), want)

    def test_a_market_wide_dip_flags_nobody(self):
        """Christmas: everyone falls 12% in one week."""
        p, groups, sectors, last, _ = simulate(3, 14)
        cut = (last - dt.timedelta(days=4)).toordinal()
        for co, (d, lv, _o) in p.cos.items():
            for i in range(len(d)):
                if d[i] >= cut:
                    lv[i] = round(lv[i] * 0.88)
        t = H.weekly(p, groups, sectors, last)["weeks"][last.isoformat()]
        self.assertLessEqual(sum(r["unusual"] for r in t["rows"]), 1)
        self.assertLess(sum(r["net"] or 0 for r in t["rows"]), 0)

    def test_a_name_that_swings_every_week_is_not_unusual(self):
        rows = [{"name": f"N{i}", "sector": "S", "end": "x", "mark": None, "before": 400, "after": 400 + i % 5, "net": i % 5,
                 "opened": 50, "closed": 50} for i in range(40)]
        rows[0].update(after=560, net=160)
        quiet = {r["name"]: [dict(r, after=402, net=2)] * 8 for r in rows}
        swings = {**quiet, "N0": [dict(rows[0], after=560 if k % 2 else 260) for k in range(8)]}
        self.assertTrue(H.test_week(rows, quiet)["rows"][0]["unusual"])
        self.assertFalse(H.test_week(rows, swings)["rows"][0]["unusual"])

    def test_no_history_is_not_tested(self):
        rows = [{"name": f"N{i}", "sector": "S", "end": "x", "mark": None, "before": 100, "after": 100, "net": 0,
                 "opened": 9, "closed": 9} for i in range(20)]
        t = H.test_week(rows, {})
        self.assertEqual(t["n_tested"], 0)
        self.assertTrue(all(r["q"] is None and not r["unusual"] for r in t["rows"]))

    def test_bh(self):
        self.assertEqual([round(q, 3) for q in H.bh_q([0.01, 0.04, 0.03, 0.5])], [0.04, 0.053, 0.053, 0.5])


class Mix(unittest.TestCase):
    def rows(self, n=41, **last):
        out = [{"d": day(i).isoformat(), "observed": True, "by_country": {"us": 50}, "by_city": {"austin": 50},
                "by_seniority": {H.LEAD_KEY: 2, "mid": 98}} for i in range(n)]
        out[-1].update(last)
        return out

    def kinds(self, rows, **kw):
        return [(e["type"], e["basis"].get("place")) for e in H.mix_events(rows, **kw)]

    def test_new_place(self):
        rows = self.rows(by_country={"us": 50, "japan": 4})
        self.assertEqual(self.kinds(rows), [("new_geography", "japan")])
        self.assertEqual(self.kinds(rows, ours=[day(30)]), [])                 # a new board in the window
        self.assertEqual(self.kinds(rows, ours=[day(5)]), [("new_geography", "japan")])

    def test_text_that_is_not_a_place(self):
        for junk in ("2 locations", "multiple", "Multiple Locations", "remote", "unspecified", "3 Location", ""):
            self.assertEqual(self.kinds(self.rows(by_city={"austin": 50, junk: 9})), [], junk)
        self.assertEqual(self.kinds(self.rows(by_city={"austin": 50, "pune": 9})), [("new_geography", "pune")])

    def test_senior_hiring_needs_more_than_noise(self):
        more = self.rows(by_seniority={H.LEAD_KEY: 20, "mid": 98})
        self.assertEqual(self.kinds(more), [("leadership_hiring", None)])
        self.assertEqual(self.kinds(more, ours=[day(39)]), [])                 # a re-tag in the window
        self.assertEqual(self.kinds(self.rows(by_seniority={H.LEAD_KEY: 5, "mid": 98})), [])
        # Three times the leads in three times the roles is growth, not a shift.
        self.assertEqual(self.kinds(self.rows(by_seniority={H.LEAD_KEY: 6, "mid": 294})), [])

    def test_mix_needs_a_full_prior_window(self):
        rows = self.rows(n=20, by_country={"us": 5, "japan": 9})
        self.assertEqual(H.mix_events(rows), [])


class Bundle(unittest.TestCase):
    def test_note_and_scope(self):
        out = H.signals(flat(60), ["A"], day(59))
        self.assertIn("never forecasts", out["note"])
        self.assertIn("not a listed name", out["note"])
        self.assertTrue(out["momentum"])

    def test_old_events_are_cut(self):
        evs = [H._event("surge", day(1).isoformat(), 1), H._event("surge", day(150).isoformat(), 1)]
        self.assertEqual(len(H.signals(flat(170), ["A"], day(169), evs, tested=True)["events"]), 1)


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
        s = H.screen(self.rows(), 30,
                     index="nifty 50", indices={"T1": ["Nifty 50"], "T2": ["Nifty 500"]})
        self.assertEqual([r["ticker"] for r in s["rows"]], ["T1"])
        self.assertIn("watchlist", s["note"])


class Evidence(unittest.TestCase):
    """#872: ranked by strength of evidence, paged on the server."""

    def rows(self):
        mk = lambda t, n, chg, mark=None, **kw: {"ticker": t, "name": t, "sector": "Tech", "country": "US", "open_roles": n,      # noqa: E731
                                                 "chg_7_pct": chg, "chg_30_pct": chg, "mark": mark, **kw}
        return ([mk("SMALL", 14, None, "small"), mk("OURS", 5000, None, "our_change"), mk("BIGPCT", 40, 90.0), mk("FLAG", 6000, 8.0),
                 mk("QUIET", 900, 0.1)] + [mk(f"N{i:02d}", 100 + i, 1.0) for i in range(60)])

    def tested(self):
        z = {"FLAG": (6.0, 0.001, True), "BIGPCT": (2.0, 0.6, False), "QUIET": (0.1, 0.99, False)}
        return {"rows": [{"name": n, "z": v[0], "q": v[1], "unusual": v[2]} for n, v in z.items()], "stopped": {}, "n_tested": 3, "n_flagged": 1}

    def test_the_order_is_evidence_not_percent(self):
        got = [r["ticker"] for r in H.screen(self.rows(), 30, tested=self.tested(), limit=500)["rows"]]
        self.assertEqual(got[:3], ["FLAG", "BIGPCT", "QUIET"])
        self.assertEqual(got[-2:], ["OURS", "SMALL"])

    def test_pages_cover_every_name_once(self):
        first = H.screen(self.rows(), 30, tested=self.tested(), limit=20)
        self.assertEqual((first["total"], first["pages"], first["page"]), (65, 4, 1))
        got = [r["ticker"] for p in range(1, 5) for r in H.screen(self.rows(), 30, tested=self.tested(), limit=20, page=p)["rows"]]
        self.assertEqual(sorted(got), sorted(r["ticker"] for r in self.rows()))
        self.assertEqual(H.screen(self.rows(), 30, limit=20, page=99)["page"], 4)

    def test_views(self):
        t = self.tested()
        self.assertEqual([r["ticker"] for r in H.screen(self.rows(), 30, tested=t, view="unusual")["rows"]], ["FLAG"])
        self.assertEqual(H.screen(self.rows(), 30, tested=t, view="falling")["total"], 0)

    def test_no_match_names_the_filter_that_hides_most(self):
        s = H.screen(self.rows(), 30, tested=self.tested(), sector="Tech", country="IN", q="n0")
        self.assertEqual(s["rows"], [])
        self.assertEqual(s["relax"][0], {"filter": "country", "value": "IN", "rows": 10})
        self.assertEqual(H.screen(self.rows(), 30, country="IN", sector="Rare")["relax"], [])


class IndexTags(unittest.TestCase):
    def test_a_tag_belongs_to_the_listing_not_to_the_letters(self):
        import entities as E
        names = lambda s: [t["index"] for t in E.INDEX_TAGS.get(s, [])]      # noqa: E731
        self.assertEqual(names("HAL.US"), ["S&P 500"])                       # Halliburton
        self.assertNotIn("S&P 500", names("HAL"))                            # Hindustan Aeronautics
        self.assertEqual(names("RACE.MI"), ["Euro Stoxx 50"])                # Ferrari
        for s in ("RACE.MI", "SIKA.SW", "BSL.AX"):
            self.assertFalse([n for n in names(s) if n.startswith(("Nifty", "NSE"))], s)

    def test_every_tag_has_a_source_and_a_date_and_is_an_index(self):
        import entities as E
        tags = [t for ts in E.INDEX_TAGS.values() for t in ts]
        for want in ("S&P 500", "S&P 400", "S&P 600", "STOXX 600", "FTSE 100", "FTSE 250", "Nifty 500"):
            self.assertTrue(any(t["index"] == want for t in tags), want)
        for t in tags:
            self.assertRegex(t["as_of"], r"^\d{4}-\d\d-\d\d$")
            self.assertIn(t["as_of"], t["source"])
            self.assertNotRegex(t["index"], "(?i)directory|main board|listing")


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

    def test_a_source_change_inside_the_windows_gives_no_shift(self):
        r = H.mix_shift(self.rows(), "by_function", ours=[D0 + dt.timedelta(days=30)])
        self.assertEqual((r["shifts"], r["reason"]), ([], "source_change:2026-07-01"))
        self.assertTrue(H.mix_shift(self.rows(), "by_function", ours=[D0 + dt.timedelta(days=2)])["shifts"])

    def test_a_day_that_changed_only_the_country_counts_withholds_only_those(self):
        day = D0 + dt.timedelta(days=30)
        ours = [H.PlaceDay(day.year, day.month, day.day)]
        self.assertTrue(H.mix_shift(self.rows(), "by_function", ours=ours)["shifts"])
        rows = [dict(r, by_country=r["by_function"]) for r in self.rows()]
        self.assertTrue(H.mix_shift(rows, "by_country")["shifts"])
        self.assertIn("source_change", H.mix_shift(rows, "by_country", ours=ours)["reason"])

    def test_signals_bundle_carries_mix_shift(self):
        out = H.signals(flat(60), ["A"], D0 + dt.timedelta(days=59), mix_rows=self.rows())
        self.assertIn("by_function", out["mix_shift"])
