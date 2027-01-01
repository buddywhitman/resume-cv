"""Reads leave the main database only while it is in trouble and the spare is there (read_pool.py). The unit tests use a stand-in; with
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
    def pools(self, lag=0.0):
        """A pool whose main database says what `self.trouble` holds, and a spare that is `lag` seconds behind."""
        self.trouble, self.opened = "", 0
        main, spare = Pool(), Pool(lag)
        rp = read_pool.ReadPool(main, "postgresql://spare", watch=False)
        rp._main_trouble = lambda: self.trouble

        def opened():
            self.opened += 1
            if isinstance(spare.lag, Exception):
                raise spare.lag
            return spare
        rp._open = opened
        return rp, main, spare

    def asked(self, rp):
        conn = rp.getconn()
        out = rp.is_replica(conn)
        rp.putconn(conn)
        return "spare" if out else "main"

    def test_while_the_main_database_answers_nobody_touches_the_spare(self):
        rp, main, spare = self.pools()
        for _ in range(5):
            rp.check()
        self.assertEqual((self.asked(rp), self.opened, rp.state["main"]), ("main", 0, "ok"))

    def test_trouble_moves_reads_and_three_good_answers_bring_them_back(self):
        rp, main, spare = self.pools(30)
        self.trouble = "locked or overloaded"
        rp.check()
        self.assertEqual((self.asked(rp), rp.state["used"], rp.state["lag_s"]), ("spare", True, 30))
        self.trouble, where = "", []
        for _ in range(3):
            rp.check()
            where.append(self.asked(rp))
        self.assertEqual((where, main.out, spare.out, spare.shut), (["spare", "spare", "main"], 0, 0, True))

    def test_a_laptop_that_is_off_or_far_behind_changes_nothing(self):
        for lag, says in ((OSError("connection refused"), "connection refused"), (read_pool.MAX_LAG_S + 1, "too far behind")):
            rp, main, spare = self.pools(lag)
            self.trouble = "slow"
            rp.check()
            self.assertEqual((self.asked(rp), rp.state["used"], rp.state["spare"]), ("main", False, says))

    def test_a_laptop_switched_off_while_in_use_is_left_at_once(self):
        rp, main, spare = self.pools()
        self.trouble = "slow"
        rp.check()
        conn = rp.getconn()
        self.assertTrue(rp.is_replica(conn))
        spare.lag = OSError("gone")
        rp.check()
        self.assertEqual(self.asked(rp), "main")
        rp.putconn(conn)                                    # borrowed before it went: no error for whoever holds it

    def test_without_a_spare_everything_is_the_main_pool(self):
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
            "_do_GET", "_fetch_listed", "_handle_map_api", "_hub_data_from_db", "_map_index", "_warm_public_caches_once", "job_hub_spec", "pool",
            "prewarm_hubs", "render_job_hub", "render_map_hub", "sitemap_xml", "start_feed_index"])


@unittest.skipUnless(dsn() and os.getenv("REPLICA_TEST_URL"), "needs a primary and a streaming replica")
class RealPair(unittest.TestCase):
    def setUp(self):
        import psycopg2.pool
        self.main = psycopg2.pool.ThreadedConnectionPool(1, 3, dsn())
        self.rp = read_pool.ReadPool(self.main, os.environ["REPLICA_TEST_URL"], primary_dsn=dsn(), watch=False)

    def test_a_locked_table_moves_reads_and_its_release_brings_them_back(self):
        import psycopg2
        import feed_index
        self.assertFalse(self.rp.check(), self.rp.state)
        locker = psycopg2.connect(dsn())
        locker.cursor().execute("LOCK TABLE jobs IN ACCESS EXCLUSIVE MODE")
        t0 = time.time()
        self.assertTrue(self.rp.check(), self.rp.state)
        self.assertLess(time.time() - t0, 4)
        conn = self.rp.getconn()
        with conn.cursor() as cur:
            cur.execute("SELECT pg_is_in_recovery(), (SELECT COUNT(*) >= 0 FROM jobs)")      # the table the lock is on
            self.assertEqual(cur.fetchone(), (True, True))
            with self.assertRaises(psycopg2.errors.ReadOnlySqlTransaction):
                cur.execute("CREATE TABLE nope (a int)")
        conn.rollback()
        conn.set_session(readonly=True)                     # as the feed index leaves it after a build
        feed_index._release_writable(self.rp, conn)
        again = self.rp.getconn()
        with again.cursor() as cur:
            cur.execute("SELECT 1")
        self.rp.putconn(again)
        locker.rollback()
        self.assertEqual([self.rp.check() for _ in range(3)], [True, True, False])

    def test_a_main_database_that_is_gone(self):
        self.rp.primary_dsn = "postgresql://postgres@localhost:1/none"
        self.assertTrue(self.rp.check(), self.rp.state)


if __name__ == "__main__":
    unittest.main()
