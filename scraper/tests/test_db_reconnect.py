"""A Postgres restart mid-run must not silently stop every later write. DB-free."""
import os
import sys
import unittest
from unittest import mock

import psycopg2

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import scraper as S


def _conn(dead=False):
    c = mock.MagicMock()
    if dead:
        c.cursor.side_effect = psycopg2.OperationalError("server closed the connection")
    return c


def _db(conn):
    db = S.DB.__new__(S.DB)
    db.conn, db.dsn = conn, "postgresql://x/y"
    return db


class Reconnect(unittest.TestCase):
    def setUp(self):
        p = mock.patch.object(S.time, "sleep")
        p.start()
        self.addCleanup(p.stop)

    def test_live_connection_is_kept(self):
        c = _conn()
        with mock.patch.object(S.psycopg2, "connect") as connect:
            self.assertIs(_db(c).conn, c)
        connect.assert_not_called()

    def test_dead_connection_is_replaced_after_server_comes_back(self):
        fresh = _conn()
        down = psycopg2.OperationalError("the database system is starting up")
        with mock.patch.object(S.psycopg2, "connect", side_effect=[down, fresh]):
            self.assertIs(_db(_conn(dead=True)).conn, fresh)
        self.assertTrue(fresh.autocommit)

    def test_gives_up_and_writes_report_it(self):
        down = psycopg2.OperationalError("connection refused")
        with mock.patch.object(S.psycopg2, "connect", side_effect=down) as connect:
            db = _db(_conn(dead=True))
            self.assertEqual(db.touch_seen("t", ["fp"]), 0)
        self.assertTrue(db.refresh_failed)
        self.assertEqual(connect.call_count, len(S.DB.RECONNECT_WAITS))


if __name__ == "__main__":
    unittest.main()
