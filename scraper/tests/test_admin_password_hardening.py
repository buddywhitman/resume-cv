"""The admin password is stored salted and slow, and a generated one is never logged.

Both came from the 13 December audit: an unsalted SHA-256 in admin_users, and the
auto-generated password written to the log (which ships to Axiom).
"""
import hashlib
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import dashboard  # noqa: E402

DASH = open(os.path.join(os.path.dirname(dashboard.__file__), "dashboard.py"), encoding="utf-8").read()


class TestAdminPasswordHash(unittest.TestCase):
    def test_not_a_plain_sha256(self):
        self.assertNotEqual(dashboard.admin_password_hash("hunter2"),
                            hashlib.sha256(b"hunter2").hexdigest())

    def test_deterministic_and_password_specific(self):
        a = dashboard.admin_password_hash("one")
        self.assertEqual(a, dashboard.admin_password_hash("one"))
        self.assertNotEqual(a, dashboard.admin_password_hash("two"))

    def test_login_paths_compare_the_slow_hash(self):
        self.assertNotIn('hashlib.sha256(password.encode("utf-8")).hexdigest()', DASH)
        self.assertGreaterEqual(DASH.count("admin_password_hash(password)"), 2)


class TestGeneratedPasswordIsNotLogged(unittest.TestCase):
    def test_the_log_line_carries_no_password(self):
        i = DASH.index('log.warning("ADMIN_PASSWORD is not set')
        line = DASH[i:i + 220]
        self.assertNotIn("ADMIN_PASSWORD,", line)
        self.assertNotIn("%s", line)

    def test_the_old_logging_form_is_gone(self):
        self.assertNotIn("generated a one-time admin password for this run: %s", DASH)


if __name__ == "__main__":
    unittest.main()


class TestNoSigningSecretInSource(unittest.TestCase):
    """With nothing configured the signing key is random per process, not a constant."""

    def test_no_dev_only_constants(self):
        base = os.path.dirname(dashboard.__file__)
        for name in ("oauth_flow.py", "apply_tracking.py", "email_unsubscribe.py"):
            src = open(os.path.join(base, name), encoding="utf-8").read()
            self.assertNotIn("dev-only", src, name)
            self.assertIn("os.urandom(32)", src, name)

    def test_unconfigured_secret_is_not_the_old_constant(self):
        import apply_tracking
        import email_unsubscribe
        import oauth_flow
        env = {k: v for k, v in os.environ.items() if k not in (
            "APPLY_LINK_SECRET", "EMAIL_UNSUB_SECRET", "ADMIN_PASSWORD", "OAUTH_SIGNING_SECRET")}
        from unittest.mock import patch
        with patch.dict(os.environ, env, clear=True):
            for mod, old in ((apply_tracking, b"dev-only-apply-secret"),
                             (email_unsubscribe, b"dev-only-unsub-secret"),
                             (oauth_flow, b"dev-only-oauth-secret")):
                self.assertNotEqual(mod._secret(), old)
                self.assertEqual(len(mod._secret()), 32)
