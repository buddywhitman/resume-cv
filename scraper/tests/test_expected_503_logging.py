"""A deliberate "try again shortly" 503 is a warning, not an error: right after a deploy the
intel index is still building, and logging each hit as an error buried real failures."""
import io
import os
import sys
import unittest
import unittest.mock

os.environ.setdefault("SKIP_DB_POOL", "1")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import dashboard as D


def send(data, status):
    h = D.DashboardHandler.__new__(D.DashboardHandler)
    h.command, h.path = "GET", "/api/intel/lm_meta"
    h.headers, h.wfile = {}, io.BytesIO()
    h.send_response = h.send_header = lambda *a, **k: None
    h.end_headers = lambda: None
    with unittest.mock.patch.object(D.log, "error") as err, unittest.mock.patch.object(D.log, "warning") as warn:
        try:
            h.send_json(data, status)
        except AttributeError:
            pass        # headers beyond the logging under test need a live socket
    return err.call_count, warn.call_count


class Expected503(unittest.TestCase):
    def test_index_warming_is_a_warning(self):
        self.assertEqual(send({"error": "index_not_ready"}, 503), (0, 1))

    def test_real_failures_stay_errors(self):
        self.assertEqual(send({"error": "boom"}, 500), (1, 0))
        self.assertEqual(send({"error": "database unavailable"}, 503), (1, 0))


class WarmingAnswer(unittest.TestCase):
    def test_warming_503_says_when_to_retry_and_reads_as_an_update(self):
        h = D.DashboardHandler.__new__(D.DashboardHandler)
        h.command, h.path = "GET", "/api/intel/lm_meta"
        h.headers, h.wfile = {}, io.BytesIO()
        sent = []
        h.send_response = lambda *a, **k: None
        h.send_header = lambda k, v: sent.append((k, v))
        h.end_headers = lambda: None
        try:
            h.send_json({"error": "index_not_ready"}, 503)
        except AttributeError:
            pass
        self.assertIn(("Retry-After", "15"), sent)
        self.assertIn(b"warming up", h.wfile.getvalue())

    def test_a_real_failure_has_no_retry_after(self):
        h = D.DashboardHandler.__new__(D.DashboardHandler)
        h.command, h.path = "GET", "/api/x"
        h.headers, h.wfile = {}, io.BytesIO()
        sent = []
        h.send_response = lambda *a, **k: None
        h.send_header = lambda k, v: sent.append((k, v))
        h.end_headers = lambda: None
        try:
            h.send_json({"error": "boom"}, 500)
        except AttributeError:
            pass
        self.assertNotIn("Retry-After", [k for k, _ in sent])


if __name__ == "__main__":
    unittest.main()
