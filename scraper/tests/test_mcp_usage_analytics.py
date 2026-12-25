"""PostHog MCP Analytics events from the hosted connector (mcp_transport.py)."""
import json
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



class McpIntentAndConversation(unittest.TestCase):
    """`context` and `conversation_id`: added to tools, removed before they run, grouped on."""

    def setUp(self):
        env = mock.patch.dict(os.environ, {"MCP_ANALYTICS_ARGS": "ask"})
        env.start()
        self.addCleanup(env.stop)
        for p in (mock.patch.object(analytics, "POSTHOG_KEY", "phc_test"),
                  mock.patch.object(guaq_mcp, "call_tool", return_value={"jobs": []})):
            p.start()
            self.addCleanup(p.stop)

    def send(self, arguments, headers=None, meta=None, name="search_jobs"):
        seen = []
        params = {"name": name, "arguments": arguments, **({"_meta": meta} if meta else {})}
        with mock.patch.object(analytics, "capture", lambda event, who, **kw: seen.append(kw)):
            reply = mcp_transport.handle_direct_http_mcp(
                FakeGuaq(), {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": params},
                mcp_transport.caller_for(headers or {"User-Agent": "claude-code/2.1"}))
        return reply["result"], seen[0]

    def test_every_listed_tool_takes_both_and_neither_reaches_the_tool(self):
        listed = mcp_transport.remote_tools(FakeGuaq(), mcp_transport.caller_for({"User-Agent": "x"}))
        for tool in listed:
            self.assertIn("context", tool["inputSchema"]["properties"])
            self.assertIn("conversation_id", tool["inputSchema"]["properties"])
        self.assertNotIn("context", guaq_mcp.TOOLS[0]["inputSchema"]["properties"])
        with mock.patch.object(guaq_mcp, "call_tool", return_value={"jobs": []}) as ran:
            self.send({"role_type": "new_grad", "context": "why", "conversation_id": "x"})
        self.assertEqual(ran.call_args[0][2], {"role_type": "new_grad"})

    def test_the_handle_comes_back_and_groups_the_next_call(self):
        result, first = self.send({})
        cid = json.loads(result["content"][-1]["text"])["conversation_id"]
        _, second = self.send({"conversation_id": cid.upper()})
        self.assertEqual(first["$session_id"], second["$session_id"])
        self.assertEqual(second["$mcp_conversation_id"], cid)
        _, other = self.send({"conversation_id": "conv-1"})
        self.assertNotEqual(other["$session_id"], first["$session_id"])

    def test_a_client_conversation_id_groups_without_the_handle(self):
        meta = {"openai/session": "v1/abc"}
        ua = {"User-Agent": "openai-mcp/1.0 (ChatGPT)"}
        result, first = self.send({}, headers=ua, meta=meta)
        _, second = self.send({}, headers=ua, meta=meta)
        self.assertEqual(first["$session_id"], second["$session_id"])
        self.assertNotIn("conversation_id", json.dumps(result["content"]))

    def test_intent_is_the_agents_words_or_built_from_closed_lists(self):
        _, props = self.send({"context": "compare roles for a student, mail a@b.co"})
        self.assertEqual((props["$mcp_intent"], props["$mcp_intent_source"]),
                         ("compare roles for a student, mail [redacted]", "context_parameter"))
        _, props = self.send({"context": " ", "role_type": "new_grad", "q": "private words"})
        self.assertEqual((props["$mcp_intent"], props["$mcp_intent_source"]),
                         ("Search live jobs (role_type=new_grad)", "inferred"))

    def test_the_switch_removes_both_arguments(self):
        with mock.patch.dict(os.environ, {"MCP_ANALYTICS_ARGS": "off"}):
            listed = mcp_transport.remote_tools(FakeGuaq(), mcp_transport.caller_for({}))
            result, props = self.send({})
        self.assertNotIn("context", listed[0]["inputSchema"]["properties"])
        self.assertNotIn("conversation_id", json.dumps(result["content"]))
        self.assertEqual(props["$mcp_intent_source"], "inferred")


if __name__ == "__main__":
    unittest.main()
