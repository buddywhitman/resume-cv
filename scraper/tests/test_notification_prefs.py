"""Notification preferences: email delegates to email_unsubscribe, telegram/in_app have their
own table, everything defaults to enabled. Real database, cleaned up after each test."""
import os
import sys
import unittest
from unittest import mock
import uuid

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

try:
    import psycopg2
    _DSN = os.environ.get("DATABASE_URL", "postgresql://postgres@localhost/job_alerts")
    psycopg2.connect(_DSN, connect_timeout=3).close()
    _HAVE_DB = True
except Exception:
    _HAVE_DB = False

import notification_prefs as np  # noqa: E402


@unittest.skipUnless(_HAVE_DB, "needs a reachable Postgres (DATABASE_URL)")
class NotificationPrefs(unittest.TestCase):
    def setUp(self):
        self.conn = psycopg2.connect(_DSN)
        with self.conn.cursor() as cur:
            cur.execute(np.SCHEMA_SQL)
        self.conn.commit()
        self.clerk = "test_np_" + uuid.uuid4().hex[:10]
        self.email = f"{self.clerk}@x.test"

    def tearDown(self):
        with self.conn.cursor() as cur:
            cur.execute("DELETE FROM notification_prefs WHERE clerk_id = %s;", (self.clerk,))
            cur.execute("DELETE FROM email_unsubscribes WHERE email = %s;", (self.email,))
        self.conn.commit()
        self.conn.close()

    def test_everything_defaults_to_enabled(self):
        with self.conn.cursor() as cur:
            prefs = np.all_prefs(cur, self.clerk, email=self.email)
        on = {"digest": True, "campaign": True, "role_alerts": True, "intel_alerts": True,
              "reminders": True}
        self.assertEqual(prefs, {"email": on, "telegram": on, "in_app": on})

    def test_a_bounced_address_gets_no_mail_and_keeps_its_settings(self):
        import company_alerts
        import webhook_handlers as wh
        with self.conn.cursor() as cur:
            cur.execute(company_alerts.SCHEMA_SQL)
            self.assertTrue(np.may_email(cur, self.clerk, "digest", self.email))
        wh._suppress(self.conn, self.email.upper(), "email.bounced")
        try:
            with self.conn.cursor() as cur:
                for cat in np.CATEGORIES:
                    self.assertFalse(np.may_email(cur, self.clerk, cat, self.email), cat)
                self.assertTrue(np.is_enabled(cur, self.clerk, "email", "digest", email=self.email))
            wh._unsuppress(self.conn, self.email)
            with self.conn.cursor() as cur:
                self.assertTrue(np.may_email(cur, self.clerk, "digest", self.email))
                np.set_enabled(cur, self.clerk, "email", "digest", False, email=self.email)
                self.assertFalse(np.may_email(cur, self.clerk, "digest", self.email))
                self.assertFalse(np.may_email(cur, self.clerk, "campaign", ""))
        finally:
            with self.conn.cursor() as cur:
                cur.execute("DELETE FROM email_suppressions WHERE address_hash = %s;",
                            (wh.email_alerts.address_hash(self.email),))
            self.conn.commit()

    def test_every_bulk_sender_asks_before_it_sends(self):
        here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        for f in ("digest", "reminder_email", "activation_email", "campaign_email", "role_alerts", "intel_alerts"):
            with open(os.path.join(here, f + ".py"), encoding="utf-8") as fh:
                self.assertIn("notification_prefs.may_email(", fh.read(), f)

    def test_every_category_has_a_working_off_link(self):
        """The "Turn off reminders" link answered "not valid" until January 2027."""
        import dashboard
        import email_unsubscribe as eu
        for cat in np.CATEGORIES:
            h, out = mock.Mock(), []
            h.wfile.write = out.append
            h._send_plain_page = lambda *a: dashboard.DashboardHandler._send_plain_page(h, *a)
            conn = psycopg2.connect(_DSN)
            with mock.patch.object(dashboard, "db_pool", mock.Mock(getconn=lambda: conn)):
                dashboard.DashboardHandler._handle_unsubscribe(h, self.email, cat, eu.token(self.email, cat))
            conn.close()
            h.send_response.assert_called_once_with(200)
            self.assertIn(eu.SCOPES[cat].encode(), out[0])
            with self.conn.cursor() as cur:
                self.assertFalse(np.may_email(cur, self.clerk, cat, self.email), cat)

    def test_all_prefs_matches_is_enabled_cell_by_cell(self):
        """all_prefs reads in two statements what is_enabled reads one cell at a time; the
        answers must not differ for any channel/category."""
        with self.conn.cursor() as cur:
            np.set_enabled(cur, self.clerk, "telegram", "digest", False)
            np.set_enabled(cur, self.clerk, "in_app", "intel_alerts", False)
            np.set_enabled(cur, self.clerk, "email", "campaign", False, email=self.email)
        self.conn.commit()
        with self.conn.cursor() as cur:
            prefs = np.all_prefs(cur, self.clerk, email=self.email)
            for ch in np.CHANNELS:
                for cat in np.CATEGORIES:
                    self.assertEqual(prefs[ch][cat], np.is_enabled(cur, self.clerk, ch, cat, email=self.email),
                                     (ch, cat))
        self.assertFalse(prefs["email"]["campaign"])
        self.assertFalse(prefs["in_app"]["intel_alerts"])

    def test_turning_off_telegram_digest_does_not_touch_other_cells(self):
        with self.conn.cursor() as cur:
            np.set_enabled(cur, self.clerk, "telegram", "digest", False)
        self.conn.commit()
        with self.conn.cursor() as cur:
            prefs = np.all_prefs(cur, self.clerk, email=self.email)
        self.assertFalse(prefs["telegram"]["digest"])
        self.assertTrue(prefs["telegram"]["campaign"])
        self.assertTrue(prefs["email"]["digest"])
        self.assertTrue(prefs["in_app"]["digest"])

    def test_turning_off_then_back_on_telegram_restores_enabled(self):
        with self.conn.cursor() as cur:
            np.set_enabled(cur, self.clerk, "telegram", "campaign", False)
        self.conn.commit()
        with self.conn.cursor() as cur:
            self.assertFalse(np.is_enabled(cur, self.clerk, "telegram", "campaign"))
            np.set_enabled(cur, self.clerk, "telegram", "campaign", True)
        self.conn.commit()
        with self.conn.cursor() as cur:
            self.assertTrue(np.is_enabled(cur, self.clerk, "telegram", "campaign"))

    def test_email_channel_delegates_to_email_unsubscribe(self):
        import email_unsubscribe
        with self.conn.cursor() as cur:
            np.set_enabled(cur, self.clerk, "email", "digest", False, email=self.email)
        self.conn.commit()
        with self.conn.cursor() as cur:
            self.assertFalse(np.is_enabled(cur, self.clerk, "email", "digest", email=self.email))
            self.assertTrue(email_unsubscribe.is_unsubscribed(cur, self.email, "digest"))
            np.set_enabled(cur, self.clerk, "email", "digest", True, email=self.email)
        self.conn.commit()
        with self.conn.cursor() as cur:
            self.assertTrue(np.is_enabled(cur, self.clerk, "email", "digest", email=self.email))

    def test_unknown_channel_or_category_is_rejected_on_write(self):
        with self.conn.cursor() as cur:
            with self.assertRaises(ValueError):
                np.set_enabled(cur, self.clerk, "carrier_pigeon", "digest", False)
            with self.assertRaises(ValueError):
                np.set_enabled(cur, self.clerk, "telegram", "spam", False)

    def test_unknown_channel_or_category_reads_as_enabled_not_an_error(self):
        with self.conn.cursor() as cur:
            self.assertTrue(np.is_enabled(cur, self.clerk, "carrier_pigeon", "digest"))


if __name__ == "__main__":
    unittest.main()
