import socket
import unittest
from unittest import mock

import scraper


class FakeCur:
    def __init__(self):
        self.sql = []

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, q, a=None):
        self.sql.append(q)

    def fetchone(self):
        return None


class FakeConn:
    def __init__(self):
        self.cur = FakeCur()

    def cursor(self):
        return self.cur

    def commit(self):
        pass


class LocalDnsDownTest(unittest.TestCase):
    def record(self, dns_up):
        db = scraper.DB.__new__(scraper.DB)
        db.conn = FakeConn()
        scraper._local_dns_probe.update(at=0.0, ok=True)
        side = None if dns_up else socket.gaierror(-3, "down")
        with mock.patch("socket.gethostbyname", side_effect=side, return_value="1.1.1.1"):
            db.record_target_health({"id": "x"}, "error", 0, 0,
                                    "page load finished with warning: net::ERR_NAME_NOT_RESOLVED at https://x")
        return db.conn.cur.sql

    def test_skipped_when_resolver_is_down(self):
        self.assertEqual(self.record(dns_up=False), [])

    def test_recorded_when_only_the_employer_is_gone(self):
        self.assertTrue(self.record(dns_up=True))


if __name__ == "__main__":
    unittest.main()
