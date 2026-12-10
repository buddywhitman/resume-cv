"""A cold hub index is built once, however many requests queue behind it.

On 2026-12-10 every request that arrived during a cold build waited on the lock and then
rebuilt the index again itself, one after another: /jobs and /map pages took 30-150 s after
each restart and held the database connections the feed needed."""
import threading
import time
import unittest
from unittest import mock

import job_hubs
import map_hubs
import map_pins


class _Cur:
    def __enter__(self): return self
    def __exit__(self, *a): return False


class _Conn:
    def cursor(self, *a, **k): return _Cur()
    def rollback(self): pass


class _Pool:
    def getconn(self): return _Conn()
    def putconn(self, c): pass


def _hammer(get, n=8):
    out = []
    ts = [threading.Thread(target=lambda: out.append(get())) for _ in range(n)]
    for t in ts: t.start()
    for t in ts: t.join(10)
    return out


class SingleBuild(unittest.TestCase):
    def _check(self, mod, patch_name, get):
        calls = []

        def slow(*a, **k):
            calls.append(1)
            time.sleep(0.2)
            return {"built": len(calls)}

        saved = dict(mod._INDEX)
        mod._INDEX.update(data=None, at=0.0)
        try:
            with mock.patch.object(mod, patch_name, slow), \
                 mock.patch.object(mod, "INDEXNOW_TARGET", None, create=True):
                out = _hammer(get)
        finally:
            mod._INDEX.clear(); mod._INDEX.update(saved)
        self.assertEqual(len(calls), 1, f"{mod.__name__}: built {len(calls)} times")
        self.assertTrue(all(o == {"built": 1} for o in out), out)

    def test_job_hubs(self):
        self._check(job_hubs, "build_index", lambda: job_hubs.get_index(_Pool()))

    def test_map_hubs(self):
        self._check(map_hubs, "_build_from_db", lambda: map_hubs.get_index(_Pool()))

    def test_map_pins(self):
        self._check(map_pins, "_build_from_db", lambda: map_pins.get_index(_Pool()))


if __name__ == "__main__":
    unittest.main()
