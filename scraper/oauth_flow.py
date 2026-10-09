"""Public OAuth 2.0 Authorization Code Flow for Employed by Guaq AI.

Enables remote MCP clients (e.g. Claude Desktop, Claude.ai, ChatGPT Custom Actions)
to authorize users via OAuth 2.0 alongside the direct API key dialog.
"""
from __future__ import annotations

import logging
import secrets
import threading
import time
from typing import Any, Optional

log = logging.getLogger("job_scraper.oauth_flow")

# In-memory stores with thread-safe locking
_AUTH_CODES: dict[str, dict[str, Any]] = {}
_OAUTH_TOKENS: dict[str, dict[str, Any]] = {}
_LOCK = threading.Lock()

AUTH_CODE_TTL_SECONDS = 300       # 5 minutes
TOKEN_TTL_SECONDS = 2_592_000      # 30 days


def issue_auth_code(clerk_id: str, client_id: str, redirect_uri: str, scope: str = "read:jobs") -> str:
    """Generate a single-use authorization code with a 5-minute expiry."""
    code = f"guaq_ac_{secrets.token_urlsafe(24)}"
    now = time.time()
    with _LOCK:
        # Prune expired codes
        expired = [k for k, v in _AUTH_CODES.items() if v.get("expires_at", 0) <= now]
        for k in expired:
            _AUTH_CODES.pop(k, None)

        _AUTH_CODES[code] = {
            "clerk_id": clerk_id,
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "scope": scope,
            "expires_at": now + AUTH_CODE_TTL_SECONDS,
        }
    return code


def exchange_auth_code(code: str, client_id: str = "", redirect_uri: str = "") -> dict[str, Any]:
    """Exchange an authorization code for an OAuth 2.0 Bearer access token."""
    now = time.time()
    with _LOCK:
        rec = _AUTH_CODES.pop(code, None)
        if not rec:
            raise ValueError("Invalid or already used authorization code")
        if rec["expires_at"] <= now:
            raise ValueError("Authorization code has expired")
        if redirect_uri and rec["redirect_uri"] and rec["redirect_uri"] != redirect_uri:
            raise ValueError("redirect_uri mismatch")

        # Issue 30-day token
        token = f"guaq_oauth_{secrets.token_urlsafe(32)}"
        token_data = {
            "clerk_id": rec["clerk_id"],
            "client_id": client_id or rec.get("client_id", ""),
            "scope": rec.get("scope", "read:jobs"),
            "issued_at": now,
            "expires_at": now + TOKEN_TTL_SECONDS,
        }
        _OAUTH_TOKENS[token] = token_data

    return {
        "access_token": token,
        "token_type": "Bearer",
        "expires_in": TOKEN_TTL_SECONDS,
        "scope": token_data["scope"],
        "user_id": token_data["clerk_id"],
    }


def validate_oauth_token(token: str) -> Optional[dict[str, Any]]:
    """Validate an OAuth Bearer token. Returns token metadata or None."""
    if not token or not token.startswith("guaq_oauth_"):
        return None
    now = time.time()
    with _LOCK:
        rec = _OAUTH_TOKENS.get(token)
        if not rec:
            return None
        if rec["expires_at"] <= now:
            _OAUTH_TOKENS.pop(token, None)
            return None
        return dict(rec)


def revoke_oauth_token(token: str) -> bool:
    """Revoke an active OAuth access token."""
    with _LOCK:
        return _OAUTH_TOKENS.pop(token, None) is not None


def render_authorize_html(client_id: str, redirect_uri: str, state: str, scope: str, current_user: str) -> str:
    """Render the minimal SaaS authorization dialog for OAuth 2.0 consent."""
    client_name = client_id or "MCP Client / External Connector"
    user_display = current_user or "Active Account"

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Authorize Integration - Employed by Guaq AI</title>
<style>
  :root {{
    --bg: #FFF9EC; --surface: #FFFFFF; --line: #14110F; --text: #14110F;
    --lime: #CCFF33; --muted: #544F47; --sh: 3px 3px 0 rgba(20,17,15,.16);
  }}
  @media (prefers-color-scheme: dark) {{
    :root {{
      --bg: #14110F; --surface: #211D19; --line: #FFF9EC; --text: #FFF9EC;
      --muted: #BDB4A6; --sh: 3px 3px 0 rgba(255,249,236,.13);
    }}
  }}
  body {{
    background: var(--bg); color: var(--text);
    font-family: system-ui, -apple-system, sans-serif;
    display: flex; align-items: center; justify-content: center;
    min-height: 100vh; margin: 0; padding: 20px;
  }}
  .card {{
    background: var(--surface); border: 2px solid var(--line);
    border-radius: 14px; box-shadow: var(--sh);
    max-width: 440px; width: 100%; padding: 28px; box-sizing: border-box;
  }}
  h1 {{ font-size: 20px; margin: 0 0 10px; }}
  p {{ font-size: 14px; line-height: 1.5; color: var(--muted); margin: 0 0 16px; }}
  .box {{
    background: var(--bg); border: 1.5px solid var(--line);
    border-radius: 8px; padding: 12px; margin-bottom: 20px; font-size: 13px;
  }}
  .actions {{ display: flex; gap: 10px; margin-top: 20px; }}
  .btn {{
    flex: 1; padding: 10px; border-radius: 8px; border: 1.5px solid var(--line);
    font-weight: 700; font-size: 14px; cursor: pointer; text-align: center;
    text-decoration: none;
  }}
  .btn.primary {{ background: var(--lime); color: #14110F; }}
  .btn.secondary {{ background: transparent; color: var(--text); }}
</style>
</head>
<body>
<div class="card">
  <h1>Authorize Access</h1>
  <p><strong>{client_name}</strong> wants to connect to your Employed by Guaq AI account (<code>{user_display}</code>).</p>
  <div class="box">
    <div><strong>Requested Scopes:</strong></div>
    <div>• Read live open positions across 17+ ATS platforms</div>
    <div>• Search employer hiring profiles &amp; company signals</div>
  </div>
  <form method="POST" action="/oauth/authorize">
    <input type="hidden" name="client_id" value="{client_id}">
    <input type="hidden" name="redirect_uri" value="{redirect_uri}">
    <input type="hidden" name="state" value="{state}">
    <input type="hidden" name="scope" value="{scope}">
    <div class="actions">
      <a class="btn secondary" href="{redirect_uri}?error=access_denied&state={state}">Cancel</a>
      <button class="btn primary" type="submit" name="authorized" value="1">Authorize</button>
    </div>
  </form>
</div>
</body>
</html>"""
