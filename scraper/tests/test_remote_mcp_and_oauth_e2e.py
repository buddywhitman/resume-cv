"""End-to-end test suite for Remote MCP (SSE & Streamable HTTP) and OAuth 2.0 flow."""
import base64
import hashlib
import io
import json
import os
import sys
import unittest
from unittest import mock
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Only while dashboard is imported: left in place, every later test in the process got a fake pool.
# `closed` is 0 or the pool takes every fake connection for a dead one and asks for another, for ever.
with mock.patch("psycopg2.pool.ThreadedConnectionPool") as _pool:
    _pool.return_value.getconn.return_value.closed = 0
    import dashboard
import mcp_transport
import oauth_flow


class DummyWfile(io.BytesIO):
    def flush(self):
        pass


class FakeHandler:
    def __init__(self, path="/", headers=None, body=b""):
        self.path = path
        self.headers = headers or {}
        self._raw_body = body
        self.rfile = io.BytesIO(body)
        self.wfile = DummyWfile()
        self.status_code = None
        self.response_headers = {}
        self.server = mock.MagicMock()
        self.server.server_port = 8050

    def get_client_ip(self):
        return "127.0.0.1"

    def risk_gate(self, path):
        return True

    def send_response(self, code):
        self.status_code = code

    def send_header(self, key, value):
        self.response_headers[key] = value

    def end_headers(self):
        pass

    def send_cors_headers(self):
        self.send_header("Access-Control-Allow-Origin", "*")

    def parse_body_json(self):
        if not self._raw_body.strip():
            return {}
        return json.loads(self._raw_body.decode("utf-8"))

    def send_json(self, payload, status=200):
        self.status_code = status
        self.wfile.write(json.dumps(payload).encode("utf-8"))

    def send_error_json(self, status, message):
        self.status_code = status
        self.wfile.write(json.dumps({"error": message}).encode("utf-8"))

    def send_html(self, html, status=200):
        self.status_code = status
        self.wfile.write(html.encode("utf-8"))

    def resolve_clerk_id(self, claimed_id=""):
        # Same contract as DashboardHandler.resolve_clerk_id: it takes the claimed id and
        # answers "dev_admin" for an anonymous caller. A no-argument fake is how a call
        # that crashed every request in production passed this test.
        return self.headers.get("X-Test-Clerk-Id", "") or "dev_admin"

    # The real handler's MCP auth helpers, bound to this fake (they only use the methods above).
    mcp_bearer = dashboard.DashboardHandler.mcp_bearer
    send_mcp_challenge = dashboard.DashboardHandler.send_mcp_challenge

    def api_key_from_request(self, query):
        auth = self.headers.get("Authorization", "")
        if auth.startswith("Bearer "):
            return auth[7:].strip()
        return query.get("api_key", [""])[0] if query else ""


class TestRemoteMcpAndOAuth(unittest.TestCase):
    def setUp(self):
        self.d = dashboard.DashboardHandler
        self.old_sessions = dict(mcp_transport._SESSIONS)

    def tearDown(self):
        mcp_transport._SESSIONS.clear()
        mcp_transport._SESSIONS.update(self.old_sessions)

    def test_mcp_sse_unauthenticated(self):
        h = FakeHandler("/mcp/sse")
        self.d._do_GET(h)
        self.assertEqual(h.status_code, 401)
        self.assertIn("resource_metadata", h.response_headers["WWW-Authenticate"])

    def test_mcp_direct_http_post(self):
        req_msg = {"jsonrpc": "2.0", "id": 10, "method": "initialize", "params": {}}
        body = json.dumps(req_msg).encode("utf-8")
        h = FakeHandler("/mcp", headers={"Authorization": "Bearer guaq_sk_mock_key"}, body=body)

        with mock.patch.object(dashboard.DashboardHandler, "api_key_from_request", return_value="guaq_sk_mock_key"):
            self.d._do_POST(h)

        self.assertEqual(h.status_code, 200)
        res = json.loads(h.wfile.getvalue().decode("utf-8"))
        self.assertEqual(res["id"], 10)
        self.assertIn("serverInfo", res["result"])

    def test_mcp_post_message_for_session(self):
        sess = mcp_transport.create_session("guaq_sk_test")
        req_msg = {"jsonrpc": "2.0", "id": 99, "method": "tools/list", "params": {}}
        body = json.dumps(req_msg).encode("utf-8")

        h = FakeHandler(f"/mcp/messages?sessionId={sess.session_id}", body=body)
        self.d._do_POST(h)

        self.assertEqual(h.status_code, 202)
        queued = sess.outbox.get_nowait()
        self.assertEqual(queued["id"], 99)
        self.assertIn("tools", queued["result"])

    def test_oauth_authorize_and_token_exchange(self):
        # 1. Authorize consent POST
        verifier = "v" * 50
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
        auth_body = json.dumps({
            "client_id": "claude_desktop",
            "redirect_uri": "https://claude.ai/callback",
            "state": "state_123",
            "scope": "read:jobs",
            "code_challenge": challenge,
            "authorized": "1"
        }).encode("utf-8")

        h_auth = FakeHandler("/oauth/authorize", headers={"X-Test-Clerk-Id": "user_clerk_1"}, body=auth_body)
        self.d._do_POST(h_auth)
        self.assertEqual(h_auth.status_code, 302)
        loc = h_auth.response_headers.get("Location", "")
        self.assertIn("code=guaq_ac_", loc)
        self.assertIn("state=state_123", loc)

        # Extract code
        code = urllib.parse.parse_qs(urllib.parse.urlparse(loc).query)["code"][0]

        # 2. Token exchange POST
        tok_body = json.dumps({
            "grant_type": "authorization_code",
            "code": code,
            "client_id": "claude_desktop",
            "redirect_uri": "https://claude.ai/callback",
            "code_verifier": verifier
        }).encode("utf-8")

        h_tok = FakeHandler("/oauth/token", body=tok_body)
        self.d._do_POST(h_tok)
        self.assertEqual(h_tok.status_code, 200)
        tok_res = json.loads(h_tok.wfile.getvalue().decode("utf-8"))
        self.assertIn("access_token", tok_res)
        self.assertTrue(tok_res["access_token"].startswith("guaq_oauth_"))

        # 3. Validate that token works in oauth_flow
        validated = oauth_flow.validate_oauth_token(tok_res["access_token"])
        self.assertIsNotNone(validated)
        self.assertEqual(validated["clerk_id"], "user_clerk_1")

    def test_social_profile_endpoint(self):
        h = FakeHandler("/api/user/social-profile", headers={"X-Test-Clerk-Id": "user_with_social"})
        with mock.patch("clerk_oauth.fetch_social_profile", return_value={"provider": "github", "username": "gituser"}):
            self.d._do_GET(h)

        self.assertEqual(h.status_code, 200)
        res = json.loads(h.wfile.getvalue().decode("utf-8"))
        self.assertTrue(res["ok"])
        self.assertEqual(res["profile"]["username"], "gituser")


if __name__ == "__main__":
    unittest.main()
