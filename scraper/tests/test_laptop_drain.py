"""ops/laptop/drain.py: scheduling and locking only (no database, no network)."""
import importlib.util
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

SPEC = importlib.util.spec_from_file_location(
    "laptop_drain", Path(__file__).resolve().parents[2] / "ops" / "laptop" / "drain.py")
D = importlib.util.module_from_spec(SPEC)
sys.modules["laptop_drain"] = D
SPEC.loader.exec_module(D)


class TestDue(unittest.TestCase):
    def test_cadence(self):
        now = 1_000_000.0
        self.assertTrue(D.due("liveness", {}, now))
        self.assertFalse(D.due("liveness", {"liveness": {"at": now - 3600}}, now))
        self.assertTrue(D.due("liveness", {"liveness": {"at": now - 7 * 3600}}, now))
        self.assertFalse(D.due("bench", {"bench": {"at": now - 86400}}, now))
        self.assertTrue(D.due("bench", {"bench": {"at": now - 8 * 86400}}, now))
        self.assertTrue(D.due("refresh", {"refresh": {"at": now}}, now))   # until its queue is empty


class TestLock(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        D.STATE_DIR = Path(self.tmp.name)
        D.LOCK_FILE = D.STATE_DIR / "drain.lock"

    def tearDown(self):
        self.tmp.cleanup()

    def test_second_drain_is_refused_and_release_frees_it(self):
        self.assertTrue(D.acquire_lock())
        self.assertFalse(D.acquire_lock())
        D.release_lock()
        self.assertTrue(D.acquire_lock())
        D.release_lock()

    def test_stale_lock_from_a_crashed_run_is_taken_over(self):
        self.assertTrue(D.acquire_lock())
        old = time.time() - D.LOCK_STALE_S - 10
        os.utime(D.LOCK_FILE, (old, old))
        self.assertTrue(D.acquire_lock())
        D.release_lock()


class TestPlan(unittest.TestCase):
    def test_plan_runs_nothing_and_needs_no_database(self):
        with tempfile.TemporaryDirectory() as tmp:
            D.STATE_DIR = Path(tmp)
            D.STATE_FILE = D.STATE_DIR / "state.json"
            self.assertEqual(D.main(["--plan"]), 0)

    def test_unreachable_database_exits_cleanly(self):
        with tempfile.TemporaryDirectory() as tmp:
            D.STATE_DIR = Path(tmp)
            D.STATE_FILE = D.STATE_DIR / "state.json"
            D.LOCK_FILE = D.STATE_DIR / "drain.lock"
            old = os.environ.get("DATABASE_URL")
            os.environ["DATABASE_URL"] = "postgresql://nobody@127.0.0.1:1/none"
            try:
                self.assertEqual(D.main(["--minutes", "1"]), 0)
                self.assertFalse(D.LOCK_FILE.exists())
            finally:
                if old is None:
                    os.environ.pop("DATABASE_URL")
                else:
                    os.environ["DATABASE_URL"] = old

    def test_commands_per_step(self):
        for step in D.STEPS:
            self.assertTrue(D.commands(step, time.time() + 60), step)


if __name__ == "__main__":
    unittest.main()
