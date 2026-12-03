"""The intel reads must not be able to take the one-CPU container down: cold computes are
capped, an expired answer is served while one thread rebuilds it, and the B2B page is
rendered once per day."""
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent.parent))
import dashboard as d


class IntelLoad(unittest.TestCase):
    def setUp(self):
        d.RESPONSE_CACHE.clear()
        d._intel_stale.clear()

    def test_saturated_server_sheds_instead_of_piling_up(self):
        with mock.patch.object(d, "INTEL_SLOTS", threading.BoundedSemaphore(1)) as slots, \
             mock.patch.object(d, "INTEL_QUEUE_WAIT", 0.05), \
             mock.patch.object(d, "_intel_compute", return_value={"x": 1}) as compute:
            slots.acquire()
            status, payload = d.intel_cached(None, "tickers", {"days": ["7"]})
            self.assertEqual((status, payload["error"]), (503, "busy"))
            compute.assert_not_called()
            slots.release()
            self.assertEqual(d.intel_cached(None, "tickers", {"days": ["7"]}), (200, {"x": 1}))

    def test_slot_is_released_after_a_bad_request(self):
        with mock.patch.object(d, "INTEL_SLOTS", threading.BoundedSemaphore(1)), \
             mock.patch.object(d, "_intel_compute", side_effect=ValueError("bad")):
            for _ in range(3):
                self.assertEqual(d.intel_cached(None, "tickers", {})[0], 400)

    def test_expired_answer_is_served_and_refreshed_in_the_background(self):
        key = d.intel_cache_key("tickers", {})
        d._intel_store(key, {"v": "old"}, 1800)
        d.RESPONSE_CACHE.clear()                       # expired
        started = threading.Event()
        with mock.patch.object(d, "_intel_refresh", side_effect=lambda *a: started.set()), \
             mock.patch.object(d, "_intel_compute") as compute:
            self.assertEqual(d.intel_cached(None, "tickers", {}), (200, {"v": "old"}))
            self.assertTrue(started.wait(2))
            compute.assert_not_called()

    def test_refresh_replaces_the_stale_answer(self):
        key = d.intel_cache_key("tickers", {})
        pool = mock.MagicMock()
        with mock.patch.object(d, "db_pool", pool), \
             mock.patch.object(d, "_intel_compute", return_value={"v": "new"}):
            d._intel_refresh("tickers", {}, key)
        self.assertEqual(d.get_cached_response(key), {"v": "new"})
        pool.putconn.assert_called_once()

    def test_too_old_is_not_served(self):
        d._intel_stale["k"] = ({"v": 1}, time.time() - d.INTEL_STALE_MAX_AGE - 1)
        self.assertIsNone(d._intel_stale_get("k"))

    def test_b2b_page_renders_once(self):
        d._render_b2b_page.cache_clear()
        a, b = d.render_b2b_page("markets"), d.render_b2b_page("markets")
        self.assertIs(a, b)
        self.assertEqual(d._render_b2b_page.cache_info().misses, 1)


if __name__ == "__main__":
    unittest.main()
