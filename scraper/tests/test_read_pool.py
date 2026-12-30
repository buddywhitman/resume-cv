"""Reads go to the replica while it keeps up and to the primary otherwise (read_pool.py). The unit tests use a stand-in; with
REPLICA_TEST_URL set to a streaming copy of DATABASE_URL the last one uses a real pair."""
import os
import sys
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import read_pool
from db_ready import dsn


class Conn:
    closed = 0

    def __init__(self, lag):
        self.lag = lag

    def cursor(self):
        return self

    def execute(self, sql, params=None):
        if isinstance(self.lag, Exception):
            raise self.lag

    def fetchone(self):
        return (self.lag,)

    def rollback(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class Pool:
    def __init__(self, lag=0.0):
        self.lag, self.out, self.shut = lag, 0, False

    def getconn(self, *a, **kw):
        self.out += 1
        return Conn(self.lag)

    def putconn(self, conn, *a, **kw):
        self.out -= 1

    def closeall(self):
        self.shut = True


class Routing(unittest.TestCase):
    def pools(self, lag):
        primary, replica = Pool(), Pool(lag)
        rp = read_pool.ReadPool(primary, "postgresql://replica")
        rp._open = lambda: replica
        return rp, primary, replica

    def test_a_replica_that_keeps_up_answers_and_gets_its_connection_back(self):
        rp, primary, replica = self.pools(2.0)
        conn = rp.getconn()
        self.assertTrue(rp.is_replica(conn))
        self.assertEqual((primary.out, replica.out), (0, 1))
        rp.putconn(conn)
        self.assertEqual((primary.out, replica.out), (0, 0))

    def test_one_that_is_behind_is_left_alone_until_it_catches_up(self):
        rp, primary, replica = self.pools(read_pool.MAX_LAG_S + 1)
        rp.putconn(rp.getconn())
        self.assertFalse(rp.state["used"])
        replica.lag = 0.0
        self.assertFalse(rp.is_replica(rp.getconn()))              # asked again only after CHECK_S
        rp._until = 0
        self.assertTrue(rp.is_replica(rp.getconn()))

    def test_one_that_fails_is_dropped_and_nobody_notices(self):
        rp, primary, replica = self.pools(OSError("gone"))
        conn = rp.getconn()
        self.assertEqual((primary.out, replica.shut, rp.state["error"]), (1, True, "gone"))
        rp.putconn(conn)
        self.assertEqual(primary.out, 0)

    def test_without_one_everything_is_the_primary(self):
        import dashboard
        with mock.patch.object(read_pool, "DSN", ""):
            self.assertIs(dashboard.read_db(), dashboard.db_pool)

    def test_people_never_read_from_it(self):
        """What a person has just saved must be there when they look. Only these places may ask for read_db()."""
        import re
        src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "dashboard.py"), encoding="utf-8").read()
        users = set()
        for m in re.finditer(r"\bread_db\(\)", src):
            line = src[src.rfind("\n", 0, m.start()) + 1:src.find("\n", m.start())]
            if not line.startswith("def "):
                users.add(re.findall(r"^(?:    )?def (\w+)", src[:m.start()], re.M)[-1])
        self.assertEqual(sorted(users), [
            "_do_GET", "_handle_map_api", "_map_index", "_render_job_hub_fresh", "_warm_public_caches_once", "pool",
            "prewarm_hubs", "render_job_hub", "render_map_hub", "sitemap_xml", "start_feed_index"])


@unittest.skipUnless(dsn() and os.getenv("REPLICA_TEST_URL"), "needs a primary and a streaming replica")
class RealPair(unittest.TestCase):
    def test_a_real_replica(self):
        import psycopg2.pool
        primary = psycopg2.pool.ThreadedConnectionPool(1, 3, dsn())
        rp = read_pool.ReadPool(primary, os.environ["REPLICA_TEST_URL"])
        conn = rp.getconn()
        self.assertTrue(rp.is_replica(conn), rp.state)
        with conn.cursor() as cur:
            cur.execute("SELECT pg_is_in_recovery()")
            self.assertTrue(cur.fetchone()[0])
            with self.assertRaises(psycopg2.errors.ReadOnlySqlTransaction):
                cur.execute("CREATE TABLE nope (a int)")
        rp.putconn(conn)
        import feed_index
        conn = rp.getconn()                     # as the feed index leaves it after a build
        conn.set_session(readonly=True)
        feed_index._release_writable(rp, conn)
        again = rp.getconn()
        with again.cursor() as cur:
            cur.execute("SELECT 1")
        rp.putconn(again)
        w = primary.getconn()
        with w.cursor() as cur:
            cur.execute("SELECT pg_switch_wal()")
        w.commit()
        primary.putconn(w)
        time.sleep(0.5)
        rp._until = 0
        self.assertTrue(rp._check(), rp.state)


if __name__ == "__main__":
    unittest.main()
