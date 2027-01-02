"""The ops console's "Refused or out of time" panel: which system turned us away, counted from what each read wrote down.
Needs Postgres (DATABASE_URL). Everything happens in one transaction that is rolled back."""
import os
import unittest

import psycopg2

import freshness

ROWS = [  # (status, error_message, degraded_reason)
    ("degraded", None, "workday page at offset 40 rate limited"),
    ("error", "Client error '429 Too Many Requests'", None),
    ("degraded", "workable page 3 returned 403", "workable page 3 returned 403"),
    ("degraded", None, "x: time limit near, the rest of the board was not read"),
    ("timeout", "", None),
    ("error", "no such board 14290", None),               # a number that only contains 429
    ("ok", "recovered after a 429", None),                # the read finished
]


@unittest.skipUnless(os.environ.get("DATABASE_URL"), "needs Postgres")
class SourcePressure(unittest.TestCase):
    def test_counts_refusals_and_slow_reads_once_each(self):
        conn = psycopg2.connect(os.environ["DATABASE_URL"])
        try:
            with conn.cursor() as cur:
                for i, (status, err, why) in enumerate(ROWS):
                    cur.execute("INSERT INTO target_health (target_id, scrape_method, last_run_at, status, error_message, degraded_reason)"
                                " VALUES (%s, 'test_vendor', NOW(), %s, %s, %s)", (f"pressure-{i}", status, err, why))
                cur.execute("INSERT INTO target_health (target_id, scrape_method, last_run_at, status, error_message)"
                            " VALUES ('pressure-old', 'test_vendor', NOW() - INTERVAL '5 days', 'error', '429')")
                cur.execute("INSERT INTO target_reads (target_id, status, duration_s, source_group) VALUES ('pressure-0', 'ok', 4, 'test_vendor'),"
                            " ('pressure-1', 'ok', 12, 'test_vendor'), ('pressure-2', 'ok', 212, 'test_vendor')")
                got = [r for r in freshness.pressure(cur, 500) if r["source"] == "test_vendor"]
        finally:
            conn.rollback()
            conn.close()
        self.assertEqual(got, [{"source": "test_vendor", "boards": 7, "refused": 3, "out_of_time": 2, "median_read_s": 12.0, "p95_read_s": 192.0}])


if __name__ == "__main__":
    unittest.main()
