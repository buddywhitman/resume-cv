"""A front that holds the shared key says who the visitor is; anyone else who sends the same headers says nothing
(DashboardHandler.parse_request; the front is web/ in Guaq-AI/employed)."""
import io
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import dashboard


def seen(headers: dict, key: str, peer: str = "127.0.0.1"):
    h = dashboard.DashboardHandler.__new__(dashboard.DashboardHandler)
    lines = b"".join(f"{k}: {v}\r\n".encode("latin-1") for k, v in headers.items())
    h.rfile, h.wfile, h.client_address = io.BytesIO(lines + b"\r\n"), io.BytesIO(), (peer, 1)
    h.raw_requestline = b"GET /api/jobs HTTP/1.1\r\n"
    with mock.patch.object(dashboard, "EDGE_PROXY_KEY", key):
        assert h.parse_request()
    assert not [k for k in h.headers if k.lower().startswith("x-edge")]
    return h.get_client_ip(), h.client_country()


EDGE = {"X-Edge-Key": "k1", "X-Edge-Client-IP": "9.9.9.9", "X-Edge-Country": "DE"}
CF = {"CF-Connecting-IP": "2a06:98c0:3600::103", "CF-IPCountry": "US"}


class Front(unittest.TestCase):
    def test_with_the_key_it_speaks_for_the_visitor(self):
        self.assertEqual(seen({**CF, **EDGE}, "k1"), ("9.9.9.9", "DE"))

    def test_with_another_key_or_none_it_does_not(self):
        for sent, ours in (("k2", "k1"), ("", "k1"), ("k1", ""), ("", ""), ("k\u00e9", "k1")):
            self.assertEqual(seen({**CF, **EDGE, "X-Edge-Key": sent}, ours), (CF["CF-Connecting-IP"], "US"), (sent, ours))

    def test_a_country_it_does_not_know_is_unknown_not_its_own(self):
        self.assertEqual(seen({**CF, "X-Edge-Key": "k1", "X-Edge-Client-IP": "9.9.9.9"}, "k1"), ("9.9.9.9", ""))

    def test_the_key_does_not_open_the_origin_to_strangers(self):
        self.assertEqual(seen(EDGE, "k1", peer="8.8.8.8")[0], "8.8.8.8")


if __name__ == "__main__":
    unittest.main()
