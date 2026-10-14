import unittest

import signals


class _Cur:
    def __init__(self, results):
        self.results = list(results)
        self.sql = []
        self.description = None
        self._rows = []

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, sql, params=None):
        self.sql.append(sql)
        cols, rows = self.results.pop(0)
        self.description = [(c,) for c in cols]
        self._rows = rows

    def fetchall(self):
        return self._rows


class _Conn:
    def __init__(self, results):
        self.cur = _Cur(results)

    def cursor(self):
        return self.cur


class TestPostingFlowCompany(unittest.TestCase):
    def test_company_match_is_case_insensitive(self):
        conn = _Conn([(["week", "posted"], [("2026-10-05", 4)])])
        out = signals.posting_flow(conn, company="stripe", weeks=4)
        self.assertIn("lower(company) = lower(", conn.cur.sql[0])
        self.assertEqual(out["series"][0]["posted"], 4)
        self.assertNotIn("note", out)

    def test_empty_series_names_the_closest_stored_companies(self):
        conn = _Conn([(["week", "posted"], []),
                      (["company", "n"], [("Stripe, Inc.", 120)])])
        out = signals.posting_flow(conn, company="Stripe", weeks=4)
        self.assertEqual(out["closest_companies"], ["Stripe, Inc."])
        self.assertIn("Stripe, Inc.", out["note"])
    def test_existing_company_without_dates_is_not_reported_as_unknown(self):
        conn = _Conn([(["week", "posted"], []),
                      (["company", "n"], [("NVIDIA", 12)])])
        out = signals.posting_flow(conn, company="nvidia", weeks=4)
        self.assertIn("no postings with a stated posted date", out["note"].lower())
        self.assertNotIn("exact company name", out["note"])


if __name__ == "__main__":
    unittest.main()


class TestCompanyProfileShares(unittest.TestCase):
    def test_profile_has_comparable_shares(self):
        class Cur:
            def __init__(self):
                self.q = 0
                self.description = None
                self.rowcount = 1
                self._rows = []
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def execute(self, sql, params=None):
                self.q += 1
                if "COUNT(DISTINCT COALESCE" in sql:
                    self.description = [("open_roles",), ("distinct_locations",), ("avg_days_open",)]
                    self._rows = [(200, 5, 10)]
                elif "AS seniority" in sql:
                    self.description = [("seniority",), ("n",)]
                    self._rows = [("senior", 50), ("mid", 150)]
                elif "AS function" in sql:
                    self.description = [("function",), ("n",)]
                    self._rows = [("engineering", 120), ("operations", 20)]
                else:
                    self.description = [("a",), ("n",)]
                    self._rows = []
            def fetchall(self): return self._rows
        class Conn:
            def cursor(self): return Cur()
        out = signals.company_profile(Conn(), "Acme")
        self.assertEqual(out["function_mix_pct"]["engineering"], 60.0)
        self.assertEqual(out["function_mix_pct"]["operations"], 10.0)
        self.assertEqual(out["seniority_mix_pct"]["senior"], 25.0)
