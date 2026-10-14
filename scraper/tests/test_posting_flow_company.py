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
