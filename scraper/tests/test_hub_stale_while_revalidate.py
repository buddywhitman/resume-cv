"""Job hub pages serve their last render while a fresh one is built.

Design brief, performance: a rarely visited SEO page (/jobs/big-law) took 17.8s to first
paint on a cold hit and 0.85s on the next. Once a hub has been rendered, a visit after its
cache entry expires now gets that page at once and one background thread re-renders it.
"""
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SKIP_DB_POOL", "1")
sys.path.insert(0, str(Path(__file__).parent.parent))
import dashboard as d  # noqa: E402


class HubStaleWhileRevalidate(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        disk = mock.patch.object(d, "_HUB_DISK", Path(self.tmp.name) / "hubs")
        disk.start()
        self.addCleanup(disk.stop)
        with d._HUB_STALE_LOCK:
            d._HUB_STALE.clear()
            d._HUB_REFRESHING.clear()
        self.renders = []
        self.gate = threading.Event()

        def fresh(spec, index, key, wait_s=None):
            self.renders.append(key)
            if len(self.renders) > 1:
                self.gate.wait(2)
            out = "page-%d" % len(self.renders)
            d._hub_stale_put(key, out)
            return out

        self.patches = [
            mock.patch.object(d, "db_pool", object()),
            mock.patch.object(d.job_hubs, "get_index", return_value={"ok": 1}),
            mock.patch.object(d.job_hubs, "resolve", return_value={"kind": "cell"}),
            mock.patch.object(d.job_hubs, "url_for", return_value="/jobs/big-law"),
            mock.patch.object(d, "get_cached_response", return_value=None),
            mock.patch.object(d, "_render_job_hub_fresh", side_effect=fresh),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        self.gate.set()
        for p in self.patches:
            p.stop()

    def test_first_visit_renders_inline(self):
        self.assertEqual(d.render_job_hub("/jobs/big-law"), "page-1")
        self.assertEqual(self.renders, ["hub:/jobs/big-law"])

    def test_expired_visit_gets_the_last_page_and_refreshes_once(self):
        d.render_job_hub("/jobs/big-law")
        # Cache expired (get_cached_response returns None): two quick visits both get the
        # last page, and only one background render starts while the first is running.
        self.assertEqual(d.render_job_hub("/jobs/big-law"), "page-1")
        self.assertEqual(d.render_job_hub("/jobs/big-law"), "page-1")
        self.gate.set()
        for _ in range(50):
            if not d._HUB_REFRESHING:
                break
            time.sleep(0.02)
        self.assertEqual(len(self.renders), 2)
        self.assertEqual(d._hub_stale_get("hub:/jobs/big-law"), "page-2")

    def test_memory_is_bounded_and_disk_keeps_the_rest(self):
        for i in range(d._HUB_STALE_MAX + 25):
            d._hub_stale_put("hub:%d" % i, "x%d" % i)
        self.assertEqual(len(d._HUB_STALE), d._HUB_STALE_MAX)
        with d._HUB_STALE_LOCK:
            self.assertNotIn("hub:0", d._HUB_STALE)
        # Evicted from memory, still served from disk (and promoted back).
        self.assertEqual(d._hub_stale_get("hub:0"), "x0")
        self.assertEqual(len(d._HUB_STALE), d._HUB_STALE_MAX)

    def test_disk_copy_survives_a_restart(self):
        d._hub_stale_put("hub:/jobs/india", "<html>india</html>")
        with d._HUB_STALE_LOCK:
            d._HUB_STALE.clear()
        self.assertEqual(d._hub_stale_get("hub:/jobs/india"), "<html>india</html>")
        self.assertTrue(d._hub_disk_path("hub:/jobs/india").name.endswith(".html.gz"))

    def test_thin_hub_drops_its_stale_copy(self):
        d._hub_stale_put("hub:/jobs/gone", "old")
        d._hub_stale_put("hub:/jobs/gone", None)
        self.assertIsNone(d._hub_stale_get("hub:/jobs/gone"))
        self.assertFalse(d._hub_disk_path("hub:/jobs/gone").exists())


class FakeCursor:
    def __init__(self, conn):
        self.conn = conn

    def execute(self, sql, params=None):
        self.conn.sql.append((sql, params))
        if self.conn.fail and "statement_timeout" not in sql:
            raise d.psycopg2.errors.QueryCanceled("canceling statement due to statement timeout")

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FakeConn:
    def __init__(self, fail=False):
        self.sql, self.fail = [], fail

    def cursor(self):
        return FakeCursor(self)

    def rollback(self):
        pass


class FakePool:
    def __init__(self, conn):
        self.conn = conn

    def getconn(self):
        return self.conn

    def putconn(self, conn):
        pass


class HubRenderSlots(unittest.TestCase):
    """At most HUB_COLD_RENDERS hubs read the database at once; a visitor with no saved copy
    waits HUB_COLD_WAIT_S for a slot, then gets a 503 (crawlers retry), never a queue that
    starves /api/jobs. Each hub query runs under a statement_timeout."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        p = mock.patch.object(d, "_HUB_DISK", Path(self.tmp.name) / "hubs")
        p.start()
        self.addCleanup(p.stop)

    def test_busy_when_every_slot_is_taken(self):
        held = []
        while d._HUB_COLD.acquire(blocking=False):
            held.append(1)
        try:
            out = d._render_job_hub_fresh({"kind": "cell"}, {}, "hub:/jobs/x", wait_s=0.05)
            self.assertIs(out, d.HUB_BUSY)
        finally:
            for _ in held:
                d._HUB_COLD.release()

    def test_slot_is_released_and_timeout_is_set(self):
        conn = FakeConn()
        data = {"n": 3}
        with mock.patch.object(d, "db_pool", FakePool(conn)), \
             mock.patch.object(d.job_hubs, "page_data", return_value=data) as pd, \
             mock.patch.object(d.job_hubs, "render", return_value={"title": "t"}), \
             mock.patch.object(d, "_hub_shell", return_value="<html>ok</html>"), \
             mock.patch.object(d, "set_cached_response"):
            for _ in range(d.HUB_COLD_RENDERS + 2):   # would deadlock if a slot leaked
                self.assertEqual(d._render_job_hub_fresh({"kind": "cell"}, {}, "hub:/jobs/y", wait_s=0.5),
                                 "<html>ok</html>")
        self.assertTrue(pd.called)
        self.assertIn("SET LOCAL statement_timeout", conn.sql[0][0])

    def test_a_query_over_the_ceiling_is_busy_not_an_error(self):
        conn = FakeConn(fail=True)

        def page_data(cur, spec, ix=None, listed=None):
            cur.execute("SELECT 1")

        with mock.patch.object(d, "db_pool", FakePool(conn)), \
             mock.patch.object(d.job_hubs, "page_data", side_effect=page_data):
            self.assertIs(d._render_job_hub_fresh({"kind": "cell"}, {}, "hub:/jobs/z", wait_s=0.5), d.HUB_BUSY)
        # and the slot came back
        self.assertTrue(d._HUB_COLD.acquire(timeout=0.5))
        d._HUB_COLD.release()

    def test_route_answers_busy_with_a_503(self):
        src = Path(d.__file__).read_text(encoding="utf-8")
        self.assertIn("if page is HUB_BUSY:\n                self._send_index_warming(path)", src)


class HeadersAndVideo(unittest.TestCase):
    def test_public_pages_allow_stale_while_revalidate(self):
        src = Path(d.__file__).read_text(encoding="utf-8")
        self.assertIn('f"public, max-age={public}, stale-while-revalidate=3600"', src)

    def test_connector_video_does_not_preload(self):
        src = Path(d.__file__).read_text(encoding="utf-8")
        self.assertIn('<video controls preload="none" playsinline poster=', src)
        self.assertNotIn('preload="metadata"', src)


if __name__ == "__main__":
    unittest.main()
