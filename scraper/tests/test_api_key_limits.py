"""API keys: the 10-key cap counts live keys only, and a suspended organisation's keys stop.

Both were in the 13 December audit. A cap that counts revoked keys locks out anyone who has
rotated ten times; an org check that reads `is_active` but not `suspended` lets a suspended
customer keep calling the API.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import api_keys  # noqa: E402


class _Cur:
    def __init__(self, conn):
        self.conn = conn
        self.description = None

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, sql, params=()):
        self.conn.sql.append(" ".join(sql.split()))
        rows = self.conn.rows_for(sql)
        self._rows = rows
        if "FROM api_keys" in sql and "key_prefix" in sql:
            self.description = [(c,) for c in ("id", "key_prefix", "name", "org_key",
                                                "created_at", "last_used_at", "revoked_at")]

    def fetchall(self):
        return self._rows

    def fetchone(self):
        return self._rows[0] if self._rows else None


class _Conn:
    def __init__(self, rows):
        self.sql = []
        self._rows = rows

    def cursor(self):
        return _Cur(self)

    def rows_for(self, sql):
        for key, rows in self._rows.items():
            if key in sql:
                return rows
        return []

    def commit(self):
        pass

    def rollback(self):
        pass


class TestActiveKeyCount(unittest.TestCase):
    def test_revoked_keys_do_not_count(self):
        keys = [(i, "guaq_x", "k", None, None, None, "2026-12-01" if i < 9 else None)
                for i in range(12)]
        conn = _Conn({"key_prefix": keys})
        self.assertEqual(api_keys.active_key_count(conn, clerk_id="u1"), 3)

    def test_the_dashboard_cap_uses_live_keys(self):
        src = open(os.path.join(os.path.dirname(api_keys.__file__), "dashboard.py")).read()
        self.assertIn("api_keys.active_key_count(conn, clerk_id, org_key) >= 10", src)
        self.assertNotIn("len(api_keys.list_keys(conn, clerk_id, org_key)) >= 10", src)


class TestSuspendedOrganisation(unittest.TestCase):
    def test_entitlements_refuse_a_suspended_org(self):
        conn = _Conn({})
        self.assertIsNone(api_keys.entitlements_for(conn, "", "org_1"))
        self.assertTrue(any("NOT COALESCE(suspended, FALSE)" in q for q in conn.sql), conn.sql)

    def test_a_key_on_a_suspended_seat_is_refused(self):
        conn = _Conn({"FROM api_keys WHERE key_hash": [(7, "u1", "org_1", None, "k")]})
        with self.assertRaises(api_keys.AuthError) as cm:
            api_keys.verify(conn, api_keys.KEY_PREFIX + "abc")
        self.assertEqual(cm.exception.status, 403)
        seat = [q for q in conn.sql if "organization_members" in q][0]
        self.assertIn("NOT COALESCE(o.suspended, FALSE)", seat)
        self.assertIn("NOT COALESCE(m.suspended, FALSE)", seat)


if __name__ == "__main__":
    unittest.main()
