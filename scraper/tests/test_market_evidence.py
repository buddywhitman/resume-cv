"""No statement about our conduct without the setting it is printed from or a test that fails when it stops being true (#873)."""
import datetime as dt
import importlib
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import market_evidence as V  # noqa: E402


class Provenance(unittest.TestCase):
    def test_each_statement_has_a_setting_or_a_test_that_exists(self):
        p = V.provenance()
        self.assertTrue(p["owner"] and dt.date.fromisoformat(p["reviewed"]))
        for s in p["statements"]:
            with self.subTest(s["id"]):
                self.assertTrue(s["setting"] or s["test"])
                self.assertEqual("{value}" in dict((x[0], x[1]) for x in V.STATEMENTS)[s["id"]], bool(s["setting"]))
                if s["setting"]:
                    self.assertIn(s["value"], s["text"])
                if s["test"]:
                    mod, cls, name = s["test"].rsplit(".", 2)
                    self.assertTrue(callable(getattr(getattr(importlib.import_module(mod), cls), name)))

    def test_the_printed_value_is_the_one_in_use(self):
        import crawl_policy
        was, crawl_policy.HOST_CONCURRENCY = crawl_policy.HOST_CONCURRENCY, 77
        try:
            self.assertIn("77", next(s["text"] for s in V.provenance()["statements"] if s["id"] == "load"))
        finally:
            crawl_policy.HOST_CONCURRENCY = was

    def test_a_pasted_symbol(self):
        for text, want in (("NVDA US Equity", "NVDA"), ("INFY IN", "INFY"), ("RELIANCE.NS", "RELIANCE"), ("NSE:TCS", "TCS"), ("T:AAPL", "AAPL"), ("barc", "BARC.L"), ("zzzz", None)):
            self.assertEqual(V._symbol(text)[0], want, text)


if __name__ == "__main__":
    unittest.main()
