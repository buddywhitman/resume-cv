"""Job hub pages serve their last render while a fresh one is built.

Design brief, performance: a rarely visited SEO page (/jobs/big-law) took 17.8s to first
paint on a cold hit and 0.85s on the next. Once a hub has been rendered, a visit after its
cache entry expires now gets that page at once and one background thread re-renders it.
"""
import os
import sys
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
        with d._HUB_STALE_LOCK:
            d._HUB_STALE.clear()
            d._HUB_REFRESHING.clear()
        self.renders = []
        self.gate = threading.Event()

        def fresh(spec, index, key):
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

    def test_store_is_bounded(self):
        for i in range(d._HUB_STALE_MAX + 25):
            d._hub_stale_put("hub:%d" % i, "x")
        self.assertEqual(len(d._HUB_STALE), d._HUB_STALE_MAX)
        self.assertIsNone(d._hub_stale_get("hub:0"))

    def test_thin_hub_drops_its_stale_copy(self):
        d._hub_stale_put("hub:/jobs/gone", "old")
        d._hub_stale_put("hub:/jobs/gone", None)
        self.assertIsNone(d._hub_stale_get("hub:/jobs/gone"))


class HeadersAndVideo(unittest.TestCase):
    def test_public_pages_allow_stale_while_revalidate(self):
        src = Path(d.__file__).read_text(encoding="utf-8")
        self.assertIn('f"public, max-age={public}, stale-while-revalidate=86400"', src)

    def test_connector_video_does_not_preload(self):
        src = Path(d.__file__).read_text(encoding="utf-8")
        self.assertIn('<video controls preload="none" playsinline poster=', src)
        self.assertNotIn('preload="metadata"', src)


if __name__ == "__main__":
    unittest.main()
