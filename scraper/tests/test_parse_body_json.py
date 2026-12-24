"""parse_body_json must not log an empty/whitespace body (Content-Length set, no real
bytes behind it - a scanner or malformed proxy, not a parse failure) as an ERROR. It was
flooding Sentry with "Error parsing JSON body: Expecting value: line 1 column 1 (char 0)"
on every one of those probes.
"""
import io
import os
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import dashboard


class _FakeHandler:
    """Only the attributes parse_body_json touches - no real socket needed."""

    def __init__(self, body: bytes):
        self.headers = {"Content-Length": str(len(body))}
        self.rfile = io.BytesIO(body)
        self.path = "/api/test"

    parse_body_json = dashboard.DashboardHandler.parse_body_json


class TestParseBodyJson(unittest.TestCase):
    def test_empty_body_returns_empty_dict_without_logging_an_error(self):
        with patch.object(dashboard.log, "error") as mock_error:
            self.assertEqual(_FakeHandler(b"").parse_body_json(), {})
            mock_error.assert_not_called()

    def test_whitespace_only_body_returns_empty_dict_without_logging_an_error(self):
        with patch.object(dashboard.log, "error") as mock_error:
            self.assertEqual(_FakeHandler(b"   \n").parse_body_json(), {})
            mock_error.assert_not_called()

    def test_genuinely_malformed_json_is_reported_but_not_as_an_error(self):
        """The fix must not swallow a real parse failure - but a body the caller sent
        badly is their fault, not an incident, and the log line has to name the route
        or the resulting Sentry issue can't be triaged."""
        with patch.object(dashboard.log, "error") as mock_error, \
                patch.object(dashboard.log, "warning") as mock_warning:
            handler = _FakeHandler(b"malformed-private-body")
            handler.path = "/api/test?token=private-query"
            self.assertEqual(handler.parse_body_json(), {})
            mock_error.assert_not_called()
            mock_warning.assert_called_once()
            self.assertIn("/api/test", mock_warning.call_args.args)
            self.assertNotIn("private-query", str(mock_warning.call_args))
            self.assertNotIn("malformed-private-body", str(mock_warning.call_args))

    def test_a_form_post_is_not_logged_as_bad_json(self):
        """RFC 6749 token and revoke requests are form-encoded by design; the OAuth routes
        read _raw_body as a form when this returns {}. It logged a warning on each one."""
        body = b"grant_type=authorization_code&code=abc&client_id=x"
        handler = _FakeHandler(body)
        handler.headers["Content-Type"] = "application/x-www-form-urlencoded; charset=utf-8"
        handler.path = "/oauth/token"
        with patch.object(dashboard.log, "warning") as mock_warning:
            self.assertEqual(handler.parse_body_json(), {})
            mock_warning.assert_not_called()
        self.assertEqual(handler._raw_body, body)

    def test_valid_json_parses_normally(self):
        self.assertEqual(_FakeHandler(b'{"a": 1}').parse_body_json(), {"a": 1})


if __name__ == "__main__":
    unittest.main(verbosity=2)
