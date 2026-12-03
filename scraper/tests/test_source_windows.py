"""claim_source_window() enforces a platform's minimum interval between scraping attempts
in the database, so no kind of run -- cron, `--target`, a second run racing the first --
can scrape that platform again inside the window.

Needs a reachable Postgres (DATABASE_URL / .env), like the other DB-backed suites.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import scraper as S

PLATFORM = "test_window_platform_zz"


class TestSourceWindows(unittest.TestCase):
    def setUp(self):
        try:
            self.db = S.DB(os.getenv("DATABASE_URL", "postgresql://localhost/job_alerts"))
        except Exception as e:
            self.skipTest(f"no database configured: {e}")
        self._clear()

    def tearDown(self):
        self._clear()
        self.db.conn.close()

    def _clear(self):
        with self.db.conn.cursor() as cur:
            cur.execute("DELETE FROM source_windows WHERE platform = %s;", (PLATFORM,))

    def _age(self, hours):
        with self.db.conn.cursor() as cur:
            cur.execute("UPDATE source_windows SET last_attempt_at = NOW() - make_interval(secs => %s) "
                        "WHERE platform = %s;", (hours * 3600, PLATFORM))

    def test_first_run_takes_the_window_and_shares_it_with_its_own_targets(self):
        self.assertTrue(self.db.claim_source_window(PLATFORM, "run-a", 8))
        self.assertTrue(self.db.claim_source_window(PLATFORM, "run-a", 8))

    def test_another_run_inside_the_window_is_refused(self):
        self.assertTrue(self.db.claim_source_window(PLATFORM, "run-a", 8))
        self._age(7.9)
        self.assertFalse(self.db.claim_source_window(PLATFORM, "run-b", 8))

    def test_window_reopens_after_the_interval(self):
        self.assertTrue(self.db.claim_source_window(PLATFORM, "run-a", 8))
        self._age(8.01)
        self.assertTrue(self.db.claim_source_window(PLATFORM, "run-b", 8))
        # ...and now run-b holds it, so run-a is the one locked out.
        self.assertFalse(self.db.claim_source_window(PLATFORM, "run-a", 8))

    def test_fails_closed_when_the_check_cannot_run(self):
        # Since DB.conn reconnects after a dropped connection (#336), closing the connection
        # no longer makes the check impossible: the claim reconnected and won. Make the
        # database really unreachable: the live connection is gone and reconnecting fails.
        self.db.conn.close()
        self.db.dsn = "postgresql://127.0.0.1:1/unreachable"
        self.db.RECONNECT_WAITS = (0,)
        self.assertFalse(self.db.claim_source_window(PLATFORM, "run-a", 8))
        self.db = S.DB(os.getenv("DATABASE_URL", "postgresql://localhost/job_alerts"))


if __name__ == "__main__":
    unittest.main()
