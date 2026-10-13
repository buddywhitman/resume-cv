"""deliver(): email and Telegram with injected senders. No real service is called."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import user_notify  # noqa: E402


class Deliver(unittest.TestCase):
    def test_email_and_telegram_both_sent_with_escaped_body(self):
        sent_mail, sent_tg = [], []
        with mock.patch.dict(os.environ, {"TELEGRAM_BOT_TOKEN": "t"}):
            r = user_notify.deliver("a@b.co", "123", "Paid <b>", "Thanks & regards",
                                    send_email=lambda to, subj, text, html: sent_mail.append((to, subj, html)),
                                    send_telegram=lambda chat, text: sent_tg.append((chat, text)) or True)
        self.assertEqual(r, {"email": "sent", "telegram": "sent"})
        self.assertEqual(sent_mail[0][0], "a@b.co")
        self.assertIn("&lt;b&gt;", sent_mail[0][2])
        self.assertIn("Thanks &amp; regards", sent_mail[0][2])
        self.assertEqual(sent_tg[0][0], "123")

    def test_a_failing_provider_is_reported_not_raised(self):
        def boom(*a, **k):
            raise OSError("resend down")
        with mock.patch.dict(os.environ, {"TELEGRAM_BOT_TOKEN": "t"}):
            r = user_notify.deliver("a@b.co", "123", "T", "B", send_email=boom, send_telegram=boom)
        self.assertEqual(r, {"email": "failed", "telegram": "failed"})

    def test_no_contact_means_nothing_is_attempted(self):
        called = []
        r = user_notify.deliver(None, None, "T", "B", send_email=lambda *a: called.append(a),
                                send_telegram=lambda *a: called.append(a))
        self.assertEqual(r, {"email": None, "telegram": None})
        self.assertEqual(called, [])

    def test_telegram_skipped_without_a_bot_token(self):
        with mock.patch.dict(os.environ, {"TELEGRAM_BOT_TOKEN": ""}):
            r = user_notify.deliver(None, "123", "T", "B", send_telegram=lambda *a: True)
        self.assertIsNone(r["telegram"])


if __name__ == "__main__":
    unittest.main()
