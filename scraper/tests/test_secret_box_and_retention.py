"""Token hashing/encryption and the retention purge SQL (fake cursor, no DB)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import secret_box  # noqa: E402
import retention  # noqa: E402
import account_deletion  # noqa: E402


class Secrets(unittest.TestCase):
    def setUp(self):
        from cryptography.fernet import Fernet
        os.environ["SECRETS_ENC_KEY"] = Fernet.generate_key().decode()

    def test_roundtrip_and_not_plaintext(self):
        sealed = secret_box.seal("123:ABC-token")
        self.assertTrue(sealed.startswith("enc1:"))
        self.assertNotIn("ABC", sealed)
        self.assertEqual(secret_box.unseal(sealed), "123:ABC-token")

    def test_legacy_plaintext_passes_through(self):
        self.assertEqual(secret_box.unseal("123:old"), "123:old")

    def test_fails_closed_without_key(self):
        os.environ.pop("SECRETS_ENC_KEY")
        with self.assertRaises(RuntimeError):
            secret_box.seal("x")

    def test_wrong_key_is_unavailable_not_a_crash(self):
        sealed = secret_box.seal("tok")
        from cryptography.fernet import Fernet
        os.environ["SECRETS_ENC_KEY"] = Fernet.generate_key().decode()
        self.assertIsNone(secret_box.unseal(sealed))

    def test_invite_hash_is_sha256_hex(self):
        h = secret_box.hash_token("abc")
        self.assertEqual(len(h), 64)
        self.assertNotEqual(h, "abc")


class _Cur:
    rowcount = 0
    def __init__(self): self.sql = []
    def execute(self, sql, params=None): self.sql.append(sql)


class Retention(unittest.TestCase):
    def test_purges_three_tables(self):
        cur = _Cur()
        out = retention.purge(cur)
        self.assertEqual(set(out), {"risk_ip_log", "device_profiles", "user_preference_audit"})
        joined = " ".join(cur.sql)
        self.assertIn("DELETE FROM risk_ip_log", joined)
        self.assertIn("SET client_ip = NULL", joined)


class DeletionCoverage(unittest.TestCase):
    def test_tables_flagged_in_pii_inventory_are_covered(self):
        covered = set(account_deletion.BY_USER_ID) | set(account_deletion.BY_CLERK_ID)
        for t in ("apply_events", "device_profiles", "risk_ip_log", "user_preference_audit",
                  "organization_members", "api_keys", "digest_sends", "campaign_sends"):
            self.assertIn(t, covered)


class PostHogErase(unittest.TestCase):
    def test_unconfigured_is_false_and_makes_no_call(self):
        from unittest import mock
        for k in ("POSTHOG_PERSONAL_API_KEY", "POSTHOG_PROJECT_ID"):
            os.environ.pop(k, None)
        with mock.patch("urllib.request.urlopen") as op:
            self.assertFalse(account_deletion.erase_posthog_person("user_x"))
            op.assert_not_called()


if __name__ == "__main__":
    unittest.main()
