"""Digest cadence, rendering and the send loop, with fake feed and senders. No network."""
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import digest  # noqa: E402

NOW = datetime(2026, 10, 7, 12, 0, tzinfo=timezone.utc)


class Cadence(unittest.TestCase):
    def test_one_cadence_per_plan_monthly_weekly_daily(self):
        self.assertEqual(digest.rows_for("free"), 15)
        self.assertEqual(digest.cadence_for("free"), "free")
        self.assertEqual(digest.cadence_for("pro"), "pro")
        self.assertEqual(digest.cadence_for("ultimate"), "ultimate")
        self.assertEqual(digest.cadence_for("anything else"), "free")
        # Free quarterly, Pro monthly, Ultimate weekly (Resend free-tier budget).
        self.assertFalse(digest.is_due("free", NOW - timedelta(days=60), NOW))
        self.assertTrue(digest.is_due("free", NOW - timedelta(days=90), NOW))
        self.assertFalse(digest.is_due("pro", NOW - timedelta(days=1), NOW))
        self.assertTrue(digest.is_due("ultimate", NOW - timedelta(days=7), NOW))
        self.assertFalse(digest.is_due("ultimate", NOW - timedelta(days=1), NOW))
        self.assertFalse(digest.is_due("pro", NOW - timedelta(days=8), NOW))
        self.assertIn("weekly", digest.render([], "ultimate")[0])
        self.assertIn("monthly", digest.render([], "pro")[0])
        self.assertIn("quarterly", digest.render([], "free")[0])
        for plan, word in (("free", "every three months"), ("pro", "once a month"), ("ultimate", "once a week")):
            self.assertIn(word, digest.render([], plan)[1])
            self.assertIn(word, digest.render([], plan)[2])

    def test_telegram_digest_is_escaped_html(self):
        text = digest.render_telegram([{"title": "R&D <Lead>", "company": "A&B", "url": "https://x/1"}], "pro")
        self.assertIn("R&amp;D &lt;Lead&gt;", text)
        self.assertIn('<a href="https://x/1">', text)

    def test_due_after_the_period_not_before(self):
        self.assertTrue(digest.is_due("free", None, NOW))
        self.assertFalse(digest.is_due("free", NOW - timedelta(days=60), NOW))
        self.assertTrue(digest.is_due("free", NOW - timedelta(days=90), NOW))
        self.assertFalse(digest.is_due("pro", NOW - timedelta(days=6), NOW))
        self.assertTrue(digest.is_due("pro", NOW - timedelta(days=30), NOW))
        self.assertTrue(digest.is_due("ultimate", NOW - timedelta(days=7), NOW))


class Render(unittest.TestCase):
    ROLES = [{"title": "Backend <Eng>", "company": "Acme", "url": "https://x.test/1", "match": 91}]

    def test_paid_digest_is_titled_weekly_and_ranks_in_order(self):
        subject, text, body = digest.render(self.ROLES, "ultimate")
        self.assertIn("weekly", subject)
        self.assertIn("1. Backend <Eng> - Acme (91% match)", text)

    def test_daily_cap_defers_email_and_sends_paid_first(self):
        cur = mock.MagicMock()
        cur.__enter__.return_value = cur
        cur.fetchone.return_value = (None, None)
        conn = mock.MagicMock()
        conn.cursor.return_value = cur
        accts = [{"clerk_id": f"u{i}", "plan_tier": "ultimate" if i == 3 else "free", "email": f"u{i}@x.test",
                  "telegram_chat": None} for i in range(4)]
        sent = []
        with mock.patch.object(digest, "DAILY_EMAIL_CAP", 2),                 mock.patch("notification_prefs.is_enabled", return_value=True), mock.patch("notification_prefs.may_email", return_value=True), mock.patch("company_alerts.add_notice"):
            report = digest.run_due(conn, accts, lambda c, n: [], now=NOW,
                                    send_email=lambda to, *a: sent.append(to))
        self.assertEqual(sent, ["u3@x.test", "u0@x.test"])
        self.assertEqual((report["sent"], report["deferred"]), (2, 2))

    def test_free_digest_is_quarterly_and_escapes_html(self):
        subject, text, body = digest.render(self.ROLES, "free")
        self.assertIn("quarterly", subject)
        self.assertIn("Backend &lt;Eng&gt;", body)
        self.assertNotIn("<Eng>", body)

    def test_empty_digest_still_says_something(self):
        _, text, _ = digest.render([], "free")
        self.assertIn("No new roles", text)

    def test_uses_the_platform_palette_and_fonts(self):
        _, _, body = digest.render(self.ROLES, "free")
        # No more violet: the header is the real wordmark image now, not a hand-approximated
        # band - see header_html's own test for that.
        for token in (digest.STYLE["lime"], digest.STYLE["ink"],
                     digest.STYLE["cream"], "Bricolage Grotesque", "Hanken Grotesk"):
            with self.subTest(token=token):
                self.assertIn(token, body)

    def test_header_is_the_real_wordmark_image_not_a_recreated_band(self):
        _, _, body = digest.render(self.ROLES, "free")
        self.assertIn(digest.WORDMARK_URL, body)
        self.assertIn("wordmark-light.png", digest.WORDMARK_URL)

    def test_has_an_unsubscribe_link_for_this_recipient_scoped_to_digest(self):
        import email_unsubscribe
        _, text, body = digest.render(self.ROLES, "free", to_email="a@b.co")
        url = email_unsubscribe.unsubscribe_url(digest.PUBLIC_BASE_URL, "a@b.co", "digest")
        self.assertIn(url, body)
        self.assertIn(url, text)


class RunDue(unittest.TestCase):
    def _conn(self, last_sent=None, unsubscribed=False, telegram_pref=None, in_app_pref=None):
        # Several distinct, differently-shaped queries happen per due account (last-sent,
        # email unsubscribe, telegram pref, in-app pref). A fixed-position cycle cannot answer
        # all of them correctly at once, so this branches on the SQL text instead, the same way
        # the real driver's result shape depends on the real query, not on call order.
        cur = mock.MagicMock()

        def fetchone():
            sql = cur.execute.call_args[0][0]
            if "digest_sends" in sql and "MAX" in sql:
                return (last_sent, last_sent)
            if "email_unsubscribes" in sql:
                return (1,) if unsubscribed else None
            if "notification_prefs" in sql and "SELECT enabled" in sql:
                channel = cur.execute.call_args[0][1][1]
                pref = {"telegram": telegram_pref, "in_app": in_app_pref}.get(channel)
                return None if pref is None else (pref,)
            return None
        cur.fetchone.side_effect = fetchone
        conn = mock.MagicMock()
        conn.cursor.return_value.__enter__.return_value = cur
        return conn, cur

    def test_free_account_gets_fifteen_and_a_record(self):
        conn, cur = self._conn(last_sent=None)
        seen = []
        def feed(clerk, n):
            seen.append(n)
            return [{"title": f"r{i}", "company": "c", "url": "u"} for i in range(40)]
        rep = digest.run_due(conn, [{"clerk_id": "c1", "plan_tier": "free", "email": "a@b.co"}], feed,
                             now=NOW, send_email=lambda *a: None, send_telegram=None)
        self.assertEqual(seen, [15])
        self.assertEqual(rep["sent"], 1)
        inserts = [c for c in cur.execute.call_args_list if "INSERT INTO digest_sends" in str(c)]
        self.assertTrue(inserts)

    def test_recently_sent_account_is_skipped(self):
        conn, _ = self._conn(last_sent=NOW - timedelta(days=2))
        rep = digest.run_due(conn, [{"clerk_id": "c1", "plan_tier": "pro", "email": "a@b.co"}],
                             lambda c, n: [], now=NOW, send_email=lambda *a: None)
        self.assertEqual(rep["skipped"], 1)
        self.assertEqual(rep["sent"], 0)

    def test_a_failed_send_is_counted_and_not_recorded(self):
        conn, cur = self._conn(last_sent=None)
        def boom(*a):
            raise OSError("resend down")
        rep = digest.run_due(conn, [{"clerk_id": "c1", "plan_tier": "ultimate", "email": "a@b.co"}],
                             lambda c, n: [{"title": "t", "company": "c", "url": "u"}],
                             now=NOW, send_email=boom)
        self.assertEqual(rep["failed"], 1)
        self.assertFalse([c for c in cur.execute.call_args_list if "INSERT INTO digest_sends" in str(c)])


    def test_unsubscribed_from_digest_email_still_gets_telegram(self):
        conn, cur = self._conn(last_sent=None, unsubscribed=True)
        emailed, tg = [], []
        # user_notify.deliver only attempts Telegram when a bot token is configured, the same
        # gate production runs under; the injected sender alone does not bypass it.
        with mock.patch.dict(os.environ, {"TELEGRAM_BOT_TOKEN": "test-token"}):
            rep = digest.run_due(
                conn, [{"clerk_id": "c1", "plan_tier": "pro", "email": "a@b.co", "telegram_chat": "123"}],
                lambda c, n: [{"title": "t", "company": "c", "url": "u"}], now=NOW,
                send_email=lambda *a: emailed.append(a), send_telegram=lambda *a: tg.append(a) or True)
        self.assertEqual(emailed, [])
        self.assertEqual(len(tg), 1)
        self.assertEqual(rep["sent"], 1)

    def test_telegram_pref_off_means_only_email_is_sent(self):
        conn, cur = self._conn(last_sent=None, telegram_pref=False)
        emailed, tg = [], []
        with mock.patch.dict(os.environ, {"TELEGRAM_BOT_TOKEN": "test-token"}):
            digest.run_due(
                conn, [{"clerk_id": "c1", "plan_tier": "pro", "email": "a@b.co", "telegram_chat": "123"}],
                lambda c, n: [{"title": "t", "company": "c", "url": "u"}], now=NOW,
                send_email=lambda *a: emailed.append(a), send_telegram=lambda *a: tg.append(a) or True)
        self.assertEqual(len(emailed), 1)
        self.assertEqual(tg, [])

    def test_in_app_notice_written_on_a_successful_send_unless_turned_off(self):
        conn, cur = self._conn(last_sent=None, in_app_pref=False)
        digest.run_due(conn, [{"clerk_id": "c1", "plan_tier": "free", "email": "a@b.co"}],
                       lambda c, n: [{"title": "t", "company": "c", "url": "u"}],
                       now=NOW, send_email=lambda *a: None)
        self.assertFalse([c for c in cur.execute.call_args_list if "INSERT INTO user_notices" in str(c)])

        conn2, cur2 = self._conn(last_sent=None)  # in_app defaults to enabled
        digest.run_due(conn2, [{"clerk_id": "c2", "plan_tier": "free", "email": "a@b.co"}],
                       lambda c, n: [{"title": "t", "company": "c", "url": "u"}],
                       now=NOW, send_email=lambda *a: None)
        self.assertTrue([c for c in cur2.execute.call_args_list if "INSERT INTO user_notices" in str(c)])

    def test_dry_run_counts_due_accounts_and_sends_nothing(self):
        conn, cur = self._conn(last_sent=None)
        called = []
        rep = digest.run_due(conn, [{"clerk_id": "c1", "plan_tier": "free", "email": "a@b.co"}],
                             lambda c, n: called.append(c) or [], now=NOW,
                             send_email=lambda *a: called.append(a), dry_run=True)
        self.assertEqual(rep["due"], 1)
        self.assertEqual(called, [])
        self.assertFalse([c for c in cur.execute.call_args_list if "INSERT INTO digest_sends" in str(c)])
        conn.commit.assert_not_called()


if __name__ == "__main__":
    unittest.main()
