"""Public OAuth 2.1 authorization server for the hosted Employed connector.

Remote MCP clients (Claude, ChatGPT, Cursor, the `employed` CLI) authorize a user here and
then call /mcp with the access token. Implements what the MCP authorization spec asks of a
server: authorization-code flow with PKCE (S256), RFC 7591 dynamic client registration,
RFC 8414 / RFC 9728 discovery documents, refresh tokens and revocation.

STATELESS ON PURPOSE
--------------------
Access tokens, refresh tokens and registered client ids are HMAC-signed blobs, not rows in a
dict. The dashboard restarts on every deploy, and an in-memory token store disconnected every
connected Claude/ChatGPT user at each one. Only the short-lived authorization codes (5 minutes,
single use, they carry the PKCE challenge) and the revocation list stay in memory; losing those
costs a user one retry of the consent screen, never a connected session.

The signing secret is OAUTH_SIGNING_SECRET, falling back to ADMIN_PASSWORD like the unsubscribe
links do. Changing it revokes every token and registration at once.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import html as _html
import json
import logging
import os
import secrets
import threading
import time
import urllib.parse
from typing import Any, Optional

log = logging.getLogger("job_scraper.oauth_flow")

# In-memory, short-lived by design (see module docstring).
_AUTH_CODES: dict[str, dict[str, Any]] = {}
_REVOKED: dict[str, float] = {}      # sha256(token) -> its expiry, so the set prunes itself
_STORE = None                        # attach_store(pool): revocations outlive a restart
_LOCK = threading.Lock()

AUTH_CODE_TTL_SECONDS = 300            # 5 minutes
TOKEN_TTL_SECONDS = 2_592_000          # 30 days
REFRESH_TTL_SECONDS = 15_552_000       # 180 days
DEFAULT_SCOPE = "read:jobs"
# Your own profile, feed, tracker and alerts (the /v1/me routes), read and write. Granted with
# every token issued since the consent screen said so; a grant from before then (when the
# screen promised "cannot change your account") lacks it, and api_keys.identify refuses it
# until the person reconnects. A refresh keeps the scope it was granted with.
ACCOUNT_SCOPE = "account"
# `openid` and `email` let a client read who signed in from /oauth/userinfo. ChatGPT asks
# for them to enforce workspace domain restrictions; the API itself only needs read:jobs.
RESOURCE_SCOPES = ["read:jobs", ACCOUNT_SCOPE]
SUPPORTED_SCOPES = ["read:jobs", ACCOUNT_SCOPE, "openid", "email"]
# Client authentication at the token endpoint. Public clients (Claude, the CLI) send PKCE
# only; clients that register as confidential (ChatGPT) get a client secret derived from
# their signed client id, so it needs no storage either.
CONFIDENTIAL_CLIENT_METHODS = ("client_secret_post", "client_secret_basic")
TOKEN_AUTH_METHODS = ["none", *CONFIDENTIAL_CLIENT_METHODS]
ACCESS_PREFIX = "guaq_oauth_"
REFRESH_PREFIX = "guaq_rt_"
CLIENT_PREFIX = "guaq_cl_"

# Clients that predate registration. The CLI's loopback flow (guaq_client.run_oauth_flow) uses
# this id without PKCE; it is only honoured with a loopback redirect.
LEGACY_CLIENT_IDS = {"employed-agent"}

# Hosts whose callback URLs an unregistered client may use (hosted connectors that supply a
# fixed client id by hand rather than registering dynamically). teams.microsoft.com is the
# OAuth redirect of Microsoft 365 Copilot's plugin vault (Copilot Chat and Researcher read the
# client from an OAuthPluginVault reference id; only Cowork registers itself by DCR).
KNOWN_REDIRECT_HOSTS = {"claude.ai", "claude.com", "chatgpt.com", "platform.openai.com",
                        "teams.microsoft.com"}

# Open registration (RFC 7591) is what the MCP authorization spec asks for: Claude, ChatGPT,
# Cursor and VS Code register themselves, so there is no allowlist of clients. What keeps a
# self-registered client from phishing a person's consent (security report, 2026-10-13):
#   - the consent screen names where the code goes and flags any ordinary website as an
#     unverified app (`redirect_trust`), with a warning above the Authorize button;
#   - a client sending codes to such a website cannot borrow a known product's name
#     (`consent_client_label`): "Claude" with an attacker callback shows as the callback host;
#   - registrations for website callbacks are rate-limited per IP (`registration_allowed`).
#     Known hosts, loopback and app schemes are not: hosted connectors register from a few
#     shared egress IPs, and a code sent to them cannot reach a third party.
RESERVED_CLIENT_NAMES = ("claude", "anthropic", "chatgpt", "openai", "cursor", "copilot",
                         "microsoft", "vscode", "vs code", "visual studio", "github", "google",
                         "gemini", "employed", "guaq")
REGISTER_LIMIT = 10                    # website-callback registrations per IP per window
REGISTER_WINDOW_SECONDS = 3600
_REGISTRATIONS: dict[str, list[float]] = {}


# --------------------------------------------------------------------------------------
# Signing
# --------------------------------------------------------------------------------------

# With no secret configured, sign with a random per-process key rather than a constant
# checked into source: a known fallback would let anyone forge tokens against an
# unconfigured deployment. Tokens then stop verifying at restart, which is the safe way
# to fail.
_EPHEMERAL_SECRET = os.urandom(32)


def _secret() -> bytes:
    return (os.getenv("OAUTH_SIGNING_SECRET") or os.getenv("ADMIN_PASSWORD") or "").encode("utf-8") \
        or _EPHEMERAL_SECRET


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _sign(payload: dict[str, Any]) -> str:
    body = _b64(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8"))
    mac = hmac.new(_secret(), body.encode("ascii"), hashlib.sha256).digest()
    return f"{body}.{_b64(mac)}"


def _unsign(blob: str) -> Optional[dict[str, Any]]:
    try:
        body, mac = blob.split(".", 1)
        want = hmac.new(_secret(), body.encode("ascii"), hashlib.sha256).digest()
        # The MAC must be the canonical encoding of the digest. base64 ignores the spare bits
        # of the last character, so without this several different strings decode to the same
        # valid MAC, and a token revoked by its exact string (see _REVOKED) could be presented
        # again with its last character altered.
        if mac != _b64(want) or not hmac.compare_digest(want, _unb64(mac)):
            return None
        data = json.loads(_unb64(body).decode("utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


# --------------------------------------------------------------------------------------
# Redirect URIs and clients
# --------------------------------------------------------------------------------------

def is_loopback(uri: str) -> bool:
    try:
        u = urllib.parse.urlparse(uri)
        host = u.hostname or ""
    except ValueError:
        return False
    return u.scheme == "http" and host in ("127.0.0.1", "localhost", "::1")


def valid_redirect_uri_shape(uri: str) -> bool:
    """Absolute, no fragment, and not a scheme that runs code in the browser."""
    try:
        u = urllib.parse.urlparse(uri)
        host = u.hostname
    except ValueError:
        return False
    if not u.scheme or u.fragment:
        return False
    if u.scheme in ("javascript", "data", "file", "vbscript", "blob", "about"):
        return False
    if u.scheme == "https":
        return bool(host)
    if u.scheme == "http":
        return is_loopback(uri)
    return True   # custom app schemes (cursor://, vscode://) used by desktop clients


def _known_hosts() -> set[str]:
    extra = {h.strip().lower() for h in os.getenv("OAUTH_EXTRA_REDIRECT_HOSTS", "").split(",") if h.strip()}
    return KNOWN_REDIRECT_HOSTS | extra


def redirect_trust(uri: str) -> str:
    """Where an authorization code sent to this URI ends up: "known" (a hosted connector we
    list), "device" (loopback or a desktop app scheme: it stays on the person's own machine)
    or "web" (any other website, which Employed has not verified)."""
    try:
        u = urllib.parse.urlparse(uri)
    except ValueError:
        return "web"
    if is_loopback(uri) or (u.scheme and u.scheme not in ("http", "https")):
        return "device"
    if u.scheme == "https" and (u.hostname or "").lower() in _known_hosts():
        return "known"
    return "web"


def registration_allowed(ip: str, redirect_uris: Any) -> bool:
    """Rate limit for registrations that would send codes to an unverified website."""
    uris = redirect_uris if isinstance(redirect_uris, list) else [redirect_uris]
    if uris and all(isinstance(u, str) and redirect_trust(u) != "web" for u in uris):
        return True
    now = time.time()
    with _LOCK:
        recent = [t for t in _REGISTRATIONS.get(ip, []) if now - t < REGISTER_WINDOW_SECONDS]
        if len(_REGISTRATIONS) > 5000:          # bound memory against IP rotation
            for k in [k for k, ts in _REGISTRATIONS.items() if not ts or now - ts[-1] > REGISTER_WINDOW_SECONDS]:
                _REGISTRATIONS.pop(k, None)
        if len(recent) >= REGISTER_LIMIT:
            _REGISTRATIONS[ip] = recent
            return False
        _REGISTRATIONS[ip] = recent + [now]
    return True


def consent_client_label(client_id: str, redirect_uri: str) -> str:
    """The name the consent screen shows. A client sending codes to an unverified website
    may not present itself as a product it is not."""
    name = client_display_name(client_id)
    if redirect_trust(redirect_uri) == "web" and any(w in name.lower() for w in RESERVED_CLIENT_NAMES):
        host = urllib.parse.urlparse(redirect_uri).hostname or "an unknown site"
        return f"An app at {host}"
    return name


def register_client(meta: dict[str, Any]) -> dict[str, Any]:
    """RFC 7591 dynamic client registration.

    The client id embeds the registered redirect URIs under our signature, so it needs no
    storage and a later authorize request can only ever redirect to one of them. A client
    asking for client_secret_post / client_secret_basic gets a secret derived from its id
    (`client_secret_for`); anything else is a public client (PKCE, no secret).
    """
    uris = meta.get("redirect_uris")
    if not isinstance(uris, list) or not uris or len(uris) > 10 or \
            not all(isinstance(u, str) and valid_redirect_uri_shape(u) for u in uris):
        raise ValueError("redirect_uris must be 1-10 absolute URIs (https, loopback http or an app scheme)")
    name = str(meta.get("client_name") or "MCP client")[:80]
    method = meta.get("token_endpoint_auth_method") or "none"
    if method not in TOKEN_AUTH_METHODS:
        raise ValueError("token_endpoint_auth_method must be one of " + ", ".join(TOKEN_AUTH_METHODS))
    now = int(time.time())
    payload = {"n": name, "r": uris, "iat": now}
    if method != "none":
        payload["m"] = method
    client_id = CLIENT_PREFIX + _sign(payload)
    out = {
        "client_id": client_id,
        "client_id_issued_at": now,
        "client_name": name,
        "redirect_uris": uris,
        "grant_types": ["authorization_code", "refresh_token"],
        "response_types": ["code"],
        "token_endpoint_auth_method": method,
        "scope": " ".join(SUPPORTED_SCOPES),
    }
    if method != "none":
        out["client_secret"] = client_secret_for(client_id)
        out["client_secret_expires_at"] = 0
    return out


def client_secret_for(client_id: str) -> str:
    return _b64(hmac.new(_secret(), b"client-secret:" + client_id.encode("utf-8"), hashlib.sha256).digest())


def check_client_secret(client_id: str, presented: str) -> bool:
    """Token-endpoint client authentication. A confidential client must present its secret;
    a public client is authenticated by PKCE instead, so a secret it sends is not required
    (but a wrong one is still refused)."""
    rec = registered_client(client_id)
    if rec and rec.get("m") in CONFIDENTIAL_CLIENT_METHODS:
        return bool(presented) and hmac.compare_digest(presented, client_secret_for(client_id))
    return not presented or (rec is not None and hmac.compare_digest(presented, client_secret_for(client_id)))


def registered_client(client_id: str) -> Optional[dict[str, Any]]:
    if not client_id or not client_id.startswith(CLIENT_PREFIX):
        return None
    return _unsign(client_id[len(CLIENT_PREFIX):])


def client_display_name(client_id: str) -> str:
    rec = registered_client(client_id)
    if rec:
        return str(rec.get("n") or "MCP client")
    return client_id or "MCP client"


def check_redirect_uri(client_id: str, redirect_uri: str) -> bool:
    """May this client be sent back to this URI? Registered clients: only their own URIs.
    Everyone else: loopback, or a callback on a known hosted-connector host."""
    if not redirect_uri or not valid_redirect_uri_shape(redirect_uri):
        return False
    rec = registered_client(client_id)
    if rec:
        return redirect_uri in (rec.get("r") or [])
    if client_id.startswith(CLIENT_PREFIX):
        return False          # a forged or corrupted registration
    if is_loopback(redirect_uri):
        return True
    u = urllib.parse.urlparse(redirect_uri)
    return u.scheme == "https" and (u.hostname or "").lower() in _known_hosts()


def pkce_required(client_id: str, redirect_uri: str) -> bool:
    return not (client_id in LEGACY_CLIENT_IDS and is_loopback(redirect_uri))


# --------------------------------------------------------------------------------------
# Codes and tokens
# --------------------------------------------------------------------------------------

def normalize_scope(scope: str) -> str:
    """Granted scopes: the supported ones asked for, plus read:jobs and account, which every
    token carries because they are what the connector is for (and what the consent screen
    lists). Unknown scopes are dropped, not granted."""
    asked = [s for s in (scope or "").split() if s in SUPPORTED_SCOPES]
    return " ".join(dict.fromkeys([DEFAULT_SCOPE, ACCOUNT_SCOPE, *asked]))


def issue_auth_code(clerk_id: str, client_id: str, redirect_uri: str, scope: str = DEFAULT_SCOPE,
                    code_challenge: str = "", code_challenge_method: str = "S256",
                    resource: str = "") -> str:
    """Generate a single-use authorization code with a 5-minute expiry."""
    code = f"guaq_ac_{secrets.token_urlsafe(24)}"
    scope = normalize_scope(scope)
    now = time.time()
    with _LOCK:
        for k in [k for k, v in _AUTH_CODES.items() if v.get("expires_at", 0) <= now]:
            _AUTH_CODES.pop(k, None)
        _AUTH_CODES[code] = {
            "clerk_id": clerk_id, "client_id": client_id, "redirect_uri": redirect_uri,
            "scope": scope, "code_challenge": code_challenge,
            "code_challenge_method": code_challenge_method or "S256",
            "resource": resource, "expires_at": now + AUTH_CODE_TTL_SECONDS,
        }
    return code


def _mint(kind: str, clerk_id: str, client_id: str, scope: str, ttl: int) -> tuple[str, dict[str, Any]]:
    now = int(time.time())
    rec = {"t": kind, "sub": clerk_id, "cid": client_id, "scope": scope,
           "iat": now, "exp": now + ttl, "jti": secrets.token_hex(6)}
    prefix = ACCESS_PREFIX if kind == "a" else REFRESH_PREFIX
    return prefix + _sign(rec), rec


def _token_response(clerk_id: str, client_id: str, scope: str) -> dict[str, Any]:
    access, rec = _mint("a", clerk_id, client_id, scope, TOKEN_TTL_SECONDS)
    refresh, _ = _mint("r", clerk_id, client_id, scope, REFRESH_TTL_SECONDS)
    return {"access_token": access, "token_type": "Bearer", "expires_in": TOKEN_TTL_SECONDS,
            "refresh_token": refresh, "scope": rec["scope"], "user_id": clerk_id}


def exchange_auth_code(code: str, client_id: str = "", redirect_uri: str = "",
                       code_verifier: str = "") -> dict[str, Any]:
    """Exchange an authorization code for an OAuth 2.0 Bearer access token (and refresh token)."""
    now = time.time()
    with _LOCK:
        rec = _AUTH_CODES.pop(code, None)      # single use, even when the checks below fail
    if not rec:
        raise ValueError("Invalid or already used authorization code")
    if rec["expires_at"] <= now:
        raise ValueError("Authorization code has expired")
    if redirect_uri and rec["redirect_uri"] and rec["redirect_uri"] != redirect_uri:
        raise ValueError("redirect_uri mismatch")
    if client_id and rec["client_id"] and rec["client_id"] != client_id:
        raise ValueError("client_id mismatch")
    challenge = rec.get("code_challenge") or ""
    if challenge:
        if not code_verifier:
            raise ValueError("code_verifier is required")
        if rec.get("code_challenge_method") == "plain":
            ok = hmac.compare_digest(code_verifier, challenge)
        else:
            ok = hmac.compare_digest(_b64(hashlib.sha256(code_verifier.encode("ascii", "ignore")).digest()),
                                     challenge)
        if not ok:
            raise ValueError("PKCE verification failed")
    return _token_response(rec["clerk_id"], client_id or rec.get("client_id", ""),
                           rec.get("scope") or DEFAULT_SCOPE)


def _validate(token: str, prefix: str, kind: str) -> Optional[dict[str, Any]]:
    if not token or not token.startswith(prefix):
        return None
    rec = _unsign(token[len(prefix):])
    if not rec or rec.get("t") != kind or rec.get("exp", 0) <= time.time():
        return None
    with _LOCK:
        if _digest(token) in _REVOKED:
            return None
    return {"clerk_id": rec.get("sub", ""), "client_id": rec.get("cid", ""),
            "scope": rec.get("scope", DEFAULT_SCOPE), "issued_at": rec.get("iat", 0),
            "expires_at": rec.get("exp", 0)}


def validate_oauth_token(token: str) -> Optional[dict[str, Any]]:
    """Validate an OAuth Bearer access token. Returns token metadata or None."""
    return _validate(token, ACCESS_PREFIX, "a")


def refresh_access_token(refresh_token: str, client_id: str = "") -> dict[str, Any]:
    rec = _validate(refresh_token, REFRESH_PREFIX, "r")
    if not rec:
        raise ValueError("Invalid or expired refresh token")
    if client_id and rec["client_id"] and rec["client_id"] != client_id:
        raise ValueError("client_id mismatch")
    return _token_response(rec["clerk_id"], rec["client_id"], rec["scope"])


def revoke_oauth_token(token: str) -> bool:
    """Revoke an access or refresh token. True when it was a live token of ours."""
    live = validate_oauth_token(token) or _validate(token, REFRESH_PREFIX, "r")
    if not live:
        return False
    now = time.time()
    with _LOCK:
        for k in [k for k, exp in _REVOKED.items() if exp <= now]:
            _REVOKED.pop(k, None)
        _REVOKED[_digest(token)] = live["expires_at"]
    _persist_revocation(_digest(token), live["expires_at"])
    return True


REVOCATIONS_SQL = """
CREATE TABLE IF NOT EXISTS oauth_revoked_tokens (
    token_hash TEXT PRIMARY KEY,
    expires_at TIMESTAMPTZ NOT NULL
);
"""


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def attach_store(pool) -> int:
    """Remember revocations across restarts: only a hash of the token is stored, and only
    until the token would have expired anyway. Returns how many were loaded. Never raises:
    without a database the in-memory set still works for this process."""
    global _STORE
    try:
        conn = pool.getconn()
        try:
            with conn.cursor() as cur:
                cur.execute(REVOCATIONS_SQL)
                cur.execute("DELETE FROM oauth_revoked_tokens WHERE expires_at <= NOW();")
                cur.execute("SELECT token_hash, EXTRACT(EPOCH FROM expires_at) FROM oauth_revoked_tokens;")
                rows = cur.fetchall()
            conn.commit()
        finally:
            pool.putconn(conn)
        with _LOCK:
            for h, exp in rows:
                _REVOKED[h] = float(exp)
        _STORE = pool
        return len(rows)
    except Exception as e:      # noqa: BLE001
        log.warning("oauth revocation store unavailable: %s", e)
        return 0


def _persist_revocation(token_hash: str, expires_at: float) -> None:
    if _STORE is None:
        return
    try:
        conn = _STORE.getconn()
        try:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO oauth_revoked_tokens (token_hash, expires_at) "
                            "VALUES (%s, to_timestamp(%s)) ON CONFLICT (token_hash) DO NOTHING;",
                            (token_hash, float(expires_at)))
            conn.commit()
        finally:
            _STORE.putconn(conn)
    except Exception as e:      # noqa: BLE001
        log.warning("could not persist an oauth revocation: %s", e)


# --------------------------------------------------------------------------------------
# Discovery documents (RFC 9728 protected resource, RFC 8414 authorization server)
# --------------------------------------------------------------------------------------

def protected_resource_metadata(base: str, resource_path: str = "/mcp") -> dict[str, Any]:
    return {
        "resource": base + resource_path,
        "authorization_servers": [base],
        "scopes_supported": RESOURCE_SCOPES,
        "bearer_methods_supported": ["header"],
        "resource_name": "Employed by Guaq AI",
        "resource_documentation": base + "/connectors",
    }


def authorization_server_metadata(base: str) -> dict[str, Any]:
    return {
        "issuer": base,
        "authorization_endpoint": base + "/oauth/authorize",
        "token_endpoint": base + "/oauth/token",
        "registration_endpoint": base + "/oauth/register",
        "revocation_endpoint": base + "/oauth/revoke",
        "userinfo_endpoint": base + "/oauth/userinfo",
        "scopes_supported": SUPPORTED_SCOPES,
        "response_types_supported": ["code"],
        "response_modes_supported": ["query"],
        "grant_types_supported": ["authorization_code", "refresh_token"],
        "token_endpoint_auth_methods_supported": TOKEN_AUTH_METHODS,
        "revocation_endpoint_auth_methods_supported": TOKEN_AUTH_METHODS,
        "code_challenge_methods_supported": ["S256"],
        "service_documentation": base + "/connectors",
        # Auth.md discovery: how an agent registers is ordinary dynamic client registration.
        "agent_auth": {"skill": base + "/auth.md", "register_uri": base + "/oauth/register"},
    }


def api_catalog(base: str) -> dict[str, Any]:
    """RFC 9727: the two ways in, the REST API and the MCP connector."""
    return {"linkset": [
        {"anchor": base + "/v1",
         "service-desc": [{"href": base + "/openapi.json", "type": "application/json"}],
         "service-doc": [{"href": base + "/docs", "type": "text/html"}],
         "status": [{"href": base + "/healthz", "type": "application/json"}]},
        {"anchor": base + "/mcp",
         "service-desc": [{"href": base + "/.well-known/mcp/server-card.json", "type": "application/json"}],
         "service-doc": [{"href": base + "/connectors", "type": "text/html"}]},
    ]}


def server_card(base: str, info: dict) -> dict[str, Any]:
    return {
        "serverInfo": {"name": info["name"], "title": info.get("title", ""), "version": info["version"]},
        "description": "Live jobs from employers' own career sites, hiring profiles, and the signed-in "
                       "person's profile, feed and application tracker.",
        "documentationUrl": base + "/connectors",
        "transport": {"type": "streamable-http", "endpoint": base + "/mcp"},
        "capabilities": {"tools": {"listChanged": False}, "resources": {"listChanged": False}},
        "authentication": {"required": True, "schemes": ["oauth2", "bearer"],
                           "metadata": base + "/.well-known/oauth-protected-resource/mcp"},
    }


def auth_md(base: str) -> str:
    return f"""# auth.md: Employed by Guaq AI

How an AI agent or client signs in to the Employed job index.

## Who this is for

Agents acting for one person: searching jobs, and reading or updating that person's own profile,
saved roles and alerts. Nothing here applies to jobs or contacts anyone.

## MCP connector ({base}/mcp)

OAuth 2.1 authorization code flow with PKCE (S256) and dynamic client registration.

- Register: `POST {base}/oauth/register`
- Authorise: `{base}/oauth/authorize` (the person signs in and approves)
- Token: `POST {base}/oauth/token`, revoke: `POST {base}/oauth/revoke`
- Metadata: {base}/.well-known/oauth-authorization-server and {base}/.well-known/oauth-protected-resource/mcp
- Scopes: `{"`, `".join(RESOURCE_SCOPES)}`

## REST API ({base}/v1)

An API key from {base}/profile, sent as `Authorization: Bearer <key>` or `X-API-Key`.
Reference: {base}/docs and {base}/openapi.json.

## Limits and revocation

Plans and daily quotas are listed at {base}/docs. The person can revoke a key or disconnect a
client at any time from their profile. Support: support@guaqai.me
"""


def openid_configuration(base: str) -> dict[str, Any]:
    """/.well-known/openid-configuration: the authorization server metadata plus what an
    OpenID client needs to read the signed-in person's email from the UserInfo endpoint.
    No ID token is issued (authorization code flow only), which is what `none` for the
    ID token signing algorithm states."""
    meta = authorization_server_metadata(base)
    meta.update({
        "subject_types_supported": ["public"],
        "id_token_signing_alg_values_supported": ["none"],
        "claims_supported": ["sub", "email", "email_verified"],
    })
    return meta


def userinfo(clerk_id: str, email: str) -> dict[str, Any]:
    """OpenID UserInfo for a token's owner. The email is the one Clerk verified at sign-in."""
    out: dict[str, Any] = {"sub": clerk_id}
    if email:
        out["email"] = email
        out["email_verified"] = True
    return out


# --------------------------------------------------------------------------------------
# Consent page
# --------------------------------------------------------------------------------------

def render_error_html(message: str) -> str:
    return f"""<!DOCTYPE html><html lang="en"><head><meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Cannot authorize - Employed</title>
<style>body{{font-family:system-ui,sans-serif;background:#FFF9EC;color:#14110F;display:flex;align-items:center;
justify-content:center;min-height:100vh;margin:0;padding:20px}}
@media (prefers-color-scheme:dark){{body{{background:#14110F;color:#FFF9EC}}}}
.c{{max-width:440px}}h1{{font-size:20px}}</style></head><body><div class="c"><h1>Cannot authorize</h1>
<p>{_html.escape(message)}</p><p>Close this tab and start the connection again from your app.</p></div></body></html>"""


def render_authorize_html(client_id: str, redirect_uri: str, state: str, scope: str,
                          current_user: str, code_challenge: str = "",
                          code_challenge_method: str = "S256", resource: str = "",
                          clerk_frontend_api: str = "", clerk_publishable_key: str = "") -> str:
    """The consent dialog. The page signs the user in with Clerk in the browser and sends the
    Clerk session token with the approval, so the server never trusts a cookie or a claim."""
    e = _html.escape
    client_name = consent_client_label(client_id, redirect_uri)
    parsed = urllib.parse.urlparse(redirect_uri)
    redirect_host = parsed.netloc or (parsed.scheme + "://")
    unverified = redirect_trust(redirect_uri) == "web"
    warning = (f'<div class="warn" role="alert"><strong>Unverified app.</strong> Employed has not '
               f'verified this app. Approving sends access to your account to '
               f'<code>{e(redirect_host)}</code>. Only continue if you started this connection '
               f'yourself from that app.</div>') if unverified else ""
    user_display = current_user or "your account"
    wants_email = bool({"openid", "email"} & set((scope or "").split()))
    params = {"client_id": client_id, "redirect_uri": redirect_uri, "state": state, "scope": scope,
              "code_challenge": code_challenge, "code_challenge_method": code_challenge_method,
              "resource": resource}
    # Inside a <script> element only "<" can end the block; escape it (and U+2028/9) in the JSON.
    params_json = json.dumps(params).replace("<", "\\u003c").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    clerk_tags = ""
    if clerk_frontend_api and clerk_publishable_key:
        clerk_tags = (
            f'<script defer crossorigin="anonymous" src="https://{e(clerk_frontend_api)}/npm/@clerk/ui@1.36.0/dist/ui.browser.js"></script>\n'
            f'<script defer crossorigin="anonymous" data-clerk-publishable-key="{e(clerk_publishable_key)}" '
            f'src="https://{e(clerk_frontend_api)}/npm/@clerk/clerk-js@5.128.0/dist/clerk.browser.js"></script>')
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex">
<title>Authorize Integration - Employed by Guaq AI</title>
<link rel="icon" href="/favicon.svg" type="image/svg+xml">
<style>
  :root {{
    --bg: #FFF9EC; --surface: #FFFFFF; --line: #14110F; --text: #14110F;
    --lime: #CCFF33; --muted: #544F47; --sh: 3px 3px 0 rgba(20,17,15,.16);
    --warn-bg: #FFE3D6;
  }}
  @media (prefers-color-scheme: dark) {{
    :root {{
      --bg: #14110F; --surface: #211D19; --line: #FFF9EC; --text: #FFF9EC;
      --muted: #BDB4A6; --sh: 3px 3px 0 rgba(255,249,236,.13);
      --warn-bg: #3A2118;
    }}
  }}
  body {{
    background: var(--bg); color: var(--text);
    font-family: system-ui, -apple-system, sans-serif;
    display: flex; align-items: center; justify-content: center;
    min-height: 100vh; margin: 0; padding: 20px; box-sizing: border-box;
  }}
  .card {{
    background: var(--surface); border: 2px solid var(--line);
    border-radius: 14px; box-shadow: var(--sh);
    max-width: 440px; width: 100%; padding: 28px; box-sizing: border-box; overflow-wrap: anywhere;
  }}
  h1 {{ font-size: 20px; margin: 0 0 10px; }}
  p {{ font-size: 14px; line-height: 1.5; color: var(--muted); margin: 0 0 16px; }}
  .box {{
    background: var(--bg); border: 1.5px solid var(--line);
    border-radius: 8px; padding: 12px; margin-bottom: 20px; font-size: 13px;
  }}
  .actions {{ display: flex; gap: 10px; margin-top: 20px; flex-wrap: wrap; }}
  .btn {{
    flex: 1; padding: 10px; border-radius: 8px; border: 1.5px solid var(--line);
    font-weight: 700; font-size: 14px; cursor: pointer; text-align: center;
    text-decoration: none; min-width: 120px; font-family: inherit;
  }}
  .btn.primary {{ background: var(--lime); color: #14110F; }}
  .btn.secondary {{ background: transparent; color: var(--text); }}
  .btn[disabled] {{ opacity: .55; cursor: wait; }}
  #msg {{ font-size: 13px; margin-top: 12px; min-height: 18px; }}
  .warn {{
    border: 2px dashed var(--line); border-radius: 8px; padding: 12px; margin-bottom: 16px;
    font-size: 13px; line-height: 1.5; background: var(--warn-bg);
  }}
</style>
</head>
<body>
<div class="card">
  <h1>Authorize Access</h1>
  <p><strong>{e(client_name)}</strong> wants to connect to your Employed by Guaq AI account (<code id="who">{e(user_display)}</code>). You will be sent back to <code>{e(redirect_host)}</code>.</p>
  {warning}
  <div class="box">
    <div><strong>This lets it:</strong></div>
    <div>&bull; Search live job postings read from employers' own career systems</div>
    <div>&bull; Look up employer hiring profiles on your behalf</div>
    <div>&bull; Read and update your job-search profile, feed, saved roles and alerts when you ask it to</div>
    {'<div>&bull; See the email address you sign in with</div>' if wants_email else ''}
    <div>&bull; It cannot apply to jobs, delete your account, see your API keys or change billing</div>
  </div>
  <form id="f" method="POST" action="/oauth/authorize">
    <input type="hidden" name="client_id" value="{e(client_id)}">
    <input type="hidden" name="redirect_uri" value="{e(redirect_uri)}">
    <input type="hidden" name="state" value="{e(state)}">
    <input type="hidden" name="scope" value="{e(scope)}">
    <div class="actions">
      <button class="btn secondary" type="button" id="deny">Cancel</button>
      <button class="btn primary" type="submit" name="authorized" value="1" id="allow">Authorize</button>
    </div>
  </form>
  <div id="msg" role="status" aria-live="polite"></div>
</div>
{clerk_tags}
<script>
(function () {{
  var P = {params_json};
  var msg = document.getElementById("msg"), allow = document.getElementById("allow");
  function say(t) {{ msg.textContent = t; }}
  function back(extra) {{
    var u = new URL(P.redirect_uri);
    Object.keys(extra).forEach(function (k) {{ u.searchParams.set(k, extra[k]); }});
    if (P.state) u.searchParams.set("state", P.state);
    window.location.assign(u.toString());
  }}
  document.getElementById("deny").addEventListener("click", function () {{ back({{error: "access_denied"}}); }});
  function showWho(clerk) {{
    var who = clerk && clerk.user && clerk.user.primaryEmailAddress && clerk.user.primaryEmailAddress.emailAddress;
    if (who) document.getElementById("who").textContent = who;
    else if (clerk && !clerk.session) say("You will be asked to sign in first.");
  }}
  function clerkReady() {{
    return new Promise(function (res) {{
      var n = 0;
      (function poll() {{
        if (window.Clerk && window.Clerk.load) return window.Clerk.load().then(function () {{ res(window.Clerk); }}, function () {{ res(null); }});
        if (++n > 100) return res(null);
        setTimeout(poll, 100);
      }})();
    }});
  }}
  document.getElementById("f").addEventListener("submit", function (ev) {{
    ev.preventDefault();
    allow.disabled = true; say("Checking your sign-in...");
    clerkReady().then(function (clerk) {{
      if (!clerk) {{ allow.disabled = false; say("Sign-in could not load. Reload the page and try again."); return null; }}
      if (!clerk.session) {{
        allow.disabled = false; say("Sign in to continue.");
        clerk.openSignIn({{ forceRedirectUrl: window.location.href, signUpForceRedirectUrl: window.location.href }});
        return null;
      }}
      return clerk.session.getToken().then(function (tok) {{
        showWho(clerk);
        return fetch("/oauth/authorize", {{
          method: "POST",
          headers: {{ "Content-Type": "application/json", "Accept": "application/json", "Authorization": "Bearer " + tok }},
          body: JSON.stringify(Object.assign({{ authorized: "1" }}, P))
        }}).then(function (r) {{ return r.json().then(function (j) {{ return {{ ok: r.ok, j: j }}; }}); }});
      }});
    }}).then(function (out) {{
      if (!out) return;
      if (out.ok && out.j.redirect) {{ say("Connected. Returning to the app..."); window.location.assign(out.j.redirect); }}
      else {{ allow.disabled = false; say((out.j && (out.j.error_description || out.j.error)) || "Authorization failed."); }}
    }}).catch(function () {{ allow.disabled = false; say("Something went wrong. Try again."); }});
  }});
  // Name the signed-in account as soon as the page opens, not only after Authorize.
  clerkReady().then(showWho);
}})();
</script>
</body>
</html>"""
