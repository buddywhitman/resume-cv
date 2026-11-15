"""Firm size for listed issuers: market-cap and employee bands from a sourced file, never
guessed, reachable as M:/E: entities and as grouping levels."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import entities as E  # noqa: E402
import intel  # noqa: E402

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts",
                                "audits", "ticker_registry"))
import build_size as B  # noqa: E402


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


class TestFile(unittest.TestCase):
    def test_rows_are_known_symbols_with_valid_bands(self):
        self.assertGreater(len(E.SIZE), 600)
        for sym, z in E.SIZE.items():
            self.assertIn(sym, E.SYMBOLS, sym)
            if "market_cap_usd" in z:
                self.assertEqual(z["cap_band"], B.cap_band(z["market_cap_usd"]), sym)
                self.assertTrue(z["market_cap_as_of"], sym)
            if "employees" in z:
                self.assertEqual(z["employee_band"], B.employee_band(z["employees"]), sym)
            self.assertIn(z.get("cap_band"), E.CAP_BANDS + (None,), sym)

    def test_bands(self):
        self.assertEqual(B.cap_band(250e9), "mega")
        self.assertEqual(B.cap_band(10e9), "large")
        self.assertEqual(B.cap_band(1e9), "small")
        self.assertEqual(B.cap_band(10e6), "nano")
        self.assertEqual(B.employee_band(10), "1-10")
        self.assertEqual(B.employee_band(10001), "10,001+")
        self.assertIsNone(B.employee_band(0))

    def test_yahoo_symbols(self):
        self.assertEqual(B.yahoo("HAL", "HAL", "NSE"), "HAL.NS")
        self.assertEqual(B.yahoo("HAL.US", "HAL", "NYSE"), "HAL")
        self.assertEqual(B.yahoo("BRK.B", "BRK.B", "NYSE"), "BRK-B")
        self.assertEqual(B.yahoo("SIE.DE", "SIE", "XETRA"), "SIE.DE")


class TestEntities(unittest.TestCase):
    def test_cap_band_key(self):
        c = _Conn([("NVIDIA",)])
        e = intel.resolve_entity(c, "M:mega")
        self.assertEqual(e["companies"], ["NVIDIA"])
        self.assertIn("lower(cap_band)", c.sql[0][0])

    def test_employee_band_key(self):
        c = _Conn([("Acme",)])
        intel.resolve_entity(c, "E:10,001+")
        self.assertIn("lower(employee_band)", c.sql[0][0])
        self.assertEqual(c.sql[0][1], ("10,001+",))

    def test_levels_and_movers(self):
        self.assertEqual(intel.LEVEL_KEYS["cap_band"], "M:")
        with self.assertRaises(ValueError):
            intel.movers(_Conn([]), kind="total", group="galaxy")

    def test_schema(self):
        for c in ("market_cap_usd", "cap_band", "employees", "employee_band", "founded_year"):
            self.assertIn(f"ADD COLUMN IF NOT EXISTS {c}", E.SCHEMA_SQL)


if __name__ == "__main__":
    unittest.main()
