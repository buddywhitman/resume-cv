"""Drift guard: every hiring-intelligence endpoint is on every surface that lists them.

One list (dashboard.INTEL_API_DOCS) drives the gate (audience_access), openapi.json, /docs,
llms.txt, the MCP tool, the guides and docs/b2b-personas.md. Adding an endpoint to the first
without the rest fails here.
"""
import json
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REPO = os.path.dirname(ROOT)

# Reached through another MCP tool rather than the hiring_intel enum.
MCP_ELSEWHERE = {"roles": "search_jobs", "facets": "count_jobs", "company": "company_profile",
                 "overview": "market_signal", "technologies": "market_signal",
                 "vendors": "market_signal", "flow": "market_signal"}


def _read(*parts):
    with open(os.path.join(*parts), encoding="utf-8") as fh:
        return fh.read()


class Sync(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import dashboard
        cls.d = dashboard
        cls.names = set(dashboard.INTEL_API_DOCS)

    def test_mcp_enum_or_named_alternative(self):
        import guaq_mcp
        tools = {t["name"]: t for t in guaq_mcp.TOOLS}
        enum = set(tools["hiring_intel"]["inputSchema"]["properties"]["endpoint"]["enum"])
        for n in self.names:
            self.assertTrue(n in enum or MCP_ELSEWHERE.get(n) in tools, f"{n} is not reachable over MCP")
        self.assertFalse(enum - self.names, "MCP enum names an endpoint the API does not have")

    def test_openapi_enum_and_audience_errors(self):
        spec = json.loads(_read(ROOT, "openapi.json"))
        get = spec["paths"]["/v1/intel/{name}"]["get"]
        self.assertEqual(sorted(get["parameters"][0]["schema"]["enum"]), sorted(self.names))
        text = json.dumps(get["responses"]["403"])
        self.assertIn("audience_forbidden", text)
        self.assertIn("workspace_pending", text)
        self.assertIn("freshness", json.dumps(spec["components"]["schemas"]["MetaResponse"]))

    def test_docs_page_and_llms(self):
        for n in self.names:
            self.assertRegex(self.d.DOCS_HTML, r"\b" + n + r"\b", n)
        full = self.d.llms_full_markdown()
        for n in self.names:
            self.assertRegex(full, r"\b" + n + r"\b", n)
        import b2b_pages
        line = b2b_pages.llms_section("https://x")
        gated = {n for n in self.names if n not in ("settings", "data")}
        for n in gated:
            self.assertRegex(line, r"\b" + n + r"\b", f"llms.txt omits {n}")
        for code in ("audience_forbidden", "workspace_pending", "freshness"):
            self.assertIn(code, self.d.DOCS_HTML)

    def test_persona_doc_lists_every_endpoint(self):
        text = _read(REPO, "docs", "b2b-personas.md")
        for n in self.names:
            self.assertIn(f"`{n}`", text, f"docs/b2b-personas.md omits {n}")

    def test_every_endpoint_is_classified_for_audiences(self):
        import audience_access as aa
        self.assertFalse(self.names - aa.CLASSIFIED)


if __name__ == "__main__":
    unittest.main()
