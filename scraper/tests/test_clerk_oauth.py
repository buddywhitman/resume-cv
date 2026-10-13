"""The social-profile read: Clerk gives the provider token, the provider gives the profile.
Everything here is mocked. No network calls, and nothing real is sent."""
import io
import json
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import clerk_oauth  # noqa: E402


def _resp(payload):
    body = io.BytesIO(json.dumps(payload).encode("utf-8"))
    cm = mock.MagicMock()
    cm.__enter__.return_value = body
    cm.__exit__.return_value = False
    return cm


class ProviderToken(unittest.TestCase):
    def test_returns_the_token_for_a_connected_provider(self):
        with mock.patch.dict(os.environ, {"CLERK_SECRET_KEY": "sk_test_x"}), \
             mock.patch("urllib.request.urlopen", return_value=_resp(
                 [{"object": "oauth_access_token", "token": "gho_abc"}])) as op:
            self.assertEqual(clerk_oauth.get_provider_token("user_1", "oauth_github"), "gho_abc")
            req = op.call_args[0][0]
            self.assertIn("/users/user_1/oauth_access_tokens/oauth_github", req.full_url)
            self.assertEqual(req.get_header("Authorization"), "Bearer sk_test_x")

    def test_none_when_the_provider_was_never_connected(self):
        import urllib.error
        err = urllib.error.HTTPError("u", 404, "nf", {}, None)
        with mock.patch.dict(os.environ, {"CLERK_SECRET_KEY": "sk_test_x"}), \
             mock.patch("urllib.request.urlopen", side_effect=err):
            self.assertIsNone(clerk_oauth.get_provider_token("user_1", "oauth_linkedin_oidc"))

    def test_missing_secret_key_is_an_error_not_a_silent_none(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(RuntimeError):
                clerk_oauth.get_provider_token("user_1", "oauth_github")


class SocialProfile(unittest.TestCase):
    def test_github_profile_is_read_with_the_user_token(self):
        calls = []

        def fake_urlopen(req, timeout=None):
            calls.append(req)
            if "clerk.com" in req.full_url:
                return _resp([{"token": "gho_abc"}])
            return _resp({"name": "Pulkit Test", "login": "pulkit", "avatar_url": "https://a/x.png",
                          "html_url": "https://github.com/pulkit"})

        with mock.patch.dict(os.environ, {"CLERK_SECRET_KEY": "sk_test_x"}), \
             mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
            prof = clerk_oauth.fetch_social_profile("user_1")
        self.assertEqual(prof, {"provider": "github", "name": "Pulkit Test", "username": "pulkit",
                                "avatar_url": "https://a/x.png", "profile_url": "https://github.com/pulkit"})
        self.assertEqual(calls[1].get_header("Authorization"), "Bearer gho_abc")

    def test_linkedin_used_when_github_is_not_connected(self):
        import urllib.error

        def fake_urlopen(req, timeout=None):
            if "oauth_github" in req.full_url:
                raise urllib.error.HTTPError(req.full_url, 404, "nf", {}, None)
            if "oauth_linkedin_oidc" in req.full_url:
                return _resp([{"token": "li_tok"}])
            return _resp({"name": "Pulkit L", "picture": "https://p/y.jpg"})

        with mock.patch.dict(os.environ, {"CLERK_SECRET_KEY": "sk_test_x"}), \
             mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
            prof = clerk_oauth.fetch_social_profile("user_1")
        self.assertEqual(prof["provider"], "linkedin")
        self.assertEqual(prof["name"], "Pulkit L")

    def test_provider_failure_returns_none_and_never_raises(self):
        with mock.patch.dict(os.environ, {"CLERK_SECRET_KEY": "sk_test_x"}), \
             mock.patch("urllib.request.urlopen", side_effect=OSError("down")):
            self.assertIsNone(clerk_oauth.fetch_social_profile("user_1"))

    def test_token_is_not_in_the_returned_profile(self):
        def fake_urlopen(req, timeout=None):
            if "clerk.com" in req.full_url:
                return _resp([{"token": "SECRET_TOKEN_VALUE"}])
            return _resp({"name": "N", "login": "n", "avatar_url": "", "html_url": ""})

        with mock.patch.dict(os.environ, {"CLERK_SECRET_KEY": "sk_test_x"}), \
             mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
            prof = clerk_oauth.fetch_social_profile("user_1")
        self.assertNotIn("SECRET_TOKEN_VALUE", json.dumps(prof))


if __name__ == "__main__":
    unittest.main()
