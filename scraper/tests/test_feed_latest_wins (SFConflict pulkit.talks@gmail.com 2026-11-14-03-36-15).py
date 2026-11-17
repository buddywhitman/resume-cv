"""Feed builds: a newer request from the same person cancels the older one, and only
FEED_BUILD_CONCURRENCY build at once. No DB: the connection is a fake with cancel()."""
import os
import sys
import threading
import time
import unittest

os.environ.setdefault("SKIP_DB_POOL", "true")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import psycopg2.errors  # noqa: E402
import dashboard as D  # noqa: E402


class FakeConn:
    def __init__(self):
        self.cancelled = threading.Event()

    def cancel(self):
        self.cancelled.set()


class LatestWins(unittest.TestCase):
    def test_a_newer_build_cancels_the_running_one(self):
        old, new = FakeConn(), FakeConn()
        started, outcome = threading.Event(), {}

        def first():
            try:
                with D._feed_build("user_a", old):
                    started.set()
                    # Stands in for the running SQL: it raises once the server cancels it.
                    if old.cancelled.wait(5):
                        raise psycopg2.errors.QueryCanceled("canceling statement due to user request")
            except D.FeedSuperseded:
                outcome["first"] = "superseded"

        t = threading.Thread(target=first)
        t.start()
        started.wait(5)
        with D._feed_build("user_a", new):
            pass
        t.join(5)
        self.assertTrue(old.cancelled.is_set())
        self.assertEqual(outcome.get("first"), "superseded")

    def test_different_people_do_not_cancel_each_other(self):
        a, b = FakeConn(), FakeConn()
        with D._feed_build("user_a2", a):
            with D._feed_build("user_b2", b):
                pass
        self.assertFalse(a.cancelled.is_set())

    def test_a_real_failure_is_not_reported_as_superseded(self):
        with self.assertRaises(ValueError):
            with D._feed_build("user_c", FakeConn()):
                raise ValueError("boom")

    def test_slots_are_released(self):
        for _ in range(D.FEED_BUILD_CONCURRENCY * 3):
            with D._feed_build("user_d", FakeConn()):
                pass
        # Every slot is free again: acquiring all of them must not block.
        got = [D._feed_slots.acquire(timeout=0.1) for _ in range(D.FEED_BUILD_CONCURRENCY)]
        for g in got:
            if g:
                D._feed_slots.release()
        self.assertTrue(all(got))


if __name__ == "__main__":
    unittest.main()
