"""Tests for Public OAuth 2.0 Authorization Code Flow."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import oauth_flow


class TestOAuthFlow(unittest.TestCase):
    def test_issue_and_exchange_code(self):
        code = oauth_flow.issue_auth_code("user_123", "claude_client", "https://claude.ai/callback")
        self.assertTrue(code.startswith("guaq_ac_"))

        token_res = oauth_flow.exchange_auth_code(code, "claude_client", "https://claude.ai/callback")
        self.assertIn("access_token", token_res)
        self.assertTrue(token_res["access_token"].startswith("guaq_oauth_"))
        self.assertEqual(token_res["token_type"], "Bearer")
        self.assertEqual(token_res["user_id"], "user_123")

        # Second exchange with the same code must fail (single-use)
        with self.assertRaises(ValueError):
            oauth_flow.exchange_auth_code(code, "claude_client", "https://claude.ai/callback")

    def test_token_validation(self):
        code = oauth_flow.issue_auth_code("user_456", "test_client", "https://example.com/cb")
        tok_data = oauth_flow.exchange_auth_code(code, "test_client", "https://example.com/cb")
        token = tok_data["access_token"]

        validated = oauth_flow.validate_oauth_token(token)
        self.assertIsNotNone(validated)
        self.assertEqual(validated["clerk_id"], "user_456")

        # Non-existent or invalid prefix token returns None
        self.assertIsNone(oauth_flow.validate_oauth_token("invalid_token"))
        self.assertIsNone(oauth_flow.validate_oauth_token("guaq_oauth_does_not_exist"))

    def test_token_revocation(self):
        code = oauth_flow.issue_auth_code("user_789", "test_client", "https://example.com/cb")
        tok_data = oauth_flow.exchange_auth_code(code, "test_client", "https://example.com/cb")
        token = tok_data["access_token"]

        self.assertTrue(oauth_flow.revoke_oauth_token(token))
        self.assertIsNone(oauth_flow.validate_oauth_token(token))

    def test_render_authorize_html(self):
        html = oauth_flow.render_authorize_html("Claude Desktop", "https://claude.ai/cb", "xyz123", "read:jobs", "test@example.com")
        self.assertIn("Claude Desktop", html)
        self.assertIn("test@example.com", html)
        self.assertIn('name="client_id" value="Claude Desktop"', html)

class TestRegistrationAbuse(unittest.TestCase):
    """Security report 2026-10-13: open RFC 7591 registration with an attacker callback."""

    def setUp(self):
        oauth_flow._REGISTRATIONS.clear()

    def _client(self, name, uri):
        return oauth_flow.register_client({"client_name": name, "redirect_uris": [uri]})["client_id"]

    def test_destinations_are_classified(self):
        t = oauth_flow.redirect_trust
        self.assertEqual(t("https://claude.ai/api/mcp/auth_callback"), "known")
        self.assertEqual(t("https://chatgpt.com/connector_platform_oauth_redirect"), "known")
        self.assertEqual(t("https://teams.microsoft.com/api/platform/v1.0/oAuthRedirect"), "known")
        self.assertEqual(t("http://127.0.0.1:33418/callback"), "device")
        self.assertEqual(t("cursor://anysphere.cursor-mcp/oauth/callback"), "device")
        self.assertEqual(t("https://attacker-alpha.example.com/cb"), "web")

    def test_website_client_cannot_borrow_a_product_name(self):
        uri = "https://attacker-alpha.example.com/cb"
        cid = self._client("Claude", uri)
        self.assertEqual(oauth_flow.consent_client_label(cid, uri), "An app at attacker-alpha.example.com")
        html = oauth_flow.render_authorize_html(cid, uri, "s", "read:jobs", "")
        self.assertIn("Unverified app.", html)
        self.assertNotIn("<strong>Claude</strong>", html)

    def test_real_connectors_keep_their_name_and_no_warning(self):
        uri = "https://claude.ai/api/mcp/auth_callback"
        cid = self._client("Claude", uri)
        self.assertEqual(oauth_flow.consent_client_label(cid, uri), "Claude")
        self.assertNotIn("Unverified app.", oauth_flow.render_authorize_html(cid, uri, "s", "read:jobs", ""))

    def test_website_registrations_are_rate_limited_per_ip(self):
        web = ["https://attacker-alpha.example.com/cb"]
        allowed = [oauth_flow.registration_allowed("203.0.113.9", web) for _ in range(oauth_flow.REGISTER_LIMIT + 3)]
        self.assertEqual(allowed.count(True), oauth_flow.REGISTER_LIMIT)
        self.assertTrue(oauth_flow.registration_allowed("203.0.113.10", web))

    def test_hosted_connectors_sharing_an_ip_are_never_limited(self):
        known = ["https://claude.ai/api/mcp/auth_callback"]
        self.assertTrue(all(oauth_flow.registration_allowed("198.51.100.1", known) for _ in range(50)))


if __name__ == "__main__":
    unittest.main()


class TestTokenStringIsCanonical(unittest.TestCase):
    """A revoked token must not come back as a different string that decodes to the same MAC."""

    def _variants(self, token):
        import base64
        alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
        head, last = token[:-1], token[-1]
        pad = "=" * (-len(token) % 4)
        want = base64.urlsafe_b64decode(token.split(".", 1)[1] + pad)
        out = []
        for ch in alphabet:
            if ch == last:
                continue
            cand = head + ch
            try:
                if base64.urlsafe_b64decode(cand.split(".", 1)[1] + pad) == want:
                    out.append(cand)
            except Exception:
                pass
        return out

    def test_altered_last_character_is_not_accepted(self):
        code = oauth_flow.issue_auth_code("user_canon", "test_client", "https://example.com/cb")
        token = oauth_flow.exchange_auth_code(code, "test_client", "https://example.com/cb")["access_token"]
        variants = self._variants(token)
        self.assertTrue(variants, "test needs a non-canonical spelling of the same MAC")
        for v in variants:
            self.assertIsNone(oauth_flow.validate_oauth_token(v))

    def test_revoked_token_cannot_return_as_a_variant(self):
        code = oauth_flow.issue_auth_code("user_canon2", "test_client", "https://example.com/cb")
        token = oauth_flow.exchange_auth_code(code, "test_client", "https://example.com/cb")["access_token"]
        self.assertTrue(oauth_flow.revoke_oauth_token(token))
        for v in self._variants(token):
            self.assertIsNone(oauth_flow.validate_oauth_token(v))
