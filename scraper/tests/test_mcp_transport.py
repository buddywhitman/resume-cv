"""Tests for remote MCP transport (SSE and HTTP streaming)."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import mcp_transport
from guaq_client import Guaq


class TestMcpTransport(unittest.TestCase):
    def setUp(self):
        self.client = Guaq("test_key", "https://jobs.guaqai.me")

    def test_session_lifecycle(self):
        sess = mcp_transport.create_session("test_key", "https://jobs.guaqai.me")
        self.assertIsNotNone(sess.session_id)
        self.assertTrue(sess.is_alive)

        fetched = mcp_transport.get_session(sess.session_id)
        self.assertEqual(fetched.session_id, sess.session_id)

        mcp_transport.remove_session(sess.session_id)
        self.assertIsNone(mcp_transport.get_session(sess.session_id))

    def test_direct_http_initialize_and_tools_list(self):
        # 1. Initialize
        msg = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}
        reply = mcp_transport.handle_direct_http_mcp(self.client, msg)
        self.assertEqual(reply["id"], 1)
        self.assertIn("protocolVersion", reply["result"])
        self.assertIn("serverInfo", reply["result"])

        # 2. tools/list
        msg2 = {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}
        reply2 = mcp_transport.handle_direct_http_mcp(self.client, msg2)
        self.assertEqual(reply2["id"], 2)
        tool_names = [t["name"] for t in reply2["result"]["tools"]]
        self.assertIn("search_jobs", tool_names)
        self.assertIn("count_jobs", tool_names)
        self.assertIn("company_profile", tool_names)

    def test_post_message_delivers_to_session_outbox(self):
        sess = mcp_transport.create_session("test_key")
        msg = {"jsonrpc": "2.0", "id": 42, "method": "tools/list", "params": {}}

        ok, status, text = mcp_transport.handle_post_message(sess.session_id, msg)
        self.assertTrue(ok)
        self.assertEqual(status, 202)

        # Response must be in outbox
        queued_reply = sess.outbox.get_nowait()
        self.assertEqual(queued_reply["id"], 42)
        self.assertIn("tools", queued_reply["result"])

    def test_post_message_unknown_session(self):
        ok, status, text = mcp_transport.handle_post_message("non_existent_session_id", {})
        self.assertFalse(ok)
        self.assertEqual(status, 404)


if __name__ == "__main__":
    unittest.main()
