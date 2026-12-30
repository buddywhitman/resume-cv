"""Government workspace: the base grade, the regional change measured from the daily panel, and lm_coverage."""
import datetime as dt
import os
import sys
import unittest
from unittest import mock

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import labour_market as lm  # noqa: E402
import labour_market_gov as gov  # noqa: E402
from test_labour_market import build, hq_us, job, q  # noqa: E402

D1 = dt.date(2026, 12, 24)
D0 = dt.date(2026, 11, 24)
START = dt.date(2026, 9, 14)


def day(back):
    return D1 - dt.timedelta(days=back)


class Grade(unittest.TestCase):
    def test_boundaries(self):
        g = lm.grade_of
        self.assertEqual(g(300, 50, 15), "good")
        for r, e, x in ((299, 50, 15), (300, 49, 15), (300, 50, 14.9)):
            self.assertEqual(g(r, e, x), "usable")
        self.assertEqual(g(100, 20, 8), "usable")
        for r, e, x in ((99, 20, 8), (100, 19, 8), (100, 20, 7.9), (31, 1, 1)):
            self.assertEqual(g(r, e, x), "thin")
        self.assertEqual((g(30, 30, 30), g(0, 0, 0)), ("too_few", "too_few"))

    def test_one_employer_with_97_of_100_roles_is_thin(self):
        ctx = build([job(i, "Giant" if i <= 97 else f"S{i}") for i in range(1, 101)])
        b = lm.lm_region(ctx, None, q(city="bengaluru"))["base"]
        self.assertEqual((b["roles"], b["employers"], b["grade"], b["shares_ok"]), (100, 4, "thin", False))
        self.assertAlmostEqual(b["effective_employers"], 1.1, delta=0.05)
        self.assertEqual(b["top_employer"], {"company": "Giant", "roles": 97, "share": 0.97})

    def test_grade_is_the_same_everywhere(self):
        ctx = build([job(i, f"E{i % 25}", loc="pune" if i % 2 else "mysuru") for i in range(1, 241)])
        one = lm.lm_region(ctx, None, q(city="pune"))["base"]["grade"]
        self.assertEqual(one, gov.lm_coverage(ctx, None, q(city="pune"))["base"]["grade"])
        self.assertEqual(one, lm.lm_fdi(ctx, None, q(city="pune"))["base"]["grade"])
        row = next(r for r in lm.lm_clusters(ctx, None, q(candidates="city", min_roles="1"))["rows"] if r["key"] == "pune")
        self.assertEqual(one, row["grade"])
        self.assertEqual(one, "usable")

    def test_mix_adds_up_to_every_role(self):
        cats = ["engineering/x", "finance/x", "legal/x", "design/x", "~null~", "~null~"]
        ctx = build([job(i, f"E{i}", cat=cats[i % 6]) for i in range(60)], hq_us(["E1", "E2"]))
        r = lm.lm_region(ctx, None, q(city="bengaluru", limit="2"))
        for rows, rest, none in ((r["functions"], r["functions_rest"], r["function_unclassified"]),
                                 (r["sectors"], r["sectors_rest"], r["sector_unclassified"])):
            self.assertEqual(sum(x["roles"] for x in rows) + rest["roles"] + none["roles"], 60)
            self.assertAlmostEqual(sum(x["share"] for x in rows) + rest["share"] + none["share"], 1.0, places=3)
        self.assertEqual((r["functions_rest"], r["function_unclassified"]["roles"]), ({"groups": 2, "roles": 20, "share": 0.3333}, 20))


class PanelConn:
    """Just enough of a connection: serves _history from {company: {date: by_city}}."""

    def __init__(self, days):
        self.days = days

    def cursor(self):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, sql, params):
        cos, a, b = params
        self.rows = [(c, d, v, {}) for c in cos for d, v in sorted(self.days.get(c, {}).items()) if a <= d <= b]

    def fetchall(self):
        return self.rows

    def commit(self):
        pass


def panel_of(days: dict, excl=()):
    """The structure load_panel builds, from the same {company: {date: by_city}} (observed days only)."""
    ends = {}
    for co, by in days.items():
        old = [(d, by[d], {}) for d in sorted(by) if D0 - dt.timedelta(days=gov.NEAR_DAYS) <= d <= D0][-1:]
        new = [(d, by[d], {}) for d in sorted(by) if d >= D1 - dt.timedelta(days=gov.NEAR_DAYS)][-2:]
        ends[co] = (old, new)
    return {"d0": D0, "d1": D1, "start": START, "baseline_days": 71, "ends": ends, "excl": set(excl), "days": 30}


ALL = [day(b) for b in range((D1 - START).days, -1, -1)]
PUNE = [("city", "pune")]


class RegionChange(unittest.TestCase):
    def measure(self, days, excl=(), regions=PUNE):
        return gov.measure(PanelConn(days), panel_of(days, excl), regions)

    def test_new_and_returning(self):
        days = {
            "New": {d: ({"pune": 6} if d >= day(10) else {"delhi": 9}) for d in ALL},
            # here two months ago, closed, and back 15 days ago: it did not arrive
            "Back": {d: ({"pune": 1} if d >= day(15) else {"pune": 2} if day(65) <= d <= day(55) else {"delhi": 3}) for d in ALL},
            "Steady": {d: {"pune": 40} for d in ALL}}
        m = self.measure(days)
        self.assertEqual([r["company"] for r in m["arrived"]], ["New"])
        self.assertEqual((m["arrived"][0]["roles"], m["arrived"][0]["first_seen"]), (6, day(10).isoformat()))
        self.assertEqual((m["before"], m["after"], m["employers_start"]), (40, 47, 1))

    def test_a_board_we_just_started_reading_is_in_neither_list(self):
        days = {"NewBoard": {d: {"pune": 50} for d in ALL if d >= day(12)},
                "Step": {d: ({"pune": 90} if d >= day(9) else {"delhi": 5}) for d in ALL}}
        m = self.measure(days, excl={"Step"})
        self.assertEqual((m["arrived"], m["quiet"], m["before"], m["after"]), ([], [], 0, 0))

    def test_too_few_baseline_days_is_not_an_arrival(self):
        read = [d for d in ALL if d <= D0][-gov.MIN_BASELINE_DAYS + 1:] + [d for d in ALL if d > D0]
        days = {"Rare": {d: ({"pune": 6} if d > D0 else {"delhi": 9}) for d in read}}
        self.assertEqual(self.measure(days)["arrived"], [])
        one_more = min(read) - dt.timedelta(days=1)
        days["Rare"][one_more] = {"delhi": 9}
        self.assertEqual(len(self.measure(days)["arrived"]), 1)

    def test_an_unread_day_is_not_zero(self):
        # not read on the last days: nothing is said about it, and it is in no sum
        days = {"Gap": {d: {"pune": 30} for d in ALL if d <= day(8)},
                "GapInBaseline": {d: ({"pune": 6} if d >= day(5) else {"delhi": 1}) for d in ALL if not day(50) <= d <= day(40)}}
        m = self.measure(days)
        self.assertEqual(m["quiet"], [])
        self.assertEqual((m["before"], m["after"]), (0, 6))
        self.assertEqual([r["company"] for r in m["arrived"]], ["GapInBaseline"])

    def test_gone_quiet(self):
        days = {"Quiet": {d: ({"pune": 12} if d < day(6) else {"delhi": 1}) for d in ALL},
                "Small": {d: ({"pune": 4} if d < day(6) else {}) for d in ALL},
                "OneDay": {d: ({"pune": 12} if d != D1 else {}) for d in ALL}}
        m = self.measure(days)
        self.assertEqual([(r["company"], r["roles_before"], r["last_seen"]) for r in m["quiet"]],
                         [("Quiet", 12, day(7).isoformat())])

    def test_a_state_sums_its_cities_once(self):
        days = {"A": {d: {"bengaluru": 10, "mysuru": 5, "pune": 7, "portland": 3} for d in ALL}}
        ka = [("state", "in-ka")]
        self.assertEqual(self.measure(days, regions=ka)["after"], 15)
        self.assertEqual(self.measure(days, regions=ka + [("city", "mysuru"), ("city", "pune")])["after"], 22)

    def block(self, days, **kw):
        names = list(days)
        ctx = build([job(i, c, loc="pune") for i, c in enumerate(names * 2, 1)], hq_us(names[:1]))
        with mock.patch.object(gov, "load_panel", return_value=panel_of(days)):
            return lm.lm_region(ctx, PanelConn(days), q(city="pune", **kw))

    def test_thin_start_withholds_the_change_and_keeps_the_counts(self):
        days = {f"E{i}": {d: {"pune": 6 if d < day(5) else 9} for d in ALL} for i in range(9)}
        c = self.block(days)["change"]
        self.assertEqual((c["change"], c["withheld"], c["before"], c["after"]), (None, "thin_base", 54, 81))
        days["E9"] = days["E0"]
        c = self.block(days)["change"]
        self.assertEqual((c["change"], c["withheld"]), (0.5, None))

    def test_a_place_the_daily_record_cannot_name_is_unknown_and_not_quiet(self):
        days = {f"E{i}": {d: {"somewhere unnamed": 6} for d in ALL} for i in range(9)}
        c = self.block(days)["change"]
        self.assertEqual((c["withheld"], c["before"], c["after"]), ("place_unreadable", 0, 0))
        self.assertEqual((c["arrived_total"], c["quiet_total"]), (None, None))

    def test_lists_are_cut_but_counted(self):
        days = {f"N{i}": {d: ({"pune": 2} if d >= day(9) else {"delhi": 3}) for d in ALL} for i in range(30)}
        r = self.block(days, limit="5")
        self.assertEqual((len(r["change"]["arrived"]), r["change"]["arrived_total"]), (5, 30))
        self.assertEqual((r["new_entrants_total"], r["new_entrants_basis"]), (30, "daily panel, 30 days"))

    def test_filters_the_panel_cannot_split_are_named(self):
        days = {f"E{i}": {d: {"pune": 6} for d in ALL} for i in range(10)}
        c = self.block(days, level="experienced", hq="us")["change"]
        self.assertEqual(c["filters_not_applied"], ["level"])
        self.assertEqual(c["before"], 6)                    # hq=us keeps one employer

    def test_a_short_trial_window_gets_no_change(self):
        days = {"E": {d: {"pune": 6} for d in ALL}}
        self.assertIsNone(self.block(days, _hist="14")["change"])


class SkillGrowth(unittest.TestCase):
    """A skill count that steps because our reader learnt a word is not demand."""

    def test_a_step_that_stays_is_our_tagging(self):
        total = [1000] * 10
        self.assertTrue(gov.tagging_step([0, 0, 20, 22, 19, 21, 20, 60, 62, 61], total, 10))
        self.assertTrue(gov.tagging_step([0, 0, 60, 62, 58, 61, 20, 19, 21, 20], total, 10))        # a word taken out

    def test_demand_that_drifts_or_spikes_is_not(self):
        total = [1000] * 10
        for vec in ([0, 0, 20, 22, 25, 28, 30, 33, 36, 40], [0, 0, 20, 21, 90, 22, 19, 20, 21, 22], [0, 0, 2, 2, 2, 2, 6, 6, 6, 6]):
            self.assertFalse(gov.tagging_step(vec, total, 10), vec)

    def test_a_busy_period_for_every_skill_is_not_a_step(self):
        self.assertFalse(gov.tagging_step([0, 0, 20, 20, 20, 20, 60, 60, 60, 60], [1000] * 6 + [3000] * 4, 10))

    def skills(self, today, **kw):
        weeks = lm.flow_weeks(today)
        c = len(weeks) - 1
        sk = [(w, "india", "mid", "python", 200) for w in weeks] + \
             [(w, "india", "mid", "safe", 200 if i >= c - 3 else 40) for i, w in enumerate(weeks)] + \
             [(w, "india", "mid", "sql", 100 + 4 * i) for i, w in enumerate(weeks)]
        ctx = build([job(i, f"E{i}", skills=["python", "safe", "sql", "rare"], loc="mysuru") for i in range(20)])
        with mock.patch.object(lm, "get_flow", return_value=lm.Flow(weeks, [(w, "india", "x", "mid", "", "mid", 50) for w in weeks], sk)):
            r = lm.lm_skills(ctx, None, q(**kw))
        return r, {s["skill"]: (s["growth_4w"], s["growth_flag"]) for s in r["skills"]}

    def test_flags_and_scope(self):
        r, s = self.skills(dt.date(2026, 12, 25), state="in-ka")
        self.assertEqual(s["safe"], (None, "tagging_step"))
        self.assertEqual(s["rare"], (None, "thin_base"))
        self.assertGreater(s["sql"][0], 0)
        self.assertEqual((r["growth_scope"]["country"], r["growth_scope"]["level"]), (["india"], []))    # not the state's

    def test_a_bulk_retag_in_the_window_withholds_every_skill(self):
        _r, s = self.skills(dt.date(2026, 11, 4), country="india")          # 13 and 14 October are inside
        self.assertEqual({f for _g, f in s.values()}, {"tagging_step", "thin_base"})

    def test_a_heatmap_cell_is_the_postings_behind_it(self):
        ctx = build([job(i, f"E{i % 7}", loc=["mysuru", "bengaluru"][i % 2], cat=["finance/x", "legal/y"][i % 3 == 0], edu="diploma",
                         rt="junior", yoe=0) for i in range(60)])
        f = dict(region="state:in-ka", level="entry", education="diploma")
        for cell in lm.lm_breakdown(ctx, None, q(by="category,city", **f))["rows"]:
            cat, city = cell["keys"]
            self.assertEqual(lm.lm_breakdown(ctx, None, q(by="company", category=cat, city=city, **f))["total"], cell["roles"])


class Coverage(unittest.TestCase):
    def test_what_is_known(self):
        rows = [job(i, f"E{i % 4}", loc="karnataka, india" if i % 2 else "mysuru", yoe=None if i % 2 else 3,
                    edu="unspecified" if i < 5 else "bachelors") for i in range(1, 11)]
        r = gov.lm_coverage(build(rows, hq_us(["E1"])), None, q(state="in-ka"))
        k = {x["key"]: x["roles"] for x in r["known"]}
        self.assertEqual((k["state"], k["city"], k["function"], k["pay"], k["yoe"], k["education"]), (10, 5, 10, 0, 5, 6))
        self.assertEqual(k["hq"], 3)
        self.assertEqual((r["total"], r["region"]["label"], len(r["largest"])), (10, "Karnataka", 4))
        self.assertTrue(r["breaks"])
        self.assertIsNone(r["boards"])

    def test_state_is_not_offered_where_we_have_no_states(self):
        r = gov.lm_coverage(build([job(1, "E", scope="uk", loc="london")]), None, q(country="uk"))
        self.assertNotIn("state", {x["key"] for x in r["known"]})


if __name__ == "__main__":
    unittest.main()
