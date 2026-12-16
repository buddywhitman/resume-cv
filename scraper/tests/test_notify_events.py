"""BL-14: alert and digest analytics (notify_events.py) and the places that call it."""
import os
import re
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import notify_events  # noqa: E402

ROOT = HERE.parent


class FakeCursor:
    def __init__(self, row=None, fail_on=None):
        self.row, self.fail_on, self.sql = row, fail_on, []

    def execute(self, sql, params=None):
        self.sql.append((sql, params))
        if self.fail_on and self.fail_on in sql and "SAVEPOINT" not in sql:
            raise RuntimeError("boom")

    def fetchone(self):
        return self.row

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FakeConn:
    def __init__(self, cur):
        self.cur = cur

    def cursor(self):
        return self.cur

    def rollback(self):
        pass


NOW = datetime(2026, 12, 16, 9, 0, tzinfo=timezone.utc)


class NotifyEventsTest(unittest.TestCase):
    def setUp(self):
        p = mock.patch.object(notify_events.analytics, "capture")
        self.capture = p.start()
        self.addCleanup(p.stop)

    def test_email_send_links_the_id_and_captures_once_per_email(self):
        cur = FakeCursor()
        notify_events.sent(cur, "user_1", "digest", "email", 12, email_id="re_abc", now=NOW)
        inserts = [s for s, _ in cur.sql if "INSERT INTO email_deliveries" in s]
        self.assertEqual(len(inserts), 1)
        name, who = self.capture.call_args.args
        kw = self.capture.call_args.kwargs
        self.assertEqual((name, who), ("email_sent", "user_1"))
        self.assertEqual(kw["topic"], "digest")
        self.assertEqual(kw["roles"], 12)
        self.assertEqual(kw["insert_id"], "email_sent:digest:user_1:re_abc")

    def test_telegram_send_has_no_database_write(self):
        notify_events.sent(None, "user_1", "role_alerts", "telegram", 3, now=NOW)
        self.assertEqual(self.capture.call_args.args[0], "telegram_sent")
        self.assertIn("2026121", self.capture.call_args.kwargs["insert_id"])

    def test_a_failed_link_never_stops_the_send(self):
        cur = FakeCursor(fail_on="INSERT INTO email_deliveries")
        notify_events.sent(cur, "user_1", "digest", "email", 1, email_id="re_x", now=NOW)
        self.assertTrue(any("ROLLBACK TO SAVEPOINT" in s for s, _ in cur.sql))
        self.assertEqual(self.capture.call_args.args[0], "email_sent")

    def test_open_and_click_are_credited_to_the_recipient(self):
        conn = FakeConn(FakeCursor(row=("user_9", "role_alerts", "alert")))
        got = notify_events.resend_engagement(conn, "msg_1", "email.opened", {"email_id": "re_1"})
        self.assertEqual(got, "email_opened")
        self.assertEqual(self.capture.call_args.args, ("email_opened", "user_9"))
        self.assertEqual(self.capture.call_args.kwargs["insert_id"], "resend:msg_1")
        notify_events.resend_engagement(conn, "msg_2", "email.clicked", {
            "email_id": "re_1", "click": {"link": "https://jobs.guaqai.me/go/5?s=x&c=user_9&t=secret"}})
        kw = self.capture.call_args.kwargs
        self.assertEqual(kw["link_path"], "https://jobs.guaqai.me/go/5")
        self.assertNotIn("secret", str(kw))

    def test_unknown_email_or_other_event_captures_nothing(self):
        conn = FakeConn(FakeCursor(row=None))
        self.assertIsNone(notify_events.resend_engagement(conn, "m", "email.opened", {"email_id": "re_z"}))
        self.assertIsNone(notify_events.resend_engagement(conn, "m", "email.delivered", {"email_id": "re_z"}))
        self.capture.assert_not_called()

    def test_notification_click_only_for_push_surfaces(self):
        notify_events.notification_clicked("user_1", "feed_exact", 5)
        self.capture.assert_not_called()
        notify_events.notification_clicked("user_1", "digest_telegram", 5, "2")
        kw = self.capture.call_args.kwargs
        self.assertEqual((kw["topic"], kw["channel"]), ("digest", "telegram"))

    def test_alert_created_skips_the_dev_identity(self):
        notify_events.alert_created("dev_admin", "company")
        notify_events.alert_created("", "company")
        self.capture.assert_not_called()
        notify_events.alert_created("user_1", "digest", "email")
        self.assertEqual(self.capture.call_args.args, ("alert_created", "user_1"))


class WiringTest(unittest.TestCase):
    """The callers, read as source: each place that turns an alert on or sends one reports it."""

    def read(self, name):
        return (ROOT / name).read_text(encoding="utf-8")

    def test_dashboard_reports_follow_toggles_and_clicks(self):
        src = self.read("dashboard.py")
        self.assertIn('notify_events.alert_created(clerk_id, "company"', src)
        self.assertIn('notify_events.alert_created(clerk_id, "company_alerts", "email")', src)
        self.assertIn('notify_events.alert_created(row[1], category, channel)', src)
        self.assertIn('notify_events.alert_created(clerk_id, "telegram", "telegram")', src)
        self.assertIn("notify_events.notification_clicked(clerk, surface", src)

    def test_every_sender_reports_its_sends(self):
        self.assertIn('notify_events.sent(cur, acct["clerk_id"], "digest", channel', self.read("digest.py"))
        role = self.read("role_alerts.py")
        self.assertIn('"role_alerts", "email"', role)
        self.assertIn('"role_alerts", "telegram"', role)
        self.assertIn('"company_alerts", "email"', self.read("email_alerts.py"))
        self.assertIn("notify_events.resend_engagement", self.read("webhook_handlers.py"))

    def test_schema_columns_are_migrated(self):
        src = self.read("company_alerts.py")
        for col in ("clerk_id", "topic"):
            self.assertRegex(src, rf"ALTER TABLE email_deliveries ADD COLUMN IF NOT EXISTS {col}\b")

    def test_feed_links_in_messages_carry_utm_medium(self):
        for name in ("digest.py", "role_alerts.py"):
            links = re.findall(r"/feed\?utm_source=\w+(?:&amp;|&)utm_medium=(email|telegram)", self.read(name))
            self.assertGreaterEqual(len(links), 3, name)

    def test_browser_events(self):
        app = self.read("src/app.js")
        self.assertIn('track("alert_prompt_shown"', app)
        self.assertIn('track("return_visit"', app)
        self.assertIn('alertPromptShown("notifications_empty")', app)
        self.assertIn("trackReturnVisit();", app)


if __name__ == "__main__":
    unittest.main()
