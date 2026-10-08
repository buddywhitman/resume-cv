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


if __name__ == "__main__":
    unittest.main()
