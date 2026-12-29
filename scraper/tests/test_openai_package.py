"""The ChatGPT package declares the OAuth endpoints this server really serves, and passes
OpenAI's documented upload rules (plugins/scripts/build.py openai_errors)."""
import sys
import unittest
from pathlib import Path

import oauth_flow

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "plugins" / "scripts"))
import build  # noqa: E402


class OpenAiPackage(unittest.TestCase):
    def test_no_upload_rule_is_broken(self):
        self.assertEqual(build.openai_errors(), [])

    def test_oauth_endpoints_match_the_server(self):
        auth = build.openai_mcp()["mcpServers"][build.NAME]["extensions"]["com.openai"]["auth"]
        meta = oauth_flow.openid_configuration(build.SITE)
        for declared, served in (("authorizationUrl", "authorization_endpoint"), ("tokenUrl", "token_endpoint"),
                                 ("registrationUrl", "registration_endpoint"),
                                 ("oidcUserinfoEndpoint", "userinfo_endpoint")):
            self.assertEqual(auth[declared], meta[served], declared)
        self.assertEqual(auth["baseScopes"], oauth_flow.RESOURCE_SCOPES)

    def test_a_missing_token_url_is_caught(self):
        mcp = build.openai_mcp()
        del mcp["mcpServers"][build.NAME]["extensions"]["com.openai"]["auth"]["tokenUrl"]
        self.assertIn("employed: auth.tokenUrl", build.openai_errors(mcp=mcp))


if __name__ == "__main__":
    unittest.main()
