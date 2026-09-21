"""A target's server being unreachable must not become a Sentry issue; anything that
could be our bug still must.

The predicate is the only thing standing between "one alert per broken careers page"
and a list where real failures are visible, so both directions are pinned. Strings are
the real ones observed in production (Sentry PYTHON-C/A/B/5) or raised by the stdlib.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from scraper import is_remote_unreachable


class TestRemoteUnreachable(unittest.TestCase):
    def test_their_server_is_not_our_incident(self):
        for msg in [
            "Error: net::ERR_CONNECTION_RESET at https://www.bhpgroup.com/careers",
            "Error: net::ERR_SSL_UNRECOGNIZED_NAME_ALERT at https://www.norsk-hydro.com/careers",
            "Error: net::ERR_CERT_COMMON_NAME_INVALID at https://www.sona-blw.com/careers",
            "Error: net::ERR_ABORTED; maybe frame was detached?",
            "Error: net::ERR_NAME_NOT_RESOLVED at https://careers.example.invalid/",
            "[Errno -2] Name or service not known",
            "[Errno 111] Connection refused",
            "ConnectionResetError(104, 'Connection reset by peer')",
            "SSLCertVerificationError: certificate verify failed: unable to get local issuer",
            "socket.gaierror: [Errno -3] Temporary failure in name resolution",
        ]:
            with self.subTest(msg=msg):
                self.assertTrue(is_remote_unreachable(Exception(msg)), msg)

    def test_anything_that_could_be_our_bug_is_still_reported(self):
        """The failure class the capture exists for: a board changed shape and our code
        broke on it. Swallowing these would hide the only signal that a scraper is
        silently returning nothing."""
        for msg in [
            "KeyError: 'jobs'",
            "AttributeError: 'NoneType' object has no attribute 'text'",
            "JSONDecodeError: Expecting value: line 1 column 1 (char 0)",
            "Timeout 12000ms exceeded.",
            "IndexError: list index out of range",
            "ValueError: invalid literal for int() with base 10: 'n/a'",
            "psycopg2.errors.UndefinedColumn: column \"visa_supported\" does not exist",
            "Error: strict mode violation: locator resolved to 2 elements",
        ]:
            with self.subTest(msg=msg):
                self.assertFalse(is_remote_unreachable(Exception(msg)), msg)


if __name__ == "__main__":
    unittest.main(verbosity=2)
