"""PostHog MCP Analytics events from the hosted connector (mcp_transport.py)."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import analytics
import guaq_mcp
import mcp_transport


class FakeGuaq:
    api_key = ""


HEADERS = {"User-Agent": "claude-code/2.1", "Mcp-Session-Id": "abc"}


def call(msg, user_id=""):
    seen = []
    with mock.patch.object(analytics, "capture", lambda event, who, **kw: seen.append((event, who, kw))):
        reply = mcp_transport.handle_direct_http_mcp(FakeGuaq(), msg, mcp_transport.caller_for(HEADERS, user_id))
    return reply, seen


class McpUsageEvents(unittest.TestCase):
    TOOL = guaq_mcp.TOOLS[0]["name"]

    def tool_call(self, name, arguments, **kw):
        return call({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                     "params": {"name": name, "arguments": arguments}}, **kw)

    def test_a_tool_call_is_one_event_without_arguments_or_results(self):
        with mock.patch.object(guaq_mcp, "call_tool", return_value={"text": "private result"}), \
             mock.patch.object(guaq_mcp, "_result", return_value={"content": []}), \
             mock.patch.dict(guaq_mcp.TOOLS[0]["inputSchema"], {"required": []}):
            _, seen = self.tool_call(self.TOOL, {"q": "private words"}, user_id="user_1")
        (event, who, props), = seen
        self.assertEqual((event, who), ("$mcp_tool_call", "user_1"))
        self.assertEqual(props["$mcp_tool_name"], self.TOOL)
        self.assertIs(props["$mcp_is_error"], False)
        self.assertEqual(props["$mcp_source"], "posthog_mcp_analytics")
        self.assertTrue(props["$session_id"].startswith("ses_"))
        self.assertNotIn("abc", props["$session_id"])
        self.assertNotIn("private", repr(props))
        self.assertNotIn("$process_person_profile", props)

    def test_a_caller_without_an_account_makes_no_person_profile(self):
        with mock.patch.dict(guaq_mcp.TOOLS[0]["inputSchema"], {"required": ["nope"]}):
            _, seen = self.tool_call(self.TOOL, {})
        (_, who, props), = seen
        self.assertTrue(who.startswith("ses_"))
        self.assertIs(props["$process_person_profile"], False)
        self.assertEqual((props["$mcp_is_error"], props["$mcp_error_type"]), (True, "validation"))

    def test_an_invented_tool_is_not_counted(self):
        _, seen = self.tool_call("made_up", {})
        self.assertEqual(seen, [])

    def test_analytics_never_changes_the_reply(self):
        with mock.patch.object(analytics, "capture", side_effect=RuntimeError("down")):
            reply = mcp_transport.handle_direct_http_mcp(
                FakeGuaq(), {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
                mcp_transport.caller_for(HEADERS))
        self.assertIn("result", reply)


if __name__ == "__main__":
    unittest.main()
