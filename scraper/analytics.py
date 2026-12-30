"""Server-side PostHog, for the events the browser cannot see.

The template already loads posthog-js and reports what happens in the page - clicks,
screens, funnels. That leaves a hole exactly where the answers matter most, because the
events worth the most money never happen in a browser at all:

  * a plan change arrives as a **webhook** from Clerk or Dodo, minutes after the person
    closed the tab. Client-side analytics records the click on "Upgrade" and then simply
    never learns whether it succeeded, so the conversion rate measured in the page is the
    rate of *attempts*.
  * a scrape run happens on a cron with no browser anywhere near it.
  * a suspension is applied by staff to somebody else's account.
  * how many roles a real user's filters actually produce is decided in SQL. The page can
    only report the number it was handed, which is capped at the scoring window - the
    same "1500 jobs" confusion `total_count` already had to fix once.

Same contract as telemetry.py, deliberately: unset `POSTHOG_KEY` and every function here
is a no-op, so local dev, CI and the Playwright suites send nothing and pay nothing. And
nothing in this module may ever raise into a caller - analytics failing is not a reason
for a feed request or a scrape to fail.

Error tracking stays in Sentry. PostHog can do it too, and running both would double the
noise and split the triage surface for no gain.
"""
from __future__ import annotations

import logging
import os

log = logging.getLogger("job_scraper.analytics")

POSTHOG_KEY = os.getenv("POSTHOG_KEY", "")
POSTHOG_HOST = os.getenv("POSTHOG_HOST", "https://us.i.posthog.com")

_client = None
_initialised = False

# Property names that must never leave this process. Narrower than telemetry's list on
# purpose - an analytics event is *composed* here rather than captured from a request, so
# the defence is not sending it, and this is the backstop for a careless caller.
_SECRET_SUBSTRINGS = ("password", "token", "secret", "api_key", "apikey",
                      "resume", "dsn", "webhook_key", "authorization")


def _scrub(props: dict) -> dict:
    return {k: ("[redacted]" if any(s in k.lower() for s in _SECRET_SUBSTRINGS) else v)
            for k, v in (props or {}).items()}


def init(component: str) -> bool:
    """Start the client. Returns whether it actually started.

    `component` tags every event with which entrypoint produced it (dashboard vs
    scraper), the same way telemetry.init_sentry does, because "which process" is the
    first question asked of anything odd.
    """
    global _client, _initialised
    if _initialised or not POSTHOG_KEY:
        return _initialised
    try:
        from posthog import Posthog
    except ImportError:
        log.warning("POSTHOG_KEY is set but the posthog package is not installed - "
                    "server-side analytics disabled")
        return False
    try:
        _client = Posthog(
            project_api_key=POSTHOG_KEY,
            host=POSTHOG_HOST,
            # The SDK batches on a background thread. These bound how long an event can
            # sit unsent, which matters because the scraper process exits between runs
            # and anything still queued at exit is lost unless flush() is called.
            flush_at=20,
            flush_interval=5.0,
            # A network problem must not become a latency problem for the feed.
            max_retries=2,
            # Historical events would be dated by arrival rather than by when they
            # happened; the SDK timestamps at capture, which is what we want.
            enable_exception_autocapture=False,   # Sentry owns errors - see the docstring
            # Stamped onto every event from this process, so "which entrypoint" is a
            # filter in PostHog rather than something to infer from the event name.
            super_properties={"component": component},
        )
        _initialised = True
        log.info("PostHog initialised for %s (host=%s)", component, POSTHOG_HOST)
        return True
    except Exception as e:
        log.warning("PostHog init failed: %s", e)
        return False


# Per-request telemetry goes to Axiom only. One feed_served per feed request (and a
# filter_applied per pane click) is volume PostHog bills for and its realtime destinations
# run on, for questions Axiom answers better; product events (signups, checkout, plan
# changes) still go to both. Override with ANALYTICS_AXIOM_ONLY="a,b" ("" sends all to both).
AXIOM_ONLY_EVENTS = {e.strip() for e in os.getenv(
    "ANALYTICS_AXIOM_ONLY", "feed_served,filter_applied").split(",") if e.strip()}


def capture(event: str, distinct_id: str, /, *, insert_id: str | None = None,
            timestamp=None, **properties) -> None:
    """Record one server-side event. Silent no-op when PostHog isn't configured. Also
    mirrored to Axiom as a structured event when that is on.

    `event` and `distinct_id` are positional-only, so a property that happens to be named
    `event` or `distinct_id` lands in **properties instead of raising TypeError. The Dodo
    webhook passed event=<dodo event type> and every payment.failed delivery crashed with
    "capture() got multiple values for argument 'event'" (Sentry PYTHON-5J, Dec 2026).

    `insert_id` makes a retried delivery the same event: it becomes the PostHog event uuid
    (a UUID5 of the string), which PostHog deduplicates together with `timestamp`. Webhooks
    pass their delivery id and the provider's own event time, so Dodo retrying a payment
    webhook does not count the revenue twice."""
    try:
        import axiom_sink
        axiom_sink.send_event("event", {**(properties or {}), "event": event,
                                        "distinct_id": str(distinct_id or "anonymous"),
                                        **({"insert_id": insert_id} if insert_id else {})})
    except Exception:
        pass
    if not _initialised or not _client or event in AXIOM_ONLY_EVENTS:
        return
    _send(event, distinct_id, _scrub(properties), insert_id, timestamp)


def _event_uuid(insert_id: str | None) -> str | None:
    if not insert_id:
        return None
    import uuid
    return str(uuid.uuid5(uuid.NAMESPACE_URL, "guaq:" + str(insert_id)))


def _send(event: str, distinct_id, properties: dict, insert_id=None, timestamp=None) -> None:
    """The one place that calls the SDK, with keyword arguments only.

    posthog 3.x's signature is capture(distinct_id=None, event=None, ...); 4.x onwards is
    capture(event, **kwargs). The positional `capture(event, distinct_id=...)` this module
    used binds on the new one and raises "got multiple values for argument 'distinct_id'"
    on the pinned 3.7.4, so from 13 Oct to 15 Dec 2026 not one server-side event (plan
    changes, applies, payments, scrape runs) reached PostHog - the debug-level log below
    hid it. Keywords bind on both; tests/test_analytics_sdk_contract.py checks that
    against whichever SDK is installed."""
    kw = {"event": event, "distinct_id": str(distinct_id or "anonymous"),
          "properties": properties}
    uid = _event_uuid(insert_id)
    if uid:
        kw["uuid"] = uid
    if timestamp is not None:
        kw["timestamp"] = timestamp
    try:
        _client.capture(**kw)
    except Exception as e:
        # Swallowed - analytics must never fail a request - but at WARNING once per
        # error type, so a contract break like the one above shows up in Axiom and Sentry
        # instead of hiding at debug for two months.
        key = type(e).__name__ + ":" + str(e)[:80]
        if key not in _WARNED:
            _WARNED.add(key)
            log.warning("PostHog capture(%s) failed: %s", event, e)
        else:
            log.debug("PostHog capture(%s) failed: %s", event, e)


_WARNED: set = set()


# A person's work permission is for the analytics record the privacy policy describes. The server logs (Axiom) have the account id
# and the address, and that is all the policy says they have.
_NOT_FOR_LOGS = frozenset({"us_work_status", "permission_end", "permission_months_left"})


def identify(distinct_id: str, /, *, set_once: dict | None = None, **properties) -> None:
    """Attach durable properties to a person (plan, role, onboarding state).

    Server-resolved values only. The browser already calls posthog.identify() with what
    it knows; these are the fields it cannot be trusted about, like plan_tier.
    `set_once` fills a property only the first time (first_paid_at, signup_source).
    """
    try:
        import axiom_sink
        axiom_sink.send_event("identify", {"distinct_id": str(distinct_id or ""),
                                           "set": {k: v for k, v in _scrub(properties).items() if k not in _NOT_FOR_LOGS},
                                           "set_once": _scrub(set_once or {})})
    except Exception:
        pass
    if not _initialised or not _client or not distinct_id:
        return
    props = {"$set": _scrub(properties)}
    if set_once:
        props["$set_once"] = _scrub(set_once)
    _send("$identify", distinct_id, props)


_PERSONAL_MAIL = {"gmail.com", "googlemail.com", "yahoo.com", "yahoo.co.in", "outlook.com",
                  "hotmail.com", "live.com", "icloud.com", "me.com", "proton.me",
                  "protonmail.com", "rediffmail.com", "aol.com", "zoho.com", "gmx.com",
                  "yandex.com", "mail.com"}


def email_kind(email: str) -> str:
    """'edu', 'personal' or 'work' - the one fact about an address worth a funnel cut
    (students vs job-changers), without sending the address or even its domain."""
    dom = (email or "").rsplit("@", 1)[-1].lower().strip()
    if not dom or "@" not in (email or ""):
        return ""
    if dom.endswith(".edu") or ".edu." in dom or ".ac." in dom or dom.endswith(".ac.in"):
        return "edu"
    return "personal" if dom in _PERSONAL_MAIL else "work"


def clerk_signup(data: dict) -> dict:
    """Properties for `user_signed_up` from a verified Clerk user.created payload:
    how they signed up and what kind of address, never the address itself."""
    data = data or {}
    providers = [str(a.get("provider") or "").replace("oauth_", "")
                 for a in (data.get("external_accounts") or []) if isinstance(a, dict)]
    emails = data.get("email_addresses") or []
    email = emails[0].get("email_address", "") if emails and isinstance(emails[0], dict) else ""
    out = {"signup_method": providers[0] if providers else ("email" if email else "other"),
           "email_kind": email_kind(email)}
    return {k: v for k, v in out.items() if v}


def flush(timeout_seconds: float | None = 10) -> None:
    """Send anything queued. Call before a short-lived process exits. A bulk job passes a
    longer limit: the SDK gives up at 10 s and drops what is still queued.

    The scraper runs on a cron and exits, and an event still sitting in the batch queue
    at exit is simply lost - which would make the run-completed event, the one that only
    ever fires at exit, the least reliable event in the system.
    """
    if not _initialised or not _client:
        return
    try:
        _client.flush(timeout_seconds=timeout_seconds)
    except Exception as e:
        log.debug("PostHog flush failed: %s", e)


# ---------------------------------------------------------------------------
# Blog traffic (server-side, cookieless)
#
# /blogs pages load no PostHog in the browser (only GTM and Clarity, after consent), so
# until Dec 2026 PostHog had no record of blog traffic at all. These helpers let the
# dashboard record one `blog_view` per blog request from the server: no cookie, no IP, no
# person profile, just which page, which kind of agent asked for it (a browser, a search
# crawler, an AI crawler or assistant) and where the visit came from. That is the SEO and
# GEO signal the blog programme needs, and it needs no consent banner change because
# nothing is stored on the visitor's device and nothing identifies them.
# ---------------------------------------------------------------------------

# (substring in the lowercased User-Agent, agent name, agent type). First match wins, so
# the user-triggered assistant fetchers sit above the crawlers of the same company.
_AGENTS = (
    ("chatgpt-user", "chatgpt-user", "ai_assistant"),
    ("oai-searchbot", "oai-searchbot", "ai_search"),
    ("gptbot", "gptbot", "ai_crawler"),
    ("perplexity-user", "perplexity-user", "ai_assistant"),
    ("perplexitybot", "perplexitybot", "ai_search"),
    ("claude-user", "claude-user", "ai_assistant"),
    ("claude-searchbot", "claude-searchbot", "ai_search"),
    ("claudebot", "claudebot", "ai_crawler"),
    ("google-extended", "google-extended", "ai_crawler"),
    ("googleother", "googleother", "ai_crawler"),
    ("meta-externalagent", "meta-externalagent", "ai_crawler"),
    ("bytespider", "bytespider", "ai_crawler"),
    ("ccbot", "ccbot", "ai_crawler"),
    ("amazonbot", "amazonbot", "ai_crawler"),
    ("applebot", "applebot", "search_crawler"),
    ("googlebot", "googlebot", "search_crawler"),
    ("bingbot", "bingbot", "search_crawler"),
    ("duckduckbot", "duckduckbot", "search_crawler"),
    ("yandexbot", "yandexbot", "search_crawler"),
)
_GENERIC_BOT = ("bot", "crawler", "spider", "slurp", "curl/", "wget/", "python-requests",
                "httpx", "go-http-client", "headless")

# (substring in the referrer host, source name).
_REFERRERS = (
    ("chatgpt.com", "chatgpt"), ("chat.openai.com", "chatgpt"),
    ("perplexity.ai", "perplexity"), ("claude.ai", "claude"),
    ("gemini.google.com", "gemini"), ("copilot.microsoft.com", "copilot"),
    ("bing.com", "bing"), ("google.", "google"), ("duckduckgo.com", "duckduckgo"),
    ("linkedin.com", "linkedin"), ("lnkd.in", "linkedin"), ("reddit.com", "reddit"),
    ("t.co", "x"), ("twitter.com", "x"), ("x.com", "x"),
    ("instagram.com", "instagram"), ("facebook.com", "facebook"),
    ("whatsapp", "whatsapp"), ("t.me", "telegram"), ("youtube.com", "youtube"),
)


def classify_user_agent(ua: str) -> tuple:
    """(agent, agent_type) for a User-Agent string. Never raises."""
    u = (ua or "").lower()
    if not u:
        return ("unknown", "unknown")
    for needle, name, kind in _AGENTS:
        if needle in u:
            return (name, kind)
    if any(s in u for s in _GENERIC_BOT):
        return ("other_bot", "other_bot")
    return ("browser", "browser")


def classify_referrer(referrer: str, own_host: str = "jobs.guaqai.me") -> tuple:
    """(referrer_host, referrer_source) with the path dropped. Never raises."""
    try:
        from urllib.parse import urlparse
        host = (urlparse(referrer or "").hostname or "").lower()
    except Exception:
        host = ""
    if not host:
        return ("", "direct")
    if host == own_host or host.endswith("." + own_host):
        return (host, "internal")
    for needle, source in _REFERRERS:
        if needle in host:
            return (host, source)
    return (host, "other")
