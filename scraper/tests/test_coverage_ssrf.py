"""coverage_worker fetches a user-supplied domain: it must never reach non-public hosts."""
import socket
import unittest
from unittest import mock

import coverage_worker as W


def _addr(ip):
    return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 443))]


class PublicHost(unittest.TestCase):
    def test_rejects_internal_names_without_resolving(self):
        with mock.patch("socket.getaddrinfo", side_effect=AssertionError("must not resolve")):
            for d in ("localhost", "127.0.0.1", "169.254.169.254", "intranet.corp", "a.local", "nodots", ""):
                self.assertFalse(W.public_host(d), d)

    def test_rejects_public_name_resolving_to_private_or_metadata(self):
        for ip in ("10.0.0.5", "192.168.1.1", "127.0.0.1", "169.254.169.254", "100.64.0.1"):
            with mock.patch("socket.getaddrinfo", return_value=_addr(ip)):
                self.assertFalse(W.public_host("rebind.example.com"), ip)

    def test_one_private_answer_among_public_ones_rejects(self):
        both = _addr("93.184.216.34") + _addr("10.0.0.1")
        with mock.patch("socket.getaddrinfo", return_value=both):
            self.assertFalse(W.public_host("mixed.example.com"))

    def test_accepts_public(self):
        with mock.patch("socket.getaddrinfo", return_value=_addr("93.184.216.34")):
            self.assertTrue(W.public_host("acme.com"))

    def test_find_by_domain_refuses_before_any_fetch(self):
        with mock.patch.object(W, "public_host", return_value=False):
            self.assertEqual(W.find_by_domain("x", "evil.example.com")[0], None)


if __name__ == "__main__":
    unittest.main()
