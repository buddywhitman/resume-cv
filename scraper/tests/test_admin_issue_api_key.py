"""admin_manage_user's `issue_api_key` action.

Before this, the only issuer of an API key was the user's own authenticated profile
page — so support/ops had no way to mint one on someone's behalf (an enterprise trial,
a locked-out user, standing up an internal integration under a real account) without
SSHing a raw INSERT into production, which is exactly the "no caller for a built
capability" gap this codebase has already found twice elsewhere.

Deliberately a thin pass-through to api_keys.issue() — the same function the profile
page calls — so there is exactly one code path that ever mints a key, not a second one
that could drift (wrong prefix, unhashed plaintext stored, etc).
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

try:
    import psycopg2
    _DSN = os.environ.get("DATABASE_URL", "postgresql://postgres@localhost/job_alerts")
    _conn = psycopg2.connect(_DSN, connect_timeout=3)
    _conn.close()
    _HAVE_DB = True
except Exception:
    _HAVE_DB = False

import api_keys
import security_engine as SE


@unittest.skipUnless(_HAVE_DB, "needs a reachable Postgres (DATABASE_URL)")
class TestIssueApiKeyAdminAction(unittest.TestCase):
    def setUp(self):
        self.conn = psycopg2.connect(_DSN)
        with self.conn.cursor() as cur:
            cur.execute(api_keys.SCHEMA_SQL)
        self.conn.commit()

    def tearDown(self):
        self.conn.rollback()
        self.conn.close()

    def _make_user(self, clerk_id):
        with self.conn.cursor() as cur:
            cur.execute(
                "INSERT INTO users (clerk_id, email, plan_tier, is_pro) "
                "VALUES (%s, %s, 'pro', TRUE) "
                "ON CONFLICT (clerk_id) DO UPDATE SET plan_tier = 'pro' "
                "RETURNING id;", (clerk_id, clerk_id + "@example.test"))
            return cur.fetchone()[0]

    def test_issues_a_real_key_the_verifier_accepts(self):
        """Not just "returns something that looks like a key" — the key api_keys.verify()
        actually accepts is the thing that matters, since that is what every /v1 caller
        goes through."""
        uid = self._make_user("test_admin_issue_1")
        result = SE.admin_manage_user(self.conn, "issue_api_key", uid, {"name": "trial"})
        self.assertTrue(result.get("success"))
        self.assertTrue(result["key"].startswith(api_keys.KEY_PREFIX))

        verified = api_keys.verify(self.conn, result["key"])
        self.assertEqual(verified["clerk_id"], "test_admin_issue_1")
        self.assertEqual(verified["entitlements"]["tier"], "pro")

    def test_the_plaintext_is_never_stored(self):
        """Same rule as every key this platform issues: only the hash lives in the row."""
        uid = self._make_user("test_admin_issue_2")
        result = SE.admin_manage_user(self.conn, "issue_api_key", uid, {})
        with self.conn.cursor() as cur:
            cur.execute("SELECT key_hash FROM api_keys WHERE id = %s;", (result["key_id"],))
            stored = cur.fetchone()[0]
        self.assertNotEqual(stored, result["key"])
        self.assertEqual(stored, api_keys.hash_key(result["key"]))

    def test_refuses_an_empty_clerk_id(self):
        """`clerk_id` is NOT NULL on this table, so an empty string is the real shape a
        malformed row can take. A key with no resolvable identity would sit in the table
        forever, unusable and unrevokable by its supposed owner — worse than not
        issuing one."""
        with self.conn.cursor() as cur:
            cur.execute("INSERT INTO users (clerk_id, email) VALUES ('', "
                        "'no-clerk@example.test') RETURNING id;")
            uid = cur.fetchone()[0]
        result = SE.admin_manage_user(self.conn, "issue_api_key", uid, {})
        self.assertIn("error", result)
        self.assertNotIn("key", result)

    def test_refuses_a_nonexistent_user_id(self):
        result = SE.admin_manage_user(self.conn, "issue_api_key", 999_999_999, {})
        self.assertIn("error", result)

    def test_default_name_when_none_given(self):
        uid = self._make_user("test_admin_issue_3")
        result = SE.admin_manage_user(self.conn, "issue_api_key", uid, {})
        with self.conn.cursor() as cur:
            cur.execute("SELECT name FROM api_keys WHERE id = %s;", (result["key_id"],))
            self.assertEqual(cur.fetchone()[0], "issued-by-admin")


if __name__ == "__main__":
    unittest.main(verbosity=2)
