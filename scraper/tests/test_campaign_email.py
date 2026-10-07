"""The v1.0 campaign: config is complete, the render uses the platform palette, escapes text, and
has a plain-text alternative. Send is injected, so no mail is sent."""
import os
import sys
import unittest
import unittest.mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import campaign_email  # noqa: E402

REQUIRED = {"id", "subject", "preheader", "from", "reply_to", "eyebrow", "headline", "intro", "points",
            "cta_label", "cta_url", "secondary_label", "secondary_url", "signoff", "footer", "address", "style"}


class Config(unittest.TestCase):
    def test_v1_0_config_is_complete(self):
        c = campaign_email.load("v1-0-release")
        self.assertTrue(REQUIRED <= set(c), REQUIRED - set(c))
        self.assertTrue(c["cta_url"].startswith("https://"))
        self.assertGreaterEqual(len(c["points"]), 3)

    def test_campaign_id_cannot_escape_the_directory(self):
        with self.assertRaises(ValueError):
            campaign_email.load("../dashboard")


class Render(unittest.TestCase):
    def setUp(self):
        self.c = campaign_email.load("v1-0-release")
        self.subject, self.text, self.html = campaign_email.render(self.c)

    def test_uses_the_platform_palette_and_fonts(self):
        # No #6C3BF4 (violet): the header is the real wordmark image now, not a hand-recreated
        # band — see test_header_is_the_real_wordmark_image below.
        for token in ("#CCFF33", "#14110F", "#FFF9EC", "Bricolage Grotesque", "Hanken Grotesk"):
            with self.subTest(token=token):
                self.assertIn(token, self.html)

    def test_header_is_the_real_wordmark_image_not_a_recreated_band(self):
        import digest
        self.assertIn(digest.WORDMARK_URL, self.html)

    def test_headline_cta_and_secondary_link_are_present(self):
        self.assertIn(self.c["headline"], self.html)
        self.assertIn(f'href="{self.c["cta_url"]}"', self.html)
        self.assertIn(f'href="{self.c["secondary_url"]}"', self.html)

    def test_text_is_escaped(self):
        c = dict(self.c, headline="Hi <script>x</script> & friends")
        _, _, body = campaign_email.render(c)
        self.assertNotIn("<script>x", body)
        self.assertIn("&lt;script&gt;", body)

    def test_plain_text_alternative_has_the_links_and_points(self):
        self.assertIn(self.c["cta_url"], self.text)
        for p in self.c["points"]:
            self.assertIn(p, self.text)

    def test_send_hands_the_campaign_sender_reply_to_and_unsubscribe_header_to_the_mailer(self):
        seen = []
        campaign_email.send(self.c, "x@y.co", sender=lambda *a: seen.append(a) or "id1")
        to, subject, text, body, frm, reply, headers = seen[0]
        self.assertEqual((to, frm, reply), ("x@y.co", self.c["from"], self.c["reply_to"]))
        self.assertEqual(subject, self.c["subject"])
        self.assertIn("List-Unsubscribe", headers)
        self.assertEqual(headers["List-Unsubscribe-Post"], "List-Unsubscribe=One-Click")

    def test_rendered_email_has_a_visible_unsubscribe_link_for_this_recipient(self):
        import email_unsubscribe
        _, text, body = campaign_email.render(self.c, to_email="x@y.co")
        self.assertIn("Unsubscribe", body)
        self.assertIn("x%40y.co", body)  # the recipient's own email is in the link, url-encoded
        self.assertIn("Unsubscribe:", text)

    def test_cta_buttons_stack_as_blocks_not_inline(self):
        self.assertIn('display:block', self.html)


if __name__ == "__main__":
    unittest.main()


class RunCampaign(unittest.TestCase):
    def _conn(self, already_sent=False):
        cur = unittest.mock.MagicMock()
        cur.fetchone.return_value = (1,) if already_sent else None
        conn = unittest.mock.MagicMock()
        conn.cursor.return_value.__enter__.return_value = cur
        return conn, cur

    def test_sends_once_per_recipient_and_records_it(self):
        conn, cur = self._conn(already_sent=False)
        sent = []
        rep = campaign_email.run_campaign(conn, "v1-0-release", [{"clerk_id": "c1", "email": "a@b.co"}],
                                          sender=lambda *a: sent.append(a) or "id1")
        self.assertEqual(rep, {"total": 1, "sent": 1, "skipped": 0, "failed": 0})
        self.assertEqual(len(sent), 1)
        inserts = [c for c in cur.execute.call_args_list if "INSERT INTO campaign_sends" in str(c)]
        self.assertEqual(len(inserts), 1)

    def test_already_sent_recipient_is_skipped_not_resent(self):
        conn, _ = self._conn(already_sent=True)
        sent = []
        rep = campaign_email.run_campaign(conn, "v1-0-release", [{"clerk_id": "c1", "email": "a@b.co"}],
                                          sender=lambda *a: sent.append(a) or "id1")
        self.assertEqual(rep, {"total": 1, "sent": 0, "skipped": 1, "failed": 0})
        self.assertEqual(sent, [])

    def test_a_failed_send_is_counted_and_not_recorded(self):
        conn, cur = self._conn(already_sent=False)
        def boom(*a):
            raise OSError("resend down")
        rep = campaign_email.run_campaign(conn, "v1-0-release", [{"clerk_id": "c1", "email": "a@b.co"}], sender=boom)
        self.assertEqual(rep["failed"], 1)
        self.assertFalse([c for c in cur.execute.call_args_list if "INSERT INTO campaign_sends" in str(c)])

    def _pref_conn(self, telegram_pref=None, in_app_pref=None, email_unsubscribed=False):
        # Distinguishes the distinct queries run_campaign now makes, the same reasoning as
        # test_digest.py's RunDue._conn: a blanket mock value cannot answer three differently
        # shaped queries (already-sent, email unsubscribe, a channel pref) at once.
        cur = unittest.mock.MagicMock()

        def fetchone():
            sql = cur.execute.call_args[0][0]
            if "campaign_sends" in sql:
                return None  # never already sent, in these tests
            if "email_unsubscribes" in sql:
                return (1,) if email_unsubscribed else None
            if "notification_prefs" in sql and "SELECT enabled" in sql:
                channel = cur.execute.call_args[0][1][1]
                pref = {"telegram": telegram_pref, "in_app": in_app_pref}.get(channel)
                return None if pref is None else (pref,)
            return None
        cur.fetchone.side_effect = fetchone
        conn = unittest.mock.MagicMock()
        conn.cursor.return_value.__enter__.return_value = cur
        return conn, cur

    def test_telegram_recipient_gets_telegram_when_email_is_unsubscribed(self):
        conn, cur = self._pref_conn(email_unsubscribed=True)
        emailed, tg = [], []
        with unittest.mock.patch.dict(os.environ, {"TELEGRAM_BOT_TOKEN": "test-token"}):
            rep = campaign_email.run_campaign(
                conn, "v1-0-release", [{"clerk_id": "c1", "email": "a@b.co", "telegram_chat": "123"}],
                sender=lambda *a: emailed.append(a), send_telegram=lambda *a: tg.append(a) or True)
        self.assertEqual(emailed, [])
        self.assertEqual(len(tg), 1)
        self.assertEqual(rep["sent"], 1)

    def test_telegram_pref_off_means_only_email_goes(self):
        conn, cur = self._pref_conn(telegram_pref=False)
        emailed, tg = [], []
        rep = campaign_email.run_campaign(
            conn, "v1-0-release", [{"clerk_id": "c1", "email": "a@b.co", "telegram_chat": "123"}],
            sender=lambda *a: emailed.append(a) or "id1", send_telegram=lambda *a: tg.append(a) or True)
        self.assertEqual(len(emailed), 1)
        self.assertEqual(tg, [])
        self.assertEqual(rep["sent"], 1)

    def test_in_app_notice_written_unless_turned_off(self):
        conn, cur = self._pref_conn(in_app_pref=False)
        campaign_email.run_campaign(conn, "v1-0-release", [{"clerk_id": "c1", "email": "a@b.co"}],
                                    sender=lambda *a: "id1")
        self.assertFalse([c for c in cur.execute.call_args_list if "INSERT INTO user_notices" in str(c)])

        conn2, cur2 = self._pref_conn()  # defaults to enabled
        campaign_email.run_campaign(conn2, "v1-0-release", [{"clerk_id": "c2", "email": "a@b.co"}],
                                    sender=lambda *a: "id1")
        self.assertTrue([c for c in cur2.execute.call_args_list if "INSERT INTO user_notices" in str(c)])

    def test_no_enabled_channel_is_skipped_not_sent(self):
        conn, cur = self._pref_conn(telegram_pref=False, email_unsubscribed=True)
        rep = campaign_email.run_campaign(
            conn, "v1-0-release", [{"clerk_id": "c1", "email": "a@b.co", "telegram_chat": "123"}],
            sender=lambda *a: "id1", send_telegram=lambda *a: True)
        self.assertEqual(rep, {"total": 1, "sent": 0, "skipped": 1, "failed": 0})
