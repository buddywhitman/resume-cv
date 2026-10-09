"""Integration tests for Role and Feedback reporting flows and Ops Console moderation.

Covers:
1. Role card report button and modal UI in dashboard_template.html
2. Feedback card report button and modal UI in dashboard_template.html
3. POST /api/reports/role validation and submission
4. GET /api/admin/reports/roles with admin auth check
5. GET /api/admin/diagnose-role telemetry / trace generation
6. POST /api/admin/reports/role-action with in-app notice notification dispatch
7. POST /api/reports/feedback validation and submission
8. GET /api/admin/reports/feedback with admin auth check
9. POST /api/admin/reports/feedback-action (delete / ignore) with in-app notice notification dispatch
"""
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
SCRAPER_DIR = os.path.dirname(HERE)
sys.path.insert(0, SCRAPER_DIR)

try:
    import psycopg2
    _DSN = os.environ.get("DATABASE_URL", "postgresql://postgres@localhost/job_alerts")
    _c = psycopg2.connect(_DSN, connect_timeout=3)
    _c.close()
    _HAVE_DB = True
except Exception:
    _HAVE_DB = False


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def call(url, payload=None, headers=None, method=None):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method or ("POST" if data else "GET"))
    req.add_header("Content-Type", "application/json")
    for k, v in (headers or {}).items():
        req.add_header(k, v)
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status, json.loads(r.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        body = e.read().decode()
        try:
            return e.code, json.loads(body or "{}")
        except ValueError:
            return e.code, {"raw": body}


class TestReportTemplateElements(unittest.TestCase):
    def setUp(self):
        tmpl_path = os.path.join(SCRAPER_DIR, "dashboard_template.html")
        with open(tmpl_path, "r", encoding="utf-8") as f:
            self.html = f.read()

    def test_role_report_button_and_styles(self):
        self.assertIn(".detail-close", self.html)
        self.assertIn("grid-auto-flow:column", self.html)
        self.assertIn(".detail-close .report-btn", self.html)
        self.assertIn("aspect-ratio:1/1", self.html)
        self.assertIn("data-report-job", self.html)
        self.assertIn('id="shReportRole"', self.html)
        self.assertIn('id="roleReportReason"', self.html)
        self.assertIn('value="not_accepting_applications"', self.html)
        self.assertIn('value="not_claimed_role"', self.html)
        self.assertIn('value="not_eligible"', self.html)
        self.assertIn('value="garbage_listing"', self.html)
        self.assertIn('value="not_claimed_company"', self.html)
        self.assertIn('value="misclassified_mistagged"', self.html)
        self.assertIn('id="roleReportTagsIn"', self.html)
        self.assertIn('id="roleReportSubmitBtn"', self.html)

    def test_feedback_report_button_and_modal(self):
        self.assertIn("fb-report-btn", self.html)
        self.assertIn("data-report-fb", self.html)
        self.assertIn('id="shReportFeedback"', self.html)
        self.assertIn('id="fbReportReason"', self.html)
        self.assertIn('value="spam_advertising"', self.html)
        self.assertIn('value="harassment_hate"', self.html)
        self.assertIn('id="fbReportSubmitBtn"', self.html)


@unittest.skipUnless(_HAVE_DB, "requires live Postgres database")
class TestReportFlowsE2E(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.port = free_port()
        cls.base = f"http://127.0.0.1:{cls.port}"
        env = dict(os.environ, ENABLE_DEV_BYPASS="true",
                   ADMIN_EMAIL="reports-admin@test.local",
                   ADMIN_PASSWORD="reports-admin-pass")
        cls.log = tempfile.TemporaryFile()
        cls.addClassCleanup(cls.log.close)
        cls.proc = subprocess.Popen(
            [sys.executable, "dashboard.py", "--port", str(cls.port)],
            cwd=SCRAPER_DIR, env=env,
            stdout=cls.log, stderr=subprocess.STDOUT)
        for _ in range(60):
            try:
                urllib.request.urlopen(cls.base + "/api/domains", timeout=2).read()
                break
            except Exception:
                if cls.proc.poll() is not None:
                    raise RuntimeError("dashboard exited:\n" +
                                       (cls.log.seek(0) or cls.log.read()).decode(errors="replace")[-3000:])
                time.sleep(0.5)
        else:
            raise RuntimeError("dashboard did not start in time")

        # Admin login
        req = urllib.request.Request(
            cls.base + "/admin/login",
            data=b"email=reports-admin@test.local&password=reports-admin-pass",
            method="POST")
        req.add_header("Content-Type", "application/x-www-form-urlencoded")
        opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor())
        opener.open(req, timeout=10)
        cls._cookie_opener = opener

    @classmethod
    def tearDownClass(cls):
        if cls.proc:
            cls.proc.terminate()
            try:
                cls.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                cls.proc.kill()

    def setUp(self):
        self.clerk = "clerk_rep_" + uuid.uuid4().hex[:10]
        self.conn = psycopg2.connect(_DSN)
        with self.conn.cursor() as cur:
            # Seed a test job
            cur.execute("""
                INSERT INTO jobs (fingerprint, target_id, company, title, url, location, is_active, posted_at, scraped_at)
                VALUES (%s, 'test_target', 'TestCorp', 'Software Engineer', 'https://example.com/job/1', 'Remote', true, NOW(), NOW())
                ON CONFLICT (fingerprint) DO UPDATE SET is_active = true
                RETURNING id;
            """, (f"fp_{self.clerk}",))
            self.job_id = cur.fetchone()[0]

            # Seed a test feedback idea
            cur.execute("""
                INSERT INTO feedback_ideas (title, description, tag, upvotes, downvotes)
                VALUES ('Spam idea', 'Buy crypto now at scam.com', 'Feature request', 0, 0)
                RETURNING id;
            """)
            self.fb_id = cur.fetchone()[0]
        self.conn.commit()

    def tearDown(self):
        with self.conn.cursor() as cur:
            cur.execute("DELETE FROM reported_roles WHERE reporter_clerk_id = %s;", (self.clerk,))
            cur.execute("DELETE FROM reported_feedback WHERE reporter_clerk_id = %s;", (self.clerk,))
            cur.execute("DELETE FROM user_notices WHERE clerk_id = %s;", (self.clerk,))
            cur.execute("DELETE FROM feedback_ideas WHERE id = %s;", (self.fb_id,))
            cur.execute("DELETE FROM jobs WHERE id = %s;", (self.job_id,))
        self.conn.commit()
        self.conn.close()

    def admin_call(self, path, payload=None, method=None):
        data = json.dumps(payload).encode() if payload is not None else None
        req = urllib.request.Request(self.base + path, data=data,
                                     method=method or ("POST" if data else "GET"))
        req.add_header("Content-Type", "application/json")
        try:
            with self._cookie_opener.open(req, timeout=15) as r:
                return r.status, json.loads(r.read().decode() or "{}")
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read().decode() or "{}")

    # --- Role Reporting Tests ---

    def test_role_report_validation(self):
        s, d = call(self.base + "/api/reports/role", {"role_title": "SWE"})
        self.assertEqual(s, 400)
        self.assertIn("job_id", d.get("error", ""))

    def test_role_report_submit_and_admin_diagnose_flow(self):
        # 1. User submits role report
        s, d = call(self.base + "/api/reports/role", {
            "job_id": self.job_id,
            "role_title": "Software Engineer",
            "company": "TestCorp",
            "url": "https://example.com/job/1",
            "reason": "misclassified_mistagged",
            "reason_label": "Misclassified / mistagged role",
            "suggested_tags": "Python, Django, Backend",
            "notes": "Tag is marked as DevOps but this is Backend",
            "clerk_id": self.clerk,
            "email": "reporter@example.com"
        })
        self.assertEqual(s, 200)
        self.assertTrue(d.get("success"))
        rep_id = d.get("report_id")
        self.assertIsNotNone(rep_id)

        # 2. Public / unauthenticated cannot view admin reports
        s_unauth, _ = call(self.base + "/api/admin/reports/roles")
        self.assertEqual(s_unauth, 401)

        # 3. Admin fetches reported roles list
        s_admin, d_admin = self.admin_call("/api/admin/reports/roles")
        self.assertEqual(s_admin, 200)
        rep_entry = next((r for r in d_admin.get("reports", []) if r["id"] == rep_id), None)
        self.assertIsNotNone(rep_entry)
        self.assertEqual(rep_entry["reason"], "misclassified_mistagged")
        self.assertEqual(rep_entry["suggested_tags"], "Python, Django, Backend")

        # 4. Admin clicks "Debug/Diagnose" -> gets trace with Axiom/Sentry/PostHog
        s_diag, d_diag = self.admin_call(f"/api/admin/diagnose-role?job_id={self.job_id}&report_id={rep_id}")
        self.assertEqual(s_diag, 200)
        self.assertIn("role", d_diag)
        self.assertIn("telemetry", d_diag)
        self.assertIn("debug_trace", d_diag)
        trace_str = d_diag.get("debug_trace", "")
        self.assertIn("axiom", trace_str)
        self.assertIn("sentry", trace_str)
        self.assertIn("posthog", trace_str)

        # 5. Admin resolves report with comments -> triggers user notification
        s_act, d_act = self.admin_call("/api/admin/reports/role-action", {
            "report_id": rep_id,
            "action": "resolve",
            "comments": "Fixed tags to Backend, Python, Django."
        })
        self.assertEqual(s_act, 200)
        self.assertTrue(d_act.get("success"))

        # 6. Verify reporter received in-app notification
        s_notif, d_notif = call(f"{self.base}/api/user/notifications?clerk_id={self.clerk}")
        self.assertEqual(s_notif, 200)
        notifs = d_notif.get("notifications", [])
        rep_notif = next((n for n in notifs if n.get("kind") == "report"), None)
        self.assertIsNotNone(rep_notif)
        self.assertIn("Update on reported role", rep_notif["title"])
        self.assertIn("Fixed tags to Backend", rep_notif["body"])

    def test_role_report_deactivate_action(self):
        # User reports role is no longer accepting applications
        s, d = call(self.base + "/api/reports/role", {
            "job_id": self.job_id,
            "role_title": "Software Engineer",
            "company": "TestCorp",
            "reason": "not_accepting_applications",
            "reason_label": "Not accepting applications anymore",
            "clerk_id": self.clerk
        })
        self.assertEqual(s, 200)
        rep_id = d["report_id"]

        # Admin deactivates role
        s_act, d_act = self.admin_call("/api/admin/reports/role-action", {
            "report_id": rep_id,
            "action": "deactivate",
            "comments": "Job closed on external career portal."
        })
        self.assertEqual(s_act, 200)

        # Job is now deactivated in database
        with self.conn.cursor() as cur:
            cur.execute("SELECT is_active FROM jobs WHERE id = %s;", (self.job_id,))
            is_active = cur.fetchone()[0]
        self.assertFalse(is_active)

    # --- Feedback Reporting Tests ---

    def test_feedback_report_validation(self):
        s, d = call(self.base + "/api/reports/feedback", {"feedback_title": "Idea"})
        self.assertEqual(s, 400)
        self.assertIn("feedback_id", d.get("error", ""))

    def test_feedback_report_and_moderation_flow(self):
        # 1. User reports feedback item
        s, d = call(self.base + "/api/reports/feedback", {
            "feedback_id": self.fb_id,
            "feedback_title": "Spam idea",
            "feedback_description": "Buy crypto now at scam.com",
            "reason": "spam_advertising",
            "reason_label": "Spam or promotional advertising",
            "notes": "Obvious crypto spam bot",
            "clerk_id": self.clerk,
            "email": "reporter@example.com"
        })
        self.assertEqual(s, 200)
        self.assertTrue(d.get("success"))
        rep_id = d.get("report_id")
        self.assertIsNotNone(rep_id)

        # 2. Admin retrieves feedback reports
        s_admin, d_admin = self.admin_call("/api/admin/reports/feedback")
        self.assertEqual(s_admin, 200)
        fb_entry = next((r for r in d_admin.get("reports", []) if r["id"] == rep_id), None)
        self.assertIsNotNone(fb_entry)
        self.assertEqual(fb_entry["reason"], "spam_advertising")

        # 3. Admin chooses "delete" -> removes UGC item and notifies reporter
        s_act, d_act = self.admin_call("/api/admin/reports/feedback-action", {
            "report_id": rep_id,
            "action": "delete",
            "comments": "Violates anti-spam guidelines."
        })
        self.assertEqual(s_act, 200)

        # Verify feedback idea removed
        with self.conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM feedback_ideas WHERE id = %s;", (self.fb_id,))
            count = cur.fetchone()[0]
        self.assertEqual(count, 0)

        # Verify reporter notified
        s_notif, d_notif = call(f"{self.base}/api/user/notifications?clerk_id={self.clerk}")
        self.assertEqual(s_notif, 200)
        notifs = d_notif.get("notifications", [])
        fb_notif = next((n for n in notifs if "feedback report" in n.get("title", "").lower()), None)
        self.assertIsNotNone(fb_notif)
        self.assertIn("removed the violating content", fb_notif["body"])
        self.assertIn("anti-spam", fb_notif["body"])

    def test_feedback_report_ignore_action(self):
        # Re-seed an idea
        with self.conn.cursor() as cur:
            cur.execute("""
                INSERT INTO feedback_ideas (title, description, tag, upvotes, downvotes)
                VALUES ('Legit proposal', 'Add dark mode contrast slider', 'Feature request', 0, 0)
                RETURNING id;
            """)
            new_fb_id = cur.fetchone()[0]
        self.conn.commit()

        try:
            s, d = call(self.base + "/api/reports/feedback", {
                "feedback_id": new_fb_id,
                "feedback_title": "Legit proposal",
                "reason": "other",
                "reason_label": "Other issue",
                "notes": "I disagree with this",
                "clerk_id": self.clerk
            })
            self.assertEqual(s, 200)
            rep_id = d["report_id"]

            # Admin ignores report with reason
            s_act, d_act = self.admin_call("/api/admin/reports/feedback-action", {
                "report_id": rep_id,
                "action": "ignore",
                "reason": "Constructive product feature suggestion."
            })
            self.assertEqual(s_act, 200)

            # Reporter receives notice with reason
            s_notif, d_notif = call(f"{self.base}/api/user/notifications?clerk_id={self.clerk}")
            self.assertEqual(s_notif, 200)
            notifs = d_notif.get("notifications", [])
            ign_notif = next((n for n in notifs if "Constructive product" in n.get("body", "")), None)
            self.assertIsNotNone(ign_notif)
            self.assertIn("reviewed and kept the content", ign_notif["body"])
        finally:
            with self.conn.cursor() as cur:
                cur.execute("DELETE FROM feedback_ideas WHERE id = %s;", (new_fb_id,))
            self.conn.commit()


if __name__ == "__main__":
    unittest.main()
