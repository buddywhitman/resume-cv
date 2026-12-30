"""Admission control: a saturated dashboard answers 503 quickly instead of queueing threads.

No server and no database. The handler's methods are called on a stub that records what
would have gone out on the socket.
"""
import io
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import dashboard  # noqa: E402


class _Socket:
    def __init__(self):
        self.status = None
        self.headers = {}
        self.wfile = io.BytesIO()

    def send_response(self, code):
        self.status = code

    def send_header(self, k, v):
        self.headers[k] = v

    def end_headers(self):
        pass

    def _release_crawler(self):
        dashboard.DashboardHandler._release_crawler(self)


class Admission(unittest.TestCase):
    def test_a_saturated_server_answers_503_with_retry_after(self):
        held = []
        slots = dashboard.DASHBOARD_MAX_CONCURRENT_REQUESTS
        try:
            for _ in range(slots):
                self.assertTrue(dashboard._request_slots.acquire(timeout=1))
                held.append(1)
            stub = _Socket()
            old_wait = dashboard.DASHBOARD_ADMISSION_WAIT_S
            dashboard.DASHBOARD_ADMISSION_WAIT_S = 0.05
            try:
                admitted = dashboard.DashboardHandler._admit_request(stub)
            finally:
                dashboard.DASHBOARD_ADMISSION_WAIT_S = old_wait
            self.assertFalse(admitted)
            self.assertEqual(stub.status, 503)
            self.assertEqual(stub.headers.get("Retry-After"), "2")
            self.assertIn(b"busy", stub.wfile.getvalue().lower())
        finally:
            for _ in held:
                dashboard._request_slots.release()

    def test_a_free_server_admits_and_the_slot_is_returned(self):
        stub = _Socket()
        self.assertTrue(dashboard.DashboardHandler._admit_request(stub))
        self.assertIsNone(stub.status)
        dashboard._request_slots.release()

    def test_every_verb_is_admitted_before_it_does_work(self):
        import inspect
        for name in ("do_GET", "do_POST"):
            with self.subTest(verb=name):
                self.assertIn("_admit_request()", inspect.getsource(getattr(dashboard.DashboardHandler, name)))

    def test_crawlers_share_a_few_slots_and_people_keep_theirs(self):
        def ask(ua, path="/map/india", cf="9.9.9.9"):
            stub = _Socket()
            stub.path = path
            stub.headers = {"User-Agent": ua, **({"CF-Connecting-IP": cf} if cf else {})}
            return stub, dashboard.DashboardHandler._admit_request(stub)
        bot, held = "Mozilla/5.0 (compatible; GPTBot/1.2)", []
        try:
            for _ in range(dashboard.CRAWLER_SLOTS):
                stub, ok = ask(bot)
                self.assertTrue(ok)
                held.append(stub)
            stub, ok = ask(bot)
            self.assertEqual((ok, stub.status, stub.headers.get("Retry-After")), (False, 429, "60"))
            for ua, path, cf in (("Mozilla/5.0 Chrome/131", "/feed", "9.9.9.9"), ("Mozilla/5.0 (compatible; Googlebot/2.1)", "/map/india", "9.9.9.9"),
                                 ("ChatGPT-User/1.0", "/jobs/india", "9.9.9.9"), ("curl/8", "/v1", "9.9.9.9"), ("curl/8", "/api/pricing", "")):
                stub, ok = ask(ua, path, cf)
                self.assertTrue(ok, ua)
                held.append(stub)
        finally:
            for stub in held:
                stub._release_crawler()
                dashboard._request_slots.release()
        self.assertTrue(dashboard._crawler_slots.acquire(timeout=0))
        dashboard._crawler_slots.release()

    def test_health_is_answered_with_every_slot_taken(self):
        from unittest import mock
        slots = dashboard.DASHBOARD_MAX_CONCURRENT_REQUESTS
        for _ in range(slots):
            self.assertTrue(dashboard._request_slots.acquire(timeout=1))
        try:
            stub, said = _Socket(), []
            stub.path, stub.headers = "/healthz", {}
            stub._answer_health = lambda: said.append(dashboard._health.check())
            with mock.patch.object(dashboard._health, "check", return_value=(True, "ok")):
                self.assertFalse(dashboard.DashboardHandler._admit_request(stub))      # answered, nothing left to do
            self.assertEqual(said, [(True, "ok")])
        finally:
            for _ in range(slots):
                dashboard._request_slots.release()

    def test_health_says_no_without_a_database_and_never_hangs_behind_another_check(self):
        from unittest import mock
        import time
        h = dashboard._Health()
        with mock.patch.object(dashboard.psycopg2, "connect", side_effect=OSError("down")):
            self.assertEqual(h.check(), (False, "OSError"))
        h._last = (time.time(), True, "ok")
        with mock.patch.object(h, "_lock") as lock:
            lock.acquire.return_value = False
            self.assertEqual(h.check(), (True, "ok"))
            h._last = (time.time() - 120, True, "ok")
            self.assertEqual(h.check(), (False, "check stuck"))

    def test_the_listen_backlog_is_raised(self):
        self.assertGreaterEqual(dashboard._Server.request_queue_size, 128)


if __name__ == "__main__":
    unittest.main()
