import inspect
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("SKIP_DB_POOL", "1")

import dashboard


class TestPublicCachesWarmBeforeServing(unittest.TestCase):
    def test_run_server_warms_once_before_serving_and_bounds_the_wait(self):
        src = inspect.getsource(dashboard.run_server)
        self.assertIn("_safe_warm", src)
        self.assertIn("join(timeout=", src)
        self.assertLess(src.index("join(timeout="), src.index("serve_forever"))

    def test_a_failing_warm_never_raises(self):
        orig = dashboard._warm_public_caches_once
        dashboard._warm_public_caches_once = lambda: (_ for _ in ()).throw(RuntimeError("db down"))
        try:
            dashboard._safe_warm()
        finally:
            dashboard._warm_public_caches_once = orig


if __name__ == "__main__":
    unittest.main()
