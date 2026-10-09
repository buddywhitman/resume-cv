"""A request that raises must not walk off with its database connection.

Nearly every handler in dashboard.py borrows with `conn = db_pool.getconn()` and returns
it with a `putconn` placed *after* the work, inside the same `try`. Any exception in
between skips the return. `maxconn` is 30 and psycopg2's ThreadedConnectionPool *raises*
"connection pool exhausted" rather than queueing, so thirty such exceptions over the
process lifetime permanently wedge the site. Low traffic hides it - production sits at
four connections - and a launch spike is exactly when exceptions get common.

_LeakProofPool tracks what each request thread borrowed and hands it back at the end of
the request. These tests pin that, without needing a real database.
"""
import sys
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))


class _FakeConn:
    def __init__(self):
        self.closed = False
        self.rolled_back = False

    def rollback(self):
        self.rolled_back = True


class _FakePool:
    """Stands in for psycopg2's ThreadedConnectionPool, including its refusal to queue."""

    def __init__(self, maxconn=3):
        self.maxconn = maxconn
        self.out = set()
        self.closed_conns = []

    def getconn(self):
        if len(self.out) >= self.maxconn:
            raise RuntimeError("connection pool exhausted")
        c = _FakeConn()
        self.out.add(c)
        return c

    def putconn(self, conn, close=False):
        self.out.discard(conn)
        if close:
            self.closed_conns.append(conn)


def _pool():
    import dashboard
    return dashboard._LeakProofPool(_FakePool())


class TestLeakProofPool(unittest.TestCase):
    def test_normal_borrow_and_return_is_unchanged(self):
        p = _pool()
        c = p.getconn()
        p.putconn(c)
        self.assertEqual(len(p._pool.out), 0)
        self.assertEqual(p.release_thread(), 0, "nothing left to release")

    def test_connection_abandoned_by_an_exception_is_reclaimed(self):
        p = _pool()
        try:
            conn = p.getconn()
            raise ValueError("handler blew up before putconn")
        except ValueError:
            pass
        self.assertEqual(len(p._pool.out), 1, "leaked, as the old code would")
        self.assertEqual(p.release_thread(), 1)
        self.assertEqual(len(p._pool.out), 0, "reclaimed at end of request")

    def test_reclaimed_connection_is_rolled_back_first(self):
        """A connection abandoned mid-exception can be sitting in a failed transaction.
        Returning it dirty makes the *next* borrower fail with 'current transaction is
        aborted' - turning one broken request into a cascade."""
        p = _pool()
        conn = p.getconn()
        p.release_thread()
        self.assertTrue(conn.rolled_back)

    def test_the_pool_cannot_be_exhausted_by_repeated_failures(self):
        """The actual failure this exists to prevent: enough failing requests to use up
        every slot, after which the site is down until someone restarts it."""
        p = _pool()
        for _ in range(20):          # far more than maxconn=3
            try:
                p.getconn()
                raise RuntimeError("boom")
            except RuntimeError:
                pass
            p.release_thread()       # what the request wrapper does in its finally
        self.assertEqual(len(p._pool.out), 0)
        p.getconn()                  # still serviceable

    def test_a_connection_killed_by_a_server_restart_is_never_handed_out(self):
        """After a Postgres restart every pooled connection is dead but still reads
        closed == 0; poll() raising is the tell. getconn must discard it and hand out
        a live one instead of failing the caller's request."""
        class Dead(_FakeConn):
            def poll(self):
                raise RuntimeError("server closed the connection unexpectedly")

            def close(self):
                self.closed = 2

        fake = _FakePool()
        made = []

        def getconn():
            c = Dead() if not made else _FakeConn()
            made.append(c)
            fake.out.add(c)
            return c
        fake.getconn = getconn
        import dashboard
        p = dashboard._LeakProofPool(fake)
        c = p.getconn()
        self.assertIsNot(c, made[0])
        self.assertIn(made[0], fake.closed_conns)
        self.assertNotIn(made[0], fake.out)

    def test_tracking_is_per_thread(self):
        """One request's cleanup must never hand back a connection another thread is
        still using - that would be far worse than the leak."""
        p = _pool()
        mine = p.getconn()
        seen = {}

        def other():
            theirs = p.getconn()
            seen["released"] = p.release_thread()
            seen["theirs"] = theirs

        t = threading.Thread(target=other)
        t.start()
        t.join()

        self.assertEqual(seen["released"], 1, "released only its own")
        self.assertIn(mine, p._pool.out, "this thread's connection untouched")

    def test_unknown_attributes_pass_through_to_the_real_pool(self):
        p = _pool()
        self.assertEqual(p.maxconn, 3)


class TestHandlersAreWrapped(unittest.TestCase):
    def test_do_get_and_do_post_release_in_a_finally(self):
        """The wrapper is the whole mechanism - if a future edit renames the inner
        handlers back, the tracking above still runs but nothing ever calls it."""
        src = (Path(__file__).parent.parent / "dashboard.py").read_text(encoding="utf-8")
        for verb in ("GET", "POST"):
            self.assertIn(f"def do_{verb}(self):", src)
            self.assertIn(f"def _do_{verb}(self):", src)
        self.assertIn("self._release_pool()", src)
        self.assertIn("db_pool.release_thread()", src)


if __name__ == "__main__":
    unittest.main()
