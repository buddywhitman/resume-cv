"""parse_body_json must not log an empty/whitespace body (Content-Length set, no real
bytes behind it — a scanner or malformed proxy, not a parse failure) as an ERROR. It was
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
    """Only the two attributes parse_body_json touches — no real socket needed."""

    def __init__(self, body: bytes):
        self.headers = {"Content-Length": str(len(body))}
        self.rfile = io.BytesIO(body)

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

    def test_genuinely_malformed_json_still_logs_an_error(self):
        """The fix must not swallow a real parse failure, only an empty one."""
        with patch.object(dashboard.log, "error") as mock_error:
            self.assertEqual(_FakeHandler(b"{not json").parse_body_json(), {})
            mock_error.assert_called_once()

    def test_valid_json_parses_normally(self):
        self.assertEqual(_FakeHandler(b'{"a": 1}').parse_body_json(), {"a": 1})


if __name__ == "__main__":
    unittest.main(verbosity=2)
