"""Resend and PostHog webhooks, and company-alert email digests.

Pure logic and a fake DB connection: no server, no real network. The Resend signature test
builds the Svix signature the same way Resend does, so a regression in verify_standard_webhook
shows up here and not in production.
"""
import base64
import hashlib
import hmac
import io
import os
import sys
import time
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
SCRAPER_DIR = os.path.dirname(HERE)
sys.path.insert(0, SCRAPER_DIR)

import email_alerts  # noqa: E402
import security_engine  # noqa: E402
import webhook_handlers  # noqa: E402

RESEND_SECRET = "whsec_" + base64.b64encode(b"resend-test-secret-bytes").decode()


def svix_headers(secret, body: bytes, msg_id="msg_1", ts=None):
    ts = str(int(time.time()) if ts is None else ts)
    key = base64.b64decode(secret.split("_", 1)[1])
    sig = base64.b64encode(hmac.new(key, f"{msg_id}.{ts}.{body.decode()}".encode(),
                                    hashlib.sha256).digest()).decode()
    return {"svix-id": msg_id, "svix-timestamp": ts, "svix-signature": f"v1,{sig}"}


class FakeCursor:
    def __init__(self, conn):
        self.conn = conn
        self.rowcount = 1
        self.last = None

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, sql, params=None):
        self.conn.statements.append((sql, params))
        self.last = (sql, params)
        # Simulate ON CONFLICT DO NOTHING for webhook_events: a repeat key inserts nothing.
        if "webhook_events" in sql and "INSERT" in sql:
            key = (params[0], params[1])
            self.rowcount = 0 if key in self.conn.seen else 1
            self.conn.seen.add(key)

    def fetchone(self):
        return None

    def fetchall(self):
        return []


class FakeConn:
    def __init__(self):
        self.statements = []
        self.seen = set()
        self.commits = 0

    def cursor(self):
        return FakeCursor(self)

    def commit(self):
        self.commits += 1

    def rollback(self):
        pass


class CadenceTests(unittest.TestCase):
    NOW = datetime(2026, 10, 5, 12, 0, tzinfo=timezone.utc)

    def test_free_never_gets_email(self):
        self.assertFalse(email_alerts.is_due("free", None, self.NOW))

    def test_pro_is_weekly(self):
        self.assertTrue(email_alerts.is_due("pro", self.NOW - timedelta(days=7), self.NOW))
        self.assertFalse(email_alerts.is_due("pro", self.NOW - timedelta(days=6, hours=23), self.NOW))

    def test_ultimate_is_daily(self):
        self.assertTrue(email_alerts.is_due("ultimate", self.NOW - timedelta(days=1), self.NOW))
        self.assertFalse(email_alerts.is_due("ultimate", self.NOW - timedelta(hours=23), self.NOW))

    def test_never_sent_is_due_immediately(self):
        self.assertTrue(email_alerts.is_due("pro", None, self.NOW))


class RenderTests(unittest.TestCase):
    def test_subject_counts_and_names_companies(self):
        rows = [{"id": 1, "company": "Acme", "role": "Engineer", "url": "https://x/1"},
                {"id": 2, "company": "Beta", "role": "Analyst", "url": None}]
        subject, text, html = email_alerts.render(rows)
        self.assertEqual(subject, "2 new roles at Acme, Beta")
        self.assertIn("Engineer — Acme", text)

    def test_single_role_is_singular(self):
        subject, _, _ = email_alerts.render([{"id": 1, "company": "Acme", "role": "E", "url": None}])
        self.assertTrue(subject.startswith("1 new role at"))

    def test_role_text_is_escaped_in_html(self):
        rows = [{"id": 1, "company": "<b>x</b>", "role": "<script>alert(1)</script>",
                 "url": "https://ok.example/?a=1&b=2"}]
        _, _, html = email_alerts.render(rows)
        self.assertNotIn("<script>alert(1)</script>", html)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", html)
        self.assertIn("&lt;b&gt;x&lt;/b&gt;", html)

    def test_address_hash_is_case_insensitive_and_not_plaintext(self):
        h = email_alerts.address_hash("Person@Example.com ")
        self.assertEqual(h, email_alerts.address_hash("person@example.com"))
        self.assertNotIn("person", h)
        self.assertEqual(len(h), 64)


class RunDueTests(unittest.TestCase):
    NOW = datetime(2026, 10, 5, 12, 0, tzinfo=timezone.utc)

    def _conn_with(self, users, pending, suppressed=()):
        conn = FakeConn()

        class C(FakeCursor):
            def fetchall(_self):
                sql = _self.last[0]
                if "FROM email_alert_state s JOIN users" in sql:
                    return users
                if "FROM company_alert_notifications n" in sql:
                    return pending
                return []

            def fetchone(_self):
                sql = _self.last[0]
                if "email_suppressions" in sql:
                    return (1,) if _self.last[1][0] in suppressed else None
                return None

        conn.cursor = lambda: C(conn)
        return conn

    def test_sends_digest_and_marks_rows_once(self):
        sent = []
        conn = self._conn_with(
            users=[("user_a", None, "a@example.com", "pro")],
            pending=[(9, "Acme", "Eng", "https://x")])
        counts = email_alerts.run_due(conn, now=self.NOW,
                                      sender=lambda *a: sent.append(a) or "id")
        self.assertEqual(counts["sent"], 1)
        self.assertEqual(counts["notifications_marked"], 1)
        self.assertEqual(sent[0][0], "a@example.com")
        marks = [s for s in conn.statements if "SET emailed_at" in s[0]]
        self.assertEqual(len(marks), 1)

    def test_not_due_user_is_skipped_without_sending(self):
        sent = []
        conn = self._conn_with(
            users=[("user_a", self.NOW - timedelta(hours=2), "a@example.com", "ultimate")],
            pending=[(9, "Acme", "Eng", None)])
        counts = email_alerts.run_due(conn, now=self.NOW, sender=lambda *a: sent.append(a))
        self.assertEqual(counts["skipped_not_due"], 1)
        self.assertEqual(sent, [])

    def test_suppressed_address_is_never_emailed(self):
        sent = []
        conn = self._conn_with(
            users=[("user_a", None, "bounced@example.com", "pro")],
            pending=[(9, "Acme", "Eng", None)],
            suppressed=(email_alerts.address_hash("bounced@example.com"),))
        counts = email_alerts.run_due(conn, now=self.NOW, sender=lambda *a: sent.append(a))
        self.assertEqual(counts["skipped_suppressed"], 1)
        self.assertEqual(sent, [])

    def test_failed_send_leaves_rows_unsent_for_retry(self):
        conn = self._conn_with(
            users=[("user_a", None, "a@example.com", "pro")],
            pending=[(9, "Acme", "Eng", None)])

        def boom(*a):
            raise OSError("network down")

        counts = email_alerts.run_due(conn, now=self.NOW, sender=boom)
        self.assertEqual(counts["failed"], 1)
        self.assertFalse([s for s in conn.statements if "SET emailed_at" in s[0]])

    def test_no_api_key_sends_nothing(self):
        with mock.patch.object(email_alerts, "RESEND_API_KEY", ""):
            conn = self._conn_with(users=[("u", None, "a@example.com", "pro")], pending=[])
            counts = email_alerts.run_due(conn, now=self.NOW)
        self.assertEqual(counts["sent"], 0)


class ResendWebhookTests(unittest.TestCase):
    BODY = b'{"type":"email.bounced","created_at":"2026-10-05T12:00:00Z","data":{"email_id":"e1","to":["Bad@Example.com"]}}'

    def setUp(self):
        self._secret = security_engine.RESEND_WEBHOOK_SIGNING_SECRET
        security_engine.RESEND_WEBHOOK_SIGNING_SECRET = RESEND_SECRET

    def tearDown(self):
        security_engine.RESEND_WEBHOOK_SIGNING_SECRET = self._secret

    def test_valid_signature_accepted(self):
        evt = security_engine.verify_resend_webhook(self.BODY, svix_headers(RESEND_SECRET, self.BODY))
        self.assertEqual(evt["type"], "email.bounced")

    def test_forged_signature_rejected(self):
        h = svix_headers("whsec_" + base64.b64encode(b"other").decode(), self.BODY)
        self.assertIsNone(security_engine.verify_resend_webhook(self.BODY, h))

    def test_stale_timestamp_rejected(self):
        old = str(int(time.time()) - 3600)
        self.assertIsNone(security_engine.verify_resend_webhook(
            self.BODY, svix_headers(RESEND_SECRET, self.BODY, ts=old)))

    def test_bounce_suppresses_address_hash_not_plaintext(self):
        conn = FakeConn()
        result = webhook_handlers.handle_resend(conn, "msg_1", {"type": "email.bounced",
            "data": {"email_id": "e1", "to": ["Bad@Example.com"]}})
        self.assertFalse(result["duplicate"])
        inserts = [s for s in conn.statements if "INSERT INTO email_suppressions" in s[0]]
        self.assertEqual(len(inserts), 1)
        self.assertEqual(inserts[0][1][0], email_alerts.address_hash("bad@example.com"))
        self.assertNotIn("Bad@Example.com", str(inserts[0][1]))

    def test_redelivery_is_a_no_op(self):
        conn = FakeConn()
        evt = {"type": "email.delivered", "data": {"email_id": "e2"}}
        first = webhook_handlers.handle_resend(conn, "msg_dup", evt)
        second = webhook_handlers.handle_resend(conn, "msg_dup", evt)
        self.assertFalse(first["duplicate"])
        self.assertTrue(second["duplicate"])

    def test_status_event_updates_delivery_row(self):
        conn = FakeConn()
        webhook_handlers.handle_resend(conn, "msg_3", {"type": "email.delivered",
            "data": {"email_id": "e3", "tags": [{"name": "kind", "value": "alert"}]}})
        rows = [s for s in conn.statements if "INSERT INTO email_deliveries" in s[0]]
        self.assertEqual(rows[0][1], ("e3", "alert", "delivered"))

    def test_suppression_removed_lifts_suppression(self):
        conn = FakeConn()
        webhook_handlers.handle_resend(conn, "msg_4", {"type": "suppression.removed",
            "data": {"email": "ok@example.com"}})
        self.assertTrue([s for s in conn.statements if "removed_at = NOW()" in s[0]])


class PostHogWebhookTests(unittest.TestCase):
    def setUp(self):
        self._secret = webhook_handlers.POSTHOG_WEBHOOK_SECRET
        webhook_handlers.POSTHOG_WEBHOOK_SECRET = "ph-test-secret"

    def tearDown(self):
        webhook_handlers.POSTHOG_WEBHOOK_SECRET = self._secret

    def test_correct_secret_accepted(self):
        self.assertTrue(webhook_handlers.verify_posthog({"X-PostHog-Secret": "ph-test-secret"}))

    def test_wrong_or_missing_secret_rejected(self):
        self.assertFalse(webhook_handlers.verify_posthog({"X-PostHog-Secret": "nope"}))
        self.assertFalse(webhook_handlers.verify_posthog({}))

    def test_unset_secret_rejects_everything(self):
        webhook_handlers.POSTHOG_WEBHOOK_SECRET = ""
        self.assertFalse(webhook_handlers.verify_posthog({"X-PostHog-Secret": ""}))

    def test_event_recorded_once_by_uuid(self):
        conn = FakeConn()
        body = b'{"event":"$pageview","uuid":"u-123"}'
        self.assertFalse(webhook_handlers.handle_posthog(conn, body)["duplicate"])
        self.assertTrue(webhook_handlers.handle_posthog(conn, body)["duplicate"])

    def test_invalid_json_is_reported_not_raised(self):
        self.assertEqual(webhook_handlers.handle_posthog(FakeConn(), b"not json"),
                         {"error": "invalid json"})


if __name__ == "__main__":
    unittest.main()


class DodoGraceTests(unittest.TestCase):
    def test_deadline_is_stored_as_a_timestamp(self):
        conn = FakeConn()
        webhook_handlers.record_past_due(conn, "sub_1", "cus_1", "2026-10-08T12:00:00Z")
        sql, params = [s for s in conn.statements if "dodo_subscription_status" in s[0]][0]
        self.assertEqual(params[0], "sub_1")
        self.assertEqual(params[2].isoformat(), "2026-10-08T12:00:00+00:00")
        self.assertEqual(conn.commits, 1)

    def test_bad_deadline_is_stored_as_null_not_raised(self):
        conn = FakeConn()
        webhook_handlers.record_past_due(conn, "sub_2", "cus_2", "not-a-date")
        sql, params = [s for s in conn.statements if "dodo_subscription_status" in s[0]][0]
        self.assertIsNone(params[2])
