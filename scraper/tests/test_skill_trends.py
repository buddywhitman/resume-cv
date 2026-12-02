"""Emerging/declining skills and vendor share within a category (intel.skill_trends).

Every reading is a share of all skill mentions on employers read on both days, measured no
earlier than the last tagging break, so a description re-read never shows up as demand.
"""
import datetime as dt
import os
import re
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import intel  # noqa: E402

D0, PREV, D1 = dt.date(2026, 10, 1), dt.date(2026, 10, 30), dt.date(2026, 10, 31)
ROWS = [(False, "python", 100), (True, "python", 150),
        (False, "sql", 100), (True, "sql", 50),
        (True, "rust", 40),
        (False, "snowflake", 30), (True, "snowflake", 20),
        (False, "databricks", 10), (True, "databricks", 30)]


class _Conn:
    def __init__(self, rows=ROWS, known=("rust",)):
        self.rows, self.sql, self.known = rows, [], known

    def cursor(self):
        conn = self

        class C:
            def __enter__(s): return s
            def __exit__(s, *a): return False

            def execute(s, sql, args=None):
                conn.sql.append((sql, args))
                s.last = sql

            def fetchone(s):
                if "MIN(snapshot_date)" in s.last:
                    return (D0,)
                if "snapshot_date < %s" in s.last:
                    return (PREV,)
                return (D1,)

            def fetchall(s):
                if "jsonb_object_keys" in s.last:       # skills the panel knew at the base
                    return [(k,) for k in conn.known]
                return conn.rows
        return C()


def _run(breaks=(), known=("rust",), rows=ROWS, **kw):
    intel._BREAKS_MEMO.clear()
    with mock.patch.object(intel, "_total_mentions", return_value={}), \
         mock.patch.object(intel, "series", return_value={"series": []}), \
         mock.patch.object(intel, "tagging_breaks", return_value=list(breaks)), \
         mock.patch.object(intel, "_new_board_companies", return_value=["NewCo"]):
        c = _Conn(rows=rows, known=known)
        return intel.skill_trends(c, **kw), c


class TestSkillTrends(unittest.TestCase):
    def test_emerging_declining_and_new(self):
        out, _ = _run(days=30, min_mentions=30)
        self.assertEqual(out["as_of"], D1.isoformat())
        self.assertEqual(out["since"], D0.isoformat())
        self.assertEqual([r["skill"] for r in out["emerging"]], ["python"])
        self.assertEqual([r["skill"] for r in out["declining"]], ["sql"])
        self.assertEqual([r["skill"] for r in out["new"]], ["rust"])
        self.assertEqual(out["excluded_new_boards"], 1)
        self.assertIsNone(out["warning"])

    def test_shares_are_of_all_mentions(self):
        out, _ = _run(min_mentions=1)
        py = next(r for r in out["emerging"] if r["skill"] == "python")
        # then: 100 of 240 mentions; now: 150 of 290
        self.assertAlmostEqual(py["share_then_pct"], 100 * 100 / 240, places=2)
        self.assertAlmostEqual(py["share_now_pct"], 100 * 150 / 290, places=2)
        self.assertEqual(py["share_index"], round(100 * (150 / 290) / (100 / 240), 1))

    def test_min_mentions_hides_thin_skills(self):
        out, _ = _run(min_mentions=60)
        names = {r["skill"] for k in ("emerging", "declining", "new") for r in out[k]}
        self.assertNotIn("snowflake", names)
        self.assertNotIn("rust", names)

    def test_new_boards_are_excluded_in_sql(self):
        _, c = _run()
        sql, args = [x for x in c.sql if "INTERSECT" in x[0]][0]
        self.assertIn("company <> ALL(%(excl)s)", sql)
        self.assertIn("INTERSECT", sql)                       # same employers on both days
        self.assertEqual(args["excl"], ["NewCo"])

    def test_base_day_never_precedes_a_tagging_break(self):
        brk = "2026-10-20"
        _, c = _run(breaks=[brk], days=30)
        floor_args = [a for s, a in c.sql if "MIN(snapshot_date)" in s][0]
        self.assertEqual(floor_args[0], dt.date.fromisoformat(brk))

    def test_a_break_on_the_newest_day_holds_the_window_back(self):
        out, c = _run(breaks=[D1.isoformat()])
        self.assertEqual(out["as_of"], PREV.isoformat())
        self.assertIn(D1.isoformat(), out["warning"])
        self.assertEqual([a for s_, a in c.sql if "INTERSECT" in s_][0]["d1"], PREV)

    def test_a_word_the_tagger_just_learned_is_not_new_demand(self):
        out, _ = _run(known=())
        self.assertEqual(out["new"], [])
        self.assertEqual(out["vocabulary_added"], ["rust"])

    def test_a_learned_word_does_not_dilute_older_skills(self):
        with_vocab, _ = _run(known=(), min_mentions=1)
        without, _ = _run(rows=[r for r in ROWS if r[1] != "rust"], min_mentions=1)
        pick = lambda o: {r["skill"]: r["share_now_pct"] for r in o["emerging"] + o["declining"]}
        self.assertEqual(pick(with_vocab), pick(without))

    def test_known_retag_days_bound_the_base(self):
        _, c = _run(days=90)
        floor_args = [a for s, a in c.sql if "MIN(snapshot_date)" in s][0]
        self.assertGreaterEqual(floor_args[0].isoformat(), max(intel.RETAG_DAYS))

    def test_consecutive_break_days_step_back_past_all_of_them(self):
        out, _ = _run(breaks=[PREV.isoformat(), D1.isoformat()])
        # the fake answers PREV for "the day before" once more; PREV is a break too, and the
        # fake has no earlier day, so the loop must stop rather than spin
        self.assertIn(D1.isoformat(), out["warning"])

    def test_vendor_category_filters_members_and_returns_vendors(self):
        out, c = _run(category="data_platform")
        sql, args = [x for x in c.sql if "INTERSECT" in x[0]][0]
        self.assertIn("t.k = ANY(%(members)s)", sql)
        self.assertIn("snowflake", args["members"])
        self.assertEqual(out["category"], "data_platform")
        self.assertIn("vendors", out)
        self.assertNotIn("emerging", out)

    def test_unknown_category_is_a_400(self):
        with self.assertRaises(ValueError):
            _run(category="no_such_category")

    def test_breaks_are_memoised_per_scope_and_snapshot(self):
        intel._BREAKS_MEMO.clear()
        calls = []
        with mock.patch.object(intel, "_total_mentions", side_effect=lambda *a: calls.append(1) or {}), \
             mock.patch.object(intel, "series", return_value={"series": []}), \
             mock.patch.object(intel, "tagging_breaks", return_value=[]):
            c = _Conn()
            intel._breaks_for(c, None, 30)
            intel._breaks_for(c, None, 30)
            intel._breaks_for(c, ["Acme"], 30)
        self.assertEqual(len(calls), 2)

    def test_the_tab_defaults_are_warmed(self):
        """A warm key must equal what the browser sends, or the first analyst pays ~80 s."""
        here = os.path.dirname(__file__)
        src = open(os.path.join(here, "..", "dashboard.py"), encoding="utf-8").read()
        tpl = open(os.path.join(here, "..", "dashboard_template.html"), encoding="utf-8").read()
        self.assertIn('("skill_trends", {"days": ["30"], "min_mentions": ["30"], "limit": ["40"]})', src)
        self.assertIn('scopeParams({ min_mentions: $("iaSkMin").value, limit: 40 })', tpl)
        self.assertIn('$("iaSkMin").value = "30";', tpl)
        self.assertIn('("skill_trends", {"days": ["30"], "category": ["data_platform"]})', src)

    def test_the_workspace_has_the_tabs(self):
        for t in ("skills", "data"):
            self.assertIn(t, intel.TABS)
        tpl = open(os.path.join(os.path.dirname(__file__), "..", "dashboard_template.html"),
                   encoding="utf-8").read()
        nav = re.search(r"var IA_TABS = (\[.*?\]\]);", tpl, re.S).group(1)
        for t in [t for t in intel.TABS if t not in intel.PERSONA_TAB_IDS]:
            self.assertIn(f'["{t}"', nav, t)


if __name__ == "__main__":
    unittest.main()
