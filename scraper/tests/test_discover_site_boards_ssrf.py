import unittest
from unittest import mock

import discover_site_boards as D


class PublicHost(unittest.TestCase):
    def test_internal_names_and_addresses_are_refused(self):
        for u in ("https://localhost/", "https://127.0.0.1/", "https://10.0.0.5/careers", "https://169.254.169.254/",
                  "https://[::1]/", "https://db.internal/", "https://printer.local/", "https://192.168.1.200:8050/"):
            self.assertFalse(D.public_host(u), u)

    def test_one_internal_address_among_many_refuses(self):
        infos = [(2, 1, 6, "", ("93.184.216.34", 0)), (2, 1, 6, "", ("10.0.0.1", 0))]
        with mock.patch("socket.getaddrinfo", return_value=infos):
            self.assertFalse(D.public_host("https://mixed.example/"))

    def test_public_address_allowed_and_unresolvable_refused(self):
        with mock.patch("socket.getaddrinfo", return_value=[(2, 1, 6, "", ("93.184.216.34", 0))]):
            self.assertTrue(D.public_host("https://example.com/"))
        with mock.patch("socket.getaddrinfo", side_effect=OSError):
            self.assertFalse(D.public_host("https://nope.invalid/"))


if __name__ == "__main__":
    unittest.main()
