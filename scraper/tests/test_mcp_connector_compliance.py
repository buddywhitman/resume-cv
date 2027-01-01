"""Marketplace compliance of the hosted MCP connector (Claude directory, ChatGPT app review).

Pure-function tests, no server and no database: tool metadata (title + the four annotation
hints + schemas on every tool), the result widget resource for both hosts, protocol
negotiation, notification handling, and the OAuth server (PKCE, dynamic client registration,
redirect validation, stateless tokens). Route-level checks live in
test_mcp_connector_routes.py.
"""
import base64
import hashlib
import json
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import guaq_mcp
import mcp_transport
import mcp_widget
import oauth_flow
from guaq_client import Guaq


class FakeGuaq(Guaq):
    def __init__(self):
        super().__init__("guaq_sk_fake", "http://127.0.0.1:1")

    def jobs(self, **kw):
        return {"data": [{"id": 7, "company": "Acme", "title": "Engineer", "url": "https://acme.example/jobs/7",
                          "posted_at": "2026-10-01T00:00:00+00:00", "visa_supported": True}],
                "has_more": False}

    def company(self, name):
        return {"company": name, "open_roles": 3, "seniority_mix": {"junior": 3}}

    def job(self, job_id):
        # The shape /v1/jobs/{id} returns for a sparse posting: unknown fields are null.
        return {"id": job_id, "company": "Acme", "title": "Engineer", "url": "https://acme.example/jobs/7",
                "location": None, "location_scope": None, "role_type": "new_grad",
                "seniority_label": None, "employment_type": None, "yoe_min": None,
                "work_arrangement": None, "category_path": None, "tech_stack": None,
                "posted_at": None, "visa_supported": None, "visa_likelihood": None,
                "description": "Build things."}


_JSON_TYPES = {"object": dict, "array": list, "string": str, "boolean": bool,
               "null": type(None), "integer": int, "number": (int, float)}


def schema_errors(value, schema, path="$"):
    """The subset of JSON Schema the output schemas use (type, properties, items, required),
    checked the way an MCP SDK checks structuredContent against outputSchema."""
    kinds = schema.get("type")
    if kinds is not None:
        kinds = [kinds] if isinstance(kinds, str) else kinds
        ok = any(isinstance(value, _JSON_TYPES[k]) and not (k in ("integer", "number") and isinstance(value, bool))
                 for k in kinds)
        if not ok:
            return [f"{path}: {value!r} is not {kinds}"]
    errors = []
    if isinstance(value, dict):
        for key in schema.get("required", []):
            if key not in value:
                errors.append(f"{path}.{key}: required")
        for key, sub in (schema.get("properties") or {}).items():
            if key in value:
                errors += schema_errors(value[key], sub, f"{path}.{key}")
    if isinstance(value, list) and isinstance(schema.get("items"), dict):
        for i, item in enumerate(value):
            errors += schema_errors(item, schema["items"], f"{path}[{i}]")
    return errors


class TestToolMetadata(unittest.TestCase):
    def test_every_tool_has_title_annotations_and_schemas(self):
        for t in guaq_mcp.TOOLS + mcp_transport.remote_tools():
            with self.subTest(tool=t["name"]):
                self.assertTrue(t.get("title"))
                self.assertTrue(t.get("description"))
                self.assertEqual(t["inputSchema"]["type"], "object")
                self.assertEqual(t["outputSchema"]["type"], "object")
                ann = t["annotations"]
                for hint in ("readOnlyHint", "destructiveHint", "idempotentHint", "openWorldHint"):
                    self.assertIsInstance(ann.get(hint), bool, f"{t['name']}.{hint} must be an explicit boolean")

    def test_read_only_tools_say_so(self):
        """Only the person's own account tools write, and every index tool stays read-only.
        A write that removes or overwrites something is destructive (OpenAI: `false` only for
        additive writes, and being able to undo it does not count); only following an
        employer purely adds."""
        writes = {"update_my_profile", "track_job", "untrack_job", "follow_company",
                  "unfollow_company", "set_email_alerts"}
        destructive = {"untrack_job", "unfollow_company", "update_my_profile", "track_job",
                       "set_email_alerts"}
        for t in mcp_transport.remote_tools():
            with self.subTest(tool=t["name"]):
                self.assertIs(t["annotations"]["readOnlyHint"], t["name"] not in writes)
                self.assertIs(t["annotations"]["destructiveHint"], t["name"] in destructive)
                if t["name"] in writes:
                    self.assertIn(t["name"], guaq_mcp.ACCOUNT_TOOLS)

    def test_annotation_title_matches_the_tool_title(self):
        """The Claude directory flags a tool without annotations.title."""
        for t in guaq_mcp.TOOLS + mcp_transport.remote_tools():
            with self.subTest(tool=t["name"]):
                self.assertEqual(t["annotations"]["title"], t["title"])

    def test_tools_the_view_calls_are_callable_from_it_in_both_hosts(self):
        by_name = {t["name"]: t for t in mcp_transport.remote_tools()}
        for name in mcp_widget.APP_CALLABLE_TOOLS:
            meta = by_name[name]["_meta"]
            self.assertIn("app", meta["ui"]["visibility"])
            self.assertIs(meta["openai/widgetAccessible"], True)
        self.assertIs(by_name["get_job"]["_meta"]["openai/widgetAccessible"], False)
        self.assertNotIn("resourceUri", by_name["track_job"]["_meta"]["ui"])

    def test_widget_only_offers_actions_the_host_supports(self):
        html = mcp_widget.WIDGET_HTML
        self.assertIn("hostCapabilities", html)
        self.assertIn("serverTools", html)
        self.assertIn("window.openai.callTool", html)
        self.assertIn('"track_job"', html)
        self.assertIn("if (!canCall() && !canFollowUp()) return null;", html)

    def test_hosted_connector_does_not_offer_file_export(self):
        names = [t["name"] for t in mcp_transport.remote_tools()]
        self.assertNotIn("export_jobs", names)
        self.assertIn("export_jobs", [t["name"] for t in guaq_mcp.TOOLS])   # stdio keeps it
        reply = mcp_transport.handle_direct_http_mcp(FakeGuaq(), {
            "jsonrpc": "2.0", "id": 1, "method": "tools/call",
            "params": {"name": "export_jobs", "arguments": {"path": "/tmp/x"}}})
        self.assertTrue(reply["result"]["isError"])

    def test_widget_tools_point_at_the_widget_for_both_hosts(self):
        by_name = {t["name"]: t for t in mcp_transport.remote_tools()}
        for name in ("search_jobs", "get_job", "company_profile", "list_companies", "count_jobs"):
            meta = by_name[name]["_meta"]
            self.assertEqual(meta["ui"]["resourceUri"], mcp_widget.WIDGET_URI)
            self.assertEqual(meta["openai/outputTemplate"], mcp_widget.WIDGET_URI_SKYBRIDGE)
            self.assertTrue(meta["openai/toolInvocation/invoking"])
            self.assertTrue(meta["openai/toolInvocation/invoked"])
        self.assertNotIn("_meta", by_name["api_meta"])

    def test_every_tool_description_says_when_to_use_it(self):
        for t in mcp_transport.remote_tools():
            self.assertGreater(len(t["description"]), 40, t["name"])

    def test_no_em_dashes_in_user_facing_tool_text(self):
        for t in guaq_mcp.TOOLS:
            self.assertNotIn("—", json.dumps(t, ensure_ascii=False))

    def test_server_text_describes_and_never_directs_the_model(self):
        """OpenAI held the server instructions for review over "Before a change, tell the
        person what will change", and Claude's directory has the submitter attest that tool
        descriptions carry no instructions about model behaviour. Confirmation is the
        hosts' job, driven by the annotations."""
        texts = {"instructions": guaq_mcp.INSTRUCTIONS}
        texts.update({t["name"]: t["description"] for t in guaq_mcp.TOOLS})
        directives = ("tell the person", "show the person", "ask the person", "ask before",
                      "only when they ask", "before a change", "confirm with", "you must",
                      "always ", "never call", "worth calling", "the right first call",
                      "rather than paging", "upgrade", "price")
        for name, text in texts.items():
            low = text.lower()
            for phrase in directives:
                self.assertNotIn(phrase, low, f"{name}: {phrase!r}")


class TestToolResults(unittest.TestCase):
    def test_result_has_text_and_structured_content(self):
        reply = mcp_transport.handle_direct_http_mcp(FakeGuaq(), {
            "jsonrpc": "2.0", "id": 2, "method": "tools/call",
            "params": {"name": "search_jobs", "arguments": {"q": "engineer"}}})
        res = reply["result"]
        self.assertFalse(res.get("isError"))
        self.assertEqual(res["structuredContent"]["jobs"][0]["id"], 7)
        self.assertIn("Acme", res["content"][0]["text"])
        self.assertIs(res["structuredContent"]["jobs"][0]["visa_supported"], True)

    def test_structured_content_matches_the_published_output_schema(self):
        """A host validates structuredContent against outputSchema and reports a mismatch as
        a tool error. get_job returns the full row, where unknown fields are null; before
        the schemas allowed null, every such posting failed (MCPJam swarm, 2026-10-12)."""
        schemas = {t["name"]: t["outputSchema"] for t in mcp_transport.remote_tools()}
        calls = {"get_job": {"id": 7}, "search_jobs": {"q": "engineer"},
                 "company_profile": {"name": "Acme"}}
        for name, args in calls.items():
            with self.subTest(tool=name):
                reply = mcp_transport.handle_direct_http_mcp(FakeGuaq(), {
                    "jsonrpc": "2.0", "id": 9, "method": "tools/call",
                    "params": {"name": name, "arguments": args}})
                res = reply["result"]
                self.assertFalse(res.get("isError"), res)
                self.assertEqual(schema_errors(res["structuredContent"], schemas[name]), [])
        self.assertIsNone(mcp_transport.handle_direct_http_mcp(FakeGuaq(), {
            "jsonrpc": "2.0", "id": 10, "method": "tools/call",
            "params": {"name": "get_job", "arguments": {"id": 7}}})["result"]["structuredContent"]["location"])

    def test_every_declared_field_accepts_null_but_results_stay_objects(self):
        def walk(schema, path):
            for key, sub in (schema.get("properties") or {}).items():
                kind = sub.get("type")
                if kind is not None:
                    self.assertIn("null", kind if isinstance(kind, list) else [kind], f"{path}.{key}")
                walk(sub, f"{path}.{key}")
            if isinstance(schema.get("items"), dict):
                walk(schema["items"], f"{path}[]")
        for t in mcp_transport.remote_tools():
            with self.subTest(tool=t["name"]):
                self.assertEqual(t["outputSchema"]["type"], "object")
                walk(t["outputSchema"], t["name"])

    def test_missing_required_argument_is_a_readable_tool_error(self):
        reply = mcp_transport.handle_direct_http_mcp(FakeGuaq(), {
            "jsonrpc": "2.0", "id": 3, "method": "tools/call",
            "params": {"name": "company_profile", "arguments": {}}})
        self.assertTrue(reply["result"]["isError"])
        self.assertIn("name", reply["result"]["content"][0]["text"])

    def test_oversized_text_is_truncated(self):
        res = guaq_mcp._result({"blob": "x" * (guaq_mcp.MAX_TEXT_CHARS * 2)})
        self.assertLess(len(res["content"][0]["text"]), guaq_mcp.MAX_TEXT_CHARS + 200)
        self.assertIn("truncated", res["content"][0]["text"])


class TestProtocol(unittest.TestCase):
    def init(self, version):
        return mcp_transport.handle_direct_http_mcp(FakeGuaq(), {
            "jsonrpc": "2.0", "id": 1, "method": "initialize",
            "params": {"protocolVersion": version, "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}})["result"]

    def test_supported_version_is_echoed(self):
        for v in ("2025-06-18", "2025-03-26", "2024-11-05"):
            self.assertEqual(self.init(v)["protocolVersion"], v)

    def test_unknown_version_gets_our_newest(self):
        self.assertEqual(self.init("1999-01-01")["protocolVersion"], guaq_mcp.PROTOCOL_VERSION)

    def test_capabilities_and_instructions(self):
        res = self.init("2025-06-18")
        self.assertIn("tools", res["capabilities"])
        self.assertIn("resources", res["capabilities"])
        self.assertTrue(res["instructions"])
        self.assertTrue(res["serverInfo"]["title"])

    def test_server_declares_its_own_icon(self):
        """Without serverInfo.icons Claude shows the guaqai.me company favicon instead."""
        icons = self.init("2025-06-18")["serverInfo"]["icons"]
        self.assertTrue(all(i["src"].startswith("https://jobs.guaqai.me/assets/brand/") for i in icons))
        self.assertIn("image/png", [i["mimeType"] for i in icons])

    def test_notification_gets_no_body(self):
        self.assertIsNone(mcp_transport.handle_direct_http_mcp(
            FakeGuaq(), {"jsonrpc": "2.0", "method": "notifications/initialized"}))

    def test_batch(self):
        out = mcp_transport.handle_direct_http_mcp(FakeGuaq(), [
            {"jsonrpc": "2.0", "id": 1, "method": "ping"},
            {"jsonrpc": "2.0", "method": "notifications/initialized"}])
        self.assertEqual([o["id"] for o in out], [1])

    def test_unknown_method_is_32601(self):
        out = mcp_transport.handle_direct_http_mcp(FakeGuaq(), {"jsonrpc": "2.0", "id": 9, "method": "nope/nope"})
        self.assertEqual(out["error"]["code"], -32601)

    def test_garbage_body_is_32600(self):
        out = mcp_transport.handle_direct_http_mcp(FakeGuaq(), {})
        self.assertEqual(out["error"]["code"], -32600)


class TestWidgetResource(unittest.TestCase):
    def read(self, uri):
        return mcp_transport.handle_direct_http_mcp(FakeGuaq(), {
            "jsonrpc": "2.0", "id": 1, "method": "resources/read", "params": {"uri": uri}})

    def test_metadata_describes_and_never_instructs_the_model(self):
        """Claude flagged "do not repeat the list" in our widget metadata as a prompt
        injection and told the user so. Metadata the host shows the model must describe,
        not command."""
        import re
        out = mcp_transport.handle_direct_http_mcp(FakeGuaq(), {"jsonrpc": "2.0", "id": 1, "method": "resources/list"})
        blob = json.dumps(out["result"]) + mcp_widget.WIDGET_DESCRIPTION
        for phrase in (r"\bdo not\b", r"\bdon't\b", r"\bnever\b", r"\bignore\b", r"\bmust\b", r"\binstead of\b"):
            self.assertIsNone(re.search(phrase, blob, re.I), phrase)

    def test_listed_for_both_hosts_with_right_mime_types(self):
        out = mcp_transport.handle_direct_http_mcp(FakeGuaq(), {"jsonrpc": "2.0", "id": 1, "method": "resources/list"})
        mimes = {r["uri"]: r["mimeType"] for r in out["result"]["resources"]}
        self.assertEqual(mimes[mcp_widget.WIDGET_URI], "text/html;profile=mcp-app")
        self.assertEqual(mimes[mcp_widget.WIDGET_URI_SKYBRIDGE], "text/html+skybridge")
        self.assertTrue(all(u.startswith("ui://") for u in mimes))

    def test_read_returns_html_with_matching_mime_and_empty_csp(self):
        for uri, mime in ((mcp_widget.WIDGET_URI, "text/html;profile=mcp-app"),
                          (mcp_widget.WIDGET_URI_SKYBRIDGE, "text/html+skybridge")):
            c = self.read(uri)["result"]["contents"][0]
            self.assertEqual(c["mimeType"], mime)
            self.assertTrue(c["text"].lstrip().startswith("<!DOCTYPE html>"))
            self.assertEqual(c["_meta"]["ui"]["csp"], {"connectDomains": [], "resourceDomains": []})
        sky = self.read(mcp_widget.WIDGET_URI_SKYBRIDGE)["result"]["contents"][0]["_meta"]
        self.assertEqual(sky["openai/widgetCSP"], {"connect_domains": [], "resource_domains": []})
        self.assertTrue(sky["openai/widgetDescription"])

    def test_unknown_resource_is_an_error(self):
        out = self.read("ui://employed/nope")
        self.assertEqual(out["error"]["code"], -32002)

    def test_widget_is_safe_and_dependency_free(self):
        html = mcp_widget.WIDGET_HTML
        self.assertNotIn("innerHTML", html)           # results are rendered as text only
        self.assertNotIn("fetch(", html)              # no network at all
        self.assertNotIn("XMLHttpRequest", html)
        self.assertNotRegex(html, r"<script[^>]+src=")   # no external scripts
        self.assertNotRegex(html, r"@import|<link[^>]+href")
        for needle in ("ui/initialize", "ui/notifications/tool-result", "toolOutput", "openai:set_globals",
                       "prefers-color-scheme", "data-theme", "max-width:420px", "ui/open-link", "openExternal"):
            self.assertIn(needle, html)

    def test_widget_domain_is_opt_in(self):
        os.environ.pop("MCP_WIDGET_DOMAIN", None)
        self.assertNotIn("domain", mcp_widget.resource_meta(True)["ui"])
        os.environ["MCP_WIDGET_DOMAIN"] = "https://jobs.guaqai.me"
        try:
            self.assertEqual(mcp_widget.resource_meta(True)["openai/widgetDomain"], "https://jobs.guaqai.me")
        finally:
            del os.environ["MCP_WIDGET_DOMAIN"]


def _s256(verifier):
    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")


class _PlanConn:
    """Just enough of a connection for api_keys.entitlements_for: one users row."""
    def __init__(self, tier):
        self.tier = tier

    def cursor(self):
        outer = self

        class Cur:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def execute(self, *a, **k): pass
            def fetchone(self): return (outer.tier, False)
        return Cur()


class TestOAuthServer(unittest.TestCase):
    def test_pkce_round_trip_and_refresh(self):
        verifier = "v" * 50
        code = oauth_flow.issue_auth_code("user_1", "cid", "https://claude.ai/api/mcp/auth_callback",
                                          "read:jobs", _s256(verifier))
        with self.assertRaises(ValueError):   # wrong verifier burns the code
            oauth_flow.exchange_auth_code(code, "cid", "https://claude.ai/api/mcp/auth_callback", "wrong")
        with self.assertRaises(ValueError):
            oauth_flow.exchange_auth_code(code, "cid", "https://claude.ai/api/mcp/auth_callback", verifier)
        code = oauth_flow.issue_auth_code("user_1", "cid", "https://claude.ai/api/mcp/auth_callback",
                                          "read:jobs", _s256(verifier))
        tok = oauth_flow.exchange_auth_code(code, "cid", "https://claude.ai/api/mcp/auth_callback", verifier)
        self.assertEqual(oauth_flow.validate_oauth_token(tok["access_token"])["clerk_id"], "user_1")
        new = oauth_flow.refresh_access_token(tok["refresh_token"], "cid")
        self.assertEqual(oauth_flow.validate_oauth_token(new["access_token"])["clerk_id"], "user_1")
        self.assertIsNone(oauth_flow.validate_oauth_token(tok["refresh_token"]))   # not an access token

    def test_missing_verifier_is_refused(self):
        code = oauth_flow.issue_auth_code("u", "cid", "https://x.example/cb", "read:jobs", _s256("a" * 50))
        with self.assertRaises(ValueError):
            oauth_flow.exchange_auth_code(code, "cid", "https://x.example/cb", "")

    def test_tokens_survive_a_restart(self):
        code = oauth_flow.issue_auth_code("user_2", "cid", "https://x.example/cb")
        tok = oauth_flow.exchange_auth_code(code, "cid", "https://x.example/cb")
        oauth_flow._AUTH_CODES.clear()
        oauth_flow._REVOKED.clear()    # everything in memory is gone, as after a deploy
        self.assertIsNotNone(oauth_flow.validate_oauth_token(tok["access_token"]))

    def test_tampered_token_is_rejected(self):
        code = oauth_flow.issue_auth_code("user_3", "cid", "https://x.example/cb")
        tok = oauth_flow.exchange_auth_code(code, "cid", "https://x.example/cb")["access_token"]
        self.assertIsNone(oauth_flow.validate_oauth_token(tok[:-3] + "AAA"))

    def test_revocation_covers_refresh_tokens(self):
        code = oauth_flow.issue_auth_code("user_4", "cid", "https://x.example/cb")
        tok = oauth_flow.exchange_auth_code(code, "cid", "https://x.example/cb")
        self.assertTrue(oauth_flow.revoke_oauth_token(tok["refresh_token"]))
        with self.assertRaises(ValueError):
            oauth_flow.refresh_access_token(tok["refresh_token"])

    def test_revocation_is_saved_and_reloaded(self):
        saved = {}

        class Cur:
            def __init__(s): s.rows = []
            def __enter__(s): return s
            def __exit__(s, *a): return False
            def execute(s, sql, params=None):
                if sql.lstrip().startswith("INSERT"):
                    saved[params[0]] = params[1]
                if sql.lstrip().startswith("SELECT"):
                    s.rows = [(h, e) for h, e in saved.items()]
            def fetchall(s): return s.rows

        class Conn:
            def cursor(s): return Cur()
            def commit(s): pass

        class Pool:
            def getconn(s): return Conn()
            def putconn(s, c): pass

        code = oauth_flow.issue_auth_code("user_9", "cid", "https://x.example/cb")
        tok = oauth_flow.exchange_auth_code(code, "cid", "https://x.example/cb")["access_token"]
        old = oauth_flow._STORE
        try:
            oauth_flow._STORE = Pool()
            self.assertTrue(oauth_flow.revoke_oauth_token(tok))
            self.assertEqual(list(saved), [oauth_flow._digest(tok)])
            oauth_flow._REVOKED.clear()                  # a restart
            self.assertIsNotNone(oauth_flow.validate_oauth_token(tok))
            self.assertEqual(oauth_flow.attach_store(Pool()), 1)
            self.assertIsNone(oauth_flow.validate_oauth_token(tok))
        finally:
            oauth_flow._STORE = old
            oauth_flow._REVOKED.clear()

    def test_dynamic_registration_pins_redirect_uris(self):
        reg = oauth_flow.register_client({"client_name": "Claude", "redirect_uris": ["https://claude.ai/api/mcp/auth_callback"]})
        self.assertEqual(reg["token_endpoint_auth_method"], "none")
        cid = reg["client_id"]
        self.assertTrue(oauth_flow.check_redirect_uri(cid, "https://claude.ai/api/mcp/auth_callback"))
        self.assertFalse(oauth_flow.check_redirect_uri(cid, "https://evil.example/cb"))
        self.assertFalse(oauth_flow.check_redirect_uri(cid[:-2] + "xx", "https://claude.ai/api/mcp/auth_callback"))
        self.assertEqual(oauth_flow.client_display_name(cid), "Claude")

    def test_registration_rejects_unsafe_uris(self):
        for bad in (["javascript:alert(1)"], ["http://evil.example/cb"], [], "https://x.example", ["https://x.example/cb#f"]):
            with self.assertRaises(ValueError):
                oauth_flow.register_client({"redirect_uris": bad})

    def test_unregistered_clients_only_get_known_hosts_or_loopback(self):
        ok = oauth_flow.check_redirect_uri
        self.assertTrue(ok("employed-agent", "http://127.0.0.1:5555/callback"))
        self.assertTrue(ok("any", "https://claude.com/api/mcp/auth_callback"))
        self.assertTrue(ok("any", "https://chatgpt.com/connector_platform_oauth_redirect"))
        self.assertTrue(ok("any", "https://platform.openai.com/apps-manage/oauth"))
        self.assertFalse(ok("any", "https://attacker.example/cb"))
        self.assertFalse(ok("any", "http://claude.ai/cb"))

    def test_pkce_is_required_except_for_the_cli_loopback_flow(self):
        self.assertFalse(oauth_flow.pkce_required("employed-agent", "http://127.0.0.1:1/callback"))
        self.assertTrue(oauth_flow.pkce_required("employed-agent", "https://claude.ai/cb"))
        self.assertTrue(oauth_flow.pkce_required("other", "http://127.0.0.1:1/callback"))

    def test_metadata_documents(self):
        base = "https://jobs.guaqai.me"
        pr = oauth_flow.protected_resource_metadata(base)
        self.assertEqual(pr["resource"], base + "/mcp")
        self.assertEqual(pr["authorization_servers"], [base])
        asm = oauth_flow.authorization_server_metadata(base)
        for k in ("authorization_endpoint", "token_endpoint", "registration_endpoint"):
            self.assertTrue(asm[k].startswith(base + "/oauth/"))
        self.assertEqual(asm["code_challenge_methods_supported"], ["S256"])
        self.assertEqual(asm["userinfo_endpoint"], base + "/oauth/userinfo")
        self.assertIn("none", asm["token_endpoint_auth_methods_supported"])
        self.assertIn("client_secret_post", asm["token_endpoint_auth_methods_supported"])
        self.assertEqual(pr["scopes_supported"], ["read:jobs", "account"])

    def test_openid_configuration_is_complete_for_an_oidc_client(self):
        """ChatGPT reads the signed-in email through OIDC (workspace domain restrictions).
        Serving the plain OAuth document here, without a userinfo endpoint or the openid
        scope, made ChatGPT refuse to create the connector."""
        oidc = oauth_flow.openid_configuration("https://jobs.guaqai.me")
        for k in ("issuer", "authorization_endpoint", "token_endpoint", "userinfo_endpoint",
                  "subject_types_supported", "id_token_signing_alg_values_supported",
                  "response_types_supported"):
            self.assertIn(k, oidc)
        self.assertIn("openid", oidc["scopes_supported"])
        self.assertIn("email", oidc["scopes_supported"])
        self.assertIn("email", oidc["claims_supported"])
        self.assertEqual(oauth_flow.userinfo("user_9", "a@b.co"),
                         {"sub": "user_9", "email": "a@b.co", "email_verified": True})
        self.assertEqual(oauth_flow.userinfo("user_9", ""), {"sub": "user_9"})

    def test_granted_scopes_drop_unknown_ones_and_always_carry_read_jobs(self):
        n = oauth_flow.normalize_scope
        self.assertEqual(n(""), "read:jobs account")
        self.assertEqual(n("openid email"), "read:jobs account openid email")
        self.assertEqual(n("admin read:jobs write:everything"), "read:jobs account")
        code = oauth_flow.issue_auth_code("u", "cid", "https://x.example/cb", "openid admin")
        self.assertEqual(oauth_flow.exchange_auth_code(code, "cid", "https://x.example/cb")["scope"],
                         "read:jobs account openid")

    def test_consent_page_lists_account_access_and_its_limits(self):
        html = oauth_flow.render_authorize_html("c", "https://claude.ai/cb", "s", "read:jobs", "")
        self.assertIn("update your job-search profile", html)
        self.assertIn("cannot apply to jobs, delete your account", html)
        self.assertNotIn("change your account</div>", html)

    def test_grant_from_before_the_account_scope_cannot_edit_the_profile(self):
        """A token whose consent screen said 'cannot change your account' must not write."""
        import api_keys
        old, _ = oauth_flow._mint("a", "user_1", "cid", "read:jobs", 600)
        new, _ = oauth_flow._mint("a", "user_1", "cid", "read:jobs account", 600)
        with self.assertRaises(api_keys.AuthError) as ctx:
            api_keys.identify(None, old)
        self.assertEqual(ctx.exception.status, 403)
        self.assertEqual(api_keys.identify(_PlanConn("pro"), new), "user_1")

    def test_free_accounts_get_a_few_account_calls_a_day(self):
        """Profile, feed, tracker and alerts are free with a small daily limit; the free feed itself is
        capped by the handler, and search and market tools stay paid (api_keys.verify)."""
        import api_keys
        tok, _ = oauth_flow._mint("a", "user_1", "cid", "read:jobs account", 600)
        counts = {}

        def count(conn, key):
            counts[key] = counts.get(key, 0) + 1
            return counts[key]
        with mock.patch.object(api_keys, "_record_call", count), mock.patch.object(api_keys, "FREE_ACCOUNT_CALLS", 2):
            for _ in range(2):
                self.assertEqual(api_keys.identify(_PlanConn("free"), tok), "user_1")
            with self.assertRaises(api_keys.AuthError) as ctx:
                api_keys.identify(_PlanConn("free"), tok)
            self.assertEqual(ctx.exception.status, 429)
            self.assertTrue(ctx.exception.extra.get("limit_reached"))
            self.assertIn("resets at 00:00 UTC", str(ctx.exception))
            self.assertIn(api_keys.PLANS_URL, str(ctx.exception))
            self.assertEqual(len(counts), 1)           # one counter per person, not per token
            self.assertNotIn("user_1", next(iter(counts)))
            self.assertEqual(api_keys.identify(_PlanConn("pro"), tok), "user_1")
            self.assertEqual(sum(counts.values()), 3)  # a paid plan is not counted

    def test_a_refused_search_names_the_tools_a_free_account_has(self):
        """25 people hit this refusal in December 2026 and one came back to the site: it said what the
        plan lacks and nothing about the feed, which is free. No upgrade line: ChatGPT rejects those."""
        import api_keys
        import guaq_mcp
        from guaq_client import GuaqError
        tok, _ = oauth_flow._mint("a", "user_1", "cid", "read:jobs account", 600)

        def ask(tool, args, free_calls):
            with mock.patch.object(api_keys, "FREE_ACCOUNT_CALLS", free_calls), \
                    self.assertRaises(api_keys.AuthError) as ctx:
                api_keys.verify(_PlanConn("free"), tok)
            e = ctx.exception
            with mock.patch.object(guaq_mcp, "call_tool", side_effect=GuaqError(str(e), e.status, e.extra)):
                out = guaq_mcp.handle(None, {"method": "tools/call", "params": {"name": tool, "arguments": args}})
            self.assertTrue(out["isError"])
            return out["content"][0]["text"]
        said = ask("search_jobs", {"q": "nurse"}, 5)
        self.assertIn("get_my_feed works on this account", said)
        self.assertIn("5 requests a day", said)
        self.assertNotRegex(said.lower(), r"upgrade|/pricing|buy|subscribe")
        self.assertEqual(mcp_transport._error_type(said), "permission")
        self.assertNotIn("get_my_feed", ask("search_jobs", {"q": "nurse"}, 0))      # switched off: not offered
        self.assertNotIn("get_my_feed works", ask("get_my_profile", {}, 5))

    def test_free_accounts_can_be_made_paid_only_again(self):
        import api_keys
        tok, _ = oauth_flow._mint("a", "user_1", "cid", "read:jobs account", 600)
        with mock.patch.object(api_keys, "FREE_ACCOUNT_CALLS", 0), self.assertRaises(api_keys.AuthError) as ctx:
            api_keys.identify(_PlanConn("free"), tok)
        self.assertEqual(ctx.exception.status, 403)
        self.assertTrue(ctx.exception.extra.get("upgrade_required"))

    def test_confidential_registration_gets_a_secret_that_is_checked(self):
        reg = oauth_flow.register_client({"client_name": "ChatGPT", "token_endpoint_auth_method": "client_secret_post",
                                          "redirect_uris": ["https://chatgpt.com/connector_platform_oauth_redirect"]})
        cid, secret = reg["client_id"], reg["client_secret"]
        self.assertEqual(reg["token_endpoint_auth_method"], "client_secret_post")
        self.assertTrue(oauth_flow.check_client_secret(cid, secret))
        self.assertFalse(oauth_flow.check_client_secret(cid, ""))
        self.assertFalse(oauth_flow.check_client_secret(cid, secret[:-2] + "xx"))
        # the secret is bound to this client id, not reusable for another registration
        other = oauth_flow.register_client({"token_endpoint_auth_method": "client_secret_basic",
                                            "redirect_uris": ["https://chatgpt.com/cb"]})
        self.assertFalse(oauth_flow.check_client_secret(other["client_id"], secret))

    def test_public_clients_need_no_secret_and_cannot_pick_an_unknown_method(self):
        reg = oauth_flow.register_client({"redirect_uris": ["https://claude.ai/api/mcp/auth_callback"]})
        self.assertNotIn("client_secret", reg)
        self.assertTrue(oauth_flow.check_client_secret(reg["client_id"], ""))
        self.assertFalse(oauth_flow.check_client_secret(reg["client_id"], "guess"))
        self.assertTrue(oauth_flow.check_client_secret("employed-agent", ""))
        with self.assertRaises(ValueError):
            oauth_flow.register_client({"token_endpoint_auth_method": "private_key_jwt",
                                        "redirect_uris": ["https://chatgpt.com/cb"]})

    def test_consent_page_says_when_the_email_is_shared(self):
        self.assertIn("email address", oauth_flow.render_authorize_html("c", "https://chatgpt.com/cb", "s",
                                                                       "read:jobs openid email", ""))
        self.assertNotIn("email address", oauth_flow.render_authorize_html("c", "https://claude.ai/cb", "s",
                                                                          "read:jobs", ""))

    def test_consent_page_escapes_everything_it_echoes(self):
        html = oauth_flow.render_authorize_html('x"><script>alert(1)</script>', "https://claude.ai/cb?a=</script>",
                                                '"><img src=x onerror=1>', "read:jobs", "<b>me</b>")
        self.assertNotIn("<script>alert(1)</script>", html)
        self.assertNotIn("<img src=x", html)
        self.assertNotIn("</script>\",", html)
        self.assertEqual(html.count("<script>"), 1)     # only our own block


if __name__ == "__main__":
    unittest.main()


class TestLegacyScopeConnection(unittest.TestCase):
    """MCPJam swarm 2026-10-14: personas on a connection approved before account access got
    profile tools advertised, called them, and met a 403 (#182)."""

    class _C:
        def __init__(self, key):
            self.api_key = key

    def _tools(self, scope):
        import oauth_flow
        import mcp_transport
        orig = oauth_flow.validate_oauth_token
        oauth_flow.validate_oauth_token = lambda k: {"clerk_id": "u", "scope": scope}
        try:
            return {t["name"] for t in mcp_transport.remote_tools(self._C("guaq_oauth_x"))}
        finally:
            oauth_flow.validate_oauth_token = orig

    def test_legacy_connection_is_not_offered_account_tools(self):
        import guaq_mcp
        names = self._tools("read:jobs")
        self.assertIn("search_jobs", names)
        self.assertFalse(names & guaq_mcp.ACCOUNT_TOOLS)

    def test_account_scope_sees_everything(self):
        import guaq_mcp
        self.assertTrue(guaq_mcp.ACCOUNT_TOOLS <= self._tools("read:jobs account"))

    def test_api_keys_see_everything(self):
        import guaq_mcp
        import mcp_transport
        names = {t["name"] for t in mcp_transport.remote_tools(self._C("guaq_sk_abc"))}
        self.assertTrue(guaq_mcp.ACCOUNT_TOOLS <= names)

    def test_reconnect_error_says_what_still_works(self):
        import guaq_mcp
        class G:
            api_key = "guaq_oauth_x"
            def my_profile(self):
                raise guaq_mcp.GuaqError("This connection was approved before Employed could edit your profile.", 403, {"reconnect": True})
        out = guaq_mcp.handle(G(), {"method": "tools/call", "params": {"name": "get_my_profile", "arguments": {}}})
        text = json.dumps(out)
        self.assertIn("still work", text)
        self.assertIn("connect it again", text)


class TestMarketToolsStateLimits(unittest.TestCase):
    def test_every_signal_has_its_own_tool_and_limits_are_stated(self):
        import guaq_mcp
        tools = {t["name"]: t for t in guaq_mcp.TOOLS}
        self.assertTrue(set(guaq_mcp.SIGNAL_TOOLS) <= set(tools))
        self.assertIn("45 days", tools["market_posting_flow"]["description"])
