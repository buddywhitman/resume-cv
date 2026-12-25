"""The hosted connector's public surface, over real HTTP against a spawned dashboard.py.

Everything a marketplace reviewer (or a crawler acting for one) touches: the /.well-known
files, the OAuth discovery documents, the 401 challenge that starts a client's sign-in, dynamic
client registration and the PKCE flow, the connector docs and support pages, and the brand
assets. Needs a reachable Postgres like the other spawned-server suites (DATABASE_URL).
"""
import base64
import hashlib
import json
import os
import subprocess
import sys
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

PORT = 8142
BASE = f"http://localhost:{PORT}"
SCRAPER_DIR = Path(__file__).parent.parent
REDIRECT = "https://claude.ai/api/mcp/auth_callback"


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


_opener = urllib.request.build_opener(_NoRedirect)


def call(path, method="GET", body=None, headers=None):
    data = None
    hdrs = dict(headers or {})
    if body is not None:
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        hdrs.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(BASE + path, data=data, method=method, headers=hdrs)
    try:
        with _opener.open(req, timeout=15) as r:
            return r.status, r.headers, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read()


class TestConnectorRoutes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        env = dict(os.environ, ENABLE_DEV_BYPASS="true", OPENAI_APPS_CHALLENGE="challenge-token-123",
                   MCP_REGISTRY_AUTH="v=MCPv1; k=ed25519; p=AAAA", ADMIN_PASSWORD="test-admin-pw",
                   FREE_ACCOUNT_CALLS_PER_DAY="1000")     # this test walks every account route
        cls.proc = subprocess.Popen([sys.executable, str(SCRAPER_DIR / "dashboard.py"), "--port", str(PORT)],
                                    env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(60):
            try:
                if call("/healthz")[0] in (200, 503):
                    break
            except OSError:
                pass
            time.sleep(0.5)

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        cls.proc.wait(timeout=10)

    # ---- /.well-known ----------------------------------------------------------------
    def test_microsoft_identity_association_is_exact_json(self):
        status, h, body = call("/.well-known/microsoft-identity-association.json")
        self.assertEqual(status, 200)
        self.assertEqual(h["Content-Type"].split(";")[0], "application/json")
        self.assertEqual(json.loads(body), {"associatedApplications": [
            {"applicationId": "71df5e54-b6ae-4c94-a857-69b3115c0abe"}]})

    def test_openai_challenge_and_registry_proof_come_from_the_environment(self):
        status, h, body = call("/.well-known/openai-apps-challenge")
        self.assertEqual((status, body), (200, b"challenge-token-123"))
        self.assertTrue(h["Content-Type"].startswith("text/plain"))
        status, _h, body = call("/.well-known/mcp-registry-auth")
        self.assertEqual((status, body), (200, b"v=MCPv1; k=ed25519; p=AAAA"))

    def test_security_txt(self):
        status, _h, body = call("/.well-known/security.txt")
        self.assertEqual(status, 200)
        self.assertIn(b"Contact: mailto:", body)
        self.assertIn(b"Expires: ", body)

    def test_oauth_discovery_documents(self):
        for path in ("/.well-known/oauth-protected-resource", "/.well-known/oauth-protected-resource/mcp"):
            status, h, body = call(path)
            self.assertEqual(status, 200, path)
            self.assertEqual(h["Access-Control-Allow-Origin"], "*")
            doc = json.loads(body)
            self.assertTrue(doc["resource"].endswith("/mcp"))
            self.assertTrue(doc["authorization_servers"])
        status, _h, body = call("/.well-known/oauth-authorization-server")
        doc = json.loads(body)
        self.assertEqual(status, 200)
        self.assertIn("registration_endpoint", doc)
        self.assertEqual(doc["code_challenge_methods_supported"], ["S256"])

    # ---- /mcp ------------------------------------------------------------------------
    def test_unauthenticated_mcp_gets_the_oauth_challenge(self):
        status, h, _b = call("/mcp", "POST", {"jsonrpc": "2.0", "id": 1, "method": "initialize"})
        self.assertEqual(status, 401)
        self.assertIn('resource_metadata="', h["WWW-Authenticate"])
        self.assertIn("/.well-known/oauth-protected-resource/mcp", h["WWW-Authenticate"])

    def test_expired_oauth_token_is_a_401_not_a_tool_error(self):
        status, h, _b = call("/mcp", "POST", {"jsonrpc": "2.0", "id": 1, "method": "ping"},
                             {"Authorization": "Bearer guaq_oauth_bogus"})
        self.assertEqual(status, 401)
        self.assertIn('error="invalid_token"', h["WWW-Authenticate"])

    def test_cors_preflight_allows_mcp_headers(self):
        status, h, _b = call("/mcp", "OPTIONS", None, {"Origin": "https://inspector.example",
                                                       "Access-Control-Request-Method": "POST"})
        self.assertEqual(status, 200)
        self.assertIn("Mcp-Protocol-Version", h["Access-Control-Allow-Headers"])
        self.assertIn("WWW-Authenticate", h["Access-Control-Expose-Headers"])

    def test_full_oauth_pkce_flow_then_mcp_session(self):
        status, _h, body = call("/oauth/register", "POST", {"client_name": "Claude", "redirect_uris": [REDIRECT]})
        self.assertEqual(status, 201)
        cid = json.loads(body)["client_id"]
        verifier = "v" * 60
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
        q = urllib.parse.urlencode({"response_type": "code", "client_id": cid, "redirect_uri": REDIRECT,
                                    "state": "st", "code_challenge": challenge, "code_challenge_method": "S256"})
        status, _h, page = call("/oauth/authorize?" + q)
        self.assertEqual(status, 200)
        self.assertIn(b"Claude", page)
        # a return address the client did not register must never be redirected to
        bad = q.replace(urllib.parse.quote(REDIRECT, safe=""), "https%3A%2F%2Fevil.example%2Fcb")
        self.assertEqual(call("/oauth/authorize?" + bad)[0], 400)
        # PKCE is mandatory for these clients
        self.assertEqual(call("/oauth/authorize?" + q.replace("code_challenge=" + challenge, "x=1"))[0], 400)
        status, _h, body = call("/oauth/authorize", "POST", {
            "client_id": cid, "redirect_uri": REDIRECT, "state": "st", "code_challenge": challenge,
            "authorized": "1"}, {"Accept": "application/json"})
        self.assertEqual(status, 200)
        loc = json.loads(body)["redirect"]
        parts = urllib.parse.parse_qs(urllib.parse.urlparse(loc).query)
        self.assertEqual(parts["state"], ["st"])
        form = urllib.parse.urlencode({"grant_type": "authorization_code", "code": parts["code"][0],
                                       "client_id": cid, "redirect_uri": REDIRECT, "code_verifier": verifier}).encode()
        status, _h, body = call("/oauth/token", "POST", form, {"Content-Type": "application/x-www-form-urlencoded"})
        self.assertEqual(status, 200)
        tokens = json.loads(body)
        self.assertTrue(tokens["refresh_token"])
        auth = {"Authorization": "Bearer " + tokens["access_token"]}
        status, _h, body = call("/mcp", "POST", {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, auth)
        self.assertEqual(status, 200)
        names = [t["name"] for t in json.loads(body)["result"]["tools"]]
        self.assertIn("search_jobs", names)
        self.assertNotIn("export_jobs", names)
        # a notification is acknowledged with 202 and no body
        status, _h, body = call("/mcp", "POST", {"jsonrpc": "2.0", "method": "notifications/initialized"}, auth)
        self.assertEqual((status, body), (202, b""))
        # GET /mcp: no server-initiated stream, so 405 for an authenticated client
        self.assertEqual(call("/mcp", "GET", None, auth)[0], 405)
        # refresh
        form = urllib.parse.urlencode({"grant_type": "refresh_token", "refresh_token": tokens["refresh_token"],
                                       "client_id": cid}).encode()
        self.assertEqual(call("/oauth/token", "POST", form, {"Content-Type": "application/x-www-form-urlencoded"})[0], 200)
        # revocation
        call("/oauth/revoke", "POST", {"token": tokens["access_token"]})
        self.assertEqual(call("/mcp", "POST", {"jsonrpc": "2.0", "id": 2, "method": "ping"}, auth)[0], 401)

    def _oauth_token(self):
        """An access token through the real register / consent / PKCE exchange."""
        _s, _h, body = call("/oauth/register", "POST", {"client_name": "Claude", "redirect_uris": [REDIRECT]})
        cid = json.loads(body)["client_id"]
        verifier = "w" * 60
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
        _s, _h, body = call("/oauth/authorize", "POST", {
            "client_id": cid, "redirect_uri": REDIRECT, "state": "st", "code_challenge": challenge,
            "authorized": "1"}, {"Accept": "application/json"})
        code = urllib.parse.parse_qs(urllib.parse.urlparse(json.loads(body)["redirect"]).query)["code"][0]
        form = urllib.parse.urlencode({"grant_type": "authorization_code", "code": code, "client_id": cid,
                                       "redirect_uri": REDIRECT, "code_verifier": verifier}).encode()
        _s, _h, body = call("/oauth/token", "POST", form, {"Content-Type": "application/x-www-form-urlencoded"})
        tokens = json.loads(body)
        self.assertIn("account", tokens["scope"].split())
        return {"Authorization": "Bearer " + tokens["access_token"]}

    def test_v1_me_profile_feed_and_tracker_over_oauth(self):
        auth = self._oauth_token()
        self.assertEqual(call("/v1/me/profile")[0], 401)
        status, _h, body = call("/v1/me/profile", headers=auth)
        self.assertEqual(status, 200, body[:300])
        before = json.loads(body)["preferences"]
        # a partial edit keeps every other answer
        status, _h, body = call("/v1/me/profile", "POST", {"cities": ["Berlin", "Amsterdam"]}, auth)
        self.assertEqual(status, 200, body[:300])
        after = json.loads(call("/v1/me/profile", headers=auth)[2])["preferences"]
        self.assertEqual(after["cities"], ["Berlin", "Amsterdam"])
        self.assertEqual(after["categories"], before["categories"])
        self.assertEqual(after["work_auth"], before["work_auth"])
        status, _h, body = call("/v1/me/profile", "POST", {"categories": ["not-a-category"]}, auth)
        self.assertEqual(status, 400)
        self.assertIn("not-a-category", json.loads(body)["error"])
        call("/v1/me/profile", "POST", {"cities": before["cities"]}, auth)
        # vocabularies, feed
        status, _h, body = call("/v1/me/options", headers=auth)
        self.assertEqual(status, 200)
        self.assertIn("engineering/software", json.loads(body)["categories"])
        status, _h, body = call("/v1/me/feed?page_size=10", headers=auth)
        self.assertEqual(status, 200, body[:300])
        feed = json.loads(body)
        self.assertIn("jobs", feed)
        # tracker: save, set a status, list, remove
        if feed["jobs"]:
            jid = feed["jobs"][0]["id"]
            status, _h, body = call("/v1/me/applications", "POST",
                                    {"job_id": jid, "status": "applied", "source": "connector"}, auth)
            self.assertEqual(status, 200, body[:300])
            apps = json.loads(call("/v1/me/applications", headers=auth)[2])["applications"]
            self.assertIn(jid, [a["job_id"] for a in apps])
            status, _h, body = call("/v1/me/applications/remove", "POST", {"job_id": jid}, auth)
            self.assertTrue(json.loads(body)["removed"])
        # unknown and out-of-scope routes
        self.assertEqual(call("/v1/me/delete-account", "POST", {}, auth)[0], 404)
        # the same through the MCP endpoint
        status, _h, body = call("/mcp", "POST", {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                                 "params": {"name": "get_my_profile", "arguments": {}}}, auth)
        self.assertEqual(status, 200)
        res = json.loads(body)["result"]
        self.assertFalse(res.get("isError"), res)
        self.assertIn("preferences", res["structuredContent"])

    def test_openid_configuration_and_userinfo(self):
        status, _h, body = call("/.well-known/openid-configuration")
        self.assertEqual(status, 200)
        doc = json.loads(body)
        self.assertTrue(doc["userinfo_endpoint"].endswith("/oauth/userinfo"))
        self.assertIn("openid", doc["scopes_supported"])
        status, h, _b = call("/oauth/userinfo")
        self.assertEqual(status, 401)
        self.assertIn("invalid_token", h["WWW-Authenticate"])
        self.assertEqual(call("/oauth/userinfo", "GET", None, {"Authorization": "Bearer guaq_oauth_bogus"})[0], 401)

    def test_confidential_client_flow_with_basic_auth_then_userinfo(self):
        """ChatGPT registers as a confidential client and authenticates at the token
        endpoint; then it reads the email from userinfo."""
        status, _h, body = call("/oauth/register", "POST", {
            "client_name": "ChatGPT", "redirect_uris": [REDIRECT], "token_endpoint_auth_method": "client_secret_basic"})
        self.assertEqual(status, 201)
        reg = json.loads(body)
        cid, secret = reg["client_id"], reg["client_secret"]
        verifier = "w" * 60
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")

        def code():
            st, _h2, b = call("/oauth/authorize", "POST", {
                "client_id": cid, "redirect_uri": REDIRECT, "state": "s", "scope": "openid email read:jobs",
                "code_challenge": challenge, "authorized": "1"}, {"Accept": "application/json"})
            self.assertEqual(st, 200)
            return urllib.parse.parse_qs(urllib.parse.urlparse(json.loads(b)["redirect"]).query)["code"][0]

        form = lambda c: urllib.parse.urlencode({"grant_type": "authorization_code", "code": c,  # noqa: E731
                                                 "redirect_uri": REDIRECT, "code_verifier": verifier}).encode()
        ctype = {"Content-Type": "application/x-www-form-urlencoded"}
        wrong = base64.b64encode(f"{cid}:nope".encode()).decode()
        self.assertEqual(call("/oauth/token", "POST", form(code()), dict(ctype, Authorization="Basic " + wrong))[0], 401)
        good = base64.b64encode(f"{cid}:{secret}".encode()).decode()
        status, _h, body = call("/oauth/token", "POST", form(code()), dict(ctype, Authorization="Basic " + good))
        self.assertEqual(status, 200)
        tokens = json.loads(body)
        self.assertEqual(tokens["scope"], "read:jobs account openid email")
        status, _h, body = call("/oauth/userinfo", "GET", None, {"Authorization": "Bearer " + tokens["access_token"]})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["sub"], "dev_admin")

    def test_registration_refuses_unsafe_redirects(self):
        status, _h, body = call("/oauth/register", "POST", {"redirect_uris": ["javascript:alert(1)"]})
        self.assertEqual(status, 400)
        self.assertEqual(json.loads(body)["error"], "invalid_redirect_uri")

    # ---- pages and assets --------------------------------------------------------------
    def test_public_pages_are_html_200(self):
        for path in ("/privacy-policy", "/terms-of-service", "/support", "/connectors"):
            status, h, body = call(path)
            self.assertEqual(status, 200, path)
            self.assertTrue(h["Content-Type"].startswith("text/html"), path)
            article = body.split(b'id="legal-main"')[1].split(b"</article>")[0]
            self.assertNotIn("—".encode(), article, path)

    def test_connector_page_documents_every_hosted_tool_and_the_url(self):
        _s, _h, body = call("/connectors")
        text = body.decode()
        for tool in ("search_jobs", "count_jobs", "get_job", "list_companies", "company_profile", "market_overview", "intel_tickers", "api_meta",
                     "get_my_profile", "update_my_profile", "get_my_feed", "track_job", "untrack_job"):
            self.assertIn(f'id="tool-{tool}"', text)
        self.assertNotIn('id="tool-export_jobs"', text)
        self.assertIn("/mcp", text)
        self.assertIn("What you can ask", text)
        self.assertIn("support@guaqai.me", text)

    def test_support_page_has_contact_and_issue_tracker(self):
        text = call("/support")[2].decode()
        self.assertIn("mailto:support@guaqai.me", text)
        self.assertIn("github.com/Guaq-AI/employed-plugins", text)

    def test_docs_mcp_redirects_to_connectors(self):
        status, h, _b = call("/docs/mcp")
        self.assertEqual((status, h["Location"]), (301, "/connectors"))

    def test_brand_assets_have_correct_types_and_long_cache(self):
        for path, ctype in (("/assets/brand/icon-512.png", "image/png"), ("/assets/brand/icon.svg", "image/svg+xml"),
                            ("/assets/brand/logo-square.svg", "image/svg+xml"),
                            ("/assets/brand/logo-square-1024.png", "image/png"),
                            ("/assets/brand/logo-square-512.png", "image/png")):
            status, h, body = call(path)
            self.assertEqual(status, 200, path)
            self.assertEqual(h["Content-Type"], ctype, path)
            self.assertIn("max-age=", h["Cache-Control"], path)
            self.assertGreater(len(body), 100, path)

    def test_square_logo_is_square(self):
        svg = call("/assets/brand/logo-square.svg")[2].decode()
        self.assertIn('viewBox="0 0 512 512"', svg)

    def test_llms_txt_lists_the_connector_pages(self):
        text = call("/llms.txt")[2].decode()
        self.assertIn("/connectors", text)
        self.assertIn("/support", text)


if __name__ == "__main__":
    unittest.main()
