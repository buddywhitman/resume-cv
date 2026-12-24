"""Marketing mail goes through Brevo when its key is set, and through Resend otherwise."""
import json
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import email_alerts  # noqa: E402


class _Response:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self):
        return b'{"messageId": "<m1>"}'


class MarketingSender(unittest.TestCase):
    def test_brevo_carries_sender_reply_to_and_unsubscribe_headers(self):
        seen = []
        with mock.patch.object(email_alerts, "BREVO_API_KEY", "k"), \
                mock.patch("urllib.request.urlopen", lambda req, timeout: seen.append(req) or _Response()):
            out = email_alerts.send_marketing("a@b.co", "s", "t", "<p>h</p>",
                                              "Employed <news@guaqai.me>", "support@guaqai.me",
                                              {"List-Unsubscribe": "<https://x/u>"})
        self.assertEqual(out, "<m1>")
        self.assertEqual(seen[0].full_url, "https://api.brevo.com/v3/smtp/email")
        body = json.loads(seen[0].data)
        self.assertEqual(body["sender"], {"name": "Employed", "email": "news@guaqai.me"})
        self.assertEqual(body["replyTo"], {"email": "support@guaqai.me"})
        self.assertIn("List-Unsubscribe", body["headers"])

    def test_without_a_brevo_key_it_is_the_resend_path(self):
        with mock.patch.object(email_alerts, "BREVO_API_KEY", ""), \
                mock.patch.object(email_alerts, "send_campaign", return_value="r1") as resend:
            self.assertEqual(email_alerts.send_marketing("a@b.co", "s", "t", "h"), "r1")
        resend.assert_called_once()


if __name__ == "__main__":
    unittest.main()
