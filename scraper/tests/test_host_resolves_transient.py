"""host_resolves() must only mark a target dead on a definitive "no such host".

A temporary resolver failure (EAI_AGAIN) was being read as NXDOMAIN, so one DNS blip
during a scrape run recorded ~12k live targets as "hostname does not resolve" until a
later run happened to succeed. Found in production health data, 2026-10-04.
"""
import asyncio
import socket
import sys
import unittest
from unittest import mock

import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import scraper  # noqa: E402


def _resolve(err_code, host):
    scraper._dns_cache.pop(host, None)
    with mock.patch("socket.gethostbyname", side_effect=socket.gaierror(err_code, "boom")):
        return asyncio.run(scraper.host_resolves({"scrape_url": f"https://{host}/careers"}))


class HostResolvesTransient(unittest.TestCase):
    def test_temporary_failure_is_not_a_dead_host(self):
        self.assertTrue(_resolve(socket.EAI_AGAIN, "transient-example.test"))

    def test_definitive_no_such_host_is_dead(self):
        self.assertFalse(_resolve(socket.EAI_NONAME, "gone-example.test"))

    def test_resolving_host_is_alive(self):
        scraper._dns_cache.pop("ok-example.test", None)
        with mock.patch("socket.gethostbyname", return_value="203.0.113.7"):
            self.assertTrue(asyncio.run(scraper.host_resolves({"scrape_url": "https://ok-example.test/"})))


if __name__ == "__main__":
    unittest.main()
