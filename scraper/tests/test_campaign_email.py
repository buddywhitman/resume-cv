"""The v1.0 campaign: config is complete, the render uses the platform palette, escapes text, and
has a plain-text alternative. Send is injected, so no mail is sent."""
import os
import sys
import unittest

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
        for token in ("#6C3BF4", "#CCFF33", "#14110F", "#FFF9EC", "Bricolage Grotesque", "Hanken Grotesk"):
            with self.subTest(token=token):
                self.assertIn(token, self.html)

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

    def test_send_hands_the_campaign_sender_and_reply_to_to_the_mailer(self):
        seen = []
        campaign_email.send(self.c, "x@y.co", sender=lambda *a: seen.append(a) or "id1")
        to, subject, text, body, frm, reply = seen[0]
        self.assertEqual((to, frm, reply), ("x@y.co", self.c["from"], self.c["reply_to"]))
        self.assertEqual(subject, self.c["subject"])


if __name__ == "__main__":
    unittest.main()
