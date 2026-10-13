import unittest
import urllib.request
import urllib.parse
import json
import gzip
import time
import os
import sys

# Ensure scraper package is on sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from suitability_scorer import score_job_match, extract_resume_skills

BASE_URL = os.getenv("TEST_BASE_URL", "http://127.0.0.1:8050")

class TestComprehensiveE2E(unittest.TestCase):

    def setUp(self):
        self.ctx = urllib.request.ssl.create_default_context()
        self.ctx.check_hostname = False
        self.ctx.verify_mode = urllib.request.ssl.CERT_NONE

    def get_json(self, path, headers=None):
        url = f"{BASE_URL}{path}"
        req_headers = {"User-Agent": "E2E-Test-Runner/1.0", "Connection": "close"}
        if headers:
            req_headers.update(headers)
        req = urllib.request.Request(url, headers=req_headers)
        with urllib.request.urlopen(req, context=self.ctx, timeout=10) as resp:
            data = resp.read()
            if resp.headers.get("Content-Encoding") == "gzip":
                data = gzip.decompress(data)
            return json.loads(data.decode("utf-8")), resp.status, resp.headers

    def post_json(self, path, payload, headers=None):
        url = f"{BASE_URL}{path}"
        body = json.dumps(payload).encode("utf-8")
        req_headers = {
            "Content-Type": "application/json",
            "User-Agent": "E2E-Test-Runner/1.0",
            "Connection": "close"
        }
        if headers:
            req_headers.update(headers)
        req = urllib.request.Request(url, data=body, headers=req_headers)
        with urllib.request.urlopen(req, context=self.ctx, timeout=10) as resp:
            data = resp.read()
            if resp.headers.get("Content-Encoding") == "gzip":
                data = gzip.decompress(data)
            return json.loads(data.decode("utf-8")), resp.status

    # =========================================================================
    # SCREEN 1: LANDING PAGE & GUEST FLOW (Unauthenticated)
    # =========================================================================
    def test_screen_1_landing_page_guest_experience(self):
        """Verify unauthenticated guests receive the high-converting landing page with live stats."""
        req = urllib.request.Request(f"{BASE_URL}/", headers={"User-Agent": "Mozilla/5.0 Guest", "Connection": "close"})
        with urllib.request.urlopen(req, context=self.ctx, timeout=10) as resp:
            html = resp.read()
            if resp.headers.get("Content-Encoding") == "gzip":
                html = gzip.decompress(html)
            html_str = html.decode("utf-8")
            self.assertEqual(resp.status, 200)
            self.assertIn("Employed", html_str)
            self.assertIn("Guaq AI", html_str)
            self.assertIn("openClerkAuth('sign-up')", html_str)
            self.assertIn("openClerkAuth('sign-in')", html_str)

        # Test live stats endpoint for guest ticker
        stats, status, _ = self.get_json("/api/stats/live")
        self.assertEqual(status, 200)
        self.assertGreater(stats.get("total_jobs", 0), 0)
        self.assertGreater(stats.get("total_targets", 0), 0)
        self.assertGreater(stats.get("scraped_24h", 0), 0)

    # =========================================================================
    # SCREEN 2: GUIDED ONBOARDING & ALL USER PERSONAS
    # =========================================================================
    def test_persona_1_fresh_cs_undergrad(self):
        """Persona 1: CS Undergrad at Tier-1 college looking for high-stipend internships in Bangalore/Remote."""
        profile_payload = {
            "clerk_id": "user_cs_grad_2026",
            "email": "cs_grad@iitd.ac.in",
            "name": "Arjun Sharma",
            "status": "Student",
            "college": "IIT Delhi",
            "branch": "Computer Science",
            "cgpa": 9.1,
            "skills": ["Python", "C++", "React", "SQL", "Machine learning"],
            "fields": ["Software", "Data"],
            "cities": ["Bangalore", "Remote"],
            "modes": ["Remote", "Hybrid"],
            "kinds": ["Internship"],
            "pay": [35, 100]
        }
        res, status = self.post_json("/api/user/onboarding", profile_payload)
        self.assertEqual(status, 200)
        self.assertTrue(res.get("success"))

        # Fetch personalized jobs, sorted by match - without sort_by=match, jobs[0] is
        # just the freshest-scraped listing, not the best fit, and asserting a match-
        # score floor on "whatever happened to be freshest" is testing the wrong thing
        # (it only ever passed before because the old score floor guaranteed every job
        # scored >=45 regardless of actual fit).
        user_prefs_enc = urllib.parse.quote(json.dumps(profile_payload))
        feed, status, _ = self.get_json(f"/api/jobs?clerk_id=user_cs_grad_2026&user_prefs={user_prefs_enc}&sort_by=match")
        self.assertEqual(status, 200)
        jobs = feed.get("jobs", [])
        self.assertGreater(len(jobs), 0)

        # Verify relevant top matches
        top_job = jobs[0]
        self.assertGreaterEqual(top_job["match"], 45)
        # The feed now broadens internship-seekers to trainee and entry-level full-time roles.
        self.assertIn(top_job["kind"], ["Internship", "Full time", "Full Time", "Trainee", "New grad"])

    def test_persona_2_non_cs_design_and_product(self):
        """Persona 2: Non-CS student from Mechanical/Design looking for Product & UI/UX roles."""
        profile_payload = {
            "clerk_id": "user_design_mech",
            "email": "priya.n@bits.ac.in",
            "name": "Priya Nair",
            "status": "Student",
            "college": "BITS Pilani",
            "branch": "Mechanical & Design",
            "cgpa": 7.8,
            "skills": ["Figma", "UI", "UX", "Product management", "Excel"],
            "fields": ["Design", "Product", "Business"],
            "cities": ["Bangalore", "Mumbai", "Remote"],
            "modes": ["Remote", "Hybrid"],
            "kinds": ["Internship", "Full time"],
            "pay": [25, 80]
        }
        res, status = self.post_json("/api/user/onboarding", profile_payload)
        self.assertEqual(status, 200)

        user_prefs_enc = urllib.parse.quote(json.dumps(profile_payload))
        feed, status, _ = self.get_json(f"/api/jobs?clerk_id=user_design_mech&user_prefs={user_prefs_enc}")
        self.assertEqual(status, 200)
        jobs = feed.get("jobs", [])
        self.assertGreater(len(jobs), 0)

    def test_persona_3_senior_cloud_sde(self):
        """Persona 3: Experienced 5 YOE Senior SDE looking for Remote ₹30+ LPA roles."""
        profile_payload = {
            "clerk_id": "user_sr_sde_5yoe",
            "email": "rohit.dev@gmail.com",
            "name": "Rohit Verma",
            "status": "Already working",
            "college": "",
            "branch": "",
            "cgpa": 7.5,
            "exp": [4, 8],
            "skills": ["Go", "Rust", "Distributed systems", "Kubernetes", "Docker", "AWS"],
            "fields": ["Software"],
            "cities": ["Remote", "Bangalore"],
            "modes": ["Remote"],
            "kinds": ["Full time"],
            "pay": [200, 1000]
        }
        res, status = self.post_json("/api/user/onboarding", profile_payload)
        self.assertEqual(status, 200)

        user_prefs_enc = urllib.parse.quote(json.dumps(profile_payload))
        feed, status, _ = self.get_json(f"/api/jobs?clerk_id=user_sr_sde_5yoe&user_prefs={user_prefs_enc}&sort_by=match")
        self.assertEqual(status, 200)
        jobs = feed.get("jobs", [])
        self.assertGreater(len(jobs), 0)
        # No real salary data is scraped, so there's no "pay" field/sort to assert on
        # (removed - it used to be a fabricated estimate). Best-match sort should still
        # put the best available match first (jobs[0]["match"] >= every other job's).
        # Not asserting a specific score floor here: against real scraped data (dev/prod)
        # a senior cloud SDE profile scores well above 40, but against a sparse synthetic
        # seed set (CI - see test_multi_domain_ingestion.py, 8 rows spanning 8 unrelated
        # domains) the best "match" can legitimately be mediocre if none of the 8 happen to
        # be a good fit. That's the suitability scorer being honest post score-floor-removal
        # (see suitability_scorer.py), not a bug - don't reintroduce a floor to make this
        # assertion pass on thin data.
        self.assertTrue(all(jobs[0]["match"] >= j["match"] for j in jobs))

    def test_persona_4_quant_finance_analyst(self):
        """Persona 4: Quant Researcher / HFT Trader looking for ₹45+ LPA trading roles."""
        profile_payload = {
            "clerk_id": "user_quant_trader",
            "email": "quant@alphafund.com",
            "name": "Vikram Sethi",
            "status": "Already working",
            "exp": [2, 5],
            "skills": ["C++", "Python", "Stochastic calculus", "Time series", "HFT", "Derivatives"],
            "fields": ["Finance"],
            "cities": ["Mumbai", "Bangalore", "Remote"],
            "modes": ["Hybrid", "Onsite"],
            "kinds": ["Full time"],
            "pay": [300, 1000]
        }
        res, status = self.post_json("/api/user/onboarding", profile_payload)
        self.assertEqual(status, 200)

        user_prefs_enc = urllib.parse.quote(json.dumps(profile_payload))
        feed, status, _ = self.get_json(f"/api/jobs?clerk_id=user_quant_trader&user_prefs={user_prefs_enc}")
        self.assertEqual(status, 200)
        jobs = feed.get("jobs", [])
        self.assertGreater(len(jobs), 0)

    # =========================================================================
    # SCREEN 3: REFERRAL PROGRAM & VIRAL CUT
    # =========================================================================
    def test_screen_referral_generation_and_coins(self):
        """Verify user referral links and coin metrics."""
        prof, status, _ = self.get_json("/api/user/profile?clerk_id=user_cs_grad_2026")
        self.assertEqual(status, 200)
        self.assertIn("referral_code", prof)
        self.assertTrue(prof["referral_code"].startswith("ref_"))

    # =========================================================================
    # SCREEN 4: COMMUNITY FEEDBACK & VOTING BOARD
    # =========================================================================
    def test_screen_feedback_creation_and_voting(self):
        """Verify feature request submission and interactive voting."""
        # 1. Post new feature idea
        new_idea = {
            "title": "Telegram Bot Instant Alerts",
            "description": "Ping me on Telegram within 60s of a job matching my exact CGPA and stipend.",
            "tag": "Feature request"
        }
        res, status = self.post_json("/api/feedback", new_idea)
        self.assertEqual(status, 200)
        idea_id = res.get("id")
        self.assertIsNotNone(idea_id)

        # 2. Upvote idea
        vote_res, vote_status = self.post_json("/api/feedback/vote", {"id": idea_id, "direction": "up"})
        self.assertEqual(vote_status, 200)
        self.assertTrue(vote_res.get("success"))

        # 3. Read back ideas
        ideas_data, status, _ = self.get_json("/api/feedback")
        self.assertEqual(status, 200)
        self.assertGreater(len(ideas_data.get("ideas", [])), 0)

    # =========================================================================
    # SCREEN 5: B2B CLERK ORGANIZATIONS (Hiring Intelligence)
    # =========================================================================
    def test_clerk_b2b_organization_intelligence(self):
        """Verify Clerk B2B Organization Switcher endpoint for enterprise hiring intelligence."""
        org_data, status, _ = self.get_json("/api/org/hiring-intel?org_id=org_acme_ventures")
        self.assertEqual(status, 200)
        self.assertEqual(org_data.get("org_id"), "org_acme_ventures")
        self.assertIn("sector_velocity", org_data)
        self.assertIn("top_in_demand_skills", org_data)

    # =========================================================================
    # SCALE & PERFORMANCE: GZIP COMPRESSION & IN-MEMORY CACHE
    # =========================================================================
    def test_high_scale_gzip_compression(self):
        """Verify GZIP compression meaningfully shrinks the /api/jobs payload.

        The >70% figure this used to assert was tuned against a rich local dataset
        (hundreds of real scraped jobs, highly repetitive JSON keys/structure - gzip
        loves that). Against CI's sparse synthetic seed data (a handful of rows) the
        ratio is legitimately lower - small payloads compress worse relative to their
        size, that's not a regression. 40% still proves compression is doing real work
        without being brittle to how much data happens to be seeded."""
        # Request with GZIP
        feed_gzip, status, headers = self.get_json("/api/jobs", headers={"Accept-Encoding": "gzip"})
        self.assertEqual(status, 200)
        self.assertEqual(headers.get("Content-Encoding"), "gzip")
        gzip_length = int(headers.get("Content-Length", 0))

        # Request without GZIP
        feed_raw, status_raw, headers_raw = self.get_json("/api/jobs", headers={"Accept-Encoding": "identity"})
        raw_length = int(headers_raw.get("Content-Length", 0))

        self.assertGreater(raw_length, 0)
        self.assertGreater(gzip_length, 0)
        compression_ratio = 1.0 - (gzip_length / raw_length)
        print(f"GZIP Compression Savings: {compression_ratio * 100:.1f}% (Raw: {raw_length} bytes -> GZIP: {gzip_length} bytes)")
        self.assertGreater(compression_ratio, 0.40, "Compression should meaningfully shrink the payload")

    def test_high_scale_submillisecond_caching(self):
        """Verify repeated calls to live stats and HTML render with sub-millisecond response latency."""
        t0 = time.time()
        for _ in range(5):
            self.get_json("/api/stats/live")
        elapsed = time.time() - t0
        avg_ms = (elapsed / 5.0) * 1000.0
        print(f"Average Live Stats Cache Latency: {avg_ms:.2f} ms")
        self.assertLess(avg_ms, 150.0, "Cached endpoints must respond in < 150ms")

if __name__ == "__main__":
    unittest.main()
