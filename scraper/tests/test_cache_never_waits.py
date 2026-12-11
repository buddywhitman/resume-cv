"""Answers every visitor needs are never rebuilt on their request after the first build, and
an intel answer someone waited for outlives a restart (2026-12-11: /api/domains 4-13 s at each
cache expiry; per-company intel views 60-115 s again after every restart)."""
import os
import sys
import threading
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("ADMIN_PASSWORD", "test-admin-password")
os.environ.setdefault("SKIP_DB_POOL", "1")
import dashboard  # noqa: E402


class SwrTest(unittest.TestCase):
    def test_expired_answer_is_served_at_once_and_rebuilt_in_background(self):
        calls = []
        gate = threading.Event()

        def build():
            calls.append(1)
            if len(calls) > 1:
                gate.wait(5)            # a slow rebuild
            return {"n": len(calls)}
        key = "t-swr-%f" % time.time()
        self.assertEqual(dashboard._swr(key, 0.01, build), {"n": 1})
        time.sleep(0.05)
        t0 = time.time()
        self.assertEqual(dashboard._swr(key, 0.01, build), {"n": 1})   # stale, instantly
        self.assertLess(time.time() - t0, 0.5)
        gate.set()
        for _ in range(50):
            if dashboard._swr(key, 60, build) == {"n": 2}:
                break
            time.sleep(0.05)
        self.assertEqual(dashboard._swr(key, 60, build), {"n": 2})


class IntelStaleWindowTest(unittest.TestCase):
    def test_every_loaded_snapshot_can_be_served(self):
        self.assertLessEqual(dashboard.INTEL_SNAPSHOT_MAX_AGE_H * 3600, dashboard.INTEL_STALE_MAX_AGE)

    def test_opened_views_join_the_warm_pass(self):
        dashboard._intel_remember("lifecycle", {"entity": ["T:CVS"], "days": ["90"], "clerk_id": ["x"]})
        views = dashboard._intel_hot_views()
        self.assertIn(("lifecycle", {"entity": ["T:CVS"], "days": ["90"]}), views)


if __name__ == "__main__":
    unittest.main()
