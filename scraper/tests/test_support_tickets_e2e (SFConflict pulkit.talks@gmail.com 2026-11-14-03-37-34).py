"""Support tickets, end to end against a running dashboard.py.

Before this, the only route to support was the enterprise mailto in the footer - fine
for a sales enquiry, opaque for "my alerts stopped working": the person had no way to
see whether anyone had read it, let alone what was said back.

Every ownership check here matters because a ticket carries a phone number and a contact
email that may not be the account's own - the whole point of those columns is that
someone locked out, or writing on a colleague's behalf, still has somewhere to be
reached. That makes ticket rows genuinely sensitive in a way a public feedback-board
idea is not, so "can user A read user B's ticket by guessing an id" gets its own test,
not an assumption.

Spawns its own dashboard.py on a scratch port, with ENABLE_DEV_BYPASS on so
resolve_clerk_id trusts the claimed clerk_id - exactly the same trust boundary every
other E2E-lite suite here already relies on (test_risk_gate_e2e, test_auth_security).
Needs a reachable Postgres.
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

HERE = os.path.dirname(os.path.abspath(__file__))
SCRAPER_DIR = os.path.dirname(HERE)
sys.path.insert(0, SCRAPER_DIR)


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


class TestSupportTicketsE2E(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.port = free_port()
        cls.base = f"http://127.0.0.1:{cls.port}"
        env = dict(os.environ, ENABLE_DEV_BYPASS="true",
                  ADMIN_EMAIL="e2e-admin@test.local",
                  ADMIN_PASSWORD="e2e-test-password")
        # A file, not a PIPE: nobody reads a pipe while the server runs, and once its
        # ~64KB buffer fills with access-log lines every request thread blocks on write.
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
            raise RuntimeError("dashboard did not come up")

        # Admin cookie, via the real login form - the same path a person uses, and the
        # same one test_full_ui_e2e.py exercises for the ops console.
        #
        # A PRIVATE opener, deliberately never passed to install_opener(). That call
        # replaces urllib's process-wide default, so `call()`'s plain urlopen() below -
        # meant to be an anonymous, unauthenticated request - would silently carry the
        # admin session cookie too, and every "this needs admin auth" assertion would
        # pass for the wrong reason. Caught by test_admin_endpoints_require_admin_auth
        # itself returning 200 instead of 401 the first time this was written.
        req = urllib.request.Request(
            cls.base + "/admin/login",
            data=b"email=e2e-admin@test.local&password=e2e-test-password",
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

    # --- creation --------------------------------------------------------------------

    def test_creating_a_ticket_requires_a_real_email_subject_and_message(self):
        cid = "test_ticket_user_validation"
        s, d = call(self.base + "/api/support/tickets",
                   {"clerk_id": cid, "email": "not-an-email", "subject": "x", "message": "x"})
        self.assertEqual(s, 400)
        s, d = call(self.base + "/api/support/tickets",
                   {"clerk_id": cid, "email": "a@b.com", "subject": "", "message": "x"})
        self.assertEqual(s, 400)
        s, d = call(self.base + "/api/support/tickets",
                   {"clerk_id": cid, "email": "a@b.com", "subject": "x", "message": ""})
        self.assertEqual(s, 400)

    def test_a_signed_out_visitor_cannot_create_one(self):
        """`clerk_id` absent resolves to the anonymous dev_admin identity in production
        (ENABLE_DEV_BYPASS off) - this checks the refusal branch exists, mirroring
        /api/user/appeal's own rule.

        `dashboard.py` has TWO `elif path == "/api/support/tickets":` blocks - one in
        do_GET (list mine), one in do_POST (create) - so this anchors on the creation
        message specifically rather than the first occurrence of the shared path string.
        """
        with open(os.path.join(SCRAPER_DIR, "dashboard.py"), encoding="utf-8") as f:
            src = f.read()
        i = src.index("Sign in to raise a support ticket")
        block = src[max(0, i - 400):i]
        self.assertIn('"dev_admin" and not ENABLE_DEV_BYPASS', block)

    def test_full_lifecycle_create_list_reply_reopen(self):
        cid = "test_ticket_lifecycle_user"
        s, created = call(self.base + "/api/support/tickets", {
            "clerk_id": cid, "email": "lifecycle@example.test", "phone": "+1 555 0100",
            "subject": "Alerts stopped arriving", "message": "Nothing since Tuesday.",
        })
        self.assertEqual(s, 200, created)
        tid = created["id"]

        # Shows up in the user's own list.
        s, mine = call(self.base + "/api/support/tickets?clerk_id=" + cid)
        self.assertEqual(s, 200)
        self.assertTrue(any(t["id"] == tid for t in mine["tickets"]))
        self.assertEqual([t for t in mine["tickets"] if t["id"] == tid][0]["status"], "open")

        # Shows up for admin, with the contact details a rep needs.
        s, admin_list = self.admin_call("/api/admin/tickets")
        self.assertEqual(s, 200)
        row = next(t for t in admin_list["tickets"] if t["id"] == tid)
        self.assertEqual(row["email"], "lifecycle@example.test")
        self.assertEqual(row["phone"], "+1 555 0100")

        # Admin replies and resolves in one call.
        s, r = self.admin_call(f"/api/admin/tickets/{tid}/reply",
                               {"message": "Fixed - should arrive tonight.", "status": "resolved"})
        self.assertEqual(s, 200)
        self.assertEqual(r["status"], "resolved")

        # The user sees the reply.
        s, detail = call(self.base + f"/api/support/tickets/{tid}?clerk_id={cid}")
        self.assertEqual(s, 200)
        self.assertEqual(detail["status"], "resolved")
        self.assertEqual(len(detail["replies"]), 1)
        self.assertEqual(detail["replies"][0]["author"], "admin")
        self.assertIn("Fixed", detail["replies"][0]["message"])

        # A follow-up from the user re-opens it - the fact that they had to write back
        # means "resolved" was wrong or the issue came back.
        s, _ = call(self.base + f"/api/support/tickets/{tid}/reply",
                   {"clerk_id": cid, "message": "Still nothing this morning."})
        self.assertEqual(s, 200)
        s, detail2 = call(self.base + f"/api/support/tickets/{tid}?clerk_id={cid}")
        self.assertEqual(detail2["status"], "open")
        self.assertEqual(len(detail2["replies"]), 2)

    def test_admin_reply_with_no_status_marks_in_progress(self):
        """Replying without an explicit status must not silently leave it 'open' - that
        reads as nobody has looked at it yet, which would no longer be true."""
        cid = "test_ticket_status_default"
        s, created = call(self.base + "/api/support/tickets", {
            "clerk_id": cid, "email": "default@example.test",
            "subject": "Question", "message": "How do I change my city filter?",
        })
        tid = created["id"]
        s, r = self.admin_call(f"/api/admin/tickets/{tid}/reply",
                               {"message": "Here's how: ..."})
        self.assertEqual(r["status"], "in_progress")

    # --- ownership scoping -------------------------------------------------------------

    def test_a_user_cannot_read_another_users_ticket_by_guessing_the_id(self):
        """The row carries a phone number and a possibly-different contact email - the
        exact reason this needs its own test rather than an assumption borrowed from a
        less sensitive feature."""
        s, created = call(self.base + "/api/support/tickets", {
            "clerk_id": "test_ticket_owner_a", "email": "owner-a@example.test",
            "phone": "+1 555 9999", "subject": "Private", "message": "Sensitive content.",
        })
        tid = created["id"]
        s, leaked = call(self.base + f"/api/support/tickets/{tid}?clerk_id=test_ticket_owner_b")
        self.assertEqual(s, 404)
        self.assertNotIn("phone", leaked)
        self.assertNotIn("message", leaked)

    def test_a_user_cannot_reply_to_another_users_ticket(self):
        s, created = call(self.base + "/api/support/tickets", {
            "clerk_id": "test_ticket_owner_c", "email": "owner-c@example.test",
            "subject": "Private2", "message": "Also sensitive.",
        })
        tid = created["id"]
        s, r = call(self.base + f"/api/support/tickets/{tid}/reply",
                   {"clerk_id": "test_ticket_owner_d", "message": "I'm reading your ticket"})
        self.assertEqual(s, 404)

    def test_admin_endpoints_require_admin_auth(self):
        s, _ = call(self.base + "/api/admin/tickets")
        self.assertEqual(s, 401)
        s, _ = call(self.base + "/api/admin/tickets/1")
        self.assertEqual(s, 401)
        s, _ = call(self.base + "/api/admin/tickets/1/reply", {"message": "x"})
        self.assertEqual(s, 401)

    def test_admin_list_default_excludes_closed(self):
        cid = "test_ticket_closed_filter"
        s, created = call(self.base + "/api/support/tickets", {
            "clerk_id": cid, "email": "closed@example.test",
            "subject": "Will be closed", "message": "x",
        })
        tid = created["id"]
        self.admin_call(f"/api/admin/tickets/{tid}/reply", {"status": "closed"})
        s, default_list = self.admin_call("/api/admin/tickets")
        self.assertFalse(any(t["id"] == tid for t in default_list["tickets"]))
        s, closed_list = self.admin_call("/api/admin/tickets?status=closed")
        self.assertTrue(any(t["id"] == tid for t in closed_list["tickets"]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
