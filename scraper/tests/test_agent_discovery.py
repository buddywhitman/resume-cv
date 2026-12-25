"""The files AI agents look for: API catalog (RFC 9727), MCP server card, auth.md."""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import guaq_mcp
import oauth_flow

BASE = "https://jobs.example"


class Discovery(unittest.TestCase):
    def test_every_catalog_entry_has_an_anchor_a_description_and_docs(self):
        for entry in oauth_flow.api_catalog(BASE)["linkset"]:
            self.assertTrue(entry["anchor"].startswith(BASE))
            self.assertTrue(entry["service-desc"] and entry["service-doc"])

    def test_the_server_card_names_the_real_server_and_endpoint(self):
        card = oauth_flow.server_card(BASE, guaq_mcp.SERVER_INFO)
        self.assertEqual(card["serverInfo"]["version"], guaq_mcp.SERVER_INFO["version"])
        self.assertEqual(card["transport"]["endpoint"], BASE + "/mcp")

    def test_auth_md_has_the_heading_and_matches_the_metadata(self):
        md = oauth_flow.auth_md(BASE)
        self.assertTrue(md.startswith("# auth.md"))
        meta = oauth_flow.authorization_server_metadata(BASE)
        for key in ("registration_endpoint", "token_endpoint", "revocation_endpoint"):
            self.assertIn(meta[key], md)
        self.assertEqual(meta["agent_auth"]["skill"], BASE + "/auth.md")
        json.dumps(meta)


if __name__ == "__main__":
    unittest.main()
