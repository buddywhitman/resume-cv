"""Applying the jobs schema never holds the site up: an unchanged one is not run, and a changed one waits for its
lock a moment at a time, so reads that come after it are served (db_schema.apply_jobs_schema). Needs Postgres."""
import logging
import os
import sys
import threading
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import db_schema

from db_ready import dsn  # noqa: E402

DSN = dsn()
LOG = logging.getLogger("test")


@unittest.skipUnless(DSN, "needs DATABASE_URL")
class SchemaLocks(unittest.TestCase):
    def setUp(self):
        import psycopg2
        self.conns = [psycopg2.connect(DSN) for _ in range(3)]
        self.ddl, self.long, self.reader = self.conns
        db_schema.apply_jobs_schema(self.ddl, LOG)

    def tearDown(self):
        for c in self.conns:
            c.close()

    def _forget(self):
        with self.ddl.cursor() as cur:
            cur.execute("UPDATE schema_meta SET value = 'older' WHERE key = 'jobs_schema'")
        self.ddl.commit()

    def _hold(self):
        with self.long.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM jobs")        # left open, like a scrape or an export

    def test_an_unchanged_schema_takes_no_lock(self):
        self._hold()
        t = time.time()
        self.assertFalse(db_schema.apply_jobs_schema(self.ddl, LOG))
        self.assertLess(time.time() - t, 1)

    def test_readers_are_served_while_a_changed_one_waits(self):
        self._forget()
        self._hold()
        done = []
        th = threading.Thread(target=lambda: done.append(db_schema.apply_jobs_schema(self.ddl, LOG, wait="300ms", pause=0.3)))
        th.start()
        waits = []
        for _ in range(12):
            t = time.time()
            with self.reader.cursor() as cur:
                cur.execute("SELECT 1 FROM jobs LIMIT 1")
            self.reader.rollback()
            waits.append(time.time() - t)
            time.sleep(0.15)
        self.assertEqual(done, [])                          # it is still waiting, and nobody else is
        self.assertLess(max(waits), 1.5, waits)
        self.long.rollback()
        th.join(20)
        self.assertEqual(done, [True])

    def test_it_gives_up_with_an_error_and_a_usable_connection(self):
        import psycopg2
        self._forget()
        self._hold()
        self.ddl.autocommit = True                          # as the scraper's is
        with self.assertRaises(psycopg2.errors.LockNotAvailable):
            db_schema.apply_jobs_schema(self.ddl, LOG, tries=2, wait="100ms", pause=0.1)
        self.assertTrue(self.ddl.autocommit)
        self.long.rollback()
        self.assertTrue(db_schema.apply_jobs_schema(self.ddl, LOG))
        with self.ddl.cursor() as cur:
            cur.execute("SHOW lock_timeout")
            self.assertEqual(cur.fetchone()[0], "0")


if __name__ == "__main__":
    unittest.main()
