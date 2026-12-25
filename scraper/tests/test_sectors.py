"""Sector/industry classification: sourced first, then a listed parent's, then labelled
inference that never passes for a classification."""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import entities as E  # noqa: E402
import intel  # noqa: E402

GICS = {"Communication Services", "Consumer Discretionary", "Consumer Staples", "Energy",
        "Financials", "Health Care", "Industrials", "Information Technology", "Materials",
        "Real Estate", "Utilities"}


class TestSourcedFile(unittest.TestCase):
    def test_every_sourced_row_is_a_gics_sector_for_a_symbol_we_know(self):
        self.assertGreater(len(E.SECTORS), 500)
        for sym, x in E.SECTORS.items():
            self.assertIn(sym, E.SYMBOLS, sym)                 # no orphan symbols
            self.assertIn(x["sector"], GICS, sym)
            self.assertIn(x["scheme"], ("GICS", "ICB", "NSE", "index"), sym)
            self.assertTrue(x["source"], sym)

    def test_known_issuers(self):
        self.assertEqual(E.SECTORS["NVDA"]["sector"], "Information Technology")
        self.assertEqual(E.SECTORS["JPM"]["sector"], "Financials")
        self.assertEqual(E.SECTORS["HAL.US"]["sector"], "Energy")    # Halliburton, not HAL (NSE)


class TestSectorFor(unittest.TestCase):
    def test_sourced_beats_every_rule(self):
        r = E.resolve("NVIDIA")
        self.assertEqual(E.sector_for(r, "NVIDIA Bank Hospital")[2], "GICS")

    def test_name_rules_are_labelled_inferred(self):
        for name, sector in (("Apollo Hospitals", "Health Care"), ("Stanford University", "Education & Research"),
                             ("First Citizens Bancorp Unlisted", "Financials"),
                             ("Nangia & Co LLP", "Industrials"), ("BSA & Associates LLP", "Industrials"),
                             ("Kirkland Attorneys", "Industrials")):
            got = E.sector_for(E.resolve(name), name)
            self.assertEqual(got[0], sector, name)
            self.assertEqual(got[2], "inferred:name", name)

    def test_ambiguous_words_do_not_classify(self):
        for name in ("Health Catalyst", "Acme Energy Software", "Bright Consulting",
                     "Myxpresso Events Llp", "Techtivity Enterprise Solutions LLP"):   # Indian LLPs
            self.assertEqual(E.sector_for(E.resolve(name), name), (None, None, None), name)

    def test_role_rule_needs_volume_and_dominance(self):
        r = E.resolve("Zeta Labs Q")
        self.assertEqual(E.sector_for(r, "Zeta Labs Q", {"life_sciences": 30, "tech": 5})[2], "inferred:roles")
        self.assertIsNone(E.sector_for(r, "Zeta Labs Q", {"life_sciences": 10})[0])          # too few
        self.assertIsNone(E.sector_for(r, "Zeta Labs Q", {"life_sciences": 30, "tech": 30})[0])  # not dominant
        self.assertIsNone(E.sector_for(r, "Zeta Labs Q", {"finance": 90})[0])   # finance roles != a bank

    def test_schema_adds_the_columns(self):
        for c in ("sector", "industry", "sector_source"):
            self.assertIn(f"ADD COLUMN IF NOT EXISTS {c} TEXT", E.SCHEMA_SQL)


class _Conn:
    def __init__(self, rows):
        self.rows, self.sql = rows, []

    def cursor(self):
        conn = self

        class C:
            def __enter__(s): return s
            def __exit__(s, *a): return False
            def execute(s, sql, args=None): conn.sql.append((sql, args))
            def fetchall(s): return conn.rows
        return C()


class TestSectorEntities(unittest.TestCase):
    def test_sector_key_resolves_and_counts_sources(self):
        c = _Conn([("A", "GICS"), ("B", "inferred:name")])
        e = intel.resolve_entity(c, "S:Financials")
        self.assertEqual(e["companies"], ["A", "B"])
        self.assertEqual(e["classification"], {"sourced": 1, "inferred": 1})
        self.assertNotIn("NOT LIKE", c.sql[0][0])

    def test_sourced_suffix_filters_inferred_in_sql(self):
        c = _Conn([("A", "GICS")])
        intel.resolve_entity(c, "S:Financials|sourced")
        self.assertIn("NOT LIKE 'inferred:%%'", c.sql[0][0])
        self.assertEqual(c.sql[0][1], ("Financials",))

    def test_industry_key_uses_the_industry_column(self):
        c = _Conn([("A", "GICS")])
        intel.resolve_entity(c, "I:Semiconductors")
        self.assertIn("lower(industry)", c.sql[0][0])

    def test_movers_accepts_sector_grouping(self):
        with self.assertRaises(ValueError):
            intel.movers(_Conn([]), kind="total", group="galaxy")

    def test_point_to_point_changes_leave_out_repaired_boards(self):
        """Cushman & Wakefield went 11 -> 2,006 roles when its board was repaired on
        2026-11-12; counted, Real Estate read +54% in a week."""
        import datetime as dt
        from unittest import mock
        d1, d7, dn = dt.date(2026, 11, 12), dt.date(2026, 11, 5), dt.date(2026, 10, 13)
        # Tickers go through hiring_signals.change, which has its own tests (test_one_change.py).
        for fn in (intel.sectors,):
            c = _Conn([])

            class Cur:
                def __enter__(s): return s
                def __exit__(s, *a): return False
                def execute(s, sql, args=None): c.sql.append((sql, args))
                def fetchone(s): return (d1,)
                def fetchall(s): return []
                description = []
            c.cursor = lambda: Cur()
            with mock.patch.object(intel, "_window_days", return_value=(d7, dn)),                  mock.patch.object(intel, "_new_board_companies",
                                   side_effect=lambda conn, a, b: ["Cushman & Wakefield"] if a == d7 else ["X"]):
                out = fn(c, days=30)
            sql, args = c.sql[-1]
            self.assertIn("company <> ALL(%(x7)s)", sql, fn.__name__)
            self.assertIn("company <> ALL(%(xn)s)", sql, fn.__name__)
            self.assertEqual(args["x7"], ["Cushman & Wakefield"])
            self.assertEqual(args["xn"], ["X"])
            self.assertEqual(out["excluded_coverage_events"], {"7d": 1, "30d": 1})

    def test_sectors_is_a_workspace_tab(self):
        self.assertIn("sectors", intel.TABS)


if __name__ == "__main__":
    unittest.main()
