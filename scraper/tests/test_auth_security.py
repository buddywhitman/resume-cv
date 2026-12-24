"""Verifies the real fix, not just that endpoints still respond: without
ENABLE_DEV_BYPASS, an unverified clerk_id claim must NOT be trusted as that user's real
identity. Before this fix, anyone could read another user's profile, résumé-matched
jobs, or is_pro status by simply passing `?clerk_id=<their id>` - no session token
checked anywhere. This spins up dashboard.py with ENABLE_DEV_BYPASS explicitly off
(the production posture) rather than relying on the .env/CI convenience default.
"""
import base64
import json
import os
import subprocess
import sys
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from server_wait import wait_listening

PORT = 8093
BASE_URL = f"http://localhost:{PORT}"
DASHBOARD_PY = Path(__file__).parent.parent / "dashboard.py"
ADMIN_EMAIL = "e2e-admin@test.local"
ADMIN_PASSWORD = "e2e-test-password"


class TestAuthSecurity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        env = os.environ.copy()
        env["ENABLE_DEV_BYPASS"] = "false"  # the real production posture
        env["ADMIN_EMAIL"] = ADMIN_EMAIL
        env["ADMIN_PASSWORD"] = ADMIN_PASSWORD
        cls.server_proc = subprocess.Popen([sys.executable, str(DASHBOARD_PY), "--port", str(PORT)], env=env)
        wait_listening(PORT, cls.server_proc)

    @classmethod
    def tearDownClass(cls):
        if cls.server_proc:
            cls.server_proc.terminate()
            cls.server_proc.wait(timeout=15)   # the next suite reuses the port

    def get_json(self, path, headers=None):
        req = urllib.request.Request(f"{BASE_URL}{path}", headers=headers or {})
        with urllib.request.urlopen(req) as resp:
            return json.loads(resp.read().decode())

    def test_unverified_clerk_id_claim_is_not_trusted(self):
        """No Authorization header + a specific (non-"dev_admin") claimed clerk_id must
        be treated as anonymous, not as that user - this is the actual vulnerability."""
        victim = self.get_json("/api/user/profile?clerk_id=some_real_victim_user")
        anon = self.get_json("/api/user/profile?clerk_id=dev_admin")
        # Both must resolve to the same (anonymous) identity server-side - an unverified
        # claim of "some_real_victim_user" must not produce a referral_code, is_pro, or
        # any other field derived from that specific identity.
        self.assertEqual(victim["referral_code"], anon["referral_code"])
        self.assertEqual(victim["clerk_id"], anon["clerk_id"])

    def test_garbage_bearer_token_falls_back_to_anonymous_not_500(self):
        res = self.get_json(
            "/api/user/profile?clerk_id=someone",
            headers={"Authorization": "Bearer not.a.real.jwt"},
        )
        self.assertIn("clerk_id", res)  # didn't crash, just ignored the bad token

    def test_admin_endpoints_require_basic_auth(self):
        for path in ("/admin", "/api/admin/users"):
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(f"{BASE_URL}{path}")
            self.assertEqual(ctx.exception.code, 401, f"{path} should require auth")

    def test_admin_endpoints_accept_correct_basic_auth(self):
        auth = "Basic " + base64.b64encode(f"{ADMIN_EMAIL}:{ADMIN_PASSWORD}".encode()).decode()
        req = urllib.request.Request(f"{BASE_URL}/api/admin/users", headers={"Authorization": auth})
        with urllib.request.urlopen(req) as resp:
            self.assertEqual(resp.status, 200)

    def test_admin_endpoints_reject_wrong_password(self):
        auth = "Basic " + base64.b64encode(f"{ADMIN_EMAIL}:wrong-password".encode()).decode()
        req = urllib.request.Request(f"{BASE_URL}/api/admin/users", headers={"Authorization": auth})
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(req)
        self.assertEqual(ctx.exception.code, 401)

    def test_dev_bypass_pro_endpoint_disabled_in_production_posture(self):
        data = json.dumps({"clerk_id": "anyone", "enable": True}).encode()
        req = urllib.request.Request(f"{BASE_URL}/api/dev/bypass-pro", data=data, headers={"Content-Type": "application/json"})
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(req)
        self.assertEqual(ctx.exception.code, 404)

    def test_anonymous_browsing_still_works(self):
        """The fix must not break guest/free-preview browsing - only impersonation."""
        res = self.get_json("/api/jobs?clerk_id=dev_admin")
        self.assertIn("jobs", res)


if __name__ == "__main__":
    unittest.main()
