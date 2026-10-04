"""Regressions for two production Sentry issues.

PYTHON-Q/R: a stored resume containing a NUL byte reached Postgres unchanged on every
feed load ("A string literal cannot contain NUL (0x00) characters"). The read path now
strips NULs from the stored value before it is used in SQL.

PYTHON-S/T/P/N: a client closing the connection mid-response raised BrokenPipeError
inside send_json and was reported as a 500 error. The socket write now treats a
disconnect as a non-error.
"""
import io
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
SCRAPER_DIR = os.path.dirname(HERE)
sys.path.insert(0, SCRAPER_DIR)

import dashboard  # noqa: E402


class StripNulsOnRead(unittest.TestCase):
    def test_stored_resume_with_nul_is_cleaned(self):
        self.assertEqual(dashboard._strip_nuls("Python\x00 developer"), "Python developer")

    def test_clean_value_is_untouched(self):
        self.assertEqual(dashboard._strip_nuls("Python developer"), "Python developer")

    def test_read_path_applies_strip(self):
        src = open(os.path.join(SCRAPER_DIR, "dashboard.py"), encoding="utf-8").read()
        self.assertIn('resume_text = _strip_nuls(u_row[1] or "")', src,
                      "the stored resume must be NUL-stripped where it is read for scoring")


class DisconnectIsNotAnError(unittest.TestCase):
    def _handler(self, wfile):
        h = dashboard.DashboardHandler.__new__(dashboard.DashboardHandler)
        h.wfile = wfile
        h.command = "GET"
        h.path = "/api/jobs?x=1"
        h.headers = {}
        h.close_connection = False
        h._quota = (None, None)
        h.send_response = mock.Mock()
        h.send_header = mock.Mock()
        h.end_headers = mock.Mock()
        h.supports_gzip = lambda: False
        h.send_security_headers = mock.Mock()
        return h

    def test_broken_pipe_during_write_does_not_raise(self):
        class Dead(io.BytesIO):
            def write(self, _):
                raise BrokenPipeError(32, "Broken pipe")

        h = self._handler(Dead())
        with self.assertLogs("job_scraper.dashboard", level="INFO") as cm:
            h.send_json({"ok": True})
        self.assertTrue(any("client disconnected" in line for line in cm.output))

    def test_reset_during_write_does_not_raise(self):
        class Reset(io.BytesIO):
            def write(self, _):
                raise ConnectionResetError(104, "reset")

        h = self._handler(Reset())
        h.send_json({"ok": True})

    def test_successful_write_still_sends_body(self):
        buf = io.BytesIO()
        h = self._handler(buf)
        h.send_json({"ok": True})
        self.assertIn(b'"ok": true', buf.getvalue())


if __name__ == "__main__":
    unittest.main()
