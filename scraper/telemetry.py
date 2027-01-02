"""Error tracking and performance profiling (Sentry), for both entrypoints.

One module rather than an init block copy-pasted into dashboard.py and scraper.py: the
scrubbing rules below are a security control, and a second hand-maintained copy of a
security control is how they drift apart.

Unset `SENTRY_DSN` and every function here is a no-op - local dev, CI and the E2E suites
send nothing and pay nothing. That is deliberate: a test run that fills the error budget
with its own deliberate failures is worse than no error tracking.
"""
from __future__ import annotations

import logging
import os
import re

log = logging.getLogger("job_scraper.telemetry")

SENTRY_DSN = os.getenv("SENTRY_DSN", "")
ENVIRONMENT = os.getenv("SENTRY_ENVIRONMENT", "production")

# Sampling. 10% by default: this process serves every feed request and scrapes ~5,000
# targets, and at launch volume 100% tracing and profiling is a measurable CPU cost and a
# large quota. Errors are not sampled - these only govern performance data. Raise them
# per-environment rather than in code.
TRACES_SAMPLE_RATE = float(os.getenv("SENTRY_TRACES_SAMPLE_RATE", "0.1"))
PROFILE_SESSION_SAMPLE_RATE = float(os.getenv("SENTRY_PROFILE_SAMPLE_RATE", "0.1"))
# send_default_pii attaches request headers, query strings and client IP.
# OFF by default: it is how an `?api_key=` query parameter reached Sentry. `_scrub` below
# still removes credentials whatever this says - "personally identifying" and "lets
# someone log in as them" are different categories and only the first is ever worth
# having in a crash report.
SEND_DEFAULT_PII = os.getenv("SENTRY_SEND_PII", "false").lower() in ("1", "true", "yes")

# Headers and body keys that must never leave this process, whatever send_default_pii says.
_SECRET_HEADERS = {
    "authorization", "cookie", "set-cookie", "x-api-key",
    "svix-signature", "webhook-signature", "clerk-session",
}
_SECRET_KEYS = {
    "password", "token", "secret", "api_key", "apikey", "session_token",
    "clerk_session", "webhook_key", "bearer_token", "dsn", "resume_text",
}

# Credentials that turn up inside free TEXT rather than under a named key: a URL or
# query string carrying `?api_key=`, a raw API key, and a log line like "generated a
# one-time admin password for this run: <pw>".
# A person's profile travels in the feed's address (user_prefs), down to the file name of their résumé. None of these
# belongs in a log: the name of the setting stays, its value goes.
_PRIVATE_PARAM_RE = re.compile(r"(?i)((?:^|[?&])(?:user_prefs|prefs|profile|resume(?:_text)?|clerk_id|email|phone|name|"
                               r"api_?key|key|token|access_token|secret|password)=)[^&\s\"']*")


def redact_params(text: str) -> str:
    """An address, or an access-log line, without what it says about the person who asked."""
    return _PRIVATE_PARAM_RE.sub(r"\1[redacted]", text or "")


_SECRET_TEXT_RES = (
    (_PRIVATE_PARAM_RE, r"\1[redacted]"),
    (re.compile(r"(?i)((?:^|[?&;])(?:api_?key|key|token|access_token|secret|password)=)[^&#\s]*"),
     r"\1[redacted]"),
    (re.compile(r"guaq_sk_[A-Za-z0-9_\-]+"), "guaq_sk_[redacted]"),
    (re.compile(r"(?i)((?:password|secret|token|api[_ ]?key)[^:=\n]{0,40}[:=]\s*)[^\s,;)&#]+"),
     r"\1[redacted]"),
)

# A hiring-intelligence request names the companies its reader is watching, and a fund's
# watchlist is close to its book. Any URL of the workspace or the intelligence API keeps its
# endpoint and these harmless parameters; everything else in the query goes.
_INTEL_URL_RE = re.compile(r"(/(?:api|v1)/intel(?:/[\w-]+)*)/?\?([^\s\"'<>]*)")
_INTEL_HASH_RE = re.compile(r"(#intel(?:/[\w-]+)?)[^\s\"'<>]*")
_INTEL_SAFE_PARAMS = frozenset({"days", "dim", "kind", "group", "level", "limit", "sort", "min_base",
                                "min_roles", "workspace", "persona"})


def redact_watchlist(text: str) -> str:
    """Drop the entity-bearing part of every workspace URL inside `text`."""
    if "intel" not in text:
        return text

    def keep(m):
        kept = [p for p in m.group(2).split("&") if p.split("=", 1)[0] in _INTEL_SAFE_PARAMS]
        return m.group(1) + "?" + "&".join(kept + ["[watchlist removed]"])
    return _INTEL_HASH_RE.sub(r"\1", _INTEL_URL_RE.sub(keep, text))


# Frame locals never leave. sentry-sdk sends them whatever send_default_pii says
# (include_local_variables defaults to True), and _clean can only redact a value whose NAME says
# it is secret. The values that matter here have ordinary names: /api/jobs holds the person's
# résumé in `u_row` and their profile in `user_prefs_str`, the résumé import holds the file in
# `data` and `data_b64` and its text in `text`, and every POST frame holds the whole `body`.
# An exception anywhere under those frames would have carried them to Sentry. The stack, the
# exception and the tags stay, which is what triage uses.
INCLUDE_LOCAL_VARIABLES = False

_initialised = False


def _redact_text(text: str) -> str:
    text = redact_watchlist(text)
    for rx, sub in _SECRET_TEXT_RES:
        text = rx.sub(sub, text)
    return text


def _is_secret_key(k) -> bool:
    k = str(k).lower()
    return k in _SECRET_HEADERS or any(s in k for s in _SECRET_KEYS)


def _clean(obj, depth: int = 0):
    """Walk the whole event: redact values under credential-named keys (headers, form
    fields, frame locals like ADMIN_PASSWORD) and credential-shaped text in every string
    (request.query_string, request.url, span descriptions, breadcrumbs, log messages).
    One walk rather than a list of known locations, because the location list is what
    missed query_string."""
    if depth > 20:
        return obj
    if isinstance(obj, dict):
        for k in list(obj):
            if _is_secret_key(k) and obj[k] not in (None, "", [], {}):
                obj[k] = "[redacted]"
            else:
                obj[k] = _clean(obj[k], depth + 1)
        return obj
    if isinstance(obj, list):
        return [_clean(v, depth + 1) for v in obj]
    if isinstance(obj, tuple):
        return tuple(_clean(v, depth + 1) for v in obj)
    if isinstance(obj, str):
        return _redact_text(obj)
    return obj


_ASYNCIO_ORPHAN_FUTURE_RE = re.compile(r"Future exception was never retrieved")


def _is_asyncio_orphan_future(event) -> bool:
    """The one asyncio ERROR this codebase produces that isn't ours.

    A scrape target that times out is cancelled by `asyncio.wait_for` in scraper.py, and
    Playwright's internal navigation future then completes with its own TimeoutError that
    nobody retrieves - asyncio logs "Future exception was never retrieved" at ERROR. The
    scrape outcome is already recorded (target_health + classify_health_status); a slow
    careers page is that table's business, not an alert.

    Matched on the event's own message/exception text, not a blanket `ignore_logger`
    on the whole `asyncio` logger - that would have also swallowed a real bug logged
    through asyncio (e.g. an unretrieved exception from a dashboard background task),
    which is exactly the class of failure this telemetry exists to catch.
    """
    try:
        if event.get("logger") != "asyncio":
            return False
        msg = (event.get("logentry") or {}).get("message", "") or event.get("message", "")
        if _ASYNCIO_ORPHAN_FUTURE_RE.search(str(msg)):
            return True
        for exc in (event.get("exception", {}).get("values") or []):
            if _ASYNCIO_ORPHAN_FUTURE_RE.search(str(exc.get("value", ""))):
                return True
    except Exception:
        pass
    return False


def _is_client_disconnect(event, hint) -> bool:
    """Drop client-initiated disconnects (BrokenPipeError, ConnectionResetError,
    ConnectionAbortedError) when streaming HTTP responses or assets. A user navigating
    away, closing the browser tab, or cancelling a curl/media download is normal network
    activity, not a server exception."""
    try:
        if hint and isinstance(hint, dict) and "exc_info" in hint:
            exc_info = hint["exc_info"]
            if exc_info and len(exc_info) >= 2 and exc_info[0]:
                exc_type = exc_info[0]
                if issubclass(exc_type, (BrokenPipeError, ConnectionResetError, ConnectionAbortedError)):
                    return True
        for exc in (event.get("exception", {}).get("values") or []):
            if exc.get("type") in ("BrokenPipeError", "ConnectionResetError", "ConnectionAbortedError"):
                return True
    except Exception:
        pass
    return False


def _drop_frame_locals(obj, depth: int = 0) -> None:
    """Remove `vars` from every stack frame in the event (exception, threads, log stacks).

    The same rule as INCLUDE_LOCAL_VARIABLES, enforced again here so that an SDK that ignores
    the option, or an event built some other way, still sends no locals."""
    if depth > 12:
        return
    if isinstance(obj, dict):
        frames = obj.get("frames")
        if isinstance(frames, list):
            for f in frames:
                if isinstance(f, dict):
                    f.pop("vars", None)
        for v in obj.values():
            _drop_frame_locals(v, depth + 1)
    elif isinstance(obj, list):
        for v in obj:
            _drop_frame_locals(v, depth + 1)


def _scrub(event, _hint):
    """Strip credentials before an event leaves the process, and drop the one asyncio
    condition that isn't ours to begin with (see _is_asyncio_orphan_future).

    `resume_text` is in the list because it is the single most sensitive thing this
    product stores - a whole CV - and it is a request parameter on the profile endpoint,
    so it would otherwise ride along on any exception raised there.
    """
    if _is_asyncio_orphan_future(event) or _is_client_disconnect(event, _hint):
        return None
    try:
        # A logged message's %s arguments travel separately from the template; the
        # template can say "password" while the parameter is the bare secret. Checked
        # before _clean, which would already have rewritten the template.
        entry = event.get("logentry")
        if isinstance(entry, dict) and entry.get("params"):
            template = str(entry.get("message", ""))
            if _redact_text(template) != template:
                entry["params"] = ["[redacted]"] * len(entry["params"])
        # Sentry keeps the query string apart from the URL it belongs to.
        req = event.get("request")
        if isinstance(req, dict) and "/intel/" in str(req.get("url", "")) and req.get("query_string"):
            req["query_string"] = "[watchlist removed]"
        _drop_frame_locals(event)
        _clean(event)
    except Exception:
        # A bug in scrubbing must not drop the event *and* must not let an unscrubbed one
        # through - returning None drops it, which is the safe direction.
        return None
    return event


def _scrub_log(record, _hint):
    """before_send_log: the same rules for Sentry Logs (enable_logs=True ships every
    WARNING+ line), which never pass through before_send. The generated admin password is
    logged at WARNING on every start without ADMIN_PASSWORD set."""
    try:
        body = record.get("body")
        if isinstance(body, str):
            record["body"] = _redact_text(body)
        attrs = record.get("attributes")
        if isinstance(attrs, dict):
            template = str(attrs.get("sentry.message.template", ""))
            leaked = record.get("body") != body or _redact_text(template) != template
            for k in list(attrs):
                if leaked and k.startswith("sentry.message.parameter"):
                    attrs[k] = "[redacted]"
            _clean(attrs)
    except Exception:
        return None
    return record


def init_sentry(component: str) -> bool:
    """Start Sentry for this process. Returns whether it actually started.

    `component` tags every event with which entrypoint raised it (dashboard vs scraper),
    which is the first question asked of any alert here.
    """
    global _initialised
    if _initialised or not SENTRY_DSN:
        return _initialised
    try:
        import sentry_sdk
    except ImportError:
        log.warning("SENTRY_DSN is set but sentry-sdk is not installed - skipping")
        return False
    opts = dict(
        dsn=SENTRY_DSN,
        environment=ENVIRONMENT,
        send_default_pii=SEND_DEFAULT_PII,
        include_local_variables=INCLUDE_LOCAL_VARIABLES,
        # No integration reads this server's request bodies today (BaseHTTPRequestHandler);
        # if one ever does, a résumé upload is the whole file. Never attach them.
        max_request_body_size="never",
        traces_sample_rate=TRACES_SAMPLE_RATE,
        profile_session_sample_rate=PROFILE_SESSION_SAMPLE_RATE,
        before_send=_scrub,
        before_send_transaction=_scrub,
        enable_logs=True,
        before_send_log=_scrub_log,
    )
    try:
        try:
            sentry_sdk.init(**opts)
        except TypeError as e:
            # `enable_logs` and `profile_session_sample_rate` are recent additions; an
            # older SDK rejects the whole init over one unknown keyword. Dropping the
            # unsupported option is better than losing error reporting entirely, and
            # better than pinning a floor that the container image may not have.
            # (Seen for real: sentry-sdk 2.20 -> "Unknown option 'enable_logs'".)
            # Logs must never ship unscrubbed: an SDK that rejects before_send_log loses
            # enable_logs with it.
            unknown = str(e).split("'")[1] if "'" in str(e) else ""
            if unknown and unknown in opts:
                log.info(f"Sentry: dropping unsupported option {unknown!r} "
                         f"(sentry-sdk {getattr(sentry_sdk, 'VERSION', '?')})")
                opts.pop(unknown)
                if unknown == "before_send_log":
                    opts.pop("enable_logs", None)
                sentry_sdk.init(**opts)
            else:
                raise
        sentry_sdk.set_tag("component", component)
        _initialised = True
        log.info(f"Sentry initialised for {component} (env={ENVIRONMENT}, "
                 f"traces={TRACES_SAMPLE_RATE}, profiles={PROFILE_SESSION_SAMPLE_RATE})")
        return True
    except Exception as e:
        # Telemetry failing to start must never take the service with it.
        log.warning(f"Sentry init failed: {e}")
        return False


def capture(exc: BaseException, **tags) -> None:
    """Report an exception that was handled. No-op when Sentry isn't running.

    Most failures in this codebase are deliberately swallowed - a broken scraper must not
    stop the other 4,999 targets - which means the only record of them is a log line.
    This is how a handled-but-real failure still becomes visible.
    """
    if not _initialised:
        return
    try:
        import sentry_sdk
        with sentry_sdk.new_scope() as scope:
            for k, v in tags.items():
                scope.set_tag(k, str(v)[:200])
            sentry_sdk.capture_exception(exc)
    except Exception:
        pass


# Ids inside a path ("/api/support/tickets/42", "/j/9f3a…", "user_2abc") would make every
# request its own transaction name, which Sentry then collapses into "<< unparameterized >>".
_ROUTE_ID_RE = re.compile(r"/(?:\d+|[0-9a-f]{8,}|[0-9a-f-]{36}|user_[A-Za-z0-9]+)(?=/|$)", re.I)


def route_name(path: str) -> str:
    """The route a request path belongs to, ids replaced by {id} and no query string."""
    return _ROUTE_ID_RE.sub("/{id}", (path or "").split("?", 1)[0])[:120] or "/"


class transaction:
    """One Sentry performance transaction around a request. A no-op when Sentry is off.

    dashboard.py is a bare BaseHTTPRequestHandler, which no Sentry integration wraps, so
    with tracing configured at 10% it still recorded zero transactions: nothing ever
    started one. Every request now does.
    """

    def __init__(self, method: str, path: str):
        self._name = f"{method} {route_name(path)}"
        self._tx = None

    def __enter__(self):
        if _initialised:
            try:
                import sentry_sdk
                self._tx = sentry_sdk.start_transaction(op="http.server", name=self._name,
                                                        source="route")
                self._tx.__enter__()
            except Exception:
                self._tx = None
        return self

    def set_status(self, code: int) -> None:
        if self._tx is not None:
            try:
                self._tx.set_http_status(int(code))
            except Exception:
                pass

    def __exit__(self, *exc):
        if self._tx is not None:
            try:
                self._tx.__exit__(*exc)
            except Exception:
                pass
        return False


# Crawlers and AI agents, most specific first. "*-user" entries are fetches made live on
# behalf of a person asking an assistant: the strongest signal that an answer cites us.
_AGENTS = [
    ("chatgpt-user", "ChatGPT-User"), ("oai-searchbot", "OAI-SearchBot"), ("gptbot", "GPTBot"),
    ("claude-user", "Claude-User"), ("claude-searchbot", "Claude-SearchBot"), ("claudebot", "ClaudeBot"),
    ("anthropic-ai", "anthropic-ai"), ("perplexity-user", "Perplexity-User"),
    ("perplexitybot", "PerplexityBot"), ("google-extended", "Google-Extended"),
    ("googleother", "GoogleOther"), ("googlebot", "Googlebot"), ("bingbot", "bingbot"),
    ("applebot", "Applebot"), ("meta-externalagent", "meta-externalagent"),
    ("bytespider", "Bytespider"), ("amazonbot", "Amazonbot"), ("duckassistbot", "DuckAssistBot"),
    ("youbot", "YouBot"), ("mistralai-user", "MistralAI-User"), ("ccbot", "CCBot"),
    ("yandexbot", "YandexBot"), ("ahrefsbot", "AhrefsBot"), ("semrushbot", "SemrushBot"),
]


def agent_class(user_agent: str) -> str:
    """Name of a known crawler/AI agent in a User-Agent, "bot" for other bots, "" for people."""
    ua = (user_agent or "").lower()
    for needle, name in _AGENTS:
        if needle in ua:
            return name
    if any(w in ua for w in ("bot", "crawler", "spider", "python-requests", "curl/", "httpx")):
        return "bot"
    return ""
