"""guaq_mcp.py over the wire: vocabularies an LLM copies literally, and JSON-RPC framing.

guaq_mcp.py is downloaded standalone from /v1/mcp, so it cannot import taxonomy — its
filter vocabularies are hardcoded. These tests are what keeps them equal to the server's.
"""
import io
import json
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import guaq_mcp
import taxonomy
from sector_adapters import SECTOR_DOMAINS

ROOT = Path(__file__).parent.parent


class TestVocabulariesMatchTheServer(unittest.TestCase):
    def test_domains(self):
        self.assertEqual(sorted(guaq_mcp.DOMAINS), sorted(d["id"] for d in SECTOR_DOMAINS))

    def test_employment_types(self):
        """'full-time' (what the description used to say) matches zero rows; the stored
        value is full_time."""
        self.assertEqual(guaq_mcp.EMPLOYMENT_TYPES, [e[0] for e in taxonomy.EMPLOYMENT_TYPES])

    def test_role_types_match_what_v1_meta_advertises(self):
        src = (ROOT / "dashboard.py").read_text(encoding="utf-8")
        m = re.search(r'"role_types":\s*\[([^\]]*)\]', src)
        self.assertIsNotNone(m, "/v1/meta no longer lists role_types in dashboard.py")
        self.assertEqual(guaq_mcp.ROLE_TYPES, re.findall(r'"([a-z_]+)"', m.group(1)))

    def test_closed_filters_are_json_schema_enums(self):
        props = next(t for t in guaq_mcp.TOOLS
                     if t["name"] == "search_jobs")["inputSchema"]["properties"]
        for key in ("domain", "employment_type", "role_type", "work_mode", "visa"):
            self.assertIn("enum", props[key], key)
        self.assertIn("full_time", props["employment_type"]["enum"])
        self.assertNotIn("full-time", json.dumps(props))


class _Client:
    def __init__(self):
        self.calls = []

    def jobs(self, **kw):
        self.calls.append(("jobs", kw))
        return {"data": [{"id": 1, "title": "Dev"}], "next_cursor": None, "has_more": False}

    def count(self, **kw):
        self.calls.append(("count", kw))
        return 1

    def job(self, job_id):
        self.calls.append(("job", job_id))
        return {"id": job_id}


def _roundtrip(lines, client=None):
    out = io.StringIO()
    guaq_mcp.serve(stdin=iter(l + "\n" for l in lines), stdout=out, client=client or _Client())
    return [json.loads(l) for l in out.getvalue().splitlines()]


class TestJsonRpc(unittest.TestCase):
    def test_a_full_session_over_stdio(self):
        c = _Client()
        replies = _roundtrip([
            json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}),
            json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}),
            json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}),
            json.dumps({"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                        "params": {"name": "search_jobs",
                                   "arguments": {"employment_type": "full_time"}}}),
        ], c)
        self.assertEqual([r["id"] for r in replies], [1, 2, 3])   # notification: no reply
        self.assertIn("tools", replies[1]["result"])
        body = json.loads(replies[2]["result"]["content"][0]["text"])
        self.assertFalse(body["has_more"])
        self.assertEqual([k for k, _ in c.calls], ["jobs"])
        self.assertEqual(c.calls[0][1]["employment_type"], "full_time")

    def test_unknown_method_is_32601_not_a_null_result(self):
        [r] = _roundtrip([json.dumps({"jsonrpc": "2.0", "id": 7, "method": "resources/list"})])
        self.assertEqual(r["id"], 7)
        self.assertEqual(r["error"]["code"], -32601)
        self.assertNotIn("result", r)

    def test_unparseable_input_is_32700(self):
        [r] = _roundtrip(["{not json"])
        self.assertIsNone(r["id"])
        self.assertEqual(r["error"]["code"], -32700)

    def test_non_integer_job_id_is_a_clean_tool_error(self):
        c = _Client()
        [r] = _roundtrip([json.dumps({"jsonrpc": "2.0", "id": 4, "method": "tools/call",
                                      "params": {"name": "get_job",
                                                 "arguments": {"id": "abc"}}})], c)
        self.assertTrue(r["result"]["isError"])
        self.assertIn("integer job id", r["result"]["content"][0]["text"])
        self.assertEqual(c.calls, [])


if __name__ == "__main__":
    unittest.main()
