"""One HTTP client for the /v1 API, shared by the CLI and the MCP server.

Deliberately stdlib-only (urllib, no requests, no httpx). This file is the one people
copy onto their own machine to talk to us - a laptop, a research box, an MCP host - and
every dependency it carries is a dependency they have to install before anything works.

The two frontends differ only in how they present results; the requests, the pagination,
the retry-after handling and the error messages are the same for both, and live here so
they cannot drift.
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Iterator, Optional

from pathlib import Path

DEFAULT_BASE = os.getenv("GUAQ_API_BASE", "https://jobs.guaqai.me")
USER_AGENT = "guaq-client/1.0"


def get_credentials_path() -> Path:
    p = Path.home() / ".employed" / "credentials.json"
    if not p.parent.exists():
        try:
            p.parent.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
    return p


def load_credentials() -> dict:
    for candidate in [Path.home() / ".employed" / "credentials.json", Path.home() / ".guaq" / "credentials.json"]:
        if candidate.exists():
            try:
                return json.loads(candidate.read_text(encoding="utf-8"))
            except Exception:
                pass
    return {}


def save_credentials(data: dict) -> None:
    p = get_credentials_path()
    try:
        p.write_text(json.dumps(data, indent=2), encoding="utf-8")
    except OSError:
        pass


class GuaqError(Exception):
    def __init__(self, message: str, status: int = 0, payload: Optional[dict] = None):
        super().__init__(message)
        self.status = status
        self.payload = payload or {}


class Guaq:
    def __init__(self, api_key: str = "", base: str = "", timeout: int = 120):
        creds = load_credentials()
        self.api_key = api_key or os.getenv("GUAQ_API_KEY", "") or creds.get("access_token", "") or creds.get("api_key", "")
        self.base = (base or os.getenv("GUAQ_API_BASE", "") or creds.get("base", "") or DEFAULT_BASE).rstrip("/")
        self.timeout = timeout
        self.last_quota: tuple = (None, None)

    # -- plumbing ----------------------------------------------------------------------

    def _request(self, path: str, params: Optional[dict] = None, raw: bool = False,
                 body: Optional[dict] = None):
        qs = urllib.parse.urlencode(
            {k: v for k, v in (params or {}).items() if v not in (None, "", [])},
            doseq=True)
        url = f"{self.base}{path}" + (f"?{qs}" if qs else "")
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
        }
        data = None
        if body is not None:   # a write: POST the JSON body
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=data, headers=headers)
        try:
            resp = urllib.request.urlopen(req, timeout=self.timeout)
        except urllib.error.HTTPError as e:
            body = e.read()
            try:
                payload = json.loads(body)
            except Exception:
                payload = {"error": body[:400].decode("utf-8", "replace")}
            # A quota refusal is the one error worth naming precisely: it is not a bug in
            # the caller's script, and the fix is time or a plan, not a code change.
            msg = payload.get("error") or f"HTTP {e.code}"
            if e.code == 401:
                msg = f"{msg}. Run 'npx -y employed-mcp login' (or authenticate in your agent) or set GUAQ_API_KEY from https://jobs.guaqai.me/profile"
            raise GuaqError(msg, e.code, payload)
        except urllib.error.URLError as e:
            raise GuaqError(f"Could not reach {self.base}: {e.reason}", 0)

        self.last_quota = (resp.headers.get("X-RateLimit-Used"),
                           resp.headers.get("X-RateLimit-Limit"))
        if raw:
            return resp
        return json.loads(resp.read())

    # -- endpoints ---------------------------------------------------------------------

    def index(self) -> dict:
        return self._request("/v1")

    def meta(self) -> dict:
        return self._request("/v1/meta")

    def jobs(self, **filters) -> dict:
        return self._request("/v1/jobs", filters)

    def count(self, **filters) -> int:
        return self._request("/v1/jobs/count", filters)["count"]

    def job(self, job_id: int) -> dict:
        return self._request(f"/v1/jobs/{int(job_id)}")

    def companies(self, **filters) -> list:
        return self._request("/v1/companies", filters)["data"]

    def company(self, name: str) -> dict:
        return self._request("/v1/companies/" + urllib.parse.quote(name, safe=""))

    def intel(self, name: str = "", **params) -> dict:
        """Hiring intelligence (organisation seats): tickers, series, compare, movers,
        geography, visa, visa_breaks, skills, skill_trends, lifecycle, earnings, and the
        persona analytics lm_* (e.g. intel("lm_flow", city="bengaluru")); `intel()` lists them. List
        values (entity=["T:NVDA", "T:AMD"]) are sent comma-joined."""
        q = {k: ",".join(v) if isinstance(v, (list, tuple)) else v for k, v in params.items()}
        # One path segment, encoded: a name like "../jobs" or "x?y" never reaches another route.
        return self._request("/v1/intel/" + urllib.parse.quote(name, safe="") if name else "/v1/intel", q)

    def signal(self, name: str, **params) -> dict:
        return self._request(f"/v1/signals/{name}", params)

    # -- your own account: profile, feed, tracker, alerts (not charged to the quota) ------

    def my_profile(self) -> dict:
        return self._request("/v1/me/profile")

    def update_my_profile(self, **fields) -> dict:
        """Change only the fields given; the rest of the saved profile is kept."""
        return self._request("/v1/me/profile", body=fields)

    def profile_options(self) -> dict:
        return self._request("/v1/me/options")

    def my_feed(self, **params) -> dict:
        return self._request("/v1/me/feed", params)

    def my_applications(self) -> dict:
        return self._request("/v1/me/applications")

    def track(self, job_id: int, status: str = "saved", remarks: str = "",
              source: str = "connector") -> dict:
        return self._request("/v1/me/applications", body={
            "job_id": int(job_id), "status": status, "remarks": remarks, "source": source})

    def untrack(self, job_id: int) -> dict:
        return self._request("/v1/me/applications/remove", body={"job_id": int(job_id)})

    def company_alerts(self) -> dict:
        return self._request("/v1/me/company-alerts")

    def follow_company(self, name: str) -> dict:
        return self._request("/v1/me/company-alerts", body={"track": name})

    def unfollow_company(self, name: str) -> dict:
        return self._request("/v1/me/company-alerts", body={"untrack": name})

    def email_alerts(self) -> dict:
        return self._request("/v1/me/email-alerts")

    def set_email_alerts(self, enabled: bool) -> dict:
        return self._request("/v1/me/email-alerts", body={"enabled": bool(enabled)})

    def iter_jobs(self, page_size: int = 100, max_rows: Optional[int] = None,
                  **filters) -> Iterator[dict]:
        """Every matching row, following the cursor.

        This is the paging loop every consumer would otherwise write themselves, and get
        subtly wrong - the usual mistake being an offset, which silently duplicates and
        skips rows whenever a scrape lands between two pages.
        """
        cursor, seen = None, 0
        while True:
            page = self.jobs(limit=page_size, cursor=cursor, **filters)
            for row in page["data"]:
                yield row
                seen += 1
                if max_rows and seen >= max_rows:
                    return
            cursor = page.get("next_cursor")
            if not cursor:
                return

    def export(self, out_path: str, fmt: str = "jsonl", chunk: int = 1 << 20,
               progress=None, **filters) -> int:
        """Stream a bulk export straight to disk. Returns bytes written.

        Written to a temporary file and renamed at the end, so an interrupted download
        never leaves a half-file that looks complete to whatever reads it next.
        """
        params = dict(filters)
        params["format"] = fmt
        resp = self._request("/v1/export", params, raw=True)
        tmp = out_path + ".part"
        total = 0
        with open(tmp, "wb") as fh:
            while True:
                buf = resp.read(chunk)
                if not buf:
                    break
                fh.write(buf)
                total += len(buf)
                if progress:
                    progress(total)
        os.replace(tmp, out_path)
        return total

    def datasets(self, name: str = "") -> dict:
        """The bulk dataset catalog (Team/Enterprise organisations), or one dataset's
        partitions with rows, bytes and sha256."""
        return self._request("/v1/datasets/" + urllib.parse.quote(name, safe="") if name else "/v1/datasets")

    def download_dataset(self, name: str, dest: str = ".", since: str = "", until: str = "",
                         progress=None) -> dict:
        """Mirror one dataset's Hive tree under `dest/<name>/`, skipping files whose sha256
        already matches. Read the result with
        polars.scan_parquet(f"{dest}/{name}/**/*.parquet", hive_partitioning=True)."""
        import hashlib

        class _NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *a, **k):
                return None                 # handled below, WITHOUT our Authorization header
        opener = urllib.request.build_opener(_NoRedirect)
        entry = self.datasets(name)
        got = skipped = 0
        for p in entry.get("partitions", []):
            d = p.get("date") or ""
            if (since and d and d < since) or (until and d and d > until):
                continue
            out = os.path.join(dest, name, *p["path"].split("/"))
            if os.path.exists(out):
                h = hashlib.sha256()
                with open(out, "rb") as fh:
                    for b in iter(lambda: fh.read(1 << 20), b""):
                        h.update(b)
                if h.hexdigest() == p["sha256"]:
                    skipped += 1
                    continue
            req = urllib.request.Request(self.base + p["url"], headers={
                "Authorization": f"Bearer {self.api_key}", "User-Agent": USER_AGENT})
            try:
                resp = opener.open(req, timeout=self.timeout)
            except urllib.error.HTTPError as e:
                if e.code not in (301, 302, 303, 307, 308):
                    raise GuaqError(f"{p['path']}: HTTP {e.code}", e.code)
                resp = urllib.request.urlopen(e.headers["Location"], timeout=self.timeout)
            os.makedirs(os.path.dirname(out), exist_ok=True)
            with open(out + ".part", "wb") as fh:
                for b in iter(lambda: resp.read(1 << 20), b""):
                    fh.write(b)
            os.replace(out + ".part", out)
            got += 1
            if progress:
                progress(p["path"])
        return {"dataset": name, "downloaded": got, "unchanged": skipped,
                "path": os.path.join(dest, name)}

    def retry(self, fn, attempts: int = 3, backoff: float = 2.0):
        """Retry a transient failure. 4xx is never retried - a bad filter or an exhausted
        quota does not get better by being asked again."""
        for i in range(attempts):
            try:
                return fn()
            except GuaqError as e:
                if e.status and 400 <= e.status < 500:
                    raise
                if i == attempts - 1:
                    raise
                time.sleep(backoff ** i)


def run_oauth_flow(base_url: str = DEFAULT_BASE, port: int = 0) -> bool:
    """Interactively authenticate using the public OAuth 2.0 flow.
    Spins up an ephemeral local callback server, opens the browser to /oauth/authorize,
    exchanges the code at /oauth/token, and saves credentials to ~/.employed/credentials.json.
    """
    import http.server
    import secrets
    import socket
    import webbrowser

    if port == 0:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]

    state = secrets.token_urlsafe(16)
    redirect_uri = f"http://127.0.0.1:{port}/callback"
    auth_params = urllib.parse.urlencode({
        "response_type": "code",
        "client_id": "employed-agent",
        "redirect_uri": redirect_uri,
        "scope": "jobs:read user:profile",
        "state": state,
    })
    auth_url = f"{base_url.rstrip('/')}/oauth/authorize?{auth_params}"

    result: dict = {"code": None, "error": None}

    class CallbackHandler(http.server.BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

        def do_GET(self):
            parsed = urllib.parse.urlparse(self.path)
            if parsed.path == "/callback":
                qs = urllib.parse.parse_qs(parsed.query)
                req_state = qs.get("state", [""])[0]
                if req_state != state:
                    result["error"] = "Invalid OAuth state parameter"
                    self.send_response(400)
                    self.send_header("Content-Type", "text/plain")
                    self.end_headers()
                    self.wfile.write(b"OAuth state mismatch")
                    return

                code = qs.get("code", [""])[0]
                if not code:
                    result["error"] = qs.get("error_description", ["Authorization failed"])[0]
                    self.send_response(400)
                    self.send_header("Content-Type", "text/plain")
                    self.end_headers()
                    self.wfile.write(b"Authorization failed")
                    return

                result["code"] = code
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                html = """<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8">
  <title>Authentication Succeeded - Employed</title>
  <style>
    body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background: #FFF9EC; color: #14110F; display: flex; align-items: center; justify-content: center; height: 100vh; margin: 0; }
    .card { background: #FFFFFF; border: 2.5px solid #14110F; box-shadow: 6px 6px 0 #14110F; padding: 48px; border-radius: 8px; max-width: 460px; text-align: center; }
    .badge { display: inline-block; background: #CCFF33; border: 2px solid #14110F; padding: 6px 14px; font-weight: 800; font-size: 13px; margin-bottom: 20px; box-shadow: 2px 2px 0 #14110F; }
    h1 { font-size: 24px; margin: 0 0 12px; font-weight: 800; }
    p { font-size: 15px; color: #544F47; line-height: 1.5; margin: 0 0 20px; }
    .note { font-size: 13px; background: #F3EFE3; border: 1.5px solid #14110F; padding: 10px 14px; font-weight: 600; color: #14110F; }
  </style>
</head>
<body>
  <div class="card">
    <div class="badge">✓ CONNECTED</div>
    <h1>Authentication Succeeded</h1>
    <p>Your agent is now authenticated with Employed by Guaq AI. You can close this page now and return to your terminal.</p>
    <div class="note">Connected successfully across AGY, Claude, Codex &amp; Copilot.</div>
  </div>
</body>
</html>"""
                self.wfile.write(html.encode("utf-8"))
            else:
                self.send_response(404)
                self.end_headers()

    server = http.server.HTTPServer(("127.0.0.1", port), CallbackHandler)
    server.timeout = 180

    print(f"Opening browser for Employed OAuth authentication...")
    print(f"If the browser doesn't open automatically, visit:")
    print(f"  {auth_url}\n")
    try:
        webbrowser.open(auth_url)
    except Exception:
        pass

    while not result["code"] and not result["error"]:
        server.handle_request()

    server.server_close()

    if result["error"]:
        print(f"Authentication failed: {result['error']}", file=sys.stderr)
        return False

    code = result["code"]
    token_url = f"{base_url.rstrip('/')}/oauth/token"
    data = urllib.parse.urlencode({
        "grant_type": "authorization_code",
        "code": code,
        "client_id": "employed-agent",
        "redirect_uri": redirect_uri,
    }).encode("utf-8")
    req = urllib.request.Request(token_url, data=data, headers={"Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            token_payload = json.loads(resp.read().decode("utf-8"))
    except Exception as e:
        print(f"Failed to exchange OAuth authorization code: {e}", file=sys.stderr)
        return False

    token = token_payload.get("access_token")
    if not token:
        print(f"Invalid token response: {token_payload}", file=sys.stderr)
        return False

    save_credentials({
        "access_token": token,
        "token_type": token_payload.get("token_type", "Bearer"),
        "expires_in": token_payload.get("expires_in", 2592000),
        "base": base_url,
    })
    print("[OK] Connected successfully!")
    print(f"  Token stored in ~/.employed/credentials.json")
    print("  You can close the browser tab now.")
    return True
