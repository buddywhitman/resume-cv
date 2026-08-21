import unittest
import urllib.request
import urllib.parse
import json
import sys
import time
import base64
import subprocess
import os
from pathlib import Path

PORT = 8092
BASE_URL = f"http://localhost:{PORT}"
DASHBOARD_PY = Path(__file__).parent.parent / "dashboard.py"
ADMIN_EMAIL = "e2e-admin@test.local"
ADMIN_PASSWORD = "e2e-test-password"
ADMIN_AUTH_HEADER = "Basic " + base64.b64encode(f"{ADMIN_EMAIL}:{ADMIN_PASSWORD}".encode()).decode()


class TestE2EAllUserPersonas(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Absolute path, not "scraper/dashboard.py" — this test is meant to be runnable
        # from either the repo root or scraper/ (see the two invocation styles documented
        # in CLAUDE.md), and a relative path silently resolves wrong from the latter,
        # leaving every test in this file failing with a bare "connection refused" that
        # doesn't point at the actual cause.
        env = os.environ.copy()
        env["ADMIN_EMAIL"] = ADMIN_EMAIL
        env["ADMIN_PASSWORD"] = ADMIN_PASSWORD
        cls.server_proc = subprocess.Popen([sys.executable, str(DASHBOARD_PY), "--port", str(PORT)], env=env)
        time.sleep(2.5)

    @classmethod
    def tearDownClass(cls):
        if cls.server_proc:
            cls.server_proc.terminate()

    def test_persona_1_free_tier_retail_customer(self):
        """User Story 1: Free Tier Retail Candidate exploring platform, paywall, & theme settings."""
        # 1. Fetch free jobs feed
        req = urllib.request.urlopen(f"{BASE_URL}/api/jobs?clerk_id=test_free_user")
        res = json.loads(req.read().decode())
        self.assertIn("jobs", res)
        self.assertGreater(res["total_count"], 0)

        # 2. Check Launch Week PPP Pricing
        ppp_req = urllib.request.urlopen(f"{BASE_URL}/api/pricing/ppp")
        ppp_res = json.loads(ppp_req.read().decode())
        self.assertTrue(ppp_res["eligible_for_ppp"])
        self.assertEqual(ppp_res["pro_monthly"], 199)
        self.assertEqual(ppp_res["ultimate_monthly"], 699)

    def test_persona_2_pro_ultimate_candidate_user(self):
        """User Story 2: Upgraded candidate using Resume Matcher, Referral Dorks, & Settings."""
        # 1. Dev Bypass Pro Upgrade
        bypass_data = json.dumps({"clerk_id": "test_pro_user", "enable": True}).encode()
        b_req = urllib.request.Request(f"{BASE_URL}/api/dev/bypass-pro", data=bypass_data, headers={"Content-Type": "application/json"})
        b_res = json.loads(urllib.request.urlopen(b_req).read().decode())
        self.assertTrue(b_res["is_pro"])

        # 2. Upload Resume Text & Query Suitability Match Feed
        prof_data = json.dumps({
            "clerk_id": "test_pro_user",
            "email": "pro@test.com",
            "name": "Pro User",
            "resume_text": "Python C++ Quantitative Trading PyTorch Machine Learning"
        }).encode()
        p_req = urllib.request.Request(f"{BASE_URL}/api/user/profile", data=prof_data, headers={"Content-Type": "application/json"})
        p_res = json.loads(urllib.request.urlopen(p_req).read().decode())
        self.assertTrue(p_res["success"])

        # 3. Query Jobs Sorted by Suitability Score
        jobs_req = urllib.request.urlopen(f"{BASE_URL}/api/jobs?clerk_id=test_pro_user&sort_by=suitability")
        jobs_res = json.loads(jobs_req.read().decode())
        self.assertTrue(jobs_res["is_pro"])
        self.assertGreater(len(jobs_res["jobs"]), 0)

        # 4. Fetch Referral Contacts for First Job
        job_id = jobs_res["jobs"][0]["id"]
        ref_req = urllib.request.urlopen(f"{BASE_URL}/api/job/{job_id}/referral-contacts")
        ref_res = json.loads(ref_req.read().decode())
        self.assertTrue(ref_res["success"])

    def test_persona_3_institutional_pe_analyst(self):
        """User Story 3: PE / Quant Fund Analyst auditing Headcount Velocity & Tech Investments."""
        # Hiring-velocity/sector-mix intelligence lives at /api/org/hiring-intel (the
        # B2B org-switcher shell), not a separate /api/admin/competitors endpoint.
        intel_req = urllib.request.urlopen(f"{BASE_URL}/api/org/hiring-intel?org_id=org_pe_analyst_test")
        intel_res = json.loads(intel_req.read().decode())
        self.assertIn("sector_velocity", intel_res)
        self.assertIn("candidate_pool_size", intel_res)

    def test_persona_4_admin_system_operator(self):
        """User Story 4: Admin Operator managing users, warnings, tier upgrades, appeals, & deletions."""
        # 1. Fetch Users List (requires HTTP Basic Auth — /admin and /api/admin/* verify
        # against ADMIN_EMAIL/ADMIN_PASSWORD now, not left wide open to anyone who finds
        # the URL)
        u_req = urllib.request.Request(f"{BASE_URL}/api/admin/users", headers={"Authorization": ADMIN_AUTH_HEADER})
        u_res = json.loads(urllib.request.urlopen(u_req).read().decode())
        self.assertIn("users", u_res)

        # 1b. Without credentials, the same endpoint must refuse.
        try:
            urllib.request.urlopen(f"{BASE_URL}/api/admin/users")
            self.fail("Expected /api/admin/users to require auth")
        except urllib.error.HTTPError as e:
            self.assertEqual(e.code, 401)

        if u_res["users"]:
            target_id = u_res["users"][0]["id"]

            # 2. Issue Warning
            w_data = json.dumps({"user_id": target_id, "action": "issue_warning", "warning_message": "E2E Test Warning"}).encode()
            w_req = urllib.request.Request(f"{BASE_URL}/api/admin/manage-user", data=w_data, headers={"Content-Type": "application/json", "Authorization": ADMIN_AUTH_HEADER})
            w_res = json.loads(urllib.request.urlopen(w_req).read().decode())
            self.assertTrue(w_res["success"])

            # 3. Upgrade Tier to Ultimate
            t_data = json.dumps({"user_id": target_id, "action": "update_tier", "plan_tier": "ultimate"}).encode()
            t_req = urllib.request.Request(f"{BASE_URL}/api/admin/manage-user", data=t_data, headers={"Content-Type": "application/json", "Authorization": ADMIN_AUTH_HEADER})
            t_res = json.loads(urllib.request.urlopen(t_req).read().decode())
            self.assertTrue(t_res["success"])

            # 4. Submit & Resolve Appeal
            app_data = json.dumps({"user_id": target_id, "action": "submit_appeal", "appeal_text": "Shared with laptop"}).encode()
            app_req = urllib.request.Request(f"{BASE_URL}/api/admin/manage-user", data=app_data, headers={"Content-Type": "application/json", "Authorization": ADMIN_AUTH_HEADER})
            app_res = json.loads(urllib.request.urlopen(app_req).read().decode())
            self.assertTrue(app_res["success"])

if __name__ == "__main__":
    unittest.main()
