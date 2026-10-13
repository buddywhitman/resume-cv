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

    def test_the_listen_backlog_is_raised(self):
        self.assertGreaterEqual(dashboard._Server.request_queue_size, 128)


if __name__ == "__main__":
    unittest.main()
