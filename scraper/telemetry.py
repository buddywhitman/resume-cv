"""Error tracking and performance profiling (Sentry), for both entrypoints.

One module rather than an init block copy-pasted into dashboard.py and scraper.py: the
scrubbing rules below are a security control, and a second hand-maintained copy of a
security control is how they drift apart.

Unset `SENTRY_DSN` and every function here is a no-op — local dev, CI and the E2E suites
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

# Sampling. Sentry's onboarding snippet says 1.0 for both, which is right while traffic is
# small and is what these default to. They are env-overridable because this process serves
# every feed request and scrapes ~5,000 targets: at real volume, 100% tracing and 100%
# profiling is a measurable CPU cost and a large quota, and the number to turn down is
# this one rather than a code change.
TRACES_SAMPLE_RATE = float(os.getenv("SENTRY_TRACES_SAMPLE_RATE", "1.0"))
PROFILE_SESSION_SAMPLE_RATE = float(os.getenv("SENTRY_PROFILE_SAMPLE_RATE", "1.0"))
# send_default_pii attaches request headers and client IP. On by default per the setup
# snippet; `_scrub` below still removes the things that are credentials rather than
# context, because "personally identifying" and "lets someone log in as them" are
# different categories and only the first is worth having in a crash report.
SEND_DEFAULT_PII = os.getenv("SENTRY_SEND_PII", "true").lower() in ("1", "true", "yes")

# Headers and body keys that must never leave this process, whatever send_default_pii says.
_SECRET_HEADERS = {
    "authorization", "cookie", "set-cookie", "x-api-key",
    "svix-signature", "webhook-signature", "clerk-session",
}
_SECRET_KEYS = {
    "password", "token", "secret", "api_key", "apikey", "session_token",
    "clerk_session", "webhook_key", "bearer_token", "dsn", "resume_text",
}

_initialised = False


_ASYNCIO_ORPHAN_FUTURE_RE = re.compile(r"Future exception was never retrieved")


def _is_asyncio_orphan_future(event) -> bool:
    """The one asyncio ERROR this codebase produces that isn't ours.

    A scrape target that times out is cancelled by `asyncio.wait_for` in scraper.py, and
    Playwright's internal navigation future then completes with its own TimeoutError that
    nobody retrieves — asyncio logs "Future exception was never retrieved" at ERROR. The
    scrape outcome is already recorded (target_health + classify_health_status); a slow
    careers page is that table's business, not an alert.

    Matched on the event's own message/exception text, not a blanket `ignore_logger`
    on the whole `asyncio` logger — that would have also swallowed a real bug logged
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


def _scrub(event, _hint):
    """Strip credentials before an event leaves the process, and drop the one asyncio
    condition that isn't ours to begin with (see _is_asyncio_orphan_future).

    `resume_text` is in the list because it is the single most sensitive thing this
    product stores — a whole CV — and it is a request parameter on the profile endpoint,
    so it would otherwise ride along on any exception raised there.
    """
    if _is_asyncio_orphan_future(event):
        return None
    try:
        req = event.get("request") or {}
        headers = req.get("headers")
        if isinstance(headers, dict):
            for k in list(headers):
                if k.lower() in _SECRET_HEADERS:
                    headers[k] = "[redacted]"
        data = req.get("data")
        if isinstance(data, dict):
            for k in list(data):
                if any(s in k.lower() for s in _SECRET_KEYS):
                    data[k] = "[redacted]"
        for values in (event.get("extra"), event.get("contexts")):
            if isinstance(values, dict):
                for k in list(values):
                    if any(s in k.lower() for s in _SECRET_KEYS):
                        values[k] = "[redacted]"
    except Exception:
        # A bug in scrubbing must not drop the event *and* must not let an unscrubbed one
        # through — returning None drops it, which is the safe direction.
        return None
    return event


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
        log.warning("SENTRY_DSN is set but sentry-sdk is not installed — skipping")
        return False
    opts = dict(
        dsn=SENTRY_DSN,
        environment=ENVIRONMENT,
        send_default_pii=SEND_DEFAULT_PII,
        traces_sample_rate=TRACES_SAMPLE_RATE,
        profile_session_sample_rate=PROFILE_SESSION_SAMPLE_RATE,
        before_send=_scrub,
        before_send_transaction=_scrub,
        enable_logs=True,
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
            unknown = str(e).split("'")[1] if "'" in str(e) else ""
            if unknown and unknown in opts:
                log.info(f"Sentry: dropping unsupported option {unknown!r} "
                         f"(sentry-sdk {getattr(sentry_sdk, 'VERSION', '?')})")
                opts.pop(unknown)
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

    Most failures in this codebase are deliberately swallowed — a broken scraper must not
    stop the other 4,999 targets — which means the only record of them is a log line.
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
