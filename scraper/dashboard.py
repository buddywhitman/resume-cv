import functools
import freshness
import gzip
import itertools
import os
import re
import sys
import json
import time
import logging
import collections
import copy
import hashlib
import hmac
import secrets
import base64
from typing import Optional
import socket
import handoff
import signal
import threading
import urllib.parse
import datetime
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from html.parser import HTMLParser
import html as _html
from pathlib import Path
import psycopg2
import psycopg2.extras          # Json() for the jsonb columns; not pulled in by `import psycopg2`
import psycopg2.errors          # QueryCanceled, for superseded feed builds
from psycopg2 import pool
from dotenv import load_dotenv

# Import pluggable sector adapters & suitability scorer
import sector_adapters
import geo
from sector_adapters import (
    classify_primary_domain,
    classify_role_level,
    classify_market_location_scope,
    SECTOR_DOMAINS,
    get_all_supported_domains,
)
from suitability_scorer import score_job_match, asks_met, extract_resume_skills, KIND_ROLE_MAP, EMPLOYMENT_TYPE_ROLE_MAP, wanted_role_types
from security_engine import (verify_ppp_eligibility, admin_manage_user,
                             verify_clerk_session_token, verify_clerk_webhook,
                             verify_dodo_webhook)
import risk_engine
import device_manager
import organizations as orgs
import employer_pilot
import audience_access
from legal_pages import LEGAL_PAGES
import connector_pages
import b2b_pages
import help_pages
from blog_data import (
    BLOG_POSTS,
    BLOG_SLUGS,
    BLOG_TAGS,
    BLOG_CATEGORIES,
    BLOG_RAW_MARKDOWN,
    BLOG_INDEX_JSON,
    BLOG_FEED_XML,
)
from html import escape as _esc
import api_keys
import apply_tracking
import coverage_requests
import liveness
import company_alerts
import clerk_oauth
import referral_payouts
import referral_coins
import free_reveals
import ops_integrations
import ops_progress
import feed_relax
import feed_search
import feed_index
import numpy as np
import user_notify
import account_deletion
import data_export
import email_unsubscribe
import notification_prefs
import email_alerts
import webhook_handlers
import dunning
from security_engine import verify_resend_webhook
import public_api
import resume_parser
import public_numbers
import taxonomy
import inference
import dodo_payments
import telemetry
import analytics

# Order matters here and got it wrong twice, both silently.
#
#   1. logging first. `init_sentry` logs whether it started, and it used to run BEFORE
#      basicConfig - so that line went to logging's last-resort handler, which drops
#      anything below WARNING. The one line telling an operator whether error reporting
#      is on was invisible, and this file's logs were read for weeks without noticing.
#   2. load_dotenv SECOND, and before telemetry. `init_sentry` reads SENTRY_DSN at
#      import time, and it used to run before the .env file was loaded at all. On the
#      edge node that is masked because docker-compose injects the variable directly;
#      anywhere the DSN comes from a .env - a local run, a bare-metal deploy - Sentry
#      simply never started, and reported nothing about the fact.
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
# Server logs also go to Axiom when AXIOM_TOKEN is set (off otherwise). See axiom_sink.py.
import axiom_sink  # noqa: E402
axiom_sink.install()
log = logging.getLogger("job_scraper.dashboard")

load_dotenv()

# Now the network-facing bits. Before anything touches the database: an exception raised
# while the schema is being initialised is exactly the kind that otherwise only exists
# as a log line on a box nobody is looking at.
telemetry.init_sentry("dashboard")
analytics.init("dashboard")


def _track_blog_view(handler, kind: str, slug: str = "", event: str = "blog_view") -> None:
    """One cookieless `blog_view` event per /blogs request (see analytics.py).

    No cookie, no IP, no person profile: the distinct id is a constant and person
    processing is off, so this counts requests, not people. Never raises.
    """
    try:
        agent, agent_type = analytics.classify_user_agent(handler.headers.get("User-Agent", ""))
        ref_host, ref_source = analytics.classify_referrer(handler.headers.get("Referer", ""))
        from urllib.parse import parse_qs, urlparse
        qs = parse_qs(urlparse(handler.path).query)
        analytics.capture(event, "blog-anonymous", kind=kind, slug=slug,
                          agent=agent, agent_type=agent_type,
                          referrer_host=ref_host, referrer_source=ref_source,
                          utm_source=(qs.get("utm_source") or [""])[0][:64],
                          **{"$process_person_profile": False})
    except Exception:
        pass


from db_schema import JOBS_FULL_SCHEMA_SQL, JOBS_TRGM_SQL

SCRAPER_DIR = Path(__file__).parent
TARGETS_FILE = SCRAPER_DIR / "targets.json"
DASHBOARD_HTML_FILE = SCRAPER_DIR / "dashboard_template.html"
# PostHog. Unset means the page loads no analytics script at all, which is what local dev,
# CI and the Playwright suites want - not a broken one pointing at nothing.
POSTHOG_KEY = os.getenv("POSTHOG_KEY", "")
POSTHOG_HOST = os.getenv("POSTHOG_HOST", "https://us.i.posthog.com")

# Clerk production instance. Its custom domain (clerk.guaqai.me) makes the session cookie
# first-party; the dev instance (*.clerk.accounts.dev) was third-party and got cleared by
# browsers. The publishable key is pk_live_ + base64("<frontend host>$"), so it is derived
# from the host. Local development overrides both env vars; never ship a test key here.
CLERK_PUBLISHABLE_KEY = os.getenv("CLERK_PUBLISHABLE_KEY", "pk_live_Y2xlcmsuZ3VhcWFpLm1lJA")
CLERK_FRONTEND_API = os.getenv("CLERK_FRONTEND_API", "clerk.guaqai.me")

DB_DSN = os.getenv("DATABASE_URL", "postgresql://localhost/job_alerts")
# Secure by default: dev/paywall-bypass must be explicitly opted into, never assumed.
# This used to default to "true", which meant every user got is_pro=True in any
# deployment that never set this var - a real, silent monetization bug, not a hardening
# nitpick. Local dev / CI must now set ENABLE_DEV_BYPASS=true explicitly.
ENABLE_DEV_BYPASS = os.getenv("ENABLE_DEV_BYPASS", "false").lower() in ("true", "1", "yes")

# The deploy channel. "beta" is the preview environment that every change reaches first
# (docs/deployment/beta.md): a separate container and database with no personal data and no live
# payment or email keys. It is never indexed and every page says so, so nobody mistakes it for
# production. Anything else (unset) is production.
APP_CHANNEL = os.getenv("APP_CHANNEL", "production").strip().lower()
IS_BETA = APP_CHANNEL == "beta"
_BETA_BADGE = (
    '<div role="status" style="position:fixed;left:50%;bottom:10px;transform:translateX(-50%);'
    'z-index:2147483000;background:#7c3aed;color:#fff;font:600 12px/1 system-ui,sans-serif;'
    'padding:7px 12px;border-radius:999px;box-shadow:0 2px 10px rgba(0,0,0,.3);'
    'pointer-events:none;letter-spacing:.02em">BETA - preview build, not production</div>'
)

ADMIN_EMAIL = os.getenv("ADMIN_EMAIL", "admin@marketintel.local")
# Where a suspended user is told to appeal. Shown on the block screen and in the appeal
# confirmation - never buried, since the whole point of naming it is that a wrongly
# suspended account has a real path back rather than a dead end.
SUPPORT_EMAIL = os.getenv("SUPPORT_EMAIL", "support@guaqai.me")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD")
if not ADMIN_PASSWORD:
    # No hardcoded fallback password - a known default checked into source is a
    # standing vulnerability. Generate one per process start so admin login is simply
    # unusable until ADMIN_PASSWORD is set. The value is never written to the log: logs
    # are shipped to Axiom and read by more people than should hold the admin password.
    # A developer at a terminal gets it on stderr instead.
    ADMIN_PASSWORD = secrets.token_urlsafe(18)
    log.warning("ADMIN_PASSWORD is not set - admin login is disabled for this run "
                "(set ADMIN_PASSWORD in the environment to enable it)")
    try:
        if sys.stderr.isatty():
            sys.stderr.write("[dev] one-time admin password for this run: %s\n" % ADMIN_PASSWORD)
    except Exception:
        pass


def admin_password_hash(password: str) -> str:
    """PBKDF2-HMAC-SHA256 with a per-deployment salt. This is what admin_users stores and
    what the login compares, so a copy of that table (or a backup of it) no longer yields
    the password to a table of unsalted SHA-256 hashes. The 200k iterations cost ~60 ms,
    and admin login is already rate-limited."""
    salt = ("guaq-admin|" + (ADMIN_EMAIL or "admin")).encode("utf-8")
    return hashlib.pbkdf2_hmac("sha256", (password or "").encode("utf-8"), salt, 200_000).hex()


ADMIN_PASSWORD_HASH = admin_password_hash(ADMIN_PASSWORD)

# --- Admin session cookie -----------------------------------------------------------
# HTTP Basic Auth cannot be logged out of, and that is not a UI bug to work around - it
# is the protocol. Once the browser has cached a credential for an origin+realm it
# re-sends it on every subsequent request, automatically, before any of our code runs.
# The old Log out button navigated to `https://logout:<ts>@host/admin`, a trick that
# stopped working when Chrome began stripping the userinfo component from top-level
# navigations (Chrome 59+, matched since by Edge and Firefox): the URL is rewritten to
# plain /admin, the cached credential rides along, and the "logout" lands the admin
# straight back on the console still signed in. Reported exactly that way.
#
# So the browser path uses a cookie we can actually revoke, and /admin no longer sends a
# `WWW-Authenticate` challenge - that header is the only thing that makes the native OS
# password box appear, and it is also what teaches the browser to cache the credential
# in the first place. Removing it is what makes logout possible at all.
#
# Basic auth still WORKS for `curl -u` and scripts (curl sends it preemptively, it does
# not need to be challenged first); it is only no longer advertised to browsers.
ADMIN_SESSION_TTL = int(os.getenv("ADMIN_SESSION_TTL_SECONDS", str(12 * 3600)))
# Deriving the signing key from the password hash rather than storing a separate secret
# gives one property worth having: changing ADMIN_PASSWORD invalidates every outstanding
# admin cookie, which is what an operator rotating a leaked password expects to happen.
_ADMIN_SIGNING_KEY = hashlib.sha256(
    (os.getenv("ADMIN_SESSION_SECRET", "") or ADMIN_PASSWORD_HASH).encode("utf-8")
    + b"|admin-session-v1"
).digest()


def issue_admin_session(now: Optional[float] = None) -> str:
    """A signed `<expiry>.<hmac>` bearer string. No server-side session table: there is
    exactly one admin identity, so there is nothing per-session to store."""
    exp = int((now if now is not None else time.time()) + ADMIN_SESSION_TTL)
    mac = hmac.new(_ADMIN_SIGNING_KEY, str(exp).encode("ascii"), hashlib.sha256).hexdigest()
    return f"{exp}.{mac}"


def verify_admin_session(token: str, now: Optional[float] = None) -> bool:
    """Constant-time verify + expiry check. Any malformed input is simply not a session."""
    try:
        exp_str, _, mac = (token or "").partition(".")
        if not exp_str or not mac:
            return False
        expected = hmac.new(_ADMIN_SIGNING_KEY, exp_str.encode("ascii"),
                            hashlib.sha256).hexdigest()
        # compare_digest before the expiry check, so a bad signature and an expired
        # signature take the same path and neither is distinguishable by timing.
        if not hmac.compare_digest(expected, mac):
            return False
        return int(exp_str) > (now if now is not None else time.time())
    except (ValueError, TypeError):
        return False

target_tracks = {}
target_ats = {}
# Targets marked `"unresolvable": true` - a name too ambiguous to place (many
# organisations share the acronym), or a real domain that resolves to an employer
# already covered under a different target id. See scraper.py's dispatch: these are
# skipped before any network call, so they carry no target_health row at all and cannot
# show up as "failing" in the ops console - the console reflects only targets we are
# actually attempting, which is the whole point of it being an accuracy tool.
unresolvable_targets = set()
if TARGETS_FILE.exists():
    try:
        targets = json.loads(TARGETS_FILE.read_text(encoding="utf-8"))
        for t in targets:
            target_tracks[t["id"].lower()] = t.get("track", [])
            target_ats[t["id"].lower()] = t.get("ats", "custom")
            if t.get("unresolvable"):
                unresolvable_targets.add(t["id"].lower())
    except Exception as e:
        log.error(f"Failed to read targets.json: {e}")

def get_job_tracks(target_id: str) -> list[str]:
    return target_tracks.get(target_id.lower(), [])

def get_target_ats(target_id: str) -> str:
    return target_ats.get((target_id or "").lower(), "custom")

# In-memory TTL cache, bounded.
#
# It used to be a plain dict that never removed anything: every distinct (user, prefs,
# filter-combination) feed request added a `jobs_scored:*` entry of up to 1,500 scored
# rows (~3.7 MB measured), expired or not. A few hundred filter clicks over a process's
# life was enough to OOM-kill the 1.5 GB container - and the scraper running inside it.
# Now: expired entries are dropped on access and on write, and the dict is capped with
# least-recently-used eviction.
from collections import OrderedDict as _OrderedDict
RESPONSE_CACHE: "_OrderedDict[str, tuple]" = _OrderedDict()
# Two budgets in one LRU. Intel answers are small (a few KB to ~200 KB) and must all stay
# warm (~40 views x 4 audiences x variants), so they get RESPONSE_CACHE_INTEL_MAX. Everything
# else, feed pages above all, can be megabytes per entry, so it keeps the old cap of 256.
# 2026-12-10: raising the single cap from 256 to 1200 for intel let feed and SEO-page entries
# grow with it, and the dashboard was OOM-killed at its 1.25 GB limit 11 times that day.
RESPONSE_CACHE_MAX = int(os.getenv("RESPONSE_CACHE_MAX", "256"))
RESPONSE_CACHE_INTEL_MAX = int(os.getenv("RESPONSE_CACHE_INTEL_MAX", "1200"))
_cache_lock = threading.Lock()
_cache_counts = {"intel": 0, "other": 0}


def _cache_kind(key: str) -> str:
    return "intel" if key.startswith("intel:") else "other"


def _cache_drop(key: str):
    """Remove one entry and keep the per-kind counts right. Caller holds _cache_lock."""
    if RESPONSE_CACHE.pop(key, None) is not None:
        k = _cache_kind(key)
        _cache_counts[k] = max(0, _cache_counts[k] - 1)


def get_cached_response(key: str, ttl_seconds: int = 30):
    now = time.time()
    with _cache_lock:
        item = RESPONSE_CACHE.get(key)
        if item is None:
            return None
        val, exp = item
        if now >= exp:
            _cache_drop(key)
            return None
        RESPONSE_CACHE.move_to_end(key)
        return val


def set_cached_response(key: str, val, ttl_seconds: int = 30):
    now = time.time()
    kind = _cache_kind(key)
    cap = RESPONSE_CACHE_INTEL_MAX if kind == "intel" else RESPONSE_CACHE_MAX
    with _cache_lock:
        # The counts are rebuilt if something cleared the dict directly (tests do).
        if not RESPONSE_CACHE:
            _cache_counts["intel"] = _cache_counts["other"] = 0
        if key not in RESPONSE_CACHE:
            _cache_counts[kind] += 1
        RESPONSE_CACHE[key] = (val, now + ttl_seconds)
        RESPONSE_CACHE.move_to_end(key)
        if _cache_counts[kind] > cap:
            for k in [k for k, (_v, exp) in RESPONSE_CACHE.items() if exp <= now]:
                _cache_drop(k)
            if _cache_counts[kind] > cap:
                # Oldest entries of the same kind first: feed pages never push intel out.
                for k in [k for k in RESPONSE_CACHE if _cache_kind(k) == kind]:
                    if _cache_counts[kind] <= cap:
                        break
                    _cache_drop(k)

_PUBLIC_CACHE = "public, max-age=60, s-maxage=300, stale-while-revalidate=600"
_flight_locks: dict = {}
_flight_guard = threading.Lock()


def _single_flight(key: str):
    """One lock per cache key: when an entry expires, one request rebuilds it and the rest
    wait for that result instead of each running the same multi-second scan (the cold
    p95 of /api/stats/live was 3.3 s and /api/taxonomy 1.4 s under exactly that stampede)."""
    with _flight_guard:
        lock = _flight_locks.setdefault(key, threading.Lock())
    return lock


_SWR: dict = {}
_SWR_LOCK = threading.Lock()


def _swr(key: str, max_age_s: float, build):
    """Stale-while-revalidate for answers every page load needs. The last good answer is
    always returned at once; when it is older than max_age_s ONE background thread rebuilds
    it. Only the very first build (nothing to serve yet) runs on a request. A plain TTL made
    whoever arrived after expiry wait for the rebuild: /api/domains, normally 1 ms, took
    4-13 s each time its 5-minute cache ran out while Postgres was busy (2026-12-11)."""
    with _SWR_LOCK:
        ent = _SWR.setdefault(key, {"data": None, "at": 0.0, "lock": threading.Lock()})
    if ent["data"] is not None:
        if time.time() - ent["at"] > max_age_s and ent["lock"].acquire(blocking=False):
            def refresh():
                try:
                    data = build()
                    if data:
                        ent["data"], ent["at"] = data, time.time()
                except Exception as e:
                    log.warning("swr refresh %s failed: %s", key, e)
                finally:
                    ent["lock"].release()
            threading.Thread(target=refresh, daemon=True, name=f"swr-{key}").start()
        return ent["data"]
    with ent["lock"]:
        if ent["data"] is None:
            data = build()
            if data:
                ent["data"], ent["at"] = data, time.time()
            return data
    return ent["data"]


def _build_stats_live():
    """(payload, ok). No fabricated fallback numbers: a failed read is zeros and not ok.

    The numbers come from public_numbers.build(), the one definition every public page
    shares. The original keys stay for existing readers; `numbers` carries the full set
    with its as-of time."""
    total_jobs = total_targets = scraped_24h = 0
    numbers = {}
    ok = False
    try:
        if db_pool:
            conn = db_pool.getconn()
            try:
                with conn.cursor() as cur:
                    numbers = public_numbers.build(cur)
                    total_jobs = numbers["live_postings"]
                    total_targets = numbers["employers"]
                    # Rows first seen in the last 24 hours ("fresh"), as before.
                    cur.execute("SELECT COUNT(*) FROM jobs WHERE is_active = TRUE AND scraped_at >= NOW() - INTERVAL '24 hours';")
                    scraped_24h = cur.fetchone()[0]
                ok = True
            finally:
                db_pool.putconn(conn)
    except Exception as e:
        log.warning(f"Error fetching live stats: {e}")
        numbers = {}
    return ({"total_jobs": total_jobs, "total_targets": total_targets,
             "scraped_24h": scraped_24h, "fresh_jobs": scraped_24h,
             "numbers": numbers}, ok)


# The landing page's product shot is one real posting, not a mockup (design brief P2): a
# role first seen this week, re-confirmed on the employer's own board in the last day, that
# states visa sponsorship and has enough extracted requirements to fill "What the posting
# asks for". Picked from the newest rows through idx_jobs_active_scraped, never a full scan.
def _landing_sample_sql() -> str:
    return (
    "SELECT " + ", ".join(CARD_COLUMNS) + " FROM ("
    "  SELECT * FROM jobs WHERE is_active AND scraped_at >= NOW() - INTERVAL '7 days'"
    "  ORDER BY scraped_at DESC LIMIT 4000) j "
    "WHERE closed_at IS NULL AND NOT COALESCE(is_aggregator, FALSE) AND visa_supported IS TRUE"
    " AND last_seen_at >= NOW() - INTERVAL '24 hours'"
    " AND education_req IS NOT NULL AND education_req NOT IN ('', 'unspecified')"
    " AND cardinality(tech_stack) >= 3 AND location IS NOT NULL AND category_path IS NOT NULL"
    " AND char_length(title) BETWEEN 8 AND 60 "
    "ORDER BY last_seen_at DESC LIMIT 60")


def _landing_sample_score(card: dict) -> tuple:
    """Prefer the posting with the most stated facts; ties go to the freshest check."""
    facts = sum(bool(x) for x in (card.get("salary"), card.get("yoe_min"), card.get("seniority"),
                                  card.get("category_name"), card.get("posted_known")))
    return (facts, min(len(card.get("tech_stack") or []), 6), -(card.get("checked_mins") or 0))


def _landing_card(card: dict) -> dict:
    """The public fields only: no match score (there is no profile to match), no tracker state."""
    drop = {"match", "asks", "reviewed", "applied", "tier", "rank", "exact", "band", "why"}
    return {k: v for k, v in card.items() if k not in drop}


def _build_landing_sample():
    """(payload, ok). An empty payload when nothing qualifies: the page then hides the shot."""
    if not db_pool:
        return {"job": None}, False
    try:
        conn = db_pool.getconn()
        try:
            with conn.cursor() as cur:
                cur.execute(_landing_sample_sql())
                rows = cur.fetchall()
            conn.rollback()
        finally:
            db_pool.putconn(conn)
    except Exception as e:
        log.warning(f"landing sample read failed: {e}")
        return {"job": None}, False
    now_ts = datetime.datetime.now(datetime.timezone.utc)
    prefs = scoring_prefs("")
    cards = []
    for row in rows:
        try:
            cards.append(_card(row, {"rank": 0, "tier": 0, "exact": None, "band": None, "why": ""},
                               prefs, ELIGIBILITY_ROUTES, "", now_ts))
        except Exception as e:
            log.debug(f"landing sample row skipped: {e}")
    if not cards:
        return {"job": None}, True
    return {"job": _landing_card(max(cards, key=_landing_sample_score))}, True


def _build_taxonomy_payload():
    """The /api/taxonomy body. Module level so the cache warmer can rebuild it off the request path."""
    return {
        "categories": taxonomy.ui_tree(),
        "regions": taxonomy.REGIONS,
        "visa_labels": taxonomy.VISA_LABEL,
        "education": [[v, lbl, hint]
                      for v, lbl, hint in taxonomy.EDUCATION_LEVELS],
        "fields_of_study": [[fid, name, [[c, cn] for c, cn in kids]]
                            for fid, name, kids in taxonomy.FIELDS_OF_STUDY],
        "employment_types": [[v, lbl, grp]
                             for v, lbl, grp in taxonomy.EMPLOYMENT_TYPES],
        "work_arrangements": [[v, lbl]
                              for v, lbl in taxonomy.WORK_ARRANGEMENTS_UI],
        "seniority": [[v, lbl] for v, lbl in taxonomy.SENIORITY_UI],
        # Skills for every discipline the index actually classifies, not the
        # four programming-shaped lists that used to be hardcoded in the
        # template. Two-level tree (area -> skill) so the client renders it
        # with the same Cascade component as categories/work-auth/location.
        # See taxonomy.SKILL_AREAS.
        "skill_areas": [[aid, label, items]
                        for aid, label, items in taxonomy.SKILL_AREAS],
        "skill_area_for_category": taxonomy.SKILL_AREA_FOR_CATEGORY,
        # Spellings the picker should fold onto its own labels ("postgres").
        "skill_aliases": taxonomy.SKILL_ALIASES,
        "org_types": [["startup", "Startup / early stage"],
                      ["mnc", "Large company / MNC"]],
        # Top-level field -> the fields next to it, for the filter pane's
        # "related fields" and the same order the empty-feed loosening uses.
        "adjacent_roots": taxonomy.ADJACENT_ROOTS,
        # Real cities from the live index, so no city card can return zero.
        "cities": _live_city_options(),
        # Same "only offer what exists" reasoning, for the Source filter.
        "sources": _live_source_options(),
        # ...and for the engagement chips: live roles per chip, and the floor
        # under which onboarding does not offer one. Empty until the first build
        # lands, which the client reads as "offer everything".
        "employment_counts": _live_employment_counts(),
        "employment_min_roles": MIN_ROLES_FOR_ENGAGEMENT_CHIP,
    }


INTEL_FORBIDDEN = {"error": "forbidden",
                   "message": "Hiring intelligence needs an analyst or organisation-admin seat. "
                              "Ask your organisation admin to add your email as an analyst."}
# Seconds each answer is reused. The daily panel moves once per scrape, so its views keep
# for half an hour; the role explorer reads live rows and keeps for two minutes.
INTEL_TTL = {"overview": 600, "company": 600, "vendors": 900, "technologies": 900,
             "flow": 900, "tickers": 1800, "series": 1800, "compare": 1800, "movers": 1800,
             "geography": 1800, "visa": 1800, "visa_series": 1800, "visa_breaks": 1800, "entity": 1800, "skills": 1800, "lifecycle": 1800, "signals": 1800, "screener": 1800,
             "roles": 300, "facets": 600, "news": 900, "earnings": 3600,
             "sectors": 1800, "skill_trends": 1800, "data": 600,
             # persona analytics (labour_market.py): answered from the in-memory FeedIndex
             "lm_meta": 1800, "lm_breakdown": 1800, "lm_skills": 1800, "lm_concepts": 1800, "lm_curriculum": 1800,
             "lm_employers": 1800, "lm_flow": 1800, "lm_region": 1800, "lm_regions": 1800, "lm_fdi": 1800,
             "lm_clusters": 1800, "lm_portfolio": 1800, "lm_peers": 1800, "lm_screener": 1800,
             "lm_market_map": 1800, "lm_radar": 1800, "lm_search": 300, "lm_resolve": 600,
             "lm_portfolio_skills": 1800, "lm_concept_check": 1800, "lm_skill_tree": 1800,
             # universities workspace (labour_market_edu.py): the catalogue is static, the rest is index reads
             "lm_programmes": 3600, "lm_programme": 1800, "lm_programme_compare": 1800,
             "lm_unit": 1800, "lm_unit_compare": 1800, "lm_match": 1800, "lm_skill_groups": 1800}
# Answered straight from the in-memory index in microseconds: no cache slot, no queue (a picker
# calls them on every keystroke).
INTEL_FAST = {"lm_search"}
_INTEL_IGNORED_PARAMS = {"clerk_id", "_", "email", "org", "workspace", "api_key"}   # who asks never changes the answer


def _canon_query(query: dict) -> dict:
    """Empty values dropped: the key and the computation must see the same question."""
    return {k: [x for x in v if x != ""] for k, v in query.items() if any(x != "" for x in v)}


def intel_cache_key(sub: str, query: dict) -> str:
    items = sorted((k, ",".join(sorted(x for x in v if x != ""))) for k, v in query.items()
                   if k not in _INTEL_IGNORED_PARAMS)
    items = [(k, v) for k, v in items if v != ""]       # `a=` and no `a` are the same question
    items = [(k, v if len(v) <= 200 else "sha1:" + hashlib.sha1(v.encode("utf-8")).hexdigest()) for k, v in items]
    return "intel:" + sub + ":" + "&".join(f"{k}={v}" for k, v in items)


def _q1(query: dict, key: str, default: str = "") -> str:
    return (query.get(key) or [default])[0] or default


def _earnings_study():
    """Hiring before each earnings report (#78 item 3). Reads the marketos database in the
    same Postgres instance, read-only, on its own short-lived connection."""
    import market_export
    try:
        m = psycopg2.connect(market_export.marketos_url(os.getenv("DATABASE_URL", ""),
                                                        os.getenv("MARKETOS_DATABASE_URL")),
                             options="-c default_transaction_read_only=on", connect_timeout=5)
    except Exception as e:
        log.warning(f"intel earnings: marketos unavailable: {e}")
        return {"available": False, "past": [], "upcoming": [],
                "message": "The earnings calendar is not reachable right now."}
    try:
        out = market_export.earnings_study(m)
        out["available"] = True
        return out
    finally:
        m.close()


def cap_intel_query(sub: str, query: dict, ent: dict):
    """The query a history-capped tier (trial) may run, or None when the view has no time
    window it can be held to (earnings spans the whole panel). Every window is clamped:
    `days`, the flow's `weeks`, and the company view's fixed series via `_hist`."""
    cap = (ent or {}).get("intel_history_days")
    if not cap:
        return query
    if sub in ("earnings", "signals"):      # signals needs >= 60 days of history; a capped tier cannot have it
        return None
    q = {k: list(v) for k, v in query.items() if k not in ("_hist", "api_key")}
    q["days"] = [str(max(1, int(orgs.clamp_days((q.get("days") or [""])[0], ent))))]
    if sub in ("flow", "lm_flow"):
        dflt = "6" if sub == "flow" else "26"
        try:
            w = int((q.get("weeks") or [dflt])[0])
        except ValueError:
            w = int(dflt)
        q["weeks"] = [str(max(1, min(w, -(-int(cap) // 7))))]
    q["_hist"] = [str(int(cap))]
    return q


def _intel_compute(conn, sub: str, query: dict):
    import intel as _intel
    import signals as _sig
    if sub.startswith("lm_"):
        import labour_market as _lm
        return _lm.compute(conn, sub, query, FEED_INDEX.current if FEED_INDEX and FEED_INDEX.ready() else None)
    ents = [e for v in query.get("entity", []) for e in v.split(",") if e.strip()]

    def companies_of(keys):
        cos = []
        for k in keys:
            cos += _intel.resolve_entity(conn, k)["companies"]
        return cos or None

    if sub == "overview":
        from market_panel import panel_health
        payload = _sig.market_overview(conn)
        payload["panel"] = panel_health(conn, days=14)
        return payload
    if sub == "company":
        name = _q1(query, "name")
        if not name:
            raise ValueError("name is required")
        payload = _sig.company_profile(conn, name)
        payload["talent_competitors"] = _sig.talent_competitors(conn, name, limit=10)
        from market_panel import company_series
        try:
            hist = int(_q1(query, "_hist", "120"))
        except ValueError:
            hist = 120
        payload["posting_flow"] = _sig.posting_flow(conn, company=name, weeks=max(1, min(6, -(-max(1, hist) // 7))))
        payload["panel_series"] = company_series(conn, name, days=max(1, min(120, hist)))
        return payload
    if sub == "vendors":
        payload = _sig.category_share(conn, _q1(query, "category", "data_platform"))
        from vendors import CATEGORY_MEMBERS
        payload["categories"] = sorted(CATEGORY_MEMBERS)
        return payload
    if sub == "technologies":
        return {"technologies": _sig.technology_adoption(conn, limit=40)}
    if sub == "flow":
        try:
            weeks = max(1, min(int(_q1(query, "weeks", "6")), 12))
        except ValueError:
            weeks = 6
        return _sig.posting_flow(conn, company=_q1(query, "company") or None, weeks=weeks)
    if sub == "earnings":
        return _earnings_study()
    if sub == "skill_trends":
        return _intel.skill_trends(conn, days=_q1(query, "days", "30"), limit=_q1(query, "limit", "30"),
                                   min_mentions=_q1(query, "min_mentions", "30"),
                                   companies=companies_of(ents), category=_q1(query, "category"))
    if sub == "data":
        # What a seat can pull by machine: the API endpoints and the dataset catalog.
        import datasets as _ds
        cat = _ds.read_catalog()
        return {"endpoints": INTEL_API_DOCS, "r2": bool(_ds.r2_config()),
                "generated": cat.get("generated"),
                "datasets": {n: {k: e.get(k) for k in ("kind", "description", "rows", "bytes",
                                                         "first_date", "last_date")}
                             | {"columns": [c["name"] for c in e.get("columns", [])],
                                "partitions": len(e.get("partitions", []))}
                             for n, e in cat.get("datasets", {}).items()}}
    if sub == "sectors":
        return _intel.sectors(conn, days=_q1(query, "days", "30"), level=_q1(query, "level", "sector"))
    if sub == "tickers":
        return _intel.tickers(conn, days=_q1(query, "days", "30"))
    if sub == "entity":
        e = _intel.resolve_entity(conn, _q1(query, "key"))
        e["companies"] = e["companies"][:50]
        return e
    if sub == "series":
        return _intel.series(conn, companies_of(ents), days=_q1(query, "days", "30"),
                             dim=_q1(query, "dim", "total"), key=_q1(query, "key"))
    if sub == "screener":
        return _intel.screener(conn, days=_q1(query, "days", "30"), min_roles=_q1(query, "min_roles", "10"),
                               sector=_q1(query, "sector"), country=_q1(query, "country"),
                               index=_q1(query, "index"), sort=_q1(query, "sort", "chg_7_pct"),
                               limit=_q1(query, "limit", "50"))
    if sub == "signals":
        cos = companies_of(ents)
        if not cos:
            raise ValueError("signals needs an entity, for example entity=T:NVDA.")
        return _intel.signals(conn, cos, days=_q1(query, "days", "180"))
    if sub == "lifecycle":
        cos = companies_of(ents)
        if not cos:
            raise ValueError("lifecycle needs an entity, for example entity=T:NVDA.")
        return _intel.lifecycle(conn, cos, days=_q1(query, "days", "90"))
    if sub == "skills":
        return _intel.skill_momentum(conn, _q1(query, "skills").split(","),
                                     companies=companies_of(ents), days=_q1(query, "days", "60"))
    if sub == "compare":
        return _intel.compare(conn, ents, days=_q1(query, "days", "30"),
                              dim=_q1(query, "dim", "total"), key=_q1(query, "key"))
    if sub == "movers":
        return _intel.movers(conn, kind=_q1(query, "kind", "total"), days=_q1(query, "days", "7"),
                             group=_q1(query, "group", "company"),
                             min_base=_q1(query, "min_base", "10"), limit=_q1(query, "limit", "25"),
                             companies=companies_of(ents), key=_q1(query, "key"),
                             include_coverage=_q1(query, "include_coverage") in ("1", "true"))
    if sub == "geography":
        return _intel.geography(conn, companies_of(ents), days=_q1(query, "days", "30"),
                                level=_q1(query, "level", "country"))
    if sub == "visa":
        return _intel.visa(conn, group=_q1(query, "group", "country"),
                           country=_q1(query, "country"), min_roles=_q1(query, "min_roles", "50"),
                           limit=_q1(query, "limit", "60"), companies=companies_of(ents))
    if sub == "visa_series":
        return _intel.visa_series(conn, companies_of(ents), country=_q1(query, "country"),
                                  days=_q1(query, "days", "60"))
    if sub == "visa_breaks":
        return _intel.visa_breaks(conn, country=_q1(query, "country"), companies=companies_of(ents),
                                  days=_q1(query, "days", "120"), min_roles=_q1(query, "min_roles", "200"),
                                  at=_q1(query, "at"), limit=_q1(query, "limit", "40"))
    if sub == "roles":
        return _intel.roles(conn, dict(query))
    if sub == "facets":
        return _intel.role_facets(conn, dict(query))
    if sub == "news":
        name = _q1(query, "name")
        if not name and ents:
            e = _intel.resolve_entity(conn, ents[0])
            name = e.get("canonical") or e["label"]
        return _intel.news(conn, name, topic=_q1(query, "topic", "workforce"))
    return None


# Load shedding for the intel reads. The container has one CPU and shares it with the job
# feed, so only INTEL_CONCURRENCY cold answers are computed at once; the rest queue for
# INTEL_QUEUE_WAIT seconds and are then told to retry. An expired answer is served as it is
# (the panel moves once per scrape) while one background thread rebuilds it.
INTEL_SLOTS = threading.BoundedSemaphore(max(1, int(os.getenv("INTEL_CONCURRENCY", "2"))))
INTEL_QUEUE_WAIT = 20
INTEL_STATEMENT_TIMEOUT_MS = 150_000      # a runaway query must not hold a slot for ever
INTEL_STALE_MAX_AGE = 72 * 3600   # the panel moves once a scrape: a day-old answer beats a 2-minute wait (and must cover the snapshot age below)
INTEL_STALE_MAX = 1200
_intel_stale: dict = {}                   # key -> (payload, stored_at); oldest first
_intel_stale_lock = threading.Lock()
# Views people actually opened recently (sub, query), most recent last: the warm pass keeps
# them fresh alongside INTEL_WARM_QUERIES, so a workspace someone uses stays instant.
INTEL_HOT_MAX = 150
_intel_hot: dict = {}
_intel_hot_lock = threading.Lock()


def _intel_remember(sub: str, query: dict):
    key = intel_cache_key(sub, query)
    with _intel_hot_lock:
        _intel_hot.pop(key, None)
        _intel_hot[key] = (sub, {k: list(v) for k, v in query.items() if k not in _INTEL_IGNORED_PARAMS})
        while len(_intel_hot) > INTEL_HOT_MAX:
            _intel_hot.pop(next(iter(_intel_hot)))


def _intel_hot_views() -> list:
    with _intel_hot_lock:
        return list(reversed(list(_intel_hot.values())))


_INTEL_BUSY = {"error": "busy", "retry_after": 10,
               "message": "Many analyses are running right now. Retry in a few seconds."}


def _intel_store(key: str, payload, ttl: int):
    set_cached_response(key, payload, ttl_seconds=ttl)
    with _intel_stale_lock:
        _intel_stale.pop(key, None)
        _intel_stale[key] = (payload, time.time())
        while len(_intel_stale) > INTEL_STALE_MAX:
            _intel_stale.pop(next(iter(_intel_stale)))


def _intel_stale_get(key: str):
    with _intel_stale_lock:
        item = _intel_stale.get(key)
    if item and time.time() - item[1] < INTEL_STALE_MAX_AGE:
        return item[0]
    return None


def _intel_timed(conn, sub: str, query: dict):
    """_intel_compute under a per-statement time limit."""
    def limit(ms):
        if conn is not None:
            with conn.cursor() as cur:
                cur.execute("SET statement_timeout = %s", (ms,))
    limit(INTEL_STATEMENT_TIMEOUT_MS)
    try:
        return _intel_compute(conn, sub, query)
    except Exception:
        if conn is not None:
            conn.rollback()
        raise
    finally:
        limit(0)


def _intel_refresh(sub: str, query: dict, key: str):
    """Rebuild one expired answer off the request path. Skips when someone else is already
    on it or every slot is taken: the stale answer stays good until a later request."""
    flight = _single_flight(key)
    if not db_pool or not flight.acquire(blocking=False):
        return
    try:
        if get_cached_response(key) is not None or not INTEL_SLOTS.acquire(blocking=False):
            return
        try:
            conn = db_pool.getconn()
            try:
                payload = _intel_timed(conn, sub, query)
                if payload is not None:
                    _intel_store(key, payload, INTEL_TTL[sub])
                conn.commit()
            finally:
                db_pool.putconn(conn)
        finally:
            INTEL_SLOTS.release()
    except Exception as e:
        log.warning(f"intel refresh {sub}: {e}")
    finally:
        flight.release()


_intel_tls = threading.local()      # .state = "hit" | "stale" | "miss" | "fast" for the response header


def _note(state: str):
    _intel_tls.state = state


def intel_peek(sub: str, query: dict):
    """(state, payload) when the answer is already in memory ("hit": fresh, "stale": expired
    but served while one background thread rebuilds it), else None. Never touches the database,
    so a bootstrap can answer every cached card without checking out a connection."""
    if sub not in INTEL_TTL or sub in INTEL_FAST:
        return None
    query = _canon_query(query)
    key = intel_cache_key(sub, query)
    hit = get_cached_response(key, ttl_seconds=INTEL_TTL[sub])
    if hit is not None:
        return "hit", hit
    stale = _intel_stale_get(key)
    if stale is not None:
        threading.Thread(target=_intel_refresh, args=(sub, query, key), daemon=True).start()
        return "stale", stale
    return None


def intel_cached(conn, sub: str, query: dict):
    """(status, payload) for one /api/intel/<sub> read, from the cache when it can be.

    Single-flight per key, so five tabs opening the same view cost one query."""
    if sub not in INTEL_TTL:
        return 404, {"error": f"Unknown intel endpoint {sub!r}.", "endpoints": sorted(INTEL_TTL)}
    if sub in INTEL_FAST:
        _note("fast")
        try:
            return 200, _intel_compute(conn, sub, query)
        except ValueError as e:
            return 400, {"error": str(e)}
        except Exception as e:
            if type(e).__name__ == "NotReady":
                return 503, {"error": "index_not_ready",
                             "message": "The live index is still building; retry in a minute."}
            raise
    query = _canon_query(query)
    peek = intel_peek(sub, query)
    if peek is not None:
        _note(peek[0])
        _intel_remember(sub, query)
        return 200, peek[1]
    key = intel_cache_key(sub, query)
    _note("miss")
    with _single_flight(key):
        hit = get_cached_response(key, ttl_seconds=INTEL_TTL[sub])
        if hit is not None:
            _note("hit")
            return 200, hit
        if not INTEL_SLOTS.acquire(timeout=INTEL_QUEUE_WAIT):
            return 503, dict(_INTEL_BUSY)
        if db_pool:
            return _intel_build_with_deadline(sub, query, key)      # owns (and releases) the slot
        try:
            payload = _intel_timed(conn, sub, query)
        except LookupError as e:
            return 404, {"error": str(e).strip("'\"")}
        except ValueError as e:
            return 400, {"error": str(e)}
        except psycopg2.errors.QueryCanceled:
            return 503, dict(_INTEL_BUSY)
        except Exception as e:
            if type(e).__name__ == "NotReady":      # labour_market: the live index is still building
                return 503, {"error": "index_not_ready",
                             "message": "The live index is still building; retry in a minute."}
            raise
        finally:
            INTEL_SLOTS.release()
        if payload is None:
            return 404, {"error": f"Unknown intel endpoint {sub!r}."}
        _intel_store(key, payload, INTEL_TTL[sub])
        # Every answer someone waited for outlives a restart, not only the warm list: the
        # per-company lifecycle / compare / movers views a workspace opens were cold again
        # after each restart (2026-12-11: 60-115 s each, 43 minutes after a restart).
        _intel_remember(sub, query)
        try:
            _snapshot_save(conn, key, payload)
            conn.commit()
        except Exception:
            try:
                conn.rollback()
            except Exception:
                pass
        return 200, payload


# A cold answer used to run inside the request for as long as the statement limit (150 s; one
# custom programme query held a connection for 178 s on 2026-12-10). The build now runs on its
# own thread and connection: a request waits at most INTEL_REQUEST_DEADLINE seconds, then is told
# to retry while the build finishes and fills the cache, so the retry is a cache read.
INTEL_REQUEST_DEADLINE = float(os.getenv("INTEL_REQUEST_DEADLINE", "25"))
_intel_building: dict = {}          # key -> (done Event, box)
_intel_building_lock = threading.Lock()


def _intel_build_thread(sub: str, query: dict, key: str, box: dict, done):
    """Compute one answer on a pooled connection; always releases the slot it was handed."""
    conn = None
    try:
        conn = db_pool.getconn()
        payload = _intel_timed(conn, sub, query)
        box["payload"] = payload
        if payload is not None:
            _intel_store(key, payload, INTEL_TTL[sub])
            _intel_remember(sub, query)
            try:
                _snapshot_save(conn, key, payload)
            except Exception as e:
                log.warning("intel snapshot %s: %s", sub, e)
        conn.commit()
    except BaseException as e:      # handed to the waiting request, or logged if it gave up
        box["error"] = e
        try:
            if conn is not None:
                conn.rollback()
        except Exception:
            pass
        if not isinstance(e, (LookupError, ValueError, psycopg2.errors.QueryCanceled)) and type(e).__name__ != "NotReady":
            log.warning("intel build %s: %s", sub, e)
    finally:
        if conn is not None:
            try:
                db_pool.putconn(conn)
            except Exception:
                pass
        INTEL_SLOTS.release()
        with _intel_building_lock:
            _intel_building.pop(key, None)
        done.set()


def _intel_build_with_deadline(sub: str, query: dict, key: str):
    """(status, payload) for a cold answer. The caller holds an INTEL_SLOTS seat, which the build
    thread gives back; a build already running for this key is joined instead of repeated."""
    import threading as _t
    with _intel_building_lock:
        running = _intel_building.get(key)
        if running is None:
            done, box = _t.Event(), {}
            _intel_building[key] = (done, box)
    if running is not None:
        INTEL_SLOTS.release()           # joined someone else's build: no seat needed
        done, box = running
    else:
        _t.Thread(target=_intel_build_thread, args=(sub, query, key, box, done), daemon=True).start()
    if not done.wait(INTEL_REQUEST_DEADLINE):
        return 503, dict(_INTEL_BUSY)
    err = box.get("error")
    if err is not None:
        if isinstance(err, LookupError):
            return 404, {"error": str(err).strip("'\"")}
        if isinstance(err, ValueError):
            return 400, {"error": str(err)}
        if isinstance(err, psycopg2.errors.QueryCanceled):
            return 503, dict(_INTEL_BUSY)
        if type(err).__name__ == "NotReady":
            return 503, {"error": "index_not_ready",
                         "message": "The live index is still building; retry in a minute."}
        raise err
    if box.get("payload") is None:
        return 404, {"error": f"Unknown intel endpoint {sub!r}."}
    return 200, box["payload"]


# One seat cannot hold the box: at most INTEL_SEAT_MAX requests in flight per identity. A
# bootstrap is one request, so a normal tab open uses one slot; a script hammering the
# endpoints (or a stuck retry loop in a browser) is told to back off with a 429.
INTEL_SEAT_MAX = int(os.getenv("INTEL_SEAT_MAX", "6"))
_seat_inflight: dict = {}
_seat_lock = threading.Lock()


def seat_enter(identity: str) -> bool:
    with _seat_lock:
        n = _seat_inflight.get(identity, 0)
        if n >= INTEL_SEAT_MAX:
            return False
        _seat_inflight[identity] = n + 1
        return True


def seat_leave(identity: str):
    with _seat_lock:
        n = _seat_inflight.get(identity, 0) - 1
        if n > 0:
            _seat_inflight[identity] = n
        else:
            _seat_inflight.pop(identity, None)


INTEL_BATCH_MAX = 24
INTEL_BATCH_DEADLINE = 8.0      # a card still computing after this is told "pending" and re-asked alone
_batch_pool = None


def _batch_compute(sub: str, q: dict):
    conn = db_pool.getconn()
    try:
        return intel_cached(conn, sub, q)
    finally:
        try:
            conn.rollback()
        except Exception:
            pass
        db_pool.putconn(conn)


def intel_batch(requests: list):
    """{request string: {status, cache, data}} for up to INTEL_BATCH_MAX already-gated
    (sub, query) pairs. Cached cards are answered from memory without a connection; the cold
    ones run in parallel (bounded by INTEL_SLOTS) and anything still running at the deadline
    comes back as 202/pending so the first paint is never held by the slowest card."""
    import concurrent.futures as cf
    global _batch_pool
    out, cold = {}, {}
    for raw, sub, q in requests:
        peek = intel_peek(sub, q)
        if peek is not None:
            out[raw] = {"status": 200, "cache": peek[0], "data": peek[1]}
        elif sub in INTEL_FAST:
            st, payload = intel_cached(None, sub, q)
            out[raw] = {"status": st, "cache": "fast", "data": payload}
        else:
            cold[raw] = (sub, q)
    if cold:
        if _batch_pool is None:
            _batch_pool = cf.ThreadPoolExecutor(max_workers=8, thread_name_prefix="intel-batch")
        # At most INTEL_SEAT_MAX cold cards per batch; the rest are told "pending" and re-asked one by one,
        # where the per-seat in-flight cap applies.
        futs = {raw: _batch_pool.submit(_batch_compute, sub, q) for raw, (sub, q) in list(cold.items())[:INTEL_SEAT_MAX]}
        for raw in list(cold)[INTEL_SEAT_MAX:]:
            out[raw] = {"status": 202, "cache": "pending", "data": {"pending": True, "retry_after": 3}}
        cf.wait(list(futs.values()), timeout=INTEL_BATCH_DEADLINE)
        for raw, fut in futs.items():
            if not fut.done():
                fut.cancel()                      # drops it if it never started; a running one finishes into the cache
                out[raw] = {"status": 202, "cache": "pending", "data": {"pending": True, "retry_after": 3}}
                continue
            try:
                st, payload = fut.result()
                out[raw] = {"status": st, "cache": "miss", "data": payload}
            except Exception as e:
                log.warning("intel batch %s: %s", raw[:80], e)
                out[raw] = {"status": 500, "cache": "miss", "data": {"error": "Something went wrong on our side."}}
    return out


def intel_api(conn, name: str, params: dict, ent: dict):
    """(status, payload) for GET /v1/intel/<name>. Trial organisations see a capped history:
    every `days` parameter is clamped to their tier's `intel_history_days`."""
    # An organisation key sees its audience's endpoints only (audience_access); the same rule
    # as /api/intel/*, so a key cannot reach what the workspace hides.
    actx = {"audience": ent.get("audience")} if ent.get("scope") == "organization" else None
    if not name:
        cap = ent.get("intel_history_days")
        if actx is not None and not actx["audience"]:
            return 403, {"error": "workspace_pending", "message": audience_access.PENDING_MESSAGE}
        visible = {k: v for k, v in INTEL_API_DOCS.items()
                   if actx is None or audience_access.allowed(actx["audience"], k)}
        return 200, {"endpoints": {f"GET /v1/intel/{k}": v for k, v in visible.items()},
                     "history_days": cap or "full panel",
                     "entity_keys": "T:<ticker>, P:<parent>, S:<GICS sector>, I:<industry> (append "
                                    "|sourced to drop inferred classifications), M:<market-cap band "
                                    "mega|large|mid|small|micro|nano>, E:<employee band, e.g. "
                                    "10,001+>, C:<company>, or an employer name",
                     "method": "Chained same-store indices over the daily panel; boards we added "
                               "or repaired are excluded from the chain and from movers."}
    if name not in INTEL_API_DOCS:
        return 404, {"error": f"Unknown intel endpoint {name!r}.",
                     "endpoints": sorted(INTEL_API_DOCS)}
    ok_aud, st_aud, body_aud = audience_access.decide(actx, name)
    if not ok_aud:
        return st_aud, body_aud
    q = {k: list(v) for k, v in (params or {}).items() if k != "api_key"}
    if ent.get("intel_history_days"):
        q = cap_intel_query(name, q, ent)
        if q is None:
            return 403, {"error": f"{name} spans the whole panel and is part of the Research, Team "
                                  "and Enterprise plans. Contact hello@guaqai.me.",
                         "upgrade_required": True, "tier": ent.get("tier")}
    return intel_cached(conn, name, q)


# /v1/intel/*: the workspace's own reads over an API key, same cache, same answers.
# Entity keys: T:<ticker> (a listed issuer and its subsidiaries), P:<parent>, C:<company>,
# or a bare employer name. Every trend is a chained same-store index; see /v1/intel.
INTEL_API_DOCS = {
    "tickers": "Every ticker we map, with open roles and same-store change. days",
    "entity": "Resolve one key to its employers. key=T:NVDA, S:Financials, I:Semiconductors",
    "sectors": "Every group at level=sector|industry|cap_band|employee_band|funding_stage with open roles, "
               "same-store change and sourced/inferred counts. days, level",
    "series": "Daily same-store index for an entity, a dimension or the market. entity, days, "
              "dim=total|country|city|function|seniority|skill, key",
    "compare": "Up to eight entities on one axis, with their function mix. entity=T:NVDA,T:AMD, "
               "days, dim, key",
    "movers": "Largest same-store changes. kind, group=company|ticker|sector|industry|cap_band|"
              "employee_band|funding_stage|market, days, key, "
              "min_base, limit, entity, include_coverage",
    "geography": "Where an entity or the market hires. entity, days, level=country|city",
    "visa": "Stated visa sponsorship share (stated only, never inferred). group, country, "
            "min_roles, limit, entity",
    "visa_series": "Stated sponsorship share over time. entity, country, days",
    "visa_breaks": "Structural breaks in the stated sponsorship share, same-store, per country "
                   "(country=* for the market): break date, shift in points, F and bootstrap "
                   "p-value, and coverage (our own board or re-tag events within 2 days of the "
                   "break: a coinciding break is not evidence of policy). country, entity, days, "
                   "min_roles, at=YYYY-MM-DD (test a known policy date), limit",
    "skills": "Skill share-of-mentions momentum. skills=python,rust, entity, days",
    "skill_trends": "Emerging, declining and new skills by share of all mentions, same-store; with "
                    "category=<vendor category>, vendor share within that category. days, limit, "
                    "min_mentions, entity, category",
    "lifecycle": "Days open, same-day closes, repost rate. entity (required), days",
    "screener": "Ticker screener: same-store hiring change over 7 days and N days, ranked, with universe "
                "and sector percentiles (groups under 8 names get none) and index tags. A watchlist "
                "and regime filter: hiring moves over weeks. days, min_roles, sector, country, "
                "index (e.g. Nifty 50), sort, limit",
    "signals": "Hiring momentum (7/28/90-day change, z-score against the entity's own weekly history, "
               "net openings) and dated events (surge, freeze, mass_removal, new_geography, "
               "leadership_hiring) with magnitude, confidence and basis. Changes spanning a "
               "source change on our side are blank. entity (required), days",
    "earnings": "Hiring before each earnings report, next to the price reaction",
    "roles": "Live postings behind any view (filters as /v1/jobs), entity",
    "facets": "Counts of live postings by facet for the same filters",
    "overview": "Market overview and panel health",
    "company": "One employer's profile, talent competitors and posting flow. name",
    "vendors": "Vendor share within a category. category",
    "technologies": "Technology adoption across employers",
    "flow": "Weekly opened/closed postings. company, weeks",
    "news": "Workforce news for an entity. entity or name, topic",
    # Persona analytics (docs/b2b-personas-api.md). Common filters on all but lm_meta: country, city,
    # function, category, seniority, education, yoe, level=entry|mid|experienced, arrangement, skill,
    # entity, sector, industry, funding_stage, listed, hq, cap_band, employee_band.
    "lm_meta": "Vocabularies with live counts, concept and programme presets, limits",
    "lm_breakdown": "Live roles grouped by one or two dimensions (pivot). by=country,function,... limit, filters",
    "lm_skills": "Ranked skills with share, new_30d, 4-week growth, top employers; focus=<skill> adds "
                 "co-occurrence. limit, min_roles, filters",
    "lm_concepts": "Concept demand (skills or title phrases): c=Name:kw1|kw2;preset_id. Roles, level split, "
                   "countries, employers, co-skills, weekly series",
    "lm_curriculum": "Syllabus coverage against demand: taught=a,b or programme=<preset>. Coverage, missing and "
                     "low-demand skills",
    "lm_employers": "Employers ranked by roles, new_30d, entry roles or same-store growth; sourced hq and inferred "
                    "home labelled apart. sort, limit, min_roles",
    "lm_flow": "Weekly first-seen postings (new boards excluded) with an optional Holt damped-trend forecast and "
               "80% interval. by (incl. city), keys, weeks (<=26), forecast (<=12), country, city, function, "
               "seniority, education, level, skill",
    "lm_region": "Scorecard for a region (country= and/or city=): mix, employers, skills, foreign share, "
                 "new entrants, salary medians",
    "lm_regions": "Scorecards side by side. regions=country:india,city:bengaluru",
    "lm_fdi": "Foreign employers in a region, entrants and prospects hiring in peer regions but not here. "
              "country/city, peers, min_peer_roles",
    "lm_clusters": "Rank countries or cities for a sector cluster. candidates=country|city, within, weights "
                   "w_demand,w_growth,w_experienced,w_competition",
    "lm_portfolio": "Hiring profile of up to 500 companies, paged: roles, same-store 30/90 day change (null with "
                    "growth_flag / growth_90d_flag when not stateable), mix, new cities, a resolution status per "
                    "name and a portfolio aggregate with competitors. companies= or companies_nl=, offset, "
                    "page_size, sort, accept=<input>=<value>",
    "lm_peers": "One company against talent-overlap and same-sector peers. company=, peers=",
    "lm_screener": "Private employers ranked by same-store growth. listed, min_roles, min_base, sort",
    "lm_market_map": "Employers hiring for a theme. kw=skills,phrases,preset ids; min_roles, sort",
    "lm_radar": "Theme entrants, contracting employers and competitors hiring for the portfolio's skills. "
                "kw=, companies=",
    # Universities (docs/b2b-personas-api.md, "Universities workspace")
    "lm_programmes": "Tiered programme catalogue (level > discipline > programme > specialisation), a reviewed generic "
                     "taxonomy on the Indian regulators' degree names. plevel, discipline, q, limit; id=<programme> for the "
                     "detail with taught skills",
    "lm_programme": "Demand for one programme's graduates: entry roles, education stated, internship mix, countries, "
                    "cities, employers (outreach), taught-vs-demanded skills, emerging skills, stated entry salary, "
                    "batches, trend, visa-stated roles abroad, new employers. Thin programmes are widened in steps "
                    "(programme, discipline, parent function) and `widening` says which step was used. "
                    "programme=<id> or taught=,pfunction=,pcategory=; plevel, specialisation, widen=off, limit, filters",
    "lm_programme_compare": "Programmes side by side under the same filters. programmes=cse,ece (2 to 6), filters",
    "lm_unit": "Market-side demand for a unit you define (campus, school or department): unit=Label~city1+city2~prog1+prog2 "
               "(or programmes=a,b and city=). Programme tokens are catalogue ids, fn:<function> or cat:<category>. Entry roles, "
               "programmes ranked, cities, employers, skill gap, stated entry pay, internships, abroad visa-stated roles, "
               "`widening`. priority_cities=, taught=, filters",
    "lm_unit_compare": "Units, campuses or peers side by side and programme by programme, from market data only. "
                       "units=Label~city+city~prog+prog|Label2~city~prog (2 to 6)",
    "lm_match": "How custom skills or concept keywords are matched, before saving: terms=a,b. Per term the exact skill "
                "pattern or synonyms, where it is matched (skill tag from the description, title words), role counts, sample "
                "titles and suggestions when the count is 0. filters",
    "lm_skill_groups": "Every tracked skill grouped by taxonomy area with live roles, entry share, growth and new roles. "
                       "q, sort=roles|growth|name|entry, min_roles, per_group, area, filters",
    "lm_search": "Typeahead over every employer, city, country, skill and sector in the live index, with aliases "
                 "(Bangalore = Bengaluru). kind=company|location|city|country|skill|sector, q, limit (<=50). "
                 "Company results carry a value to pass as companies=/entity=",
    "lm_concept_check": "Live preview of one custom concept: count, how it is matched (fields, rule, patterns), a "
                        "count per keyword, sample postings and, when thin, did-you-mean terms and a broader parent "
                        "concept. c=Name:kw1|kw2 or a preset id, filters",
    "lm_skill_tree": "Skills grouped by taxonomy skill area with live counts, new_30d and share. q, sort=roles|name|"
                     "new_30d, filters",
    "lm_resolve": "Resolve a pasted list of company names to our employers with a status per name (matched, "
                  "suggested, ambiguous, no_open_roles, not_covered). companies= (comma) or companies_nl= (lines), "
                  "up to 500",
    "lm_portfolio_skills": "What a portfolio asks for: skills with lift against the market, vendor/tool mentions, "
                           "thesis keyword mentions (skill, title, stored description) and new roles 30d vs the 30 "
                           "before. companies=, kw=, limit",
}


def datasets_api(rest: str, ent: dict, root=None):
    """GET /v1/datasets[/<name>[/<file>]] -> ("json", status, payload) | ("file", path) |
    ("redirect", url). Files come from R2 by presigned URL when R2 is configured, else
    straight off the edge node's disk."""
    import datasets as _ds
    root = root or _ds.ROOT
    cat = _ds.read_catalog(root)
    hist = ent.get("intel_history_days")
    name, _, rel = (rest or "").partition("/")

    def entry_view(n, e):
        parts = _ds.visible_partitions(e, hist)
        return dict(e, partitions=[dict(p, url=f"/v1/datasets/{n}/{p['path']}") for p in parts],
                    rows=sum(p["rows"] for p in parts), bytes=sum(p["bytes"] for p in parts))
    if not name:
        cfg = _ds.r2_config()
        return "json", 200, {
            "generated": cat.get("generated"), "layout": cat.get("layout"),
            "datasets": {n: entry_view(n, e) for n, e in cat.get("datasets", {}).items()},
            "read_with": {
                "polars": 'pl.scan_parquet("company_daily/**/*.parquet", hive_partitioning=True)',
                "duckdb": "SELECT * FROM read_parquet('company_daily/**/*.parquet', hive_partitioning=1)",
                "cli": "guaq datasets company_daily --download ./employed --since 2026-10-01"},
            "s3": ({"endpoint": "https://" + cfg["endpoint"], "bucket": cfg["bucket"],
                    "prefix": cfg["prefix"], "region": "auto",
                    "access": "Each file URL here redirects to a presigned link. For aws s3 sync, "
                              "Athena, Spark or a Snowflake stage, ask hello@guaqai.me for "
                              "read-only bucket credentials."} if cfg else None)}
    e = cat.get("datasets", {}).get(name)
    if not e:
        return "json", 404, {"error": f"Unknown dataset {name!r}.",
                             "datasets": sorted(cat.get("datasets", {}))}
    if not rel:
        return "json", 200, entry_view(name, e)
    if rel not in {p["path"] for p in _ds.visible_partitions(e, hist)}:
        return "json", 404, {"error": "No such file in this dataset for your plan."}
    cfg = _ds.r2_config()
    if cfg:
        return "redirect", _ds.presign(f"{name}/{rel}", cfg)
    path = _ds.resolve(name, rel, root)
    if path is None:
        return "json", 404, {"error": "No such file."}
    return "file", path


# The workspace's landing views, computed ahead of the first analyst who asks. A key must
# match what the browser sends exactly (intel_cache_key), so these mirror the tabs' defaults.
INTEL_WARM_QUERIES = [
    ("tickers", {"days": ["30"]}),
    ("sectors", {"days": ["30"]}),
    ("sectors", {"days": ["30"], "level": ["sector"]}),
    ("skill_trends", {"days": ["30"]}),
    ("skill_trends", {"days": ["30"], "min_mentions": ["30"], "limit": ["40"]}),
    ("skill_trends", {"days": ["30"], "category": ["data_platform"]}),
    ("vendors", {"category": ["data_platform"]}),
    ("series", {"days": ["30"], "dim": ["total"]}),
    ("movers", {"kind": ["total"], "days": ["7"], "group": ["company"]}),
    ("movers", {"kind": ["total"], "days": ["7"], "group": ["ticker"]}),
    ("movers", {"kind": ["country"], "days": ["7"], "group": ["market"]}),
    ("movers", {"kind": ["city"], "days": ["7"], "group": ["market"]}),
    ("movers", {"kind": ["function"], "days": ["7"], "group": ["market"]}),
    ("movers", {"kind": ["total"], "days": ["7"], "group": ["company"], "min_base": ["10"], "limit": ["40"]}),
    ("visa", {"group": ["country"], "min_roles": ["50"]}),
    ("visa_series", {"days": ["90"]}),
    # also pays for the panel-wide coverage-event scan behind its overlay (about a minute)
    ("visa_breaks", {}),
    ("overview", {}),
    ("technologies", {}),
    ("flow", {"weeks": ["6"]}),
    ("lm_meta", {}),
    ("lm_flow", {}),
    ("lm_programmes", {}),
    ("lm_skill_groups", {}),
    ("lm_programme", {"programme": ["cse"]}),
    ("lm_programme", {"programme": ["mba"]}),
    ("lm_concepts", {}),          # also scans the stored descriptions for every preset keyword (lm_jd)
    ("lm_skill_tree", {}),
    ("lm_skills", {"limit": ["300"]}),
]
# Every card the four workspaces open with (measured 2026-12-09 from a signed-in run of every tab; the
# regression test compares this list with tests/data/intel_boot_views.json). Warmed with the rest.
INTEL_BOOT_VIEWS = [
    ('overview', {}),
    ('flow', {'weeks': ['6']}),
    ('technologies', {}),
    ('vendors', {'category': ['data_platform']}),
    ('sectors', {'days': ['30']}),
    ('tickers', {'days': ['30']}),
    ('lm_breakdown', {'by': ['level']}),
    ('lm_breakdown', {'by': ['function'], 'level': ['entry'], 'limit': ['12']}),
    ('lm_breakdown', {'by': ['function'], 'level': ['entry'], 'limit': ['50']}),
    ('lm_employers', {'level': ['entry'], 'limit': ['25'], 'sort': ['entry']}),
    ('lm_breakdown', {'by': ['education'], 'level': ['entry']}),
    ('lm_skills', {'level': ['entry'], 'limit': ['80']}),
    ('lm_skill_groups', {'min_roles': ['10'], 'per_group': ['60'], 'sort': ['roles']}),
    ('lm_meta', {}),
    ('lm_programmes', {}),
    ('lm_skill_groups', {'min_roles': ['1'], 'per_group': ['400']}),
    ('lm_breakdown', {'by': ['education,function'], 'limit': ['20']}),
    ('lm_breakdown', {'by': ['function,country'], 'limit': ['20']}),
    ('lm_programme', {'programme': ['cse']}),
    ('lm_employers', {'level': ['entry'], 'limit': ['200'], 'sort': ['entry']}),
    ('lm_region', {'country': ['us']}),
    ('lm_regions', {'regions': ['city:bengaluru,city:new york,city:london,city:singapore']}),
    ('lm_flow', {'by': ['city'], 'forecast': ['0'], 'keys': ['bengaluru,new york,london,singapore'], 'weeks': ['26']}),
    ('lm_fdi', {'country': ['us']}),
    ('lm_clusters', {'candidates': ['country'], 'w_competition': ['2'], 'w_demand': ['5'], 'w_experienced': ['3'], 'w_growth': ['3']}),
    ('lm_employers', {'limit': ['300'], 'sort': ['roles']}),
    ('lm_screener', {'limit': ['200'], 'listed': ['private,unknown'], 'min_roles': ['10'], 'sort': ['growth']}),
    ('lm_skill_tree', {'sort': ['roles']}),
    ('series', {'days': ['30'], 'dim': ['total']}),
    ('movers', {'days': ['7'], 'group': ['market'], 'kind': ['country']}),
    ('earnings', {}),
    ('movers', {'days': ['7'], 'group': ['company'], 'kind': ['total'], 'limit': ['40'], 'min_base': ['10']}),
    ('sectors', {'days': ['30'], 'level': ['sector']}),
    ('compare', {'days': ['30'], 'dim': ['total'], 'entity': ['S:Industrials', 'S:Health Care', 'S:Information Technology', 'S:Financials', 'S']}),
    ('skill_trends', {'days': ['30'], 'limit': ['40'], 'min_mentions': ['30']}),
    ('skill_trends', {'category': ['data_platform'], 'days': ['30']}),
    ('roles', {'limit': ['50'], 'offset': ['0'], 'sort': ['newest']}),
    ('facets', {'sort': ['newest']}),
    ('geography', {'days': ['30'], 'level': ['country']}),
    ('visa', {'group': ['country'], 'min_roles': ['50']}),
    ('visa_series', {'days': ['90']}),
]
INTEL_WARM_QUERIES = list(INTEL_WARM_QUERIES) + [v for v in INTEL_BOOT_VIEWS if v not in INTEL_WARM_QUERIES]
# A warmed answer must outlive the gap to the next warm pass (the sleep plus the pass
# itself), or views with a short INTEL_TTL are cold again for most of every cycle.
INTEL_WARM_INTERVAL = 900
INTEL_WARM_MIN_TTL = 3 * 3600        # the panel moves once a scrape; a pass only fills what is missing or expired


# Computed answers outlive a restart: the warm loop writes each one here, and a fresh process loads
# them as "stale" so the first visit after a deploy is served at once (and rebuilt in the background)
# instead of waiting on a 1-2 minute cold compute (series, lm_skills, technologies, skill_trends).
INTEL_SNAPSHOT_MAX_AGE_H = 72     # never more than INTEL_STALE_MAX_AGE: a loaded snapshot older than that was never served
_SNAPSHOT_DDL = """CREATE TABLE IF NOT EXISTS intel_snapshots (
    cache_key TEXT PRIMARY KEY, payload JSONB NOT NULL, computed_at TIMESTAMPTZ NOT NULL DEFAULT now())"""


def _snapshot_save(conn, key: str, payload):
    try:
        with conn.cursor() as cur:
            cur.execute(_SNAPSHOT_DDL)
            cur.execute("INSERT INTO intel_snapshots (cache_key, payload, computed_at) VALUES (%s, %s, now()) "
                        "ON CONFLICT (cache_key) DO UPDATE SET payload = EXCLUDED.payload, computed_at = now()",
                        (key, json.dumps(payload, default=str)))
        conn.commit()
    except Exception as e:
        conn.rollback()
        log.warning("intel snapshot save: %s", e)


def load_intel_snapshots():
    """Seed the stale store from the table; returns how many answers were loaded."""
    if not db_pool:
        return 0
    conn = db_pool.getconn()
    n = 0
    try:
        with conn.cursor() as cur:
            cur.execute(_SNAPSHOT_DDL)
            cur.execute("SELECT cache_key, payload, EXTRACT(EPOCH FROM computed_at) FROM intel_snapshots "
                        "WHERE computed_at > now() - make_interval(hours => %s) ORDER BY computed_at LIMIT %s",
                        (INTEL_SNAPSHOT_MAX_AGE_H, INTEL_STALE_MAX))
            rows = cur.fetchall()
        conn.commit()
        with _intel_stale_lock:
            for key, payload, ts in rows:
                if key not in _intel_stale:
                    _intel_stale[key] = (payload, float(ts))
                    n += 1
    except Exception as e:
        conn.rollback()
        log.warning("intel snapshot load: %s", e)
    finally:
        db_pool.putconn(conn)
    return n


def _warm_intel_once():
    if not db_pool:
        return
    conn = db_pool.getconn()
    try:
        views = list(INTEL_WARM_QUERIES)
        views += [v for v in _intel_hot_views() if v not in views]
        for sub, q in views:
            try:
                key = intel_cache_key(sub, q)
                if get_cached_response(key) is not None:
                    continue                      # still fresh: recomputing it every pass was constant background load
                # one slot, so a warm pass leaves the other for whoever is waiting
                with _single_flight(key), INTEL_SLOTS:
                    payload = _intel_timed(conn, sub, q)
                    if payload is not None:
                        _intel_store(key, payload, max(INTEL_TTL[sub], INTEL_WARM_MIN_TTL))
                        _snapshot_save(conn, key, payload)
                conn.commit()
            except Exception as e:
                try:
                    conn.rollback()
                except Exception:
                    pass
                log.warning(f"intel warm {sub}: {e}")
    finally:
        db_pool.putconn(conn)


def _warm_intel_forever(interval=INTEL_WARM_INTERVAL, first_delay=60):
    try:
        log.info("intel snapshots loaded: %d", load_intel_snapshots())
    except Exception as e:
        log.warning("intel snapshots: %s", e)
    time.sleep(first_delay)
    while True:
        try:
            _warm_intel_once()
        except Exception as e:  # never let the warmer die
            log.warning(f"intel warmer: {e}")
        time.sleep(interval)


def _warm_public_caches_once():
    with _single_flight("stats_live"):
        payload, ok = _build_stats_live()
        if ok:
            set_cached_response("stats_live", payload, ttl_seconds=900)
    with _single_flight("taxonomy_payload"):
        set_cached_response("taxonomy_payload", _build_taxonomy_payload(), ttl_seconds=900)
    with _single_flight("landing_sample"):
        payload, ok = _build_landing_sample()
        if ok:
            set_cached_response("landing_sample", payload, ttl_seconds=3600)
    # The public hub indexes (/jobs, /map): built here after a restart, so the first crawler
    # or reel visitor never waits on a cold aggregation. Fresh ones return at once.
    if db_pool:
        job_hubs.get_index(db_pool)
        map_hubs.get_index(db_pool)
        import oauth_flow
        if not getattr(oauth_flow, "_STORE", None):
            oauth_flow.attach_store(db_pool)     # revoked tokens stay revoked across a deploy
        hiring_index.get_snapshot(db_pool)
        hiring_index.refresh_if_due(db_pool)   # once a day, after the low-traffic hour
        map_pins.get_index(db_pool, lambda c: guess_logo_domain(c, ""))


def _safe_warm():
    try:
        _warm_public_caches_once()
    except Exception as e:
        log.warning(f"initial cache warm: {e}")


def _warm_public_caches_forever(interval=240, first_delay=20):
    """Rebuild the two public payloads before they expire, so no visitor pays for a miss.
    Runs in-process (no HTTP), under the same single-flight lock the handlers use."""
    time.sleep(first_delay)
    while True:
        try:
            _warm_public_caches_once()
        except Exception as e:  # never let the warmer die
            log.warning(f"cache warmer: {e}")
        time.sleep(interval)


# The shell's one big inline <script> (~560KB of its ~740KB), served as its own file.
# Inline, every visit re-downloaded it inside the HTML (~150KB brotli), and the HTML can't
# be revalidated: Cloudflare drops ETags from uncached HTML on this zone. As a
# content-hashed file it is `immutable`: Cloudflare caches it at the edge and a browser
# keeps it until a deploy changes the hash. It stays a plain synchronous <script src> in
# the same position, so execution order is unchanged.
_APP_JS: dict = {}            # "app.<hash>.js" -> (raw bytes, gzip bytes)
APP_JS_MIN_BYTES = 50_000
_INLINE_SCRIPT_RE = re.compile(r"<script>(.*?)</script>", re.S)


_STYLE_BLOCK_RE = re.compile(r"(<style[^>]*>)(.*?)(</style>)", re.S)
_CSS_COMMENT_RE = re.compile(r"/\*.*?\*/", re.S)


def _strip_style_comments(html: str) -> str:
    """Drop CSS comments from the shell's inline <style> blocks before serving.

    The stylesheet carries long design-history comments (~54KB of its ~210KB) that every first
    visit downloaded inside the HTML. They stay in src/app.css for people; the browser never needs
    them. The stylesheet has no string containing "/*", which test_html_etag checks."""
    return _STYLE_BLOCK_RE.sub(lambda m: m.group(1) + _CSS_COMMENT_RE.sub("", m.group(2)) + m.group(3), html)


def _externalize_app_script(html: str) -> str:
    big = max(_INLINE_SCRIPT_RE.finditer(html), key=lambda m: len(m.group(1)), default=None)
    if big is None or len(big.group(1)) < APP_JS_MIN_BYTES:
        return html
    body = big.group(1).encode("utf-8")
    name = f"app.{hashlib.sha1(body).hexdigest()[:16]}.js"
    if name not in _APP_JS:
        _APP_JS[name] = (body, gzip.compress(body, compresslevel=9))
        # A long-lived process sees a few versions at most; keep the last handful so a
        # page loaded just before a template change can still fetch its script.
        for old in list(_APP_JS)[:-4]:
            _APP_JS.pop(old, None)
    _APP_JS["current"] = name
    return html[:big.start()] + f'<script src="/static/{name}"></script>' + html[big.end():]



# The interactive map's script, content-hashed like the app script so the edge keeps it forever.
_JOBMAP_JS: dict = {}


def _jobmap_asset() -> dict:
    """{"jobmap.<hash>.js": (raw, gzip), "current": name} - built on first use."""
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "jobmap.js"), "rb") as f:
            body = f.read()
    except OSError:
        return {}
    name = f"jobmap.{hashlib.sha1(body).hexdigest()[:16]}.js"
    if name not in _JOBMAP_JS:
        _JOBMAP_JS.clear()
        _JOBMAP_JS[name] = (body, gzip.compress(body, compresslevel=9))
    _JOBMAP_JS["current"] = name
    return _JOBMAP_JS


def jobmap_script_url() -> str:
    d = _jobmap_asset()
    return "/assets/" + d["current"] if d else ""

# --- feed build admission ------------------------------------------------------------------
# A client aborting a fetch does not stop the server. Onboarding asks for a fresh match
# count after every answer (debounced 400ms, the stale fetch aborted client-side), so a
# person answering at a normal pace left the server running every abandoned build to
# completion: measured on prod, 29 /api/jobs in two minutes from one onboarding session,
# 18 running at once, each slowed to 15-45s by the others (p95 38.6s). Two rules:
#   * latest wins per person: a newer build from the same owner cancels the older one's
#     running query (psycopg2 conn.cancel(), safe from another thread), and an older
#     build still queued never starts;
#   * at most FEED_BUILD_CONCURRENCY uncached builds at once. They are CPU-bound under one
#     GIL, so 18 at once all finish late; three at once finish in order.
FEED_BUILD_CONCURRENCY = int(os.getenv("FEED_BUILD_CONCURRENCY", "3"))
FEED_BUILD_WAIT_S = float(os.getenv("FEED_BUILD_WAIT_S", "45"))
_feed_slots = threading.BoundedSemaphore(FEED_BUILD_CONCURRENCY)
_feed_lock = threading.Lock()
_feed_gen: dict = {}       # owner -> newest generation
_feed_conn: dict = {}      # owner -> (generation, connection) currently building


_CHANGELOG = {"mtime": None, "data": {"schema": 1, "releases": []}}


def changelog_payload() -> dict:
    """The release notes the app shows, newest first. Re-read when the file changes (a deploy
    swaps it); an unreadable file is an empty list, never an error page."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "changelog.json")
    try:
        mt = os.path.getmtime(path)
        if _CHANGELOG["mtime"] != mt:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            # "Under the hood" is for CHANGELOG.md only; the app shows what a person can feel.
            _CHANGELOG["data"] = {"schema": 1, "releases": [{k: v for k, v in r.items() if k != "internal"}
                                                               for r in data.get("releases", [])]}
            _CHANGELOG["mtime"] = mt
    except Exception:
        pass
    return _CHANGELOG["data"]


class FeedSuperseded(Exception):
    """A newer feed request from the same owner replaced this one."""


class FeedBusy(Exception):
    """No build slot freed up in time."""


class _feed_build:
    def __init__(self, owner, conn):
        self.owner, self.conn, self.gen, self.slot = owner, conn, 0, False

    def _stale(self):
        return self.owner and _feed_gen.get(self.owner) != self.gen

    def __enter__(self):
        if self.owner:
            with _feed_lock:
                self.gen = _feed_gen.get(self.owner, 0) + 1
                _feed_gen[self.owner] = self.gen
                running = _feed_conn.get(self.owner)
                # Keep the map bounded: owners with nothing running are just counters.
                if len(_feed_gen) > 20000:
                    for k in [k for k in _feed_gen if k not in _feed_conn][:10000]:
                        _feed_gen.pop(k, None)
                    _feed_gen[self.owner] = self.gen
            if running:
                try:
                    running[1].cancel()
                except Exception:
                    pass
        if not _feed_slots.acquire(timeout=FEED_BUILD_WAIT_S):
            raise FeedBusy()
        self.slot = True
        if self._stale():
            raise FeedSuperseded()
        if self.owner:
            with _feed_lock:
                _feed_conn[self.owner] = (self.gen, self.conn)
        return self

    def __exit__(self, exc_type, exc, tb):
        if self.owner:
            with _feed_lock:
                if _feed_conn.get(self.owner, (None,))[0] == self.gen:
                    _feed_conn.pop(self.owner, None)
        if self.slot:
            _feed_slots.release()
        # A query cancelled because a newer request superseded it is not an error.
        if exc_type is not None and isinstance(exc, psycopg2.errors.QueryCanceled) and self._stale():
            raise FeedSuperseded() from exc
        return False


def get_dashboard_html() -> str:
    cached = get_cached_response("dashboard_html", ttl_seconds=60)
    if cached:
        return cached
    if DASHBOARD_HTML_FILE.exists():
        html = DASHBOARD_HTML_FILE.read_text(encoding="utf-8")
        # PostHog's project key is public (it only allows writes), but it is still
        # deployment configuration, not source - a repo-committed key would follow a fork
        # into someone else's analytics. Substituted here so the template stays a static
        # file, and left as the literal placeholder when unset, which is what the
        # template's PH_ON check tests for: no key, no third-party script at all.
        html = (html.replace("__POSTHOG_KEY__", POSTHOG_KEY)
                    .replace("__POSTHOG_HOST__", POSTHOG_HOST)) if POSTHOG_KEY else html
        html = (html.replace("__CLERK_PUBLISHABLE_KEY__", CLERK_PUBLISHABLE_KEY)
                    .replace("__CLERK_FRONTEND_API__", CLERK_FRONTEND_API)
                    .replace("__PUBLIC_BASE_URL__", PUBLIC_BASE_URL))
        html = _externalize_app_script(_strip_style_comments(html))
        set_cached_response("dashboard_html", html, ttl_seconds=60)
        return html
    return "<h1>PotentiallyEmployed Dashboard Loading...</h1>"

# Initialize Connection Pool
class _LeakProofPool:
    """The pool, plus a guarantee that a request thread cannot walk off with a connection.

    Nearly every handler here borrows with `conn = db_pool.getconn()` and returns it with
    a `db_pool.putconn(conn)` placed *after* the work, inside the same `try`. Any
    exception in between - a DB error, a bad input, a bug - skips the putconn and the
    connection is gone for good. `maxconn` is 30, so thirty such exceptions over the
    process's whole lifetime permanently wedge the site with "connection pool exhausted",
    and psycopg2's pool raises that rather than queueing. Low traffic hides it (production
    sits at 4 connections); a launch spike is exactly when exceptions get common.

    Rather than restructure 31 call sites into try/finally - a large, risky diff for a
    latent bug - this tracks what each thread borrowed and hands it back when the request
    ends. ThreadingHTTPServer gives one thread per request, so "end of request" is a real
    boundary. Call sites keep working unchanged; a leaked connection now costs one
    request, not the pool.
    """

    def __init__(self, pool):
        self._pool = pool
        self._local = threading.local()

    def _borrowed(self):
        got = getattr(self._local, "conns", None)
        if got is None:
            got = set()
            self._local.conns = got
        return got

    def getconn(self, *a, **kw):
        # psycopg2's pool raises PoolError the instant all maxconn are out instead of
        # waiting - and ThreadingHTTPServer starts a thread per request with no cap, so
        # a burst of slow feed requests turned into 500s for everyone after the 30th.
        # Wait briefly for one to come back; only then give up.
        deadline = time.time() + 10
        while True:
            try:
                conn = self._pool.getconn(*a, **kw)
                # A Postgres restart leaves every pooled connection dead while `closed`
                # still reads 0, and each one then failed a user's request before being
                # discarded (measured: ~2 minutes of /api/jobs errors after one restart).
                # The server sends a termination notice before closing, so poll() - a
                # local read, no round trip - raises on exactly those.
                poll = getattr(conn, "poll", None)
                if poll and getattr(conn, "closed", 0) == 0:
                    try:
                        poll()
                    except Exception:
                        try:
                            conn.close()
                        except Exception:
                            pass
                if getattr(conn, "closed", 0) != 0:
                    try:
                        self._pool.putconn(conn, close=True)
                    except Exception:
                        pass
                    continue
                break
            except pool.PoolError:
                if time.time() >= deadline:
                    raise
                time.sleep(0.05)
        self._borrowed().add(conn)
        return conn

    def putconn(self, conn, *a, **kw):
        self._borrowed().discard(conn)
        return self._pool.putconn(conn, *a, **kw)

    def release_thread(self):
        """Return anything this thread still holds. Safe to call when it holds nothing."""
        held = self._borrowed()
        if not held:
            return 0
        n = 0
        for conn in list(held):
            try:
                # A connection abandoned mid-exception may be in a failed transaction;
                # rolling back before returning it keeps the next borrower from
                # inheriting "current transaction is aborted".
                if not conn.closed:
                    conn.rollback()
                self._pool.putconn(conn)
                n += 1
            except Exception:
                try:
                    self._pool.putconn(conn, close=True)
                except Exception:
                    pass
        held.clear()
        return n

    def __getattr__(self, name):
        return getattr(self._pool, name)


# Retried, because failing here is permanent: db_pool stays None for the life of the
# process and every route guards on `if not db_pool`, so the site comes up serving
# nothing from the database and never recovers without a restart nobody knows to do -
# `GET /` still answers 200, which is exactly what the deploy smoke test checks.
#
# The way it actually happens is a race, not an outage: the host reboots, Postgres and
# this container start together, and Postgres answers "the database system is starting
# up" for a few seconds. Waiting that out costs a minute at worst; not waiting costs
# the whole service until someone notices.
DB_POOL_MIN = int(os.getenv("DB_POOL_MIN", "4"))
DB_POOL_MAX = int(os.getenv("DB_POOL_MAX", "75"))
SKIP_DB_POOL = os.getenv("SKIP_DB_POOL", "").lower() in ("true", "1", "yes")
DB_POOL_RETRIES = 0 if SKIP_DB_POOL else int(os.getenv("DB_POOL_RETRIES", "1" if os.getenv("TESTING") else "12"))
db_pool = None


def init_pool(retries: Optional[int] = None, min_conn: Optional[int] = None, max_conn: Optional[int] = None,
              quiet: bool = False):
    """Initializes or returns the database connection pool. Supports testing and fast recovery.

    quiet=True logs a final failure at DEBUG: the background recovery loop calls this every
    few seconds during an outage and would otherwise file an error event each time."""
    global db_pool
    if db_pool is not None:
        return db_pool
    _min = min_conn or DB_POOL_MIN
    _max = max_conn or DB_POOL_MAX
    _retries = DB_POOL_RETRIES if retries is None else retries
    for _attempt in range(_retries):
        try:
            db_pool = _LeakProofPool(psycopg2.pool.ThreadedConnectionPool(_min, _max, DB_DSN))
            return db_pool
        except Exception as e:
            if _attempt == _retries - 1:
                (log.debug if quiet else log.error)(
                    f"Failed to initialize DB connection pool after {_retries} attempts: {e}")
            else:
                log.warning(f"DB pool not ready ({e}); retrying in 5s [{_attempt + 1}/{_retries}]")
                time.sleep(5)
    return None


if not SKIP_DB_POOL:
    init_pool()

# Initialize DB Schema & High-Scale Indexes
def _schema_fingerprint() -> str:
    """Hash of everything init_db_schema() would apply. Unchanged since the last
    successful run means there is nothing to apply."""
    import inspect
    import entities as _entities
    from intel import SETTINGS_SCHEMA_SQL
    parts = [inspect.getsource(init_db_schema), JOBS_FULL_SCHEMA_SQL, JOBS_TRGM_SQL,
             risk_engine.RISK_TABLES_SQL, device_manager.SCHEMA_SQL, _entities.SCHEMA_SQL,
             orgs.SCHEMA_SQL, employer_pilot.SCHEMA_SQL, api_keys.SCHEMA_SQL, company_alerts.SCHEMA_SQL,
             company_alerts.NOTICES_SQL, coverage_requests.SCHEMA_SQL, SETTINGS_SCHEMA_SQL,
             apply_tracking.SCHEMA_SQL, ADMIN_EMAIL, ADMIN_PASSWORD_HASH]
    return hashlib.sha256("\x00".join(parts).encode("utf-8")).hexdigest()


def init_db_schema():
    if not db_pool:
        return
    conn = None
    try:
        conn = db_pool.getconn()
        # Skip it all when nothing changed. Every statement below is IF NOT EXISTS, but
        # ALTER TABLE ... ADD COLUMN IF NOT EXISTS takes ACCESS EXCLUSIVE on the table
        # before it checks, so on every boot the dashboard queued behind the scrape's open
        # transactions on `jobs` while holding up every read behind it: measured 89s of
        # schema init, i.e. 89s of 502s on every deploy. The fingerprint covers the SQL
        # and this function's own source, so any schema change still applies.
        fingerprint = None
        try:
            fingerprint = _schema_fingerprint()
            with conn.cursor() as cur:
                cur.execute("CREATE TABLE IF NOT EXISTS schema_meta (key TEXT PRIMARY KEY, value TEXT,"
                            " updated_at TIMESTAMPTZ DEFAULT NOW())")
                cur.execute("SELECT value FROM schema_meta WHERE key = 'dashboard_schema'")
                row = cur.fetchone()
            conn.commit()
            if row and row[0] == fingerprint and not os.getenv("FORCE_SCHEMA_INIT"):
                log.info("Database schema unchanged since last boot; skipped DDL.")
                return
        except Exception as e:
            conn.rollback()
            log.warning("schema fingerprint check failed (%s); applying schema", e)
        with conn.cursor() as cur:
            # jobs table shape is shared with scraper.py via db_schema.py - see that
            # file's docstring for why (this and scraper.py's copy had already drifted:
            # different types/defaults for the same columns, whichever ran first won).
            cur.execute(JOBS_FULL_SCHEMA_SQL)
            # Separate statement, separate failure domain: CREATE EXTENSION is
            # superuser-only on many managed instances, and folding it into the block
            # above would abort the whole schema - jobs table included - on a permission
            # error. Losing it costs search speed, nothing else.
            # Risk/device tables, then the device-authorisation columns on top. Their
            # own execute() and their own except: device_profiles belongs to
            # risk_engine, so on a fresh database it does not exist when this block
            # starts, and an ALTER against a missing table inside the main statement
            # aborts everything before it - which is how a device-limit change deleted
            # the users table in CI.
            try:
                cur.execute(risk_engine.RISK_TABLES_SQL)
                cur.execute(device_manager.SCHEMA_SQL)
                # Entity resolution cache. Created here so a fresh deployment has it
                # before anything tries to read a ticker, rather than only after the
                # first maintenance run.
                import entities as _entities
                cur.execute(_entities.SCHEMA_SQL)
                cur.execute(orgs.SCHEMA_SQL)
                cur.execute(employer_pilot.SCHEMA_SQL)
                cur.execute(api_keys.SCHEMA_SQL)
                cur.execute(company_alerts.SCHEMA_SQL)
                cur.execute(company_alerts.NOTICES_SQL)
            except Exception as e:
                conn.rollback()
                log.warning("device/risk schema not applied (%s)", e)
            # Apply clicks and per-day feed sizes (apply_tracking.py). Own failure domain:
            # losing these costs analytics, never the feed.
            try:
                cur.execute(apply_tracking.SCHEMA_SQL)
                cur.execute(coverage_requests.SCHEMA_SQL)
            except Exception as e:
                conn.rollback()
                log.warning("apply tracking schema not applied (%s)", e)

            try:
                cur.execute(JOBS_TRGM_SQL)
            except Exception as e:
                conn.rollback()
                log.warning("pg_trgm search indexes unavailable (%s) - text search will "
                            "fall back to sequential scans", e)
            # Create settings before the browser can issue concurrent reads and writes.
            from intel import SETTINGS_SCHEMA_SQL
            cur.execute(SETTINGS_SCHEMA_SQL)
            cur.execute("""
                CREATE TABLE IF NOT EXISTS users (
                    id SERIAL PRIMARY KEY,
                    clerk_id TEXT UNIQUE NOT NULL,
                    email TEXT,
                    name TEXT,
                    is_pro BOOLEAN DEFAULT FALSE,
                    referral_code TEXT UNIQUE,
                    resume_text TEXT,
                    created_at TIMESTAMPTZ DEFAULT NOW()
                );

                ALTER TABLE users ADD COLUMN IF NOT EXISTS referral_code TEXT UNIQUE;
                ALTER TABLE users ADD COLUMN IF NOT EXISTS resume_text TEXT;
                -- When the person accepted the privacy notice, and which version (DPDP consent record).
                ALTER TABLE users ADD COLUMN IF NOT EXISTS consent_version TEXT;
                ALTER TABLE users ADD COLUMN IF NOT EXISTS consent_at TIMESTAMPTZ;
                ALTER TABLE users ADD COLUMN IF NOT EXISTS is_suspended BOOLEAN DEFAULT FALSE;
                ALTER TABLE users ADD COLUMN IF NOT EXISTS suspension_reason TEXT;
                ALTER TABLE users ADD COLUMN IF NOT EXISTS warning_message TEXT;
                -- NULL = a suspension has no end date, i.e. a ban. A real timestamp is a
                -- temporary suspension that lifts itself. Same "no permanent action
                -- without a human choosing it explicitly" shape as risk_engine's
                -- deny-registry expiry, deliberately: an admin who forgets to set a
                -- duration bans by default, which is the safer accident to make.
                ALTER TABLE users ADD COLUMN IF NOT EXISTS suspended_until TIMESTAMPTZ;
                ALTER TABLE users ADD COLUMN IF NOT EXISTS suspended_at TIMESTAMPTZ;
                ALTER TABLE users ADD COLUMN IF NOT EXISTS appeal_text TEXT;
                ALTER TABLE users ADD COLUMN IF NOT EXISTS appeal_submitted_at TIMESTAMPTZ;
                ALTER TABLE users ADD COLUMN IF NOT EXISTS password_hash TEXT;
                ALTER TABLE users ADD COLUMN IF NOT EXISTS plan_tier TEXT DEFAULT 'free';
                -- Platform role: member | analyst | admin. The first piece of real RBAC.
                --
                -- ADMIN_EMAIL existed already but was consulted in exactly one place -
                -- HTTP Basic Auth on /admin - and nowhere in the Clerk-authenticated app.
                -- So signing in as the platform owner produced an ordinary free consumer
                -- account: no admin recognition, no intelligence view, and the onboarding
                -- wizard, because a brand-new account legitimately has no profile. That was
                -- reported as "I signed in and got sent to onboarding instead of admin".
                --
                -- Roles are checked SERVER-side on every request that depends on them. A
                -- role held only in the browser is a suggestion, not an authorisation.
                ALTER TABLE users ADD COLUMN IF NOT EXISTS platform_role TEXT DEFAULT 'member';
                CREATE INDEX IF NOT EXISTS idx_users_platform_role ON users (platform_role)
                    WHERE platform_role <> 'member';
                ALTER TABLE users ADD COLUMN IF NOT EXISTS coins INT DEFAULT 0;
                ALTER TABLE users ADD COLUMN IF NOT EXISTS friends_joined INT DEFAULT 0;
                ALTER TABLE users ADD COLUMN IF NOT EXISTS referred_by_code TEXT;
                UPDATE users SET referral_code = 'ref_' || substr(md5(random()::text || id::text), 1, 8) WHERE referral_code IS NULL;
                -- Rows are created from several places (Clerk webhook, sign-in, onboarding,
                -- checkout). A column default means none of them can ever create a code-less user.
                ALTER TABLE users ALTER COLUMN referral_code SET DEFAULT
                    ('ref_' || substr(md5(random()::text || clock_timestamp()::text), 1, 8));
                -- This person's OWN price band (dodo_payments.PRICE_BANDS key), captured
                -- at onboarding completion - the one authenticated request nearly every
                -- account makes early - so that if they later refer someone who pays, the
                -- coin reward can be converted into the currency THEY see pricing in,
                -- not the referred person's. NULL until then; grant_referral_reward()
                -- treats NULL as 'high' (USD), the same "guess too little, not too much"
                -- default resolve_price_band() already uses.
                ALTER TABLE users ADD COLUMN IF NOT EXISTS price_band TEXT;
                -- One person, more than one Clerk identity. Clerk creates a second user
                -- when a social sign-in isn't linked to an existing verified email, and
                -- each one otherwise carries its own preferences, onboarding and plan -
                -- so someone who paid on one is on the free tier on the other. A merged
                -- row points at the canonical one and everything follows the link rather
                -- than the rows being deleted: the old clerk_id keeps working, which
                -- matters because Dodo's subscription metadata still names it.
                ALTER TABLE users ADD COLUMN IF NOT EXISTS merged_into INT;
                CREATE INDEX IF NOT EXISTS idx_users_merged_into ON users (merged_into);
                CREATE INDEX IF NOT EXISTS idx_users_email_lower ON users (LOWER(email));
                -- The email Clerk has VERIFIED for this identity. Written only from a
                -- signed Clerk webhook or Clerk's Backend API - never from a request body.
                -- `email` above stays as a display/contact field the browser supplies,
                -- and must never decide anything: it was once the input to admin
                -- promotion, account merging and org-seat binding, which let any
                -- signed-in user claim the owner's address and become admin.
                ALTER TABLE users ADD COLUMN IF NOT EXISTS verified_email TEXT;
                CREATE INDEX IF NOT EXISTS idx_users_verified_email ON users (LOWER(verified_email));
                -- Which Dodo subscription is THE subscription for this account. Events for
                -- any other subscription id are not allowed to move the tier: a stray
                -- duplicate subscription renewing or cancelling used to overwrite the plan
                -- the person was actually paying for.
                ALTER TABLE users ADD COLUMN IF NOT EXISTS dodo_customer_id TEXT;
                ALTER TABLE users ADD COLUMN IF NOT EXISTS dodo_subscription_id TEXT;

                CREATE INDEX IF NOT EXISTS idx_users_clerk_id ON users (clerk_id);

                CREATE TABLE IF NOT EXISTS active_sessions (
                    id SERIAL PRIMARY KEY,
                    user_id INT REFERENCES users(id) ON DELETE CASCADE,
                    device_fingerprint TEXT NOT NULL,
                    ip_address TEXT,
                    user_agent TEXT,
                    last_active_at TIMESTAMPTZ DEFAULT NOW(),
                    UNIQUE(user_id, device_fingerprint)
                );

                CREATE TABLE IF NOT EXISTS user_preferences (
                    user_id INT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
                    preferred_domain TEXT DEFAULT 'tech',
                    preferred_tracks TEXT[],
                    location_scope TEXT DEFAULT 'all',
                    role_types TEXT[],
                    seniority_stage TEXT DEFAULT 'undergrad',
                    grad_year INT,
                    education_level TEXT,
                    education_status TEXT,
                    clearance_status TEXT,
                    requires_sponsorship BOOLEAN DEFAULT FALSE,
                    open_to_relocation BOOLEAN DEFAULT FALSE,
                    target_salary_min INT,
                    company_size_pref TEXT,
                    employment_type TEXT,
                    certifications TEXT[],
                    telegram_chat_id TEXT,
                    telegram_bot_token TEXT,
                    telegram_enabled BOOLEAN DEFAULT FALSE,
                    onboarding_completed BOOLEAN DEFAULT FALSE
                );

                ALTER TABLE user_preferences ADD COLUMN IF NOT EXISTS status TEXT DEFAULT 'Student';
                ALTER TABLE user_preferences ADD COLUMN IF NOT EXISTS college TEXT;
                ALTER TABLE user_preferences ADD COLUMN IF NOT EXISTS branch TEXT;
                ALTER TABLE user_preferences ADD COLUMN IF NOT EXISTS cgpa NUMERIC(4,2) DEFAULT 7.5;
                ALTER TABLE user_preferences ADD COLUMN IF NOT EXISTS exp_min INT DEFAULT 0;
                ALTER TABLE user_preferences ADD COLUMN IF NOT EXISTS exp_max INT DEFAULT 3;
                ALTER TABLE user_preferences ADD COLUMN IF NOT EXISTS skills TEXT[] DEFAULT '{}';
                ALTER TABLE user_preferences ADD COLUMN IF NOT EXISTS fields TEXT[] DEFAULT '{}';
                ALTER TABLE user_preferences ADD COLUMN IF NOT EXISTS cities TEXT[] DEFAULT '{}';
                ALTER TABLE user_preferences ADD COLUMN IF NOT EXISTS modes TEXT[] DEFAULT '{}';
                ALTER TABLE user_preferences ADD COLUMN IF NOT EXISTS kinds TEXT[] DEFAULT '{}';
                ALTER TABLE user_preferences ADD COLUMN IF NOT EXISTS pay_min INT DEFAULT 0;
                ALTER TABLE user_preferences ADD COLUMN IF NOT EXISTS pay_max INT DEFAULT 1000;
                ALTER TABLE user_preferences ADD COLUMN IF NOT EXISTS onboarding_completed BOOLEAN DEFAULT FALSE;
                -- Everything above CREATE TABLE that isn't also mirrored as an ALTER is
                -- unreachable on any database whose user_preferences predates that column:
                -- CREATE TABLE IF NOT EXISTS is a no-op on an existing table, so a column
                -- added only to the CREATE block never lands. That is exactly what happened
                -- to the telegram_* columns - declared, never created, so the alerts feature
                -- failed with "column telegram_chat_id does not exist" on every existing
                -- deployment. Mirror every column here; ADD COLUMN IF NOT EXISTS is
                -- idempotent and cheap.
                ALTER TABLE user_preferences ADD COLUMN IF NOT EXISTS telegram_chat_id TEXT;
                ALTER TABLE user_preferences ADD COLUMN IF NOT EXISTS telegram_bot_token TEXT;
                ALTER TABLE user_preferences ADD COLUMN IF NOT EXISTS telegram_enabled BOOLEAN DEFAULT FALSE;
                -- Feed layout ("scroll" | "pages") and page size, chosen on the Profile tab.
                -- Kept on the account so it follows the person to every device.
                ALTER TABLE user_preferences ADD COLUMN IF NOT EXISTS feed_layout TEXT;
                ALTER TABLE user_preferences ADD COLUMN IF NOT EXISTS feed_page_size INTEGER;
                ALTER TABLE user_preferences ADD COLUMN IF NOT EXISTS preferred_domain TEXT DEFAULT 'tech';
                ALTER TABLE user_preferences ADD COLUMN IF NOT EXISTS preferred_tracks TEXT[];
                ALTER TABLE user_preferences ADD COLUMN IF NOT EXISTS location_scope TEXT DEFAULT 'all';
                ALTER TABLE user_preferences ADD COLUMN IF NOT EXISTS role_types TEXT[];
                ALTER TABLE user_preferences ADD COLUMN IF NOT EXISTS seniority_stage TEXT DEFAULT 'undergrad';
                ALTER TABLE user_preferences ADD COLUMN IF NOT EXISTS grad_year INT;
                ALTER TABLE user_preferences ADD COLUMN IF NOT EXISTS education_level TEXT;
                ALTER TABLE user_preferences ADD COLUMN IF NOT EXISTS education_status TEXT;
                ALTER TABLE user_preferences ADD COLUMN IF NOT EXISTS clearance_status TEXT;
                ALTER TABLE user_preferences ADD COLUMN IF NOT EXISTS requires_sponsorship BOOLEAN DEFAULT FALSE;
                ALTER TABLE user_preferences ADD COLUMN IF NOT EXISTS open_to_relocation BOOLEAN DEFAULT FALSE;
                ALTER TABLE user_preferences ADD COLUMN IF NOT EXISTS target_salary_min INT;
                ALTER TABLE user_preferences ADD COLUMN IF NOT EXISTS company_size_pref TEXT;
                ALTER TABLE user_preferences ADD COLUMN IF NOT EXISTS employment_type TEXT;
                ALTER TABLE user_preferences ADD COLUMN IF NOT EXISTS certifications TEXT[];
                -- The rebuilt onboarding's axes. Every one of these is a long-lived fact
                -- about the person rather than a momentary filter, which is why they live
                -- on the profile and are applied to every request.
                --
                -- 'in_college' | 'professional'. Decides which questions get asked at all
                -- (a student is never shown a YOE slider full of senior roles) and which
                -- employment types are offered.
                ALTER TABLE user_preferences ADD COLUMN IF NOT EXISTS stage TEXT;
                ALTER TABLE user_preferences ADD COLUMN IF NOT EXISTS field_of_study TEXT;
                ALTER TABLE user_preferences ADD COLUMN IF NOT EXISTS grad_month INT;
                -- taxonomy.py category paths ("engineering/software/backend"). Stored as
                -- paths, not ids, so a parent selection is a prefix and reaches children.
                ALTER TABLE user_preferences ADD COLUMN IF NOT EXISTS categories TEXT[];
                -- {"us": ["citizen"], "in": ["citizen"]} - country -> the statuses held.
                -- jsonb because the value is a map, and because the visa vocabulary is
                -- per-country and will keep changing.
                ALTER TABLE user_preferences ADD COLUMN IF NOT EXISTS work_auth JSONB;
                ALTER TABLE user_preferences ADD COLUMN IF NOT EXISTS location_countries TEXT[];
                ALTER TABLE user_preferences ADD COLUMN IF NOT EXISTS employment_types TEXT[];
                -- 'ic' | 'manager'. Only asked once there is enough experience for the
                -- question to mean anything.
                ALTER TABLE user_preferences ADD COLUMN IF NOT EXISTS leadership_track TEXT;
                -- How this person said they would take a role somewhere they are
                -- not authorised to work: authorized / sponsored / borderless, any
                -- combination. Stored rather than re-derived from
                -- location_countries on every load, because deriving it is exactly
                -- the inference the onboarding step exists to replace: 'they picked
                -- Germany, so they must want a visa' is wrong for everyone who
                -- meant a remote contract instead.
                ALTER TABLE user_preferences ADD COLUMN IF NOT EXISTS eligibility_routes TEXT[];

                CREATE TABLE IF NOT EXISTS referrals (
                    id SERIAL PRIMARY KEY,
                    referrer_user_id INT REFERENCES users(id),
                    referred_user_id INT REFERENCES users(id),
                    referral_code TEXT NOT NULL,
                    converted_pro BOOLEAN DEFAULT FALSE,
                    created_at TIMESTAMPTZ DEFAULT NOW()
                );

                -- The real referral-coin ledger. `referrals` above predates this feature
                -- and nothing ever inserted into it (grep confirms) - left as-is rather
                -- than repurposed, because renaming/altering a table a production deploy
                -- might already have rows in is a riskier diff than adding a new one.
                --
                -- referred_user_id is UNIQUE: that constraint IS the idempotency guard
                -- for "only ever grant once per referred user", not a check on
                -- users.coins beforehand - a webhook retry or Dodo redelivery just hits
                -- ON CONFLICT DO NOTHING instead of racing a read-then-write.
                CREATE TABLE IF NOT EXISTS referral_rewards (
                    id SERIAL PRIMARY KEY,
                    referrer_user_id INT NOT NULL REFERENCES users(id),
                    referred_user_id INT NOT NULL UNIQUE REFERENCES users(id),
                    referral_code TEXT NOT NULL,
                    -- Fixed reference value every grant is denominated from (₹200), kept
                    -- alongside the converted amount so the row stays auditable back to
                    -- a real value even if PRICE_BANDS' ratio changes later.
                    inr_reference_paise INT NOT NULL DEFAULT 20000,
                    price_band TEXT NOT NULL,
                    reward_currency TEXT NOT NULL,
                    reward_amount_minor INT NOT NULL,
                    coins_granted INT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'granted',
                    created_at TIMESTAMPTZ DEFAULT NOW(),
                    reversed_at TIMESTAMPTZ,
                    reversed_by TEXT
                );
                CREATE INDEX IF NOT EXISTS idx_referral_rewards_referrer
                    ON referral_rewards (referrer_user_id);
                -- The free tier's ten roles per visitor, across every surface (free_reveals.py).
                CREATE TABLE IF NOT EXISTS free_reveals (
                    visitor TEXT NOT NULL,
                    job_id BIGINT NOT NULL,
                    first_seen TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                    PRIMARY KEY (visitor, job_id)
                );
                CREATE INDEX IF NOT EXISTS idx_free_reveals_seen ON free_reveals (first_seen);
                -- Coins reserved at checkout and spent when the payment lands. 'pending' rows
                -- hold coins for referral_coins.RESERVATION_MINUTES; the webhook flips one to
                -- 'redeemed' exactly once (the WHERE status='pending' is the idempotency guard).
                CREATE TABLE IF NOT EXISTS coin_redemptions (
                    code TEXT PRIMARY KEY,
                    user_id INT NOT NULL REFERENCES users(id),
                    coins INT NOT NULL,
                    bp INT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending',
                    created_at TIMESTAMPTZ DEFAULT NOW(),
                    redeemed_at TIMESTAMPTZ
                );
                CREATE INDEX IF NOT EXISTS idx_coin_redemptions_user ON coin_redemptions (user_id, status);
                ALTER TABLE referral_rewards ADD COLUMN IF NOT EXISTS paid_at TIMESTAMPTZ;
                ALTER TABLE referral_rewards ADD COLUMN IF NOT EXISTS paid_by TEXT;
                CREATE TABLE IF NOT EXISTS referral_payout_details (
                    user_id INTEGER PRIMARY KEY REFERENCES users(id),
                    country TEXT NOT NULL,
                    method TEXT NOT NULL,
                    currency TEXT NOT NULL,
                    upi_id TEXT,
                    paypal_email TEXT,
                    account_holder TEXT,
                    bank_name TEXT,
                    swift_bic TEXT,
                    iban TEXT,
                    account_number TEXT,
                    routing TEXT,
                    bank_country TEXT,
                    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                );

                CREATE TABLE IF NOT EXISTS subscriptions (
                    id SERIAL PRIMARY KEY,
                    user_id INT REFERENCES users(id),
                    razorpay_order_id TEXT,
                    razorpay_payment_id TEXT,
                    amount INT,
                    status TEXT,
                    created_at TIMESTAMPTZ DEFAULT NOW()
                );

                CREATE TABLE IF NOT EXISTS feedback_ideas (
                    id SERIAL PRIMARY KEY,
                    title TEXT NOT NULL,
                    description TEXT,
                    tag TEXT DEFAULT 'Feature request',
                    upvotes INT DEFAULT 1,
                    downvotes INT DEFAULT 0,
                    created_at TIMESTAMPTZ DEFAULT NOW()
                );

                -- Who voted for what. Without this, /api/feedback/vote was a bare
                -- "upvotes = upvotes + 1" and /api/feedback returned a hardcoded v:0,
                -- so the board counted clicks rather than people: your vote was
                -- forgotten on reload, un-voting in the UI never reached the server,
                -- and one person could run a feature to the top of the roadmap by
                -- holding down a key. The primary key is what makes a vote idempotent.
                -- The counts stay on feedback_ideas rather than being derived from
                -- this table, because the seeded ideas carry numbers that predate it.
                CREATE TABLE IF NOT EXISTS feedback_votes (
                    idea_id INT NOT NULL REFERENCES feedback_ideas(id) ON DELETE CASCADE,
                    clerk_id TEXT NOT NULL,
                    direction SMALLINT NOT NULL,
                    created_at TIMESTAMPTZ DEFAULT NOW(),
                    PRIMARY KEY (idea_id, clerk_id)
                );

                -- One row per (step, option), incremented every time a real user picks that
                -- option during onboarding. Backs "sort onboarding cards by popularity" -
                -- the whole point is showing the options most people actually pick first, so
                -- a fresh cold-start table (every count 0) has to leave the original order
                -- alone rather than reshuffling on a coin flip; see the tie-break in
                -- taxonomy.sort_by_popularity.
                CREATE TABLE IF NOT EXISTS onboarding_option_clicks (
                    step TEXT NOT NULL,
                    option_key TEXT NOT NULL,
                    clicks BIGINT NOT NULL DEFAULT 0,
                    PRIMARY KEY (step, option_key)
                );

                -- One row per write to user_preferences, holding the whole new value.
                -- Exists because "did something reset my profile?" was unanswerable: the
                -- row in Postgres was intact, the access log holds only a URL and a
                -- status code, and nothing could distinguish "the client displayed
                -- defaults" from "something wrote defaults and something else restored
                -- them". A URL is not a diff.
                --
                -- Append-only, and the snapshot is jsonb so it survives the next column
                -- being added to user_preferences without this table needing to know.
                CREATE TABLE IF NOT EXISTS user_preference_audit (
                    id BIGSERIAL PRIMARY KEY,
                    user_id INTEGER NOT NULL,
                    written_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                    source TEXT NOT NULL,
                    client_ip TEXT,
                    user_agent TEXT,
                    snapshot JSONB NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_pref_audit_user
                    ON user_preference_audit (user_id, written_at DESC);

                CREATE TABLE IF NOT EXISTS admin_users (
                    id SERIAL PRIMARY KEY,
                    email TEXT UNIQUE NOT NULL,
                    password_hash TEXT NOT NULL,
                    created_at TIMESTAMPTZ DEFAULT NOW()
                );

                -- Support tickets. `email`/`phone` are what THIS ticket should be
                -- reached at, deliberately separate from the account's own email -
                -- someone locked out of their account, or asking on a colleague's
                -- behalf, still needs a place to be answered. `clerk_id` is nullable so
                -- an unauthenticated visitor can still raise one (e.g. "I can't sign
                -- in"), the one case that would otherwise have no route to support at
                -- all.
                CREATE TABLE IF NOT EXISTS support_tickets (
                    id SERIAL PRIMARY KEY,
                    clerk_id TEXT,
                    email TEXT NOT NULL,
                    phone TEXT,
                    subject TEXT NOT NULL,
                    message TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'open',
                    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                );
                CREATE INDEX IF NOT EXISTS idx_tickets_clerk ON support_tickets (clerk_id)
                    WHERE clerk_id IS NOT NULL;
                CREATE INDEX IF NOT EXISTS idx_tickets_status_updated
                    ON support_tickets (status, updated_at DESC);

                -- A real thread, not a single "admin response" column. A ticket that
                -- needs a follow-up question either from support or from the user would
                -- otherwise overwrite the previous message with no record either side
                -- ever said the first thing.
                CREATE TABLE IF NOT EXISTS support_ticket_replies (
                    id SERIAL PRIMARY KEY,
                    ticket_id INTEGER NOT NULL REFERENCES support_tickets(id) ON DELETE CASCADE,
                    author TEXT NOT NULL,       -- 'user' | 'admin'
                    author_label TEXT,           -- who on the support side replied, for the user's view
                    message TEXT NOT NULL,
                    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                );
                CREATE INDEX IF NOT EXISTS idx_ticket_replies_ticket
                    ON support_ticket_replies (ticket_id, created_at);

                -- Saved AND applied roles, one table: "Save" alone is status='saved',
                -- clicking Apply moves it to 'applied' automatically, and the user can
                -- walk it forward through a real interview pipeline afterward. `history`
                -- is a JSONB array of {status, remarks, at} - a full second table per
                -- status change would be more "correct" relationally, but a handful of
                -- stages per application over a job search's lifetime is exactly the
                -- shape jsonb already handles elsewhere here (tech_stack, certifications)
                -- for the same reason: it's read as one unit (the whole timeline for one
                -- card) far more often than it's queried by an individual stage.
                -- UNIQUE(user_id, job_id): one tracked state per person per role, so
                -- re-clicking Apply on an already-tracked role updates it rather than
                -- duplicating it.
                CREATE TABLE IF NOT EXISTS user_job_applications (
                    id SERIAL PRIMARY KEY,
                    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    job_id INTEGER NOT NULL,
                    status TEXT NOT NULL DEFAULT 'saved',
                    history JSONB NOT NULL DEFAULT '[]'::jsonb,
                    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                    UNIQUE(user_id, job_id)
                );
                CREATE INDEX IF NOT EXISTS idx_applications_user
                    ON user_job_applications (user_id, updated_at DESC);

                CREATE TABLE IF NOT EXISTS reported_roles (
                    id SERIAL PRIMARY KEY,
                    job_id INTEGER NOT NULL,
                    role_title TEXT NOT NULL,
                    company TEXT NOT NULL,
                    url TEXT NOT NULL DEFAULT '',
                    reason TEXT NOT NULL,
                    reason_label TEXT NOT NULL DEFAULT '',
                    suggested_tags TEXT NOT NULL DEFAULT '',
                    notes TEXT NOT NULL DEFAULT '',
                    reporter_clerk_id TEXT NOT NULL DEFAULT '',
                    reporter_email TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'pending',
                    action_taken TEXT NOT NULL DEFAULT '',
                    action_notes TEXT NOT NULL DEFAULT '',
                    actioned_at TIMESTAMPTZ,
                    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                );
                CREATE INDEX IF NOT EXISTS idx_reported_roles_status
                    ON reported_roles (status, created_at DESC);

                CREATE TABLE IF NOT EXISTS reported_feedback (
                    id SERIAL PRIMARY KEY,
                    feedback_id INTEGER NOT NULL,
                    feedback_title TEXT NOT NULL,
                    feedback_description TEXT NOT NULL DEFAULT '',
                    reason TEXT NOT NULL,
                    reason_label TEXT NOT NULL DEFAULT '',
                    notes TEXT NOT NULL DEFAULT '',
                    reporter_clerk_id TEXT NOT NULL DEFAULT '',
                    reporter_email TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'pending',
                    ignore_reason TEXT NOT NULL DEFAULT '',
                    actioned_at TIMESTAMPTZ,
                    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                );
                CREATE INDEX IF NOT EXISTS idx_reported_feedback_status
                    ON reported_feedback (status, created_at DESC);

                INSERT INTO admin_users (email, password_hash)
                VALUES (%s, %s)
                ON CONFLICT (email) DO NOTHING;

                INSERT INTO feedback_ideas (title, description, tag, upvotes, downvotes)
                SELECT 'WhatsApp alerts, not email', 'Nobody checks email. Ping me on WhatsApp the second something matches.', 'Feature request', 0, 0
                WHERE NOT EXISTS (SELECT 1 FROM feedback_ideas WHERE title = 'WhatsApp alerts, not email');

                INSERT INTO feedback_ideas (title, description, tag, upvotes, downvotes)
                SELECT 'Show the actual number of applicants', 'If a role already has 2,000 applicants I want to know before I spend an hour on it.', 'Feature request', 0, 0
                WHERE NOT EXISTS (SELECT 1 FROM feedback_ideas WHERE title = 'Show the actual number of applicants');

                INSERT INTO feedback_ideas (title, description, tag, upvotes, downvotes)
                SELECT 'Filter out roles that secretly want experience', 'Half the fresher roles want 2 years. Let me hide those.', 'Feature request', 0, 0
                WHERE NOT EXISTS (SELECT 1 FROM feedback_ideas WHERE title = 'Filter out roles that secretly want experience');

                -- These three used to be seeded with invented counts (184/141/129 up),
                -- shown to users as if real people had voted. Recount them from the
                -- vote ledger; idempotent, and a no-op once they match.
                UPDATE feedback_ideas i SET
                    upvotes = (SELECT COUNT(*) FROM feedback_votes v WHERE v.idea_id = i.id AND v.direction > 0),
                    downvotes = (SELECT COUNT(*) FROM feedback_votes v WHERE v.idea_id = i.id AND v.direction < 0)
                WHERE i.title IN ('WhatsApp alerts, not email', 'Show the actual number of applicants',
                                  'Filter out roles that secretly want experience');
            """, (ADMIN_EMAIL, ADMIN_PASSWORD_HASH))
            cur.execute(risk_engine.RISK_TABLES_SQL)
            if fingerprint:
                cur.execute("INSERT INTO schema_meta (key, value) VALUES ('dashboard_schema', %s)"
                            " ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = NOW()",
                            (fingerprint,))
            conn.commit()
        log.info("Database schema, performance indexes & admin credentials initialized successfully.")
    except Exception as e:
        log.warning(f"Could not auto-initialize DB schema: {e}")
    finally:
        if conn and db_pool:
            db_pool.putconn(conn)

init_db_schema()

# Rate limiting settings
RATE_LIMIT_WINDOW_SECONDS = 60
MAX_REQUESTS_PER_MINUTE = 600
MAX_SENSITIVE_PER_MINUTE = 120
rate_limit_records = {}

# Admin credential guessing. The sensitive-route limiter above allows 120 POSTs a minute
# per IP and nothing counted failures, so /admin/login and HTTP Basic on /api/admin/* were
# brute-forceable at ~170k guesses a day per IP. Failures, not requests, are what's
# counted: after 5 in 15 minutes an IP is locked out of admin auth for 15 minutes, and a
# burst across many IPs adds a delay to every failure.
_ADMIN_FAIL_WINDOW = 900
_admin_failures: dict = {}
_admin_fail_lock = threading.Lock()

_inmem_reported_roles = []
_inmem_reported_feedback = []
_inmem_reports_lock = threading.Lock()


def admin_login_locked(ip: str) -> bool:
    now = time.time()
    with _admin_fail_lock:
        recent = [t for t in _admin_failures.get(ip, []) if now - t < _ADMIN_FAIL_WINDOW]
        _admin_failures[ip] = recent
        return len(recent) >= 5


def record_admin_failure(ip: str) -> None:
    now = time.time()
    with _admin_fail_lock:
        _admin_failures.setdefault(ip, []).append(now)
        total = sum(1 for ts in _admin_failures.values() for t in ts
                    if now - t < _ADMIN_FAIL_WINDOW)
        # Bound memory against an IP-rotating attacker.
        if len(_admin_failures) > 5000:
            for k in [k for k, ts in _admin_failures.items()
                      if not ts or now - ts[-1] > _ADMIN_FAIL_WINDOW]:
                _admin_failures.pop(k, None)
    if total > 50:
        time.sleep(1.0)



# Brochure / syllabus parsing (syllabus_parser.py) is CPU work on an uploaded file, so it is held
# to: an org analyst or admin seat, a signed-in identity, 2 parses at a time for the whole
# container and 8 per seat per 10 minutes. The file is parsed from memory and discarded; only
# what the user confirms is stored (intel settings, `edu_programmes`).
SYLLABUS_SLOTS = threading.BoundedSemaphore(2)
SYLLABUS_WINDOW_S, SYLLABUS_MAX_PER_WINDOW = 600, 8
_syllabus_hits: dict = {}
_syllabus_lock = threading.Lock()


def syllabus_rate_limited(clerk_id: str, now: float = None) -> bool:
    now = time.time() if now is None else now
    with _syllabus_lock:
        hits = [t for t in _syllabus_hits.get(clerk_id, []) if now - t < SYLLABUS_WINDOW_S]
        if len(hits) >= SYLLABUS_MAX_PER_WINDOW:
            _syllabus_hits[clerk_id] = hits
            return True
        hits.append(now)
        _syllabus_hits[clerk_id] = hits
        if len(_syllabus_hits) > 2000:
            for k in [k for k, v in _syllabus_hits.items() if not v or now - v[-1] > SYLLABUS_WINDOW_S]:
                _syllabus_hits.pop(k, None)
    return False


_SYLLABUS_CACHE = collections.OrderedDict()      # (clerk_id, sha256 of the bytes) -> (expires, parse result)
_SYLLABUS_CACHE_MAX, _SYLLABUS_CACHE_TTL = 24, 3600
_SYLLABUS_CACHE_LOCK = threading.Lock()


def decode_syllabus_upload(body: dict):
    """(filename, bytes) from a base64 `data_base64` + `filename` body. Raises ValueError with a
    sentence meant for the uploader."""
    filename = str(body.get("filename") or "")[:200]
    b64 = body.get("data_base64") or ""
    if not filename or not b64:
        raise ValueError("No file provided.")
    try:
        return filename, base64.b64decode(b64, validate=False)
    except Exception:
        raise ValueError("The upload could not be decoded.")


def syllabus_cache_get(clerk_id: str, digest: str, now: float = None):
    """The parse result already computed for these exact bytes by this seat (a re-upload costs
    nothing and is not rate limited). The document is not kept, only its parsed structure."""
    now = time.time() if now is None else now
    with _SYLLABUS_CACHE_LOCK:
        hit = _SYLLABUS_CACHE.get((clerk_id, digest))
        if hit and hit[0] > now:
            _SYLLABUS_CACHE.move_to_end((clerk_id, digest))
            return copy.deepcopy(hit[1])
        _SYLLABUS_CACHE.pop((clerk_id, digest), None)
    return None


def syllabus_cache_put(clerk_id: str, digest: str, result: dict, now: float = None) -> None:
    now = time.time() if now is None else now
    with _SYLLABUS_CACHE_LOCK:
        _SYLLABUS_CACHE[(clerk_id, digest)] = (now + _SYLLABUS_CACHE_TTL, copy.deepcopy(result))
        while len(_SYLLABUS_CACHE) > _SYLLABUS_CACHE_MAX:
            _SYLLABUS_CACHE.popitem(last=False)


def parse_syllabus_upload(body: dict, decoded=None) -> dict:
    """The parse result for an upload body (see decode_syllabus_upload)."""
    import syllabus_parser
    filename, data = decoded or decode_syllabus_upload(body)
    text, info = syllabus_parser.extract_document_text(data, filename)
    return syllabus_parser.parse_document(text, filename, info)


def is_rate_limited(ip: str, max_requests: int = MAX_REQUESTS_PER_MINUTE) -> bool:
    if ip in ("127.0.0.1", "::1", "localhost"):
        return False
    now = time.time()
    if ip not in rate_limit_records:
        rate_limit_records[ip] = []
    rate_limit_records[ip] = [t for t in rate_limit_records[ip] if now - t < RATE_LIMIT_WINDOW_SECONDS]
    if len(rate_limit_records[ip]) >= max_requests:
        return True
    rate_limit_records[ip].append(now)
    return False

# ==============================================================================
# ABUSE RISK GATE
# ==============================================================================
# Scoring itself lives in risk_engine.py. This is the glue: what the handler can
# observe about a request, cached so the four corroborating COUNT queries don't run
# on every feed load.
RISK_CACHE = {}                 # (identity, device_id, ip) -> (expiry, RiskAssessment)
RISK_CACHE_TTL = 60
_ASN_CACHE = {}                 # ip -> reverse-DNS name ("" once looked up and empty)
_ASN_PENDING = set()


def _resolve_asn_async(ip: str):
    """Reverse-DNS an address in the background and cache the result.

    Hosting providers name their PTR records after themselves
    (ec2-…compute.amazonaws.com, ….hetzner.cloud, ….vultrusercloud.com), so rDNS is a
    surprisingly good free substitute for a paid ASN feed - no dependency, no external
    API, no per-lookup cost. It runs off the request path because a cold resolver can
    take seconds; the first request from a new address just scores without it.
    """
    if ip in _ASN_PENDING or ip in _ASN_CACHE:
        return
    _ASN_PENDING.add(ip)

    def work():
        name = ""
        try:
            name = socket.gethostbyaddr(ip)[0]
        except Exception:
            pass
        if len(_ASN_CACHE) > 10000:
            _ASN_CACHE.clear()
        _ASN_CACHE[ip] = name
        _ASN_PENDING.discard(ip)

    threading.Thread(target=work, daemon=True).start()


COMPANY_COLORS = [
    "#E23744", "#FC8019", "#00B2A9", "#6B8FBF", "#387ED1", "#C8102E",
    "#FF9900", "#0078D4", "#5B2E91", "#0C2451", "#00A67C", "#2874F0",
    "#5F259F", "#F43397", "#111827", "#004C8F", "#FF6C37", "#FF3E5F",
    "#0052CC", "#F38020", "#08BD80", "#D0021B", "#E5006E", "#3B5998"
]

def get_company_brand_color(company_name: str) -> str:
    h = int(hashlib.md5(company_name.encode("utf-8")).hexdigest()[:6], 16)
    return COMPANY_COLORS[h % len(COMPANY_COLORS)]

def extract_domain_host(url: str) -> str:
    try:
        parsed = urllib.parse.urlparse(url)
        netloc = parsed.netloc.lower()
        if netloc.startswith("www."):
            netloc = netloc[4:]
        return netloc or "career-page.com"
    except:
        return "career-page.com"

# Job-board/ATS hosts the posting URL's own domain (`src`) can land on. A logo lookup
# for "boards.greenhouse.io" or "jobs.lever.co" would return THAT platform's icon, not
# the employer's - so a `src` on one of these is never usable as the logo domain, and
# the company name is the only signal left.
_ATS_LOGO_HOST_SUFFIXES = (
    "greenhouse.io", "lever.co", "myworkdayjobs.com", "icims.com",
    "smartrecruiters.com", "bamboohr.com", "jazzhr.com", "workable.com",
    "successfactors.com", "successfactors.eu", "darwinbox.in", "darwinbox.com",
    "phenompeople.com", "taleo.net", "brassring.com", "hiringthing.com",
    "ashbyhq.com", "recruitee.com", "breezy.hr", "personio.com", "personio.de",
    "freshteam.com", "jobvite.com", "applytojob.com", "workday.com",
    # Oracle Cloud HCM hosts every tenant under its own subdomain (jpmc.fa.oraclecloud.com).
    # Without this the tenant host was used as the logo domain and Oracle's own logo came back.
    "oraclecloud.com",
)

def guess_logo_domain(company_name: str, src_host: str) -> str:
    """Best-guess domain to fetch a real company logo for, or "" if there is truly
    nothing to try. Not authoritative - the client-side logo <img> falls back to the
    initial-letter tile on any 404, so a wrong guess costs nothing but one failed
    request; it never risks showing the wrong company's logo (a 404 request never
    renders a mismatched image, it renders nothing and falls back)."""
    host = (src_host or "").lower()
    if host and not any(host == s or host.endswith("." + s) for s in _ATS_LOGO_HOST_SUFFIXES):
        # careers.stripe.com / jobs.airbnb.com -> the registrable domain most logo
        # APIs actually index against, not the careers subdomain itself.
        parts = host.split(".")
        if len(parts) > 2 and parts[0] in ("careers", "jobs", "apply", "boards"):
            return ".".join(parts[1:])
        return host
    slug = re.sub(r"[^a-z0-9]+", "", (company_name or "").lower())
    return f"{slug}.com" if slug else ""

# Every industry_domain the classifiers can emit must appear here. Six of them
# (operations, design_media, law_policy, hardware_engineering, hr_people,
# life_sciences) used to be missing and silently fell through to the "Software"
# default - so a compliance role, a nurse posting and an HR generalist all showed up
# in the UI labelled "Software" and matched the Software field filter. Keys are the
# `jobs.industry_domain` values; see sector_adapters.DOMAIN_MATCHERS and
# hierarchical_tagger.PRIMARY_DOMAINS for where they come from.
DOMAIN_FIELD_MAP = {
    "tech": "Software",
    "finance": "Finance",
    "business": "Business",
    "consulting": "Consulting",
    "operations": "Operations",
    "design_media": "Design",
    "law_policy": "Legal & Policy",
    "hardware_engineering": "Hardware",
    "hr_people": "HR & People",
    "life_sciences": "Life Sciences",
    "marketing": "Marketing",
    # Tech sub-domains - "tech" alone held half the index, so "Software" was the only
    # chip a security/data/AI seeker had and it returned everything.
    "ai_ml": "AI & ML",
    "data": "Data",
    "security": "Cybersecurity",
    "embedded": "Embedded",
    "devops_cloud": "DevOps & Cloud",
    "product": "Product",
    "research": "Research",
    # Rows the classifier genuinely could not place. This MUST have an entry: without
    # one, `DOMAIN_FIELD_MAP.get(domain, "Software")` labelled them "Software" on the
    # card while the Software filter (industry_domain = 'tech') could never return them -
    # visible but unreachable, which is worse than either honest option.
    "unspecified": "Other",
    # Legacy alias values that predate the current taxonomy.
    "design": "Design", "media": "Design",
}

# The exact set of labels the UI may show as "Field" chips. Derived from the map above
# so the two can't drift - a domain added to DOMAIN_FIELD_MAP shows up as a filter
# automatically instead of quietly becoming an unreachable "Software" row.

# Only labels the classifier can actually emit. DOMAIN_FIELD_MAP also carries legacy
# alias keys ("data", "design", "product") that no matcher produces any more, and
# deriving the chips from all of its values put permanently-empty "Data" and "Product"
# filters in the UI - a filter that can never match anything is worse than no filter,
# because the user reads the empty result as "there are no data jobs".
try:
    from hierarchical_tagger import PRIMARY_DOMAINS as _LIVE_DOMAINS
    # "unspecified" is not a matcher key - it is what the classifier returns when nothing
    # matched - but it is a real value in the column, so it needs a chip or ~20% of the
    # index becomes unreachable by any field filter.
    UI_FIELD_LABELS = sorted(
        {DOMAIN_FIELD_MAP[d] for d in _LIVE_DOMAINS if d in DOMAIN_FIELD_MAP}
        | {DOMAIN_FIELD_MAP["unspecified"]})
except Exception:  # pragma: no cover - fall back to the full vocabulary
    UI_FIELD_LABELS = sorted(set(DOMAIN_FIELD_MAP.values()))

# `jobs.role_type` (the tagger's seniority ladder) -> what the UI shows. Two views of the
# same column: a coarse "kind" for the top-level Internship/New grad/Full time split, and
# a full "level" ladder for people who want to be specific. Ordered least->most senior so
# the filter chips read as a progression rather than alphabetically.
ROLE_TYPE_KIND = {
    "internship": "Internship",
    "new_grad": "New grad",
    "junior": "Full Time",
    "mid": "Full Time",
    "senior": "Full Time",
    "lead_exec": "Full Time",
    "founding_engineer": "Full Time",
}
ROLE_TYPE_LABEL = {
    "internship": "Internship",
    "new_grad": "New grad",
    "junior": "Junior",
    "mid": "Mid",
    "senior": "Senior",
    "lead_exec": "Lead / Exec",
    "founding_engineer": "Founding",
}
UI_KIND_LABELS = ["Internship", "New grad", "Full Time"]

# location_scope is a stored, SQL-filterable column but had no filter in the UI at all -
# so the only geography control users had was the City chip list, which matched the raw
# scraped location string by *equality* and therefore matched almost nothing. Labels are
# served from here via /api/domains for the same reason the field chips are: so the UI
# can't offer a bucket the classifier never emits.
#
# Derived from taxonomy.COUNTRY_NAME rather than typed out again. It WAS typed out
# again - 37 countries, hand-maintained, next to a 45-country table in taxonomy.py that
# nothing compared it to. Every scope outside those 37 fell through to `scope.upper()`,
# so the filter chip for Romania read "RO" and the one for Côte d'Ivoire read "CI". With
# the country table now at 197 that fallback would have been the common case.
LOCATION_SCOPE_LABEL = {taxonomy.COUNTRY_TO_SCOPE[c]: n
                        for c, n in taxonomy.COUNTRY_NAME.items()}
LOCATION_SCOPE_LABEL.update({
    # Shorter than the country table's formal name, because a chip is not a form field.
    "ae": "UAE", "us": "United States", "uk": "United Kingdom",
    # Not places. `multiple` is the third-largest scope on the live index: "EMEA",
    # "3 Locations", a posting that genuinely spans markets.
    "remote": "Remote", "multiple": "Multiple locations", "unspecified": "Not specified",
})
# The EU chip is a genuine grouping users ask for, and no single location_scope value
# expresses it - it expands to its member scopes at query time.
LOCATION_GROUPS = {
    "eu": ["de", "fr", "nl", "ie", "es", "it", "pl", "pt", "dk", "se", "fi", "at", "be"],
}
UI_LEVEL_LABELS = ["Internship", "New grad", "Junior", "Mid", "Senior", "Lead / Exec", "Founding"]

# Reverse of DOMAIN_FIELD_MAP: the UI's coarse "Field" label -> the industry_domain
# values that map onto it. Used to push a user's own onboarding field preferences into
# SQL so their row budget is spent on domains they actually care about.
FIELD_DOMAIN_MAP: dict[str, list[str]] = {}
for _dom, _field in DOMAIN_FIELD_MAP.items():
    FIELD_DOMAIN_MAP.setdefault(_field.lower(), []).append(_dom)

# City chips are matched against the raw scraped `location` string, which is free text and
# spells the same place several ways. Measured on the live index: 'Bangalore' appears in
# 4,510 rows and 'Bengaluru' in a further 3,050 - one chip has to reach both, or picking
# it silently hides more listings than it shows. (Exact equality reached 613.)
# Education is ordinal, so eligibility is "the role asks for no more than I hold" rather
# than an exact match. A Master's holder qualifies for roles asking for a Bachelor's.
#
# `unspecified` is deliberately NOT in the ladder: most postings state no requirement at
# all, and a role that never asked for a degree is open to everyone. Those rows are always
# shown, whatever the user's level - filtering them out would hide the majority of the
# index behind a requirement no employer actually set.
EDUCATION_LADDER = ["high_school", "diploma", "bachelors", "masters", "phd"]
# md/jd sit alongside phd: they are terminal professional degrees, not a rung above it.
EDUCATION_ALIASES = {"md": "phd", "jd": "phd"}

# What onboarding offers -> the highest rung that implies.
UI_EDUCATION_LEVELS = [
    ("high_school", "High school / Secondary"),
    ("diploma", "Diploma / Associate"),
    ("bachelors", "Bachelor's degree"),
    ("masters", "Master's degree"),
    ("phd", "Doctorate (PhD / MD / JD)"),
]


def education_reqs_allowed(user_level: str) -> list:
    """Every education_req a holder of `user_level` is eligible for, `unspecified` first.

    Returns an empty list for an unknown/blank level, which the caller treats as "no
    education filter at all" - an unrecognised value must widen, never narrow.
    """
    level = EDUCATION_ALIASES.get((user_level or "").strip().lower(),
                                  (user_level or "").strip().lower())
    if level not in EDUCATION_LADDER:
        return []
    top = EDUCATION_LADDER.index(level)
    allowed = ["unspecified"] + EDUCATION_LADDER[:top + 1]
    # The aliases have to come back too, or a doctorate holder misses every MD/JD role.
    allowed += [a for a, canon in EDUCATION_ALIASES.items()
                if canon in allowed]
    return allowed


# A stated *preference* is a broad interest; a clicked *filter chip* is a precise
# narrowing. One label sometimes needs to mean both.
#
# The tech sub-domains (ai_ml, data, security, embedded, devops_cloud, product, research)
# were carved OUT of `tech`. Anyone who onboarded picking "Software" before that split
# meant the whole bucket, so leaving their saved preference mapped to `tech` alone
# silently narrowed their feed - every AI, data, security and DevOps role they would
# previously have been shown quietly disappeared. Their preference expands to the
# umbrella; the "Software" chip in the filter panel stays strict, because it now sits
# beside explicit AI & ML / Data / Cybersecurity chips and would be meaningless otherwise.
PREF_FIELD_DOMAIN_MAP = {
    "software": ["tech", "ai_ml", "data", "security", "embedded", "devops_cloud",
                 "product", "research"],
}

# The city alias map now lives in taxonomy.py, alongside the country and region cards
# that produce these chips, so the onboarding picker, the feed filter and the scorer all
# match a city the same way. This module kept its own copy for a while and it had already
# started to drift (it spelled the Gurgaon/Gurugram pair one way and the onboarding list
# the other). Anything not in the map matches itself, so an unlisted city still works.
CITY_SYNONYMS = taxonomy.CITY_ALIASES


def _live_location_options() -> list[dict]:
    """Location chips to offer, restricted to scopes that actually have live jobs.

    Offering the full 37-country vocabulary would put chips in the UI that return zero
    rows - the same "a filter exists but can never match" problem the City chips already
    had. Cached briefly because this runs on every page load.
    """
    return _swr("location_options", 300, _build_location_options) or []


def _build_location_options() -> list[dict]:
    opts = []
    try:
        if db_pool:
            conn = db_pool.getconn()
            try:
                with conn.cursor() as cur:
                    cur.execute(
                        "SELECT LOWER(COALESCE(location_scope,'unspecified')), COUNT(*) "
                        "FROM jobs WHERE is_active GROUP BY 1 HAVING COUNT(*) >= 25 "
                        "ORDER BY 2 DESC;")
                    for scope, n in cur.fetchall():
                        if scope == "unspecified":
                            continue        # not a place; nothing to filter toward
                        opts.append({"value": scope,
                                     "label": LOCATION_SCOPE_LABEL.get(scope, scope.upper()),
                                     "count": n})
            finally:
                db_pool.putconn(conn)
    except Exception as e:
        log.warning(f"could not build location options: {e}")
        return []
    live = {o["value"] for o in opts}
    for group, members in LOCATION_GROUPS.items():
        if sum(1 for m in members if m in live) >= 2:
            # `members` ships to the client because the feed filters twice: once in SQL
            # (which expands the group, see sel_scopes) and once over the already-loaded
            # rows. The second pass compares against a row's own scope, so without the
            # expansion a group chip would match nothing and blank the feed.
            opts.insert(0, {"value": group, "label": "European Union",
                            "members": list(members),
                            "count": sum(o["count"] for o in opts if o["value"] in members)})
    set_cached_response("location_options", opts, ttl_seconds=300)
    return opts


# ---------------------------------------------------------------------------
# PROFILE-DERIVED ELIGIBILITY
# ---------------------------------------------------------------------------
# These read the saved profile and answer "can this person actually take this job".
# They are applied on every request rather than sitting behind a toggle, because the
# old "Only what I fully qualify for" switch was a similarity threshold wearing an
# eligibility label and, once the scorer was corrected, silently emptied the feed.
#
# The governing rule throughout: an *absent* signal must never exclude. A posting that
# states no education requirement, no visa position and no cohort is open to everyone,
# and most postings state none of them. Filtering on a field the data usually doesn't
# carry hides eligible roles instead of revealing ineligible ones.

# How far ahead of graduation a new-grad posting still makes sense to show. A first-year
# student applying to a role that starts in eight months is not a match; an internship is.
NEW_GRAD_HORIZON_MONTHS = 18

# Rows a free account sees. Enforced server-side in /api/jobs - see the comment there for
# why sending the full list and hiding it in the browser is not a paywall.
FREE_TIER_ROWS = int(os.getenv("FREE_TIER_ROWS", "10"))
# Tiers, cheapest first. `ultimate` adds the referral-contact finder on top of pro's
# unlimited feed; `plan_tier` is set from the payment webhook, never by the client.
PLAN_TIERS = ("free", "pro", "ultimate")

# Deep-linkable screens of the app shell. Each is served the same single-page document,
# which reads the path on load and opens that screen. Keep in step with SCREEN_PATHS in
# dashboard_template.html - a path here that the client does not know opens the feed, and
# a path the client pushes that is missing here 404s on reload, which is worse.
APP_SCREEN_PATHS = frozenset({
    "/feed", "/saved", "/referrals", "/feedback", "/notifications", "/profile", "/profile/edit",
    "/settings", "/api-mcp",
})

# One per onboarding step key, so a reload (or a deep link) mid-wizard gets the app
# shell instead of a 404 - the client's own ONBOARDING_STEP_KEYS in
# dashboard_template.html decides which of these actually apply to a given profile;
# this set just has to be a superset so nothing pushed client-side 404s on reload.
ONBOARDING_STEP_PATHS = frozenset({
    "/onboarding/" + k for k in (
        "resume", "confirm", "stage", "education", "grad", "college", "exp", "leadership",
        "categories", "workauth", "location", "routes", "employment", "skills", "referral",
    )
})


# ---------------------------------------------------------------------------
# ACCOUNT MERGING
# ---------------------------------------------------------------------------
# Ordered worst to best, so max() picks the tier a merged person should end up on.
_TIER_RANK = {"free": 0, "pro": 1, "ultimate": 2}

# clerk_ids that are not people. `dev_admin` is the identity every unauthenticated request
# falls back to and the one ?e2e_bypass=1 browses as, so it accumulates whatever email the
# last request sent - never merge it with anything.
SYNTHETIC_IDENTITIES = frozenset({"dev_admin", "test_user", "anonymous"})


def best_tier(tiers) -> str:
    """The highest plan among several identities. Merging must never demote anyone."""
    return max((t or "free" for t in tiers),
               key=lambda t: _TIER_RANK.get(str(t).strip().lower(), 0),
               default="free")



def load_profile_preferences(cur, user_id: int) -> dict | None:
    """The stored profile for one user, in the shape the client and the feed read. None when the user
    has no preferences row yet. Used by the profile route and by the digest, so both rank the same profile."""
    cur.execute("SELECT status, college, branch, cgpa, exp_min, exp_max, skills, fields, cities, modes, kinds, pay_min, pay_max, onboarding_completed, telegram_chat_id, COALESCE(telegram_enabled, FALSE), education_level, education_status, stage, field_of_study, grad_month, grad_year, categories, work_auth, location_countries, employment_types, leadership_track, eligibility_routes FROM user_preferences WHERE user_id = %s;", (user_id,))
    p_row = cur.fetchone()
    if not p_row:
        return None
    (status, college, branch, cgpa, exp_min, exp_max, skills, fields,
     cities, modes, kinds, pay_min, pay_max, ob_done, tg_chat, tg_on,
     edu_level, edu_status, stage, field_of_study, grad_month,
     grad_year, categories, work_auth, location_countries,
     employment_types, leadership_track, eligibility_routes) = p_row
    preferences = {
        "status": status or "Student",
        "college": college or "",
        "branch": branch or "",
        "cgpa": float(cgpa) if cgpa else 7.5,
        "exp": [exp_min or 0, exp_max or 3],
        "skills": skills or [],
        "fields": fields or [],
        "cities": cities or [],
        "modes": modes or [],
        "kinds": kinds or [],
        "education": edu_level or "",
        "education_status": edu_status or "",
        "pay": [pay_min or 0, pay_max or 1000],
        "stage": stage or ("in_college" if (status or "Student") == "Student" else "professional"),
        "field_of_study": field_of_study or "",
        "grad_month": grad_month,
        "grad_year": grad_year,
        "categories": categories or [],
        "work_auth": work_auth or {},
        "location_countries": location_countries or [],
        "employment_types": employment_types or [],
        "leadership_track": leadership_track or "",
        "routes": eligibility_routes or [],
        # Inside preferences: every profile-card value rides one object.
        "telegram": {"chat_id": tg_chat or "", "enabled": bool(tg_on)},
    }
    return {"onboarding_completed": bool(ob_done), "preferences": preferences}


# employment_types is left out on purpose: the browser's default profile pre-ticks ["full_time"].
PROFILE_ANSWER_KEYS = ("fields", "categories", "cities", "location_countries", "work_auth", "kinds",
                       "skills", "field_of_study", "routes")


def profile_has_answers(p) -> bool:
    """True when the profile carries at least one real onboarding answer (a field, a place, work
    authorisation, ...). A profile object made only of the client's defaults has none."""
    return isinstance(p, dict) and any(p.get(k) for k in PROFILE_ANSWER_KEYS)


def feed_prefs_for_request(sent: str, cur, user_id) -> str:
    """The profile the feed should rank with. The browser sends its profile with every request; when
    that profile has no answers in it (it was rendered before the saved one loaded, a retry after a
    503, a profile fetch that returned defaults) the person gets an unpersonalised feed with no
    "similar roles" boundary: random roles for someone who picked Bengaluru. For a signed-in person
    with a saved, onboarded profile, use the saved one instead. A literal `{}` is left alone: the
    onboarding match counter sends it on purpose and ranks nothing."""
    try:
        parsed = json.loads(sent or "{}")
    except (TypeError, ValueError):
        parsed = None
    if isinstance(parsed, dict) and (not parsed or profile_has_answers(parsed)):
        return sent
    if user_id is None:
        return sent
    loaded = load_profile_preferences(cur, user_id)
    if loaded and loaded["onboarding_completed"] and profile_has_answers(loaded["preferences"]):
        log.info("[feed] request carried no profile answers; ranking with user %s's saved profile", user_id)
        return json.dumps(loaded["preferences"])
    return sent


def digest_feed_for(cur, clerk_id: str, n: int) -> list[dict]:
    """The top n roles for one user, ranked by the same scorer the feed uses, for digests.

    Returns rows shaped for digest.render(). Empty when the user has no stored profile yet, so a
    digest never ranks a blank profile and calls the result a match."""
    row = canonical_user(cur, clerk_id)
    if not row:
        return []
    loaded = load_profile_preferences(cur, row[0])
    if not loaded or not loaded["onboarding_completed"]:
        return []
    cur.execute("SELECT resume_text FROM users WHERE id = %s;", (row[0],))
    resume = (cur.fetchone() or [""])[0] or ""
    scored = build_scored_jobs(cur, "", resume, json.dumps(loaded["preferences"]), page_size=max(n, 10))
    # The feed's own order (exact matches first, then by rank), so the digest leads with the
    # same roles the feed does. Re-sorting by the card's text-match percentage put a loosely
    # related role above an exact one.
    out = []
    for j in list(scored)[:n]:
        out.append({"id": j.get("id"), "title": j.get("role", ""), "company": j.get("co", ""),
                    "url": j.get("url", ""), "match": j.get("match"),
                    "exact": j.get("exact")})
    return out

def canonical_user(cur, clerk_id: str):
    """(user_id, clerk_id, plan_tier, is_pro) for the row this identity resolves to.

    Follows `merged_into` so a person who signed in with Google after signing up by email
    sees one profile and one plan whichever identity they arrive on. Bounded to a few hops
    - the merge always points at a row that is itself canonical, but a loop introduced by
    hand should not hang a request.
    """
    cur.execute("SELECT id, clerk_id, COALESCE(plan_tier,'free'), COALESCE(is_pro,FALSE), "
                "merged_into FROM users WHERE clerk_id = %s;", (clerk_id,))
    row = cur.fetchone()
    if not row:
        return None
    for _ in range(4):
        if not row[4]:
            break
        cur.execute("SELECT id, clerk_id, COALESCE(plan_tier,'free'), COALESCE(is_pro,FALSE), "
                    "merged_into FROM users WHERE id = %s;", (row[4],))
        nxt = cur.fetchone()
        if not nxt:
            break
        row = nxt
    return row[:4]


def referral_reward_amount(price_band: str) -> dict:
    """The flat referral payout: INR 99 for an India-band referrer, USD 1 for everyone else.

    Set in the referrer's terms, not by a conversion: India is paid in rupees, every other
    country in dollars, whatever the friend's price. referral_payouts.REWARD_TEXT says the same.
    """
    if price_band == "in":
        return {"band": "in", "currency": "INR", "amount_minor": 9900}
    return {"band": price_band if price_band in dodo_payments.PRICE_BANDS else "high",
            "currency": "USD", "amount_minor": 100}


def _referred_by_code_for(cur, canonical_id: int, own_code) -> str | None:
    """The referral code this canonical user was referred by, chasing a merge.

    merge_accounts_by_email sums coins/friends_joined onto the winning row but never
    moved referred_by_code - so if the identity that captured the referral link loses
    a merge (e.g. the other identity paid first and became canonical), the code would
    otherwise vanish. This is the one path that matters for reward accrual: check any
    row merged INTO the canonical one for a referred_by_code the winner itself lacks.
    """
    if own_code:
        return own_code
    cur.execute("SELECT referred_by_code FROM users WHERE merged_into = %s "
                "AND referred_by_code IS NOT NULL LIMIT 1;", (canonical_id,))
    row = cur.fetchone()
    return row[0] if row else None


def grant_referral_reward(cur, referred_user_id: int) -> dict | None:
    """Grant the referrer's coins for `referred_user_id`'s first-ever paying conversion.

    Call this ONLY right after detecting a genuine free/no-plan -> paid transition for
    that user (see the Dodo webhook handler). Returns the grant made, or None if there
    is no referrer, it would be a self-referral, or the reward was already granted -
    the UNIQUE constraint on referral_rewards.referred_user_id is what actually makes
    this safe to call twice (a redelivered or retried webhook), not the caller's own
    old-tier check, which is only a cheap skip.
    """
    cur.execute("SELECT referred_by_code FROM users WHERE id = %s;", (referred_user_id,))
    row = cur.fetchone()
    if not row:
        return None
    code = _referred_by_code_for(cur, referred_user_id, row[0])
    if not code:
        return None
    cur.execute("SELECT id, price_band FROM users WHERE referral_code = %s;", (code,))
    referrer = cur.fetchone()
    if not referrer or referrer[0] == referred_user_id:
        return None  # unknown code, or a self-referral slipping through
    referrer_id, price_band = referrer[0], referrer[1] or "high"
    reward = referral_reward_amount(price_band)
    coins = reward["amount_minor"] // 100
    cur.execute(
        "INSERT INTO referral_rewards (referrer_user_id, referred_user_id, referral_code,"
        " inr_reference_paise, price_band, reward_currency, reward_amount_minor,"
        " coins_granted) VALUES (%s, %s, %s, 20000, %s, %s, %s, %s)"
        " ON CONFLICT (referred_user_id) DO NOTHING RETURNING id;",
        (referrer_id, referred_user_id, code, reward["band"], reward["currency"],
         reward["amount_minor"], coins))
    if cur.fetchone() is None:
        return None  # already granted for this referred user - the retry/redelivery case
    cur.execute("UPDATE users SET coins = coins + %s WHERE id = %s;", (coins, referrer_id))
    cur.execute("SELECT clerk_id FROM users WHERE id = %s;", (referrer_id,))
    _rc = cur.fetchone()
    if _rc and _rc[0]:
        company_alerts.add_notice(cur, _rc[0], "referral", "Referral received",
                                  f"A friend you referred subscribed. {coins} coins were added to your balance and "
                                  "will be taken off your next subscription payment, up to 25% off.")
    return {"referrer_user_id": referrer_id, "coins": coins,
            "currency": reward["currency"], "amount_minor": reward["amount_minor"]}


def merge_accounts_by_email(conn, email: str) -> dict | None:
    """Fold every account sharing a verified email into one. Returns what changed.

    Canonical is the **paid** identity, not the oldest: Dodo's subscription metadata names
    a specific clerk_id, so making the free identity canonical would leave the next renewal
    webhook upgrading a row nothing reads. Ties break toward the one that finished
    onboarding, then the oldest.

    Preferences are moved rather than merged field-by-field. Two half-filled onboarding
    answers cannot be reconciled into one honest profile, and the completed one is
    unambiguously the better answer.
    """
    email = (email or "").strip().lower()
    if not email or "@" not in email:
        return None
    with conn.cursor() as cur:
        cur.execute(
            "SELECT u.id, u.clerk_id, COALESCE(u.plan_tier,'free'), COALESCE(u.is_pro,FALSE),"
            "       COALESCE(p.onboarding_completed, FALSE), u.created_at,"
            "       COALESCE(u.coins,0), COALESCE(u.friends_joined,0)"
            "  FROM users u LEFT JOIN user_preferences p ON p.user_id = u.id"
            # verified_email, not email: `email` is whatever a browser last POSTed, so
            # merging on it let anyone set their own address to a paying customer's and
            # be folded into that customer's account on the victim's next Clerk event.
            " WHERE LOWER(u.verified_email) = %s AND u.merged_into IS NULL"
            # Synthetic identities are not people. `dev_admin` is the fallback every
            # unauthenticated request resolves to and the identity ?e2e_bypass=1 browses
            # as, so it shares whatever email the last onboarding POST happened to send.
            # Merging it folded the E2E identity into a real customer's account, which
            # would have shown that person's saved profile to anyone hitting the bypass.
            "   AND u.clerk_id <> ALL(%s)"
            " ORDER BY u.created_at ASC;", (email, list(SYNTHETIC_IDENTITIES)))
        rows = cur.fetchall()
        if len(rows) < 2:
            return None

        winner = max(rows, key=lambda r: (_TIER_RANK.get(r[2], 0), 1 if r[4] else 0,
                                          -r[0]))
        losers = [r for r in rows if r[0] != winner[0]]
        tier = best_tier([r[2] for r in rows])
        # Referral coins and friend counts are earned by the person, not the identity.
        coins = sum(r[6] for r in rows)
        friends = sum(r[7] for r in rows)

        # If the canonical row never onboarded but one of the others did, move that
        # profile across - otherwise merging would hand the person an empty feed.
        if not winner[4]:
            donor = next((r for r in losers if r[4]), None)
            if donor:
                cur.execute("DELETE FROM user_preferences WHERE user_id = %s;", (winner[0],))
                cur.execute("UPDATE user_preferences SET user_id = %s WHERE user_id = %s;",
                            (winner[0], donor[0]))

        # The tracker and followed companies belong to the person too. Reads resolve to the
        # canonical row, so anything left on a merged one would silently vanish. Where both
        # accounts tracked the same role, the canonical account's row stands.
        loser_ids = [r[0] for r in losers]
        loser_clerks = [r[1] for r in losers]
        cur.execute("UPDATE user_job_applications a SET user_id = %s"
                    " WHERE a.user_id = ANY(%s)"
                    "   AND NOT EXISTS (SELECT 1 FROM user_job_applications w"
                    "                   WHERE w.user_id = %s AND w.job_id = a.job_id);",
                    (winner[0], loser_ids, winner[0]))
        cur.execute("DELETE FROM user_job_applications WHERE user_id = ANY(%s);", (loser_ids,))
        cur.execute("SELECT to_regclass('tracked_companies') IS NOT NULL;")
        if cur.fetchone()[0]:
          cur.execute("UPDATE tracked_companies t SET clerk_id = %s"
                    " WHERE t.clerk_id = ANY(%s)"
                      "   AND NOT EXISTS (SELECT 1 FROM tracked_companies w"
                      "                   WHERE w.clerk_id = %s AND w.company = t.company);",
                      (winner[1], loser_clerks, winner[1]))
          cur.execute("DELETE FROM tracked_companies WHERE clerk_id = ANY(%s);", (loser_clerks,))

        cur.execute("UPDATE users SET plan_tier = %s, is_pro = %s, coins = %s,"
                    " friends_joined = %s WHERE id = %s;",
                    (tier, tier in ("pro", "ultimate"), coins, friends, winner[0]))
        cur.execute("UPDATE users SET merged_into = %s, plan_tier = %s, is_pro = %s"
                    " WHERE id = ANY(%s);",
                    (winner[0], tier, tier in ("pro", "ultimate"), [r[0] for r in losers]))
        conn.commit()
    return {"email": email, "canonical": winner[1], "tier": tier,
            "merged": [r[1] for r in losers]}


def verified_primary_email(clerk_user: dict) -> str:
    """The user's primary email, but only when Clerk says it is verified.

    An unverified address is a claim, not an identity - merging on one would let anyone
    take over an account by signing up with someone else's email and never confirming it.
    """
    if not isinstance(clerk_user, dict):
        return ""
    primary_id = clerk_user.get("primary_email_address_id")
    for e in (clerk_user.get("email_addresses") or []):
        if not isinstance(e, dict):
            continue
        if primary_id and e.get("id") != primary_id:
            continue
        status = ((e.get("verification") or {}).get("status") or "").lower()
        if status == "verified":
            return (e.get("email_address") or "").strip().lower()
    return ""


CLERK_SECRET_KEY = os.getenv("CLERK_SECRET_KEY", "")
_clerk_lookup_failed_at: dict = {}


def verified_email_for(cur, clerk_id: str) -> str:
    """This identity's Clerk-verified email, or "" if none is known.

    The stored `verified_email` is written only by the signed Clerk webhook. For a row
    that predates that column (or whose webhook never arrived) it is filled once from
    Clerk's Backend API when CLERK_SECRET_KEY is configured, then served from the DB.
    Never derived from anything the request carries.
    """
    if not clerk_id or clerk_id in SYNTHETIC_IDENTITIES:
        return ""
    cur.execute("SELECT verified_email FROM users WHERE clerk_id = %s;", (clerk_id,))
    row = cur.fetchone()
    if row and row[0]:
        return row[0].strip().lower()
    if not CLERK_SECRET_KEY:
        return ""
    # One Backend API attempt per identity per 10 minutes: a Clerk outage must not turn
    # every profile load into a slow outbound call.
    if time.time() - _clerk_lookup_failed_at.get(clerk_id, 0) < 600:
        return ""
    try:
        req = urllib.request.Request(
            f"https://api.clerk.com/v1/users/{urllib.parse.quote(clerk_id, safe='')}",
            headers={"Authorization": f"Bearer {CLERK_SECRET_KEY}",
                     "User-Agent": "guaq-dashboard/1.0"})
        with urllib.request.urlopen(req, timeout=5) as resp:
            email = verified_primary_email(json.loads(resp.read().decode("utf-8")))
    except Exception as e:
        _clerk_lookup_failed_at[clerk_id] = time.time()
        log.warning("Clerk verified-email lookup failed for %s: %s", clerk_id, e)
        return ""
    if email:
        cur.execute("""INSERT INTO users (clerk_id, verified_email) VALUES (%s, %s)
                       ON CONFLICT (clerk_id) DO UPDATE SET verified_email=EXCLUDED.verified_email""",
                    (clerk_id, email))
    else:
        _clerk_lookup_failed_at[clerk_id] = time.time()
    return email


def apply_dodo_event(ident: dict):
    """Apply one verified Dodo event. Returns (clerk_id, tier, direction) or None when the
    event can't be tied to an account. Raises on any failure that should make Dodo retry.

    The tier is RECONCILED from Dodo's current subscription list for the customer, not
    read off the event (see dodo_payments.entitlement_from_subscriptions for the three
    ways trusting events one by one went wrong). Refunds and lost disputes cancel the
    subscription they paid for first, so the reconcile that follows sees it gone.
    """
    clerk_id, customer_id = ident["clerk_id"], ident["customer_id"]
    sub_id = ident["subscription_id"]

    if ident["type"] in dodo_payments.REVOKING_EVENTS:
        if ident["type"] == "refund.succeeded" and ident["is_partial"]:
            return None          # a goodwill partial refund is not a revocation
        if not ident["payment_id"]:
            return None
        pay = dodo_payments.get_payment(ident["payment_id"])
        sub_id = sub_id or str(pay.get("subscription_id") or "")
        clerk_id = clerk_id or str((pay.get("metadata") or {}).get("clerk_id") or "")
        customer_id = customer_id or str((pay.get("customer") or {}).get("customer_id") or "")
        if sub_id:
            try:
                dodo_payments.cancel_subscription(sub_id, reason=f"auto: {ident['type']}")
            except Exception as e:
                # Already cancelled is fine; anything else still gets reconciled below.
                log.warning("could not cancel %s after %s: %s", sub_id, ident["type"], e)

    conn = db_pool.getconn()
    try:
        with conn.cursor() as cur:
            # Resolve the account: metadata first, then the Dodo customer we linked it to.
            if not clerk_id and customer_id:
                cur.execute("SELECT clerk_id FROM users WHERE dodo_customer_id = %s LIMIT 1;",
                            (customer_id,))
                r = cur.fetchone()
                clerk_id = r[0] if r else ""
            if not clerk_id:
                log.warning("Dodo %s for customer %s names no account", ident["type"], customer_id)
                return None
            # The row every reader uses: merged identities resolve to one canonical row,
            # and a payment made while signed in as the merged-away identity used to
            # upgrade a row nothing reads.
            row = canonical_user(cur, clerk_id)
            if not row:
                cur.execute("INSERT INTO users (clerk_id, name) VALUES (%s, 'User') "
                            "ON CONFLICT (clerk_id) DO NOTHING;", (clerk_id,))
                row = canonical_user(cur, clerk_id)
            user_id, _cid, old_tier, _pro = row

            if customer_id and dodo_payments.is_configured():
                tier, primary = dodo_payments.entitlement_from_subscriptions(
                    dodo_payments.list_subscriptions(customer_id))
            else:
                # No API to ask (misconfigured): fall back to the event itself.
                tier, primary = dodo_payments.tier_from_event_only(ident, old_tier), sub_id

            cur.execute("UPDATE users SET plan_tier = %s, is_pro = %s, "
                        "dodo_customer_id = COALESCE(NULLIF(%s,''), dodo_customer_id), "
                        "dodo_subscription_id = NULLIF(%s,'') WHERE id = %s;",
                        (tier, tier in ("pro", "ultimate"), customer_id, primary, user_id))
            if cur.rowcount != 1:
                raise RuntimeError(f"plan write matched {cur.rowcount} rows for {clerk_id}")
            # The referral counts HERE, after the plan write succeeded: any upgrade into a
            # paid tier (free -> Pro, free -> Ultimate, Pro -> Ultimate). Renewals and
            # downgrades never reach it. grant_referral_reward's UNIQUE(referred_user_id)
            # is the real once-only guard, so a Pro -> Ultimate after a Pro grant is a
            # no-op. It runs in THIS transaction so a rollback above can't leave a reward
            # granted for a plan write that never happened.
            reward = None
            if (tier in ("pro", "ultimate")
                    and _TIER_RANK.get(tier, 0) > _TIER_RANK.get(old_tier, 0)):
                reward = grant_referral_reward(cur, user_id)
            # Spend the coins that paid for this checkout's discount, once.
            _red = ident.get("coin_redemption") or ""
            if _red and ident["type"] in dodo_payments.ACTIVATING_EVENTS:
                cur.execute("UPDATE coin_redemptions SET status = 'redeemed', redeemed_at = NOW() "
                            "WHERE code = %s AND status = 'pending' RETURNING user_id, coins;", (_red,))
                _rr = cur.fetchone()
                if _rr:
                    cur.execute("UPDATE users SET coins = GREATEST(COALESCE(coins,0) - %s, 0) "
                                "WHERE id = %s;", (_rr[1], _rr[0]))
        conn.commit()
        if reward:
            log.info(f"Referral reward: referrer {reward['referrer_user_id']} "
                     f"+{reward['coins']} coins ({reward['currency']} "
                     f"{reward['amount_minor']/100:.2f}) for referred user {user_id}")
    except Exception:
        conn.rollback()
        raise
    finally:
        db_pool.putconn(conn)
    rank = {"free": 0, "pro": 1, "ultimate": 2}
    direction = ("upgrade" if rank.get(tier, 0) > rank.get(old_tier, 0)
                 else "downgrade" if rank.get(tier, 0) < rank.get(old_tier, 0) else "renew")
    return clerk_id, tier, direction


def org_membership(conn, clerk_id: str, org_key=None):
    """orgs.membership_for with the only email it may use: the Clerk-verified one."""
    with conn.cursor() as cur:
        email = verified_email_for(cur, clerk_id)
    conn.commit()
    return orgs.membership_for(conn, clerk_id, email, org_key)


def _merge_from_clerk_event(data: dict):
    """Fold duplicate identities for the verified email on a signed Clerk user event."""
    email = verified_primary_email(data)
    if not email or not db_pool:
        return None
    conn = db_pool.getconn()
    try:
        # Keep this row's email in step first, or a user who *changed* their address to
        # one they already own would never be seen as a duplicate.
        clerk_id = data.get("id")
        if clerk_id:
            with conn.cursor() as cur:
                # Upsert: the webhook can arrive before the browser's first profile POST
                # has created the row, and a verified address dropped on the floor there
                # is never recovered.
                cur.execute("INSERT INTO users (clerk_id, email, verified_email, name) "
                            "VALUES (%s, %s, %s, 'User') "
                            "ON CONFLICT (clerk_id) DO UPDATE SET "
                            "verified_email = EXCLUDED.verified_email, "
                            "email = COALESCE(users.email, EXCLUDED.email);",
                            (clerk_id, email, email))
                conn.commit()
        return merge_accounts_by_email(conn, email)
    except Exception as e:
        log.warning(f"account merge failed for {email}: {e}")
        telemetry.capture(e, route="clerk-webhook-merge")
        try:
            conn.rollback()
        except Exception:
            pass
        return None
    finally:
        db_pool.putconn(conn)


# Every place a signed-in person's data lands, keyed the way that table keys it. Kept
# as data rather than a chain of statements so a table added later has one obvious place
# to be registered for erasure.
_ERASE_BY_CLERK_ID = (
    # (table, action) - "delete" removes the rows, "detach" keeps a row that has a
    # reason to outlive the account but strips everything that points at the person.
    ("feedback_votes", "DELETE FROM feedback_votes WHERE clerk_id = %s"),
    ("support_tickets", "DELETE FROM support_tickets WHERE clerk_id = %s"),  # replies cascade
    ("device_profiles", "DELETE FROM device_profiles WHERE clerk_id = %s"),
    ("risk_ip_log", "DELETE FROM risk_ip_log WHERE clerk_id = %s"),
    ("organization_members", "DELETE FROM organization_members WHERE clerk_id = %s"),
    # A key must stop working the moment its owner is gone; the row stays so usage
    # history for the key hash still adds up.
    ("api_keys", "UPDATE api_keys SET revoked_at = COALESCE(revoked_at, NOW()), "
                 "clerk_id = NULL WHERE clerk_id = %s"),
    # Abuse history is kept for the ban-evasion checks, minus who and where.
    ("risk_events", "UPDATE risk_events SET clerk_id = NULL, ip = NULL, device_id = NULL "
                    "WHERE clerk_id = %s"),
)
_ERASE_BY_USER_ID = (
    # Payment records are the business's books (GST requires keeping them); only the
    # link to the person is removed. Referrals keep the other party's credit.
    ("subscriptions", "UPDATE subscriptions SET user_id = NULL WHERE user_id = %s"),
    ("referrals", "UPDATE referrals SET referrer_user_id = NULL WHERE referrer_user_id = %s"),
    ("referrals", "UPDATE referrals SET referred_user_id = NULL WHERE referred_user_id = %s"),
    ("user_preference_audit", "DELETE FROM user_preference_audit WHERE user_id = %s"),
    # Last: cascades to active_sessions, user_preferences and user_job_applications.
    ("users", "DELETE FROM users WHERE id = %s"),
)


def erase_user_data(conn, clerk_id: str) -> dict:
    """Remove our copy of one person's data after they delete their Clerk account.

    Before this, a deleted account left its email, resume text, profile, applications,
    device fingerprints and IP history in Postgres indefinitely - while the privacy
    policy told people they could have it deleted. Clerk is the system of record for the
    account; its signed `user.deleted` event is the trigger (see the Clerk webhook).

    Each statement runs in its own savepoint: a table that does not exist on this
    deployment (the risk and API-key tables are created lazily by their own modules)
    must not abort the whole erasure and leave the rest in place.
    Returns {table: rows_affected} for the log line.
    """
    affected: dict = {}

    def run(table, sql, arg):
        with conn.cursor() as cur:
            cur.execute("SAVEPOINT erase_step")
            try:
                cur.execute(sql, (arg,))
                affected[table] = affected.get(table, 0) + cur.rowcount
                cur.execute("RELEASE SAVEPOINT erase_step")
            except psycopg2.errors.UndefinedTable:
                cur.execute("ROLLBACK TO SAVEPOINT erase_step")

    with conn.cursor() as cur:
        cur.execute("SELECT id FROM users WHERE clerk_id = %s", (clerk_id,))
        row = cur.fetchone()
    for table, sql in _ERASE_BY_CLERK_ID:
        run(table, sql, clerk_id)
    if row:
        for table, sql in _ERASE_BY_USER_ID:
            run(table, sql, row[0])
    conn.commit()
    return affected


# /v1/me: the signed-in person's own profile, feed, tracker and alerts, over the same API key
# or OAuth token as the rest of /v1, so Claude, ChatGPT, Cursor and the CLI can do what the
# Profile, Feed and Saved tabs do. Each route is the web app's own handler, run as the key's
# owner (see v1_me_route), so validation, paywalls and side effects cannot drift between the
# two. Deliberately absent: deleting the account, API keys, payouts and billing - an agent
# acting on a prompt is the wrong place for those, and the web app keeps them.
V1_ME_ROUTES = {
    ("GET", "profile"): "/api/user/profile",
    ("POST", "profile"): "/api/user/onboarding",
    ("GET", "feed"): "/api/jobs",
    ("GET", "applications"): "/api/user/applications",
    ("POST", "applications"): "/api/user/applications",
    ("POST", "applications/remove"): "/api/user/applications/remove",
    ("GET", "company-alerts"): "/api/user/company-alerts",
    ("POST", "company-alerts"): "/api/user/company-alerts",
    ("GET", "email-alerts"): "/api/user/email-alerts",
    ("POST", "email-alerts"): "/api/user/email-alerts",
}

# Every key POST /v1/me/profile accepts. The web wizard always posts the whole profile;
# an agent sends only what changed, so the route merges onto the stored one first.
PROFILE_FIELDS = ("stage", "college", "branch", "cgpa", "exp", "skills", "fields", "cities",
                  "modes", "kinds", "pay", "education", "education_status", "field_of_study",
                  "grad_month", "grad_year", "categories", "work_auth", "location_countries",
                  "employment_types", "leadership_track", "routes", "completed")


def profile_options() -> dict:
    """The values each profile field accepts, for an agent filling the profile in."""
    return {
        "stage": ["in_college", "professional"],
        "education": [k for k, _ in UI_EDUCATION_LEVELS],
        "education_status": ["pursuing", "completed"],
        "leadership_track": ["ic", "manager"],
        "modes": ["remote", "office"],
        "routes": {"authorized": "Roles where I already have the right to work",
                   "sponsored": "Roles that sponsor a visa",
                   "borderless": "Remote roles open across borders"},
        "employment_types": {v: label for v, label, _g in taxonomy.EMPLOYMENT_TYPES},
        "categories": {p: taxonomy.CATEGORY_INDEX[p]["name"] for p in taxonomy.CATEGORY_ORDER},
        "countries": {code: {"name": taxonomy.COUNTRY_NAME.get(code, code),
                             "work_auth": c.get("visas") or []}
                      for r in taxonomy.REGIONS for c in r["countries"]
                      for code in [c["code"]]},
        "work_auth_statuses": dict(taxonomy.VISA_LABEL),
        "cities": sorted(taxonomy.CITY_ALIASES),
        "application_statuses": {s: APPLICATION_STATUS_LABEL[s] for s in APPLICATION_STATUSES},
        "notes": {
            "exp": "[min, max] years of experience, e.g. [0, 2].",
            "pay": "[min, max] expected pay; the web app shows it in thousands per year.",
            "cities": "Free text; synonyms match ('bangalore' finds Bengaluru). The list is "
                      "the cities with known aliases, not a limit.",
            "work_auth": "Map of country code to the statuses the person holds there, e.g. "
                         "{\"in\": [\"citizen\"], \"us\": [\"need_sponsorship\"]}. "
                         "'authorised' means 'I can work here' without naming the document.",
            "location_countries": "Country codes the person wants to work in.",
            "completed": "true once stage, categories, places and work_auth are set, so the "
                         "web app stops showing the onboarding wizard.",
        },
    }


def merge_profile_patch(current: dict, onboarded: bool, patch: dict) -> dict:
    """The full /api/user/onboarding body for `patch` applied over `current`.

    Strict where the web route is lenient: the route drops an unknown category or country
    silently, which is right for a form that only offers valid options, and wrong for an
    agent, which needs to hear that "software" is not a category id so it can look one up.
    Raises ValueError naming every rejected value.
    """
    unknown = sorted(set(patch) - set(PROFILE_FIELDS))
    errors = []
    if unknown:
        errors.append("unknown field(s) " + ", ".join(unknown) + "; allowed: "
                      + ", ".join(PROFILE_FIELDS))

    def bad(field, values, allowed):
        miss = [v for v in values if v not in allowed]
        if miss:
            errors.append(f"{field}: {', '.join(map(str, miss))} not recognised "
                          "(call profile_options for the accepted values)")

    def as_list(field):
        v = patch.get(field)
        if v is None:
            return []
        if isinstance(v, str):
            v = [x.strip() for x in v.split(",") if x.strip()]
        if not isinstance(v, list):
            errors.append(f"{field} must be a list")
            return []
        return v

    for f in ("skills", "fields", "cities", "modes", "kinds", "categories",
              "location_countries", "employment_types", "routes"):
        if f in patch:
            patch[f] = as_list(f)
    if "categories" in patch:
        bad("categories", patch["categories"], taxonomy.CATEGORY_INDEX)
    if "location_countries" in patch:
        patch["location_countries"] = [str(c).lower() for c in patch["location_countries"]]
        bad("location_countries", patch["location_countries"], taxonomy.COUNTRY_TO_SCOPE)
    if "employment_types" in patch:
        bad("employment_types", patch["employment_types"],
            {v for v, _l, _g in taxonomy.EMPLOYMENT_TYPES})
    if "routes" in patch:
        bad("routes", patch["routes"], ELIGIBILITY_ROUTES)
    if "modes" in patch:
        bad("modes", patch["modes"], feed_relax.WORK_MODE_IDS)
    if patch.get("stage") not in (None, "in_college", "professional"):
        errors.append("stage must be in_college or professional")
    if patch.get("education") not in (None, "", *[k for k, _ in UI_EDUCATION_LEVELS]):
        errors.append("education must be one of " + ", ".join(k for k, _ in UI_EDUCATION_LEVELS))
    if patch.get("leadership_track") not in (None, "", "ic", "manager"):
        errors.append("leadership_track must be ic or manager")
    if "work_auth" in patch:
        wa = patch["work_auth"]
        if not isinstance(wa, dict):
            errors.append("work_auth must be an object of country code -> list of statuses")
        else:
            wa = {str(k).lower(): ([v] if isinstance(v, str) else list(v or []))
                  for k, v in wa.items()}
            bad("work_auth countries", list(wa), taxonomy.COUNTRY_TO_SCOPE)
            bad("work_auth statuses", sorted({x for v in wa.values() for x in v}),
                taxonomy.VISA_LABEL)
            patch["work_auth"] = wa
    for f, lo, hi in (("exp", 0, 60), ("pay", 0, 100000)):
        if f in patch:
            v = patch[f]
            if (not isinstance(v, list) or len(v) != 2
                    or not all(isinstance(x, (int, float)) and lo <= x <= hi for x in v)
                    or v[0] > v[1]):
                errors.append(f"{f} must be [min, max] numbers between {lo} and {hi}")
    if errors:
        raise ValueError("; ".join(errors))

    body = dict(current or {})
    for k in ("plan_tier", "is_pro", "referral_code", "coins", "friends_joined",
              "onboarding_completed", "platform_role", "organization", "telegram"):
        body.pop(k, None)
    completed = patch.pop("completed", None)
    body.update(patch)
    body["status"] = "Student" if body.get("stage") == "in_college" else "Already working"
    body["completed"] = bool(onboarded) if completed is None else bool(completed)
    # None, not absent: the route's INSERT coalesces these, and its defaults ("dev@local",
    # "User") would otherwise overwrite the real email and name on every agent edit.
    body["email"] = None
    body["name"] = None
    body.pop("referred_by_code", None)
    return body


def api_index() -> dict:
    """What /v1 answers, served at /v1 without a key.

    Unauthenticated on purpose: the first thing anyone does with an API is try to find
    out what it offers, and making that step require the credential they are trying to
    decide whether to buy is a self-inflicted wound. It exposes no data.
    """
    return {
        "name": "Guaq AI jobs API",
        "version": "1",
        "auth": "Authorization: Bearer guaq_sk_...  (or X-API-Key, or ?api_key=)",
        "keys": "Create one in your profile at https://jobs.guaqai.me/profile",
        "endpoints": {
            "GET /v1/jobs": "Filtered, cursor-paginated postings. Filters: q, company, "
                            "domain, category, role_type, employment_type, seniority, "
                            "leadership, org_type, education, location_scope, city, "
                            "work_mode, tech, visa, campus, yoe_min, yoe_max, grad_year, "
                            "seen_after, seen_before, posted_after, posted_before, scraped_after, active, limit, cursor",
            "GET /v1/jobs/count": "How many rows the same filters match",
            "GET /v1/jobs/{id}": "One posting",
            "GET /v1/companies": "Employers with live role counts",
            "GET /v1/companies/{name}": "One employer's hiring profile and flow",
            "GET /v1/export": "Bulk pull of the same filters. format=jsonl|csv|parquet",
            "GET /v1/signals/{name}": "Market intelligence (organisation seats). "
                                      "overview, technologies, vendors, flow, india, gcc, "
                                      "quant, it_services, semis, baskets, sector, "
                                      "function_mix",
            "GET /v1/intel/{name}": "Hiring intelligence (organisation seats): tickers, series, "
                                    "compare, movers, geography, visa, skills, lifecycle, "
                                    "earnings and more. GET /v1/intel lists them",
            "GET /v1/datasets": "Bulk daily Parquet panels (Team/Enterprise organisations): "
                                "company_daily, company_breakdown, market_breakdown, entity_map, "
                                "ticker_features, ticker_signals, earnings_events. Hive layout, S3-compatible",
            "GET /v1/meta": "Your plan, quota, and the vocabularies the filters accept",
            "GET /v1/me/profile": "Your saved profile (not charged to the quota)",
            "POST /v1/me/profile": "Update any profile fields; the rest are kept",
            "GET /v1/me/options": "The values each profile field accepts",
            "GET /v1/me/feed": "Your personalised feed, ranked against your profile",
            "GET /v1/me/applications": "Your tracker: saved and applied roles with status",
            "POST /v1/me/applications": "Save a role or set its status {job_id, status, remarks}",
            "POST /v1/me/applications/remove": "Remove a role from your tracker {job_id}",
            "GET /v1/me/company-alerts": "Companies you follow",
            "POST /v1/me/company-alerts": "{track: name} or {untrack: name}",
            "GET /v1/me/email-alerts": "Email alert state",
            "POST /v1/me/email-alerts": "{enabled: true|false}",
        },
        "quota": "Every response carries X-RateLimit-Used and X-RateLimit-Limit.",
        "clients": {
            "cli": "https://jobs.guaqai.me/v1/cli   (save as guaq_cli.py)",
            "mcp": "https://jobs.guaqai.me/v1/mcp   (save as guaq_mcp.py, point your MCP "
                   "host at it with GUAQ_API_KEY set)",
            "shared": "https://jobs.guaqai.me/v1/client   (save as guaq_client.py beside "
                      "either of the above - both import it)",
            "note": "Stdlib only. No pip install.",
        },
        "enterprise": "hello@guaqai.me",
    }


def tier_allows(plan_tier: str, feature: str) -> bool:
    """Single place that answers "does this plan include X".

    Every gate reads this rather than testing `is_pro` inline - the referral finder was
    sold as an Ultimate benefit while its endpoint checked nothing at all.
    """
    tier = (plan_tier or "free").strip().lower()
    if feature == "unlimited_feed":
        return tier in ("pro", "ultimate")
    if feature == "referrals":
        return tier == "ultimate"
    if feature == "company_alerts":
        return tier in ("pro", "ultimate")
    return False


def months_until(grad_year, grad_month) -> int | None:
    """Months from now until the stated graduation, or None if we weren't told."""
    try:
        y = int(grad_year)
    except (TypeError, ValueError):
        return None
    try:
        m = int(grad_month)
    except (TypeError, ValueError):
        m = 6                        # mid-year is the least-wrong guess for "some time in Y"
    if not (1 <= m <= 12) or not (2000 <= y <= 2100):
        return None
    today = datetime.date.today()
    return (y - today.year) * 12 + (m - today.month)


def _safe_prefs(prefs_str: str) -> dict:
    """Parse a `user_prefs` query param, returning {} for anything unusable.

    The caller controls this string, so a malformed one must not 500 the feed.
    """
    try:
        p = json.loads(prefs_str or "{}")
        return p if isinstance(p, dict) else {}
    except Exception:
        return {}


def authorised_scopes(prefs: dict) -> list[str]:
    """The `location_scope` values this person can work in without sponsorship."""
    auth = prefs.get("work_auth") or {}
    if not isinstance(auth, dict):
        return []
    out = []
    for code, statuses in auth.items():
        if not statuses:
            continue
        scope = taxonomy.COUNTRY_TO_SCOPE.get(str(code).strip().lower())
        # "I would need sponsorship" is the one status that is *not* authorisation - it
        # is the user telling us this country is the international case for them.
        if scope and any(s != "need_sponsorship" for s in statuses):
            out.append(scope)
    return sorted(set(out))


# --- Eligibility routes ---------------------------------------------------------------
# "Remote" is not one thing, and treating it as one is what produced two separate live
# complaints: remote US roles shown to someone with no US work authorisation, and no way
# at all to reach the roles a person genuinely CAN take abroad without a visa.
#
# The mistake was collapsing two independent questions into one three-state chip:
#   * WHERE does the work physically happen - office / hybrid / remote
#   * WHAT makes me allowed to take it - I already may / they sponsor / no permission needed
#
# Those are orthogonal. `work_arrangement` has always answered the first. These three
# routes answer the second, and the product of the two axes expresses every case people
# actually describe:
#
#   remote from home, in my own country ... arrangement=remote  × AUTHORIZED
#   office job in my own country ......... arrangement=on_site × AUTHORIZED
#   "Remote (US only)" and I'm in the US . arrangement=remote  × AUTHORIZED  (scope=us ∈ A)
#   "Remote (US only)" and I'm not ....... excluded by AUTHORIZED, which is the point
#   relocate abroad, they sponsor ........ arrangement=on_site × SPONSORED
#   remote for a foreign employer ........ arrangement=remote  × SPONSORED (they'd sponsor later)
#   remote contract/EOR gig abroad ....... arrangement=remote  × BORDERLESS
#
# BORDERLESS is the one that did not exist. It is the "my friend has a full-time job at a
# US SaaS company and a visa was never mentioned" case: the employer engages people
# wherever they are, through a contractor agreement or an employer-of-record, so work
# authorisation in the employer's country is simply not part of the transaction. Under
# the old model those roles were unreachable - `international` demanded evidence of visa
# sponsorship, which such an employer has no reason to ever mention.
ELIGIBILITY_ROUTES = ("authorized", "sponsored", "borderless")

# The application-tracking pipeline. Order matters for the UI (rendered as a ladder,
# earliest first) but nothing here enforces moving forward-only - "rejected" can follow
# any stage, and a user can jump straight from "applied" to "offer" if that's what
# actually happened. `saved` is the implicit start (a bookmark, not yet applied) and is
# never itself a value a status-update UI offers - clicking Apply is what creates the
# row at all, or moves an existing "saved" row to "applied".
APPLICATION_STATUSES = (
    "saved", "visited", "applied", "oa", "phone_screen", "technical_interview",
    "behavioral_interview", "onsite", "offer", "rejected", "withdrawn", "ghosted",
    "not_applied",
)
# `visited` is what an Apply click actually proves: a career page opened in a new tab.
# Calling that "Applied" (which is what this used to record) made the Saved tab claim
# applications nobody had sent, and there is no way back from a lie the user never told.
# The row still gets created on the click - it is only the claim that waits for them to
# confirm it, and `not_applied` is the other answer, with the reason kept in `history`.
APPLICATION_STATUS_LABEL = {
    "saved": "Saved", "visited": "Opened, not applied",
    "not_applied": "Decided not to apply", "applied": "Applied", "oa": "Online Assessment",
    "phone_screen": "Phone Screen", "technical_interview": "Technical Interview",
    "behavioral_interview": "Behavioral Interview", "onsite": "Onsite",
    "offer": "Offer", "rejected": "Rejected", "withdrawn": "Withdrawn",
    "ghosted": "Ghosted (no response)",
}
# Where a tracker status change came from (stored on each history entry, see
# apply_tracking.py): the row an Apply click creates, the tracker's own status dropdown,
# the "why didn't you apply" dialog, the feed's Save button, the "did you apply?" prompt.
APPLICATION_SOURCES = ("apply_click", "tracker_dropdown", "why_dialog", "save_button",
                       "apply_prompt", "connector", "other")
# The legacy `?auth=` values, which still arrive from saved links and the E2E suites.
LEGACY_AUTH_MODES = {
    "all": ("authorized", "sponsored", "borderless"),
    "national": ("authorized",),
    "international": ("sponsored",),
}


def needs_sponsorship_everywhere(prefs: dict) -> bool:
    """Stated a country and that they would need sponsorship there, and named nowhere they
    may already work (an F-1 student in the US). Not the same as never having answered."""
    auth = prefs.get("work_auth") or {}
    if not isinstance(auth, dict) or authorised_scopes(prefs):
        return False
    return any("need_sponsorship" in (statuses or []) for statuses in auth.values())


def eligibility_route_sql(routes, auth_scopes, city_patterns, needs_sponsorship: bool = False):
    """`(sql, params)` for "I could actually take this job", or `(None, [])` for no
    restriction.

    The arms are OR-ed: a role qualifies if ANY selected route reaches it. Everything
    else in the feed AND-s, which is the right default, but AND-ing these would be
    incoherent - no single row is simultaneously in my country and abroad.

    `city_patterns` (the saved home-city preference) is folded INTO the authorized arm
    rather than AND-ed across the whole query. That placement is the fix for a real
    reported bug: a user's saved cities were Bangalore and Hyderabad, and AND-ing them on
    top of "abroad, and sponsors a visa" is unsatisfiable by construction - a role in
    Zurich is not in Bangalore - so the feed returned 0 and looked like missing data.
    "Cities I want to live in" is a statement about roles I would take *locally*; it has
    nothing to say about a role I would relocate for or invoice from home.
    """
    if not auth_scopes and not needs_sponsorship:
        # Nothing to compare against - with no stated authorisation every route is
        # vacuous, and guessing one would hide roles rather than protect anyone.
        return None, []
    # Someone who said they need sponsorship wherever they named has no "authorised" home,
    # but is still protected from roles that state they will not sponsor: the routes run
    # with an empty home, so only likely sponsors, location-free roles that do not refuse,
    # and roles open worldwide pass.
    auth_scopes = list(auth_scopes or [])
    routes = [r for r in (routes or ()) if r in ELIGIBILITY_ROUTES]
    if not routes or len(routes) == len(ELIGIBILITY_ROUTES):
        # All three selected is genuinely "no eligibility restriction" only if the
        # unreachable rows are still excluded, so it is NOT a short-circuit: a role that
        # states it will not sponsor, abroad, is reachable by none of the three.
        routes = list(ELIGIBILITY_ROUTES)

    arms, params = [], []
    for route in routes:
        if route == "authorized":
            # `unspecified` scope is the plurality of the index (38,911 active rows) and
            # absent must never exclude - a posting that failed to name a country is not
            # evidence that it is abroad. It is admitted here unless it states a refusal.
            # A role offered in several countries ("Bengaluru; Singapore", "Remote - APAC")
            # is one they may take when ANY of its countries is one they may work in.
            arm = ("(LOWER(COALESCE(location_scope,'unspecified')) = ANY(%s)"
                   " OR location_scopes && %s::text[]"
                   " OR (LOWER(COALESCE(location_scope,'')) IN ('remote','unspecified')"
                   "     AND visa_supported IS NOT FALSE"
                   "     AND requires_local_residence IS NOT TRUE))")
            arm_params = [auth_scopes, list(auth_scopes)]
            if city_patterns:
                # A globally-remote role has no city to match, so requiring one would
                # discard exactly the roles a "Remote" city preference is asking for.
                arm = ("(" + arm + " AND (LOWER(COALESCE(location, '')) LIKE ANY(%s)"
                       " OR LOWER(COALESCE(location_scope,'')) = 'remote'))")
                arm_params.append(city_patterns)
            arms.append(arm)
            params.extend(arm_params)
        elif route == "sponsored":
            # Not `visa_supported IS TRUE`: that is stated on under 2% of the index and
            # its absence is not a no. A stated refusal stays absolute; everything else
            # is ranked by likelihood. See inference.py.
            # `requires_local_residence IS NOT TRUE` is the other half of the refusal
            # test, and it was missing. A stated refusal was only ever detected as
            # citizenship or work-authorisation language, so "must be a permanent
            # resident of the United States", "only candidates residing in Germany" and
            # "must be based in the New York metro area" all read as "sponsorship not
            # mentioned" and were served to people who would need a visa. An employer
            # who says you must ALREADY live there is telling you it is not moving you.
            arms.append(
                "(LOWER(COALESCE(location_scope,'unspecified')) <> ALL(%s)"
                " AND LOWER(COALESCE(location_scope,'')) NOT IN ('remote','unspecified')"
                " AND visa_supported IS NOT FALSE"
                " AND requires_local_residence IS NOT TRUE"
                " AND (visa_supported IS TRUE OR COALESCE(visa_likelihood, 0) >= %s))")
            params.extend([auth_scopes, inference.SPONSOR_FEED_THRESHOLD])
        elif route == "borderless":
            # Deliberately narrow, and it must stay that way. Only two things make a role
            # takeable from another country with no permission at all: the employer scoped
            # it to the whole world, or it SAYS it hires internationally (an EOR, a
            # contractor agreement - `hires_globally`, a stated fact, never inferred).
            #
            # "remote + employment_type=contract" is NOT sufficient and must not be added:
            # a W2 staffing contract in Ohio is a contract role that still requires US
            # work authorisation, and there are 49,773 contract rows to get wrong.
            # A residency requirement is absolute here, not merely a signal: this route
            # is "I stay where I am", and "you must live in X" is the exact negation of
            # it. A globally-remote posting that also says "must reside in the EU" is
            # not globally remote.
            arms.append(
                "(visa_supported IS NOT FALSE"
                " AND requires_local_residence IS NOT TRUE"
                " AND (LOWER(COALESCE(location_scope,'')) = 'remote'"
                "      OR hires_globally IS TRUE))")

    return "(" + " OR ".join(arms) + ")", params


def record_preference_write(cur, user_id: int, source: str, ip: str = "",
                            user_agent: str = "") -> None:
    """Snapshot a user's preferences immediately AFTER they are written, with who wrote
    them and from where.

    This exists because of a question nobody could answer: an account reported that its
    profile had been "reset to empty" and the row in Postgres was completely intact -
    college, CGPA, skills, categories, a July 2027 graduation, all present. Two
    explanations fitted equally well (the client displayed defaults, or something really
    did write and something else restored it) and there was NO record able to tell them
    apart. The access log holds a URL and a status code; it cannot say what a request
    changed.

    So: one row per write, holding the full new value. That makes "was this profile ever
    actually emptied, and by what" a query rather than an argument. Deliberately
    append-only and deliberately cheap - one INSERT ... SELECT against a row already in
    the buffer cache, on a path that runs a handful of times per user per lifetime.

    Never raises: an audit-trail failure must not fail the write it is auditing. That
    ordering is the point - the user's save is the thing that matters, this is the note
    about it. It is written inside the caller's transaction so it commits with the change
    it describes, and rolls back with it too; a log of a write that did not happen would
    be worse than no log.
    """
    try:
        cur.execute(
            """
            INSERT INTO user_preference_audit (user_id, source, client_ip, user_agent,
                                               snapshot)
            SELECT %s, %s, %s, %s, to_jsonb(p) - 'user_id'
              FROM user_preferences p WHERE p.user_id = %s;
            """,
            (user_id, source, (ip or "")[:64], (user_agent or "")[:200], user_id))
    except Exception as e:
        log.warning("preference audit write failed for user %s (%s): %s",
                    user_id, source, e)


def role_type_condition(role_types, broad: bool = False) -> str:
    """SQL for "the job is at one of these rungs", with one deliberate widening.

    A posting titled "Software Engineer I" or "Associate Engineer" that asks for no
    experience *is* a new-grad role. The classifier files it as `junior` because that is
    what the title literally says, and it is right to - but a graduating student asking
    for new-grad roles wants those, and excluding them is the difference between a feed
    and an empty page.

    Measured on the live index: Hyderabad holds 10 rows classified `new_grad` and 118
    classified `junior` with yoe_min <= 1. Filtering on the label alone hid 92% of what
    that student could actually apply to.

    The widening is deliberately one-directional and bounded by stated experience: junior
    roles wanting two or more years stay out.
    """
    base = "LOWER(COALESCE(role_type, 'internship')) = ANY(%s)"
    wanted = {str(r).strip().lower() for r in (role_types or [])}
    extra = []
    if "new_grad" in wanted:
        extra.append("(LOWER(COALESCE(role_type,'')) = 'junior' AND COALESCE(yoe_min, 0) <= 1)")
    if broad:
        # Used only when the exact filter leaves too little. "Trainee" is an internship in a lot
        # of the world's job-board English, and an entry-level full-time role that asks for at
        # most a year is one a new graduate can take whatever the title calls it.
        if "internship" in wanted:
            extra.append("LOWER(COALESCE(employment_type,'')) = 'trainee'")
        if "new_grad" in wanted:
            extra.append("(LOWER(COALESCE(employment_type,'full_time')) IN ('full_time','full-time','permanent')"
                         " AND COALESCE(yoe_min, 0) <= 1"
                         " AND LOWER(COALESCE(role_type,'')) NOT IN ('senior','lead_exec','internship'))")
    return "(" + base + "".join(" OR " + e for e in extra) + ")" if extra else base


# "Hours & contract" chips. Two independent questions that "full time" gets confused for:
#   hours     full time (about a working week) or part time
#   duration  permanent (no end date) or contract / temporary (an end date)
# A full-time contract is both Full time and Contract; a permanent part-time role is both
# Permanent and Part time. Most postings state neither, so Full time and Permanent keep every
# job that does not state the opposite; Part time, Contract, Freelance and Volunteer are
# explicit shapes and stay exact.
NOT_FULL_TIME = ["part_time", "part-time", "parttime", "volunteer", "freelance"]
NOT_PERMANENT = ["contract", "freelance", "volunteer", "fellowship", "postdoc",
                 "apprenticeship", "internship", "trainee"]


def employment_condition(kinds) -> tuple[str, list]:
    """SQL for the Hours & contract chips, OR-ed, or ("", []) when none were picked.

    Measured on the live index: about 74,000 permanent, contract and fellowship rows are
    full-time jobs that a literal `employment_type = 'full_time'` test hid."""
    wanted = [str(k).strip().lower() for k in (kinds or []) if str(k).strip()]
    parts, params = [], []
    for chip, excluded in (("full_time", NOT_FULL_TIME), ("permanent", NOT_PERMANENT)):
        if chip in wanted:
            parts.append("(LOWER(COALESCE(role_type,'')) <> 'internship'"
                         " AND LOWER(COALESCE(employment_type,'full_time')) <> ALL(%s))")
            params.append(excluded)
    rest = [k for k in wanted if k not in ("full_time", "permanent")]
    if rest:
        parts.append("LOWER(COALESCE(employment_type,'full_time')) = ANY(%s)")
        params.append(sorted(set(taxonomy.employment_type_values(rest))))
    if not parts:
        return "", []
    return "(" + " OR ".join(parts) + ")", params


def kind_condition(role_types, employment_kinds, broad: bool = False) -> tuple[str, list]:
    """The "Type of role" chips as ONE condition.

    Two groups, shown apart in the UI. Level (internship, new grad, experienced: role_type)
    says which stages; Hours & contract (employment_type) narrows the jobs. So it reads:
        internships (if ticked)  OR  (job levels ticked  AND  hours/contract ticked)
    "Internship + Full time" is every internship plus full-time jobs; "New grad + Part time"
    is part-time new-grad roles. The old AND of the two columns asked for internships that
    are also non-internship jobs: 12 rows out of 456,602, and it emptied feeds."""
    levels = sorted({str(r).strip().lower() for r in (role_types or []) if str(r).strip()})
    jobs = [r for r in levels if r != "internship"]
    emp_sql, emp_params = employment_condition(employment_kinds)
    job_parts, job_params = [], []
    if jobs:
        job_parts.append(role_type_condition(jobs, broad))
        job_params.append(jobs)
    if emp_sql:
        job_parts.append(emp_sql)
        job_params.extend(emp_params)
    parts, params = [], []
    if "internship" in levels:
        parts.append(role_type_condition(["internship"], broad))
        params.append(["internship"])
    if job_parts:
        parts.append("(" + " AND ".join(job_parts) + ")" if len(job_parts) > 1 else job_parts[0])
        params.extend(job_params)
    if not parts:
        return "", []
    return ("(" + " OR ".join(parts) + ")" if len(parts) > 1 else parts[0]), params


def work_mode_condition(modes) -> str:
    """"remote" keeps roles stated remote; "office" keeps every role not stated remote.

    Two modes because that is the real question (do I have to be at an office), and "office"
    keeps the unstated majority because 66% of rows never say: most of those are office roles,
    and hiding them to enforce a preference the posting cannot speak to emptied feeds. Both, or
    neither, filters nothing."""
    m = set(feed_relax.normalize_work_modes(modes))
    remote = ("(LOWER(COALESCE(work_arrangement,'')) = 'remote'"
              " OR LOWER(COALESCE(location_scope,'')) = 'remote')")
    if m == {"remote"}:
        return remote
    if m == {"office"}:
        return "NOT " + remote
    return ""


def category_prefix_conditions(paths) -> tuple[str, list]:
    """SQL for "the job is in any of these categories, or in a child of one".

    A prefix match, not equality, so choosing a parent card ("Engineering") reaches every
    subcategory beneath it *and* the roles that only matched the parent itself - the misc
    roles no subcategory names. Dropping those is how a category filter quietly loses real
    jobs, which is the failure this codebase keeps re-learning in a new place each time.
    """
    clean = sorted({str(p).strip().lower() for p in (paths or []) if str(p).strip()})
    if not clean:
        return "", []
    # Reject anything that isn't a real path: this reaches SQL as a LIKE pattern, and an
    # unvalidated value would let a caller inject wildcards that match everything.
    known = [p for p in clean if p in taxonomy.CATEGORY_INDEX]
    if not known:
        # The caller DID choose categories; we just don't recognise any of them. Returning
        # no condition means the feed silently widens to the entire index while the user
        # believes it is filtered - the inverse of the starvation bug this file keeps
        # re-learning, and just as dishonest. It can't be made to narrow to nothing either
        # (that is an empty feed with no explanation), so it stays wide and says so, which
        # is the only version an operator can actually act on. Reachable in practice when
        # a saved preference names a category a later taxonomy edit renamed or removed.
        log.warning("category filter ignored - none of %s is a known category path; "
                    "this request is NOT category-filtered", clean[:8])
        return "", []
    clean = known
    return ("(category_path = ANY(%s) OR category_path LIKE ANY(%s))",
            [clean, [p + "/%" for p in clean]])


def still_studying(prefs: dict) -> bool:
    """Yet to graduate and without real work experience: someone who can only take entry-level
    roles, whatever they ticked. A student working part time through a degree with two or more
    years behind them is not held to this."""
    p = prefs or {}
    studying = (str(p.get("stage") or "") == "in_college"
                or str(p.get("status") or "").strip().lower() == "student"
                or str(p.get("education_status") or "") == "pursuing")
    if not studying:
        m = months_until(p.get("grad_year"), p.get("grad_month"))
        studying = m is not None and m > 0
    exp = p.get("exp") or []
    try:
        lo = float(exp[0]) if exp else 0.0
    except (TypeError, ValueError):
        lo = 0.0
    return studying and lo < 2


# What someone still studying may be shown: internships and new-grad roles, plus junior roles
# asking at most a year (a "Software Engineer I" wanting no experience is a new-grad role).
# Not mid, senior or above, whatever the engagement: a full-time, part-time or contract role
# graded II or III is not one a student can get. Students mostly keep the default 0-3 years
# slider, so the years filter alone let every "Engineer III" asking two years through.
# A roman grade in the title ("Engineer II", "SDET-III") is never entry level, whatever level
# the row was stored with: checked here too, so a row classified before the grade rule
# existed cannot reach a student. Internships are exempt ("Software Engineering Intern III").
# A title that says it is above entry level, whatever role_type the row was stored with
# (Oct 2026: "Senior ..." roles still reached students because the row read junior/mid).
# Careful with the words that are also entry-level job names: "Lead Generation Executive" is
# an entry sales role and "Staff Nurse" / "Staff Accountant" are entry roles, so "lead" must
# not be followed by "gen..." and "staff" counts only before an engineering-ladder noun.
# feed_index.SENIOR_TITLE_RE is the same pattern for Python; keep the two in step.
SENIOR_TITLE_SQL = feed_index.SENIOR_TITLE_SQL_FALLBACK
ENTRY_LEVEL_SQL = ("(LOWER(COALESCE(role_type,'')) = 'internship'"
                   " OR ((LOWER(COALESCE(role_type,'')) = 'new_grad'"
                   "      OR (LOWER(COALESCE(role_type,'')) = 'junior' AND COALESCE(yoe_min,0) <= 1))"
                   "     AND COALESCE(title,'') !~* '\\m(ii|iii|iv)\\M'"
                   f"     AND COALESCE(title,'') !~* '{SENIOR_TITLE_SQL}'"
                   f"     AND COALESCE(title,'') !~* '{feed_index.MANAGER_TITLE_SQL}'))")
# Gig work a student asked for (freelance, volunteer) at any level the posting does not
# state as above entry.
STUDENT_GIG_SQL = ("(LOWER(COALESCE(employment_type,'')) = ANY(%s)"
                   " AND LOWER(COALESCE(role_type,'')) NOT IN ('senior','lead_exec','founding_engineer')"
                   " AND (LOWER(COALESCE(role_type,'')) <> 'mid'"
                   "      OR 'seniority' = ANY(COALESCE(inferred_signals,'{}'))))")
# Rows that state neither a level nor years: the classifier's placeholder "mid, 2 years".
# Innocent until proven guilty, so a student sees them, ranked below the entry-level roles;
# never a role whose title or years say it is above entry.
UNSTATED_LEVEL_SQL = ("(LOWER(COALESCE(role_type,'')) IN ('junior','mid')"
                      " AND 'seniority' = ANY(COALESCE(inferred_signals,'{}'))"
                      " AND ('experience' = ANY(COALESCE(inferred_signals,'{}'))"
                      "      OR (role_type = 'mid' AND yoe_min = 2))"
                      " AND COALESCE(title,'') !~* '\\m(ii|iii|iv)\\M'"
                      f" AND COALESCE(title,'') !~* '{SENIOR_TITLE_SQL}'"
                      f" AND COALESCE(title,'') !~* '{feed_index.MANAGER_TITLE_SQL}')")


def new_grad_is_plausible(prefs: dict) -> bool:
    """Whether new-grad postings should be shown to this profile at all.

    A student graduating in three years cannot take a new-grad role that starts next
    summer, and showing them is what makes a fresher's feed read as noise. Professionals
    and anyone who didn't tell us keep seeing them - an unknown must widen, never narrow.
    """
    m = months_until(prefs.get("grad_year"), prefs.get("grad_month"))
    if m is None:
        return True
    return m <= NEW_GRAD_HORIZON_MONTHS


def _live_city_options() -> dict[str, list[dict]]:
    """{country_scope: [{"value","label","count"}, ...]} - the cities that actually exist.

    Built from the index rather than hardcoded, for the reason every other option list
    here is: a card that returns zero rows reads to the user as "there are no jobs in
    Pune", which is worse than not offering Pune at all. Ordered by live count, which is
    also the order the product wants ("sorted by most common cities").

    `location` is free scraped text, so this counts *substring* hits per known city name
    rather than grouping by it - grouping by the raw string would produce thousands of
    one-row "cities" like "Bengaluru, Karnataka, India (Hybrid)".
    """
    # Stale-while-revalidate, single-flight. Measured cold on prod: /api/taxonomy took
    # 26.7s, because this runs ~61 COUNT queries and every landing-page load fetches it -
    # and with a plain TTL cache every request arriving during a rebuild ran its own 61
    # queries on its own pooled connection. Now: the last good answer is always served
    # immediately; one background thread refreshes it when it is over an hour old (city
    # counts move slowly); the very first build happens once, at server start.
    snap = _CITY_OPTIONS
    if snap["data"] is not None:
        if time.time() - snap["at"] > 3600 and _city_refresh_lock.acquire(blocking=False):
            threading.Thread(target=_refresh_city_options, daemon=True).start()
        return snap["data"]
    with _city_build_lock:                       # first build: one builder, others wait
        if _CITY_OPTIONS["data"] is None:
            _CITY_OPTIONS["data"], _CITY_OPTIONS["at"] = _build_city_options(), time.time()
    return _CITY_OPTIONS["data"]


# {slug: (display label, an ILIKE pattern over the url column)} - the aggregator
# platforms worth naming individually, decided from live volume rather than the full
# ~40-host regex scraper.py's is_aggregator_url() matches against: on production,
# in.linkedin.com and unstop.com alone account for practically every aggregator row
# (1,510 and 1,257 of ~2,800 sampled at once), everything else (Hacker News, RemoteOK,
# Indeed, Naukri, ...) in the single digits each. Naming a platform with near-zero rows
# would just be an empty chip - exactly the trap _live_city_options() above already
# exists to avoid - so the long tail is one "Other job boards" bucket instead.
SOURCE_PLATFORMS = [
    ("linkedin", "LinkedIn", "%linkedin.com%"),
    ("unstop", "Unstop", "%unstop.com%"),
]


def _build_source_options() -> list[dict]:
    """[{"value","label","count"}, ...] - "direct" plus each named aggregator platform
    plus "other" for every aggregator host not named above, in that fixed order (not
    sorted by count: "Direct" belongs first regardless of its share, same reasoning as
    routes always listing "authorized" first). Same principle as _build_city_options():
    only offer a source a user could actually narrow to."""
    out = []
    if not db_pool:
        return out
    try:
        conn = db_pool.getconn()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) FROM jobs WHERE is_active AND is_aggregator IS NOT TRUE;")
                out.append({"value": "direct", "label": "Direct from the employer",
                            "count": cur.fetchone()[0]})
                other_patterns = []
                for slug, label, pat in SOURCE_PLATFORMS:
                    cur.execute(
                        "SELECT COUNT(*) FROM jobs WHERE is_active AND is_aggregator IS TRUE "
                        "AND LOWER(url) LIKE %s;", (pat,))
                    n = cur.fetchone()[0]
                    if n > 0:
                        out.append({"value": slug, "label": label, "count": n})
                    other_patterns.append(pat)
                other_where = " AND ".join(["LOWER(url) NOT LIKE %s"] * len(other_patterns))
                cur.execute(
                    "SELECT COUNT(*) FROM jobs WHERE is_active AND is_aggregator IS TRUE "
                    f"AND {other_where};", other_patterns)
                n = cur.fetchone()[0]
                if n > 0:
                    out.append({"value": "other", "label": "Other job boards", "count": n})
        finally:
            db_pool.putconn(conn)
    except Exception as e:
        log.warning(f"could not build source options: {e}")
        return []
    return out


_SOURCE_OPTIONS: dict = {"data": None, "at": 0.0}
_source_build_lock = threading.Lock()
_source_refresh_lock = threading.Lock()


def _refresh_source_options():
    try:
        fresh = _build_source_options()
        if fresh:
            _SOURCE_OPTIONS["data"], _SOURCE_OPTIONS["at"] = fresh, time.time()
    finally:
        _source_refresh_lock.release()


def _live_source_options() -> list[dict]:
    """Same stale-while-revalidate, single-flight pattern as _live_city_options() above
    - cheap here regardless (a handful of COUNT queries, not city's ~61 per rebuild),
    but a second, differently-shaped cache for a near-identical need is its own kind of
    trap, so this stays consistent with it rather than being "simpler because it can
    afford to be"."""
    snap = _SOURCE_OPTIONS
    if snap["data"] is not None:
        if time.time() - snap["at"] > 3600 and _source_refresh_lock.acquire(blocking=False):
            threading.Thread(target=_refresh_source_options, daemon=True).start()
        return snap["data"]
    with _source_build_lock:
        if _SOURCE_OPTIONS["data"] is None:
            _SOURCE_OPTIONS["data"], _SOURCE_OPTIONS["at"] = _build_source_options(), time.time()
    return _SOURCE_OPTIONS["data"]


# How many live roles each engagement chip would actually return, so onboarding never offers
# a card that shows zero ("Postdoc", "Fellowship"). Same stale-while-revalidate, single-flight
# shape as the city and source options above: one GROUP BY over the live rows, rebuilt in the
# background when over an hour old, and the last good answer served meanwhile.
_EMPLOYMENT_COUNTS: dict = {"data": None, "at": 0.0}
_emp_build_lock = threading.Lock()
_emp_refresh_lock = threading.Lock()
# A chip with fewer live roles than this is not offered in onboarding.
MIN_ROLES_FOR_ENGAGEMENT_CHIP = 10


def _build_employment_counts():
    """{chip id: live roles} for every chip whose count is worth knowing, or None on failure
    (a failed build must not be cached as "nothing exists"). Full time and Permanent are
    left out: they are the defaults and cover most of the index."""
    if not db_pool:
        return None
    try:
        conn = db_pool.getconn()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT LOWER(COALESCE(employment_type,'full_time')),"
                    "       LOWER(COALESCE(role_type,'')), COUNT(*)"
                    " FROM jobs WHERE is_active GROUP BY 1, 2;")
                rows = cur.fetchall()
        finally:
            db_pool.putconn(conn)
    except Exception as e:
        log.warning(f"could not build employment counts: {e}")
        return None
    by_emp: dict = {}
    by_role: dict = {}
    for emp, role, n in rows:
        by_emp[emp] = by_emp.get(emp, 0) + n
        by_role[role] = by_role.get(role, 0) + n
    out = {}
    for chip in ("part_time", "contract", "freelance", "volunteer", "fellowship", "postdoc",
                 "apprenticeship", "trainee"):
        out[chip] = sum(by_emp.get(v, 0) for v in taxonomy.employment_type_values([chip]))
    # The level chips are read off role_type as well as employment_type (an "Associate
    # Intern" is stored as a full-time internship), so count both.
    out["internship"] = by_role.get("internship", 0) + by_emp.get("internship", 0)
    out["new_grad_program"] = by_role.get("new_grad", 0) + by_emp.get("new_grad_program", 0)
    out["campus_hire"] = by_emp.get("campus_hire", 0) + by_role.get("new_grad", 0)
    return out


def _refresh_employment_counts():
    try:
        fresh = _build_employment_counts()
        if fresh:
            _EMPLOYMENT_COUNTS["data"], _EMPLOYMENT_COUNTS["at"] = fresh, time.time()
    finally:
        _emp_refresh_lock.release()


def _live_employment_counts() -> dict:
    snap = _EMPLOYMENT_COUNTS
    if snap["data"] is not None:
        if time.time() - snap["at"] > 3600 and _emp_refresh_lock.acquire(blocking=False):
            threading.Thread(target=_refresh_employment_counts, daemon=True).start()
        return snap["data"]
    with _emp_build_lock:
        if snap["data"] is None:
            built = _build_employment_counts()
            if built:
                snap["data"], snap["at"] = built, time.time()
    return snap["data"] or {}


def source_exclusion_conditions(excluded: list) -> tuple[list, list]:
    """SQL conditions + params that exclude every row belonging to any slug in
    `excluded` ("direct", a SOURCE_PLATFORMS slug, or "other"). Returns ([], []) for an
    empty/falsy list - the caller only appends what comes back, so "nothing excluded"
    costs nothing.

    "other" needs the SAME NOT-LIKE-anything-named exclusion _build_source_options()
    uses to COUNT that bucket, just inverted into a WHERE that removes it instead of
    isolating it - the two must stay in lockstep or a platform added to
    SOURCE_PLATFORMS silently leaks back into "other" on one side but not the other.
    """
    conditions, params = [], []
    excl = set(excluded or [])
    if not excl:
        return conditions, params
    if "direct" in excl:
        conditions.append("is_aggregator IS TRUE")
    named_patterns = [pat for _, _, pat in SOURCE_PLATFORMS]
    for slug, _, pat in SOURCE_PLATFORMS:
        if slug in excl:
            conditions.append("NOT (is_aggregator IS TRUE AND LOWER(url) LIKE %s)")
            params.append(pat)
    if "other" in excl:
        other_where = " AND ".join(["LOWER(url) NOT LIKE %s"] * len(named_patterns))
        conditions.append(f"NOT (is_aggregator IS TRUE AND {other_where})" if named_patterns
                          else "is_aggregator IS NOT TRUE")
        params.extend(named_patterns)
    return conditions, params


_CITY_OPTIONS: dict = {"data": None, "at": 0.0}
_city_build_lock = threading.Lock()
_city_refresh_lock = threading.Lock()


def _refresh_city_options():
    try:
        fresh = _build_city_options()
        if fresh:
            _CITY_OPTIONS["data"], _CITY_OPTIONS["at"] = fresh, time.time()
    finally:
        _city_refresh_lock.release()


def _build_city_options() -> dict:
    out: dict[str, list[dict]] = {}
    if not db_pool:
        return out
    # Which cities to count, per country. The alias map is the vocabulary; a name with no
    # aliases is counted under itself. resume_parser.py pre-fills against the same table.
    by_country = taxonomy.CITIES_BY_COUNTRY
    try:
        conn = db_pool.getconn()
        try:
            with conn.cursor() as cur:
                # One pass per country for all its cities (787 cities; one query each took
                # minutes). A city counts a row once however many of its spellings match.
                for scope, cities in by_country.items():
                    names, pats = [], []
                    for city in cities:
                        for pat in taxonomy.city_patterns(city):
                            names.append(city)
                            pats.append(pat.lower())
                    cur.execute(
                        "SELECT p.city, COUNT(DISTINCT j.id) FROM jobs j"
                        " JOIN unnest(%s::text[], %s::text[]) AS p(city, pat)"
                        "   ON LOWER(COALESCE(j.location, '')) LIKE p.pat"
                        " WHERE j.is_active AND (LOWER(COALESCE(j.location_scope,'')) = %s"
                        "                        OR j.location_scopes && %s::text[])"
                        " GROUP BY p.city;", (names, pats, scope, [scope]))
                    rows = [{"value": c.lower(), "label": c, "count": n}
                            for c, n in cur.fetchall() if n >= 10]
                    if rows:
                        out[scope] = sorted(rows, key=lambda r: -r["count"])
                # Every other city that actually has roles, anywhere: the first part of each
                # live location, read through the world city table (GeoNames), kept when it
                # names a city in the same country the row is in and has ten or more roles.
                cur.execute(
                    "SELECT LOWER(COALESCE(location_scope,'')), LOWER(split_part(location, ',', 1)), COUNT(*)"
                    " FROM jobs WHERE is_active AND COALESCE(location,'') <> ''"
                    " GROUP BY 1, 2 HAVING COUNT(*) >= 3;")
                found: dict = {}
                for scope, seg, n in cur.fetchall():
                    seg = re.sub(r"^[\W\d_]+|[\W\d_]+$", "", seg or "").strip()
                    hit = sector_adapters.world_city(seg) if seg else None
                    if hit and hit[0] == scope:
                        found.setdefault(scope, {}).setdefault(hit[1], 0)
                        found[scope][hit[1]] += n
                for scope, cities in found.items():
                    have = {feed_search.fold(r["label"]) for r in out.get(scope, [])}
                    extra = [{"value": name.lower(), "label": name, "count": n}
                             for name, n in cities.items() if n >= 10 and feed_search.fold(name) not in have]
                    if extra:
                        out[scope] = sorted(out.get(scope, []) + extra, key=lambda r: -r["count"])[:150]
        finally:
            db_pool.putconn(conn)
    except Exception as e:
        log.warning(f"could not build city options: {e}")
        return {}
    return out


# Any spelling of a city -> every spelling of it. CITY_ALIASES is keyed on the canonical
# name ("bengaluru" -> [bengaluru, bangalore, bangaluru]), so a forward lookup only works
# when the caller already happens to say "Bengaluru". Ask for "Bangalore" - which is what
# the onboarding stores, and what most people type - and the lookup missed, leaving a bare
# `%bangalore%` that matches none of the rows spelled "Bengaluru". On the live index that
# is ~3,050 rows silently invisible to anyone filtering on the city they actually live in.
#
# Built once at import: every name in the alias table becomes a key. A spelling ("Bombay")
# reaches the canonical group; a neighbouring area ("Thane", "Noida") stays itself - see
# taxonomy.city_spellings for why the old fully-symmetric map was wrong.
_CITY_VARIANTS = {}
for _canonical, _variants in CITY_SYNONYMS.items():
    for _v in [_canonical, *_variants]:
        _k = str(_v).strip().lower()
        if _k and _k not in _CITY_VARIANTS:
            _CITY_VARIANTS[_k] = sorted(taxonomy.city_spellings(_k))


def city_like_patterns(cities) -> list[str]:
    """ILIKE patterns covering every spelling of the requested cities, accented or not."""
    pats = []
    for c in cities:
        # Postgres rejects a NUL byte in a string literal outright ("A string literal
        # cannot contain NUL (0x00) characters"), and psycopg2 doesn't escape it away -
        # it raises, unhandled, straight out of this function. `cities` comes from
        # arbitrary user_prefs JSON (never validated against a taxonomy, unlike
        # categories below), so a stray \x00 in it must not be able to 500 this endpoint.
        key = str(c).replace("\x00", "").strip().lower()
        if not key:
            continue
        for variant in _CITY_VARIANTS.get(key, [key]):
            pats.append(f"%{variant}%".lower())
            pats.append(f"%{feed_search.fold(variant)}%")
    return sorted(set(pats))


def _strip_nuls(value):
    """Postgres rejects a NUL byte inside any text/JSON literal outright ("A string
    literal cannot contain NUL (0x00) characters"), and nothing upstream of the DB layer
    ever stripped one - a stray \\x00 anywhere in a request (a query param, or a string
    buried in a POST JSON body) reached psycopg2 unchanged and came back as an unhandled
    500 leaking that raw Postgres error. Applied once at the two request-parsing choke
    points (`_do_GET`'s parsed query dict, `parse_body_json`'s decoded body) rather than
    at each of the many places a request value eventually becomes a SQL parameter."""
    if isinstance(value, str):
        return value.replace("\x00", "") if "\x00" in value else value
    if isinstance(value, list):
        return [_strip_nuls(v) for v in value]
    if isinstance(value, dict):
        return {k: _strip_nuls(v) for k, v in value.items()}
    return value


def _csv(values) -> list[str]:
    """Split a comma-separated query param into a clean lowercase list."""
    out = []
    for chunk in values:
        for part in str(chunk).split(","):
            part = part.strip().lower()
            if part and part != "all":
                out.append(part)
    return out


def parse_posted_at(value):
    """`jobs.posted_at` -> an aware datetime, or None if it cannot be trusted.

    The column is TEXT and every source writes what it happens to have, so one parser has
    to cope with all of it. Measured on the live index, the forms that actually occur are:

        '2026-08-21'                 a plain ISO date (most ATS list endpoints)
        '2026-08-21T10:30:00Z'       ISO with a time, sometimes with an offset
        '1781507031822'              epoch milliseconds (Workday, some Greenhouse rows)
        '1781507031'                 epoch seconds

    Returning None rather than guessing is the whole point: the caller falls back to the
    scrape time and *says so on the card*. A wrong date here is worse than no date,
    because "posted 3 days ago" is a claim a user acts on.
    """
    if value is None:
        return None
    if isinstance(value, datetime.datetime):
        return value if value.tzinfo else value.replace(tzinfo=datetime.timezone.utc)
    if isinstance(value, datetime.date):
        return datetime.datetime(value.year, value.month, value.day,
                                 tzinfo=datetime.timezone.utc)
    s = str(value).strip()
    if not s:
        return None
    # All-digits is an epoch stamp. Length tells the unit apart: seconds are 10 digits
    # until 2286, milliseconds 13. Guessing wrong puts the date in 1970 or the year 58000,
    # so anything outside a sane window is discarded rather than clamped.
    if s.isdigit():
        n = int(s)
        if len(s) >= 12:
            n /= 1000.0
        try:
            dt = datetime.datetime.fromtimestamp(n, datetime.timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None
        return dt if 2000 <= dt.year <= 2100 else None
    try:
        dt = datetime.datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=datetime.timezone.utc)


class ScoredJobs(list):
    """The scored rows, plus how many rows the filter actually matched.

    These are two different numbers whenever the filter matches more than the 1500-row
    scoring window, and conflating them is what made the feed header disagree with the
    filter chips beside it. `len()` is what was scored; `match_total` is what exists.
    A list subclass keeps every existing caller working unchanged - they iterate and
    slice, and only the header needs the extra figure.
    """
    match_total = 0
    exact_total = None
    window_saturated = False


def _diagnose_feed_verdict(ob_done: bool, stages: list) -> str:
    """Plain-English read of a diagnose-feed funnel - the actual explanation, not just
    the numbers, since a support answer is "here's what to do" not "here's a table"."""
    if not ob_done:
        return ("Onboarding was never marked complete - the wizard may have been "
                "abandoned partway through, so no saved preferences narrow this feed "
                "at all. If the person insists they finished it, check whether the "
                "browser lost the session mid-wizard.")
    final = stages[-1]["remaining"] if stages else 0
    if final > 0:
        return (f"Not empty: {final} rows survive every filter in this simulated "
                "default load. If the account's real feed still looks empty, the cause "
                "is upstream of this - the client sending different `user_prefs` than "
                "what's stored, or an explicit search/chip filter set in the UI that "
                "narrows further than this default view does.")
    # The first stage (in application order) that hit zero is the filter to loosen -
    # everything before it still had matches, so it's the one that actually excluded.
    culprit = None
    for s in stages:
        if s["remaining"] == 0:
            culprit = s
            break
    return (f"Empty. \"{culprit['stage']}\" is the filter that took the count to zero - "
           "every stage before it still had matches. Loosen or clear that preference "
           "for this account to restore results.") if culprit else (
           "Empty, but no single stage in the funnel reached zero on its own - check "
           "for a combination of narrow preferences rather than one filter.")


FEED_MIN_ROWS = 20
# Rows per page of the feed. The feed is the whole eligible set, ranked; the browser asks for
# the next page as the reader scrolls, so nobody is capped at a window of the newest rows.
FEED_PAGE = 200


def scoring_prefs(user_prefs_str: str, categories=None, org_types=None, work_modes=None,
                  cities=None, location_scopes=None) -> dict:
    """The profile the per-card scorer reads, with the filter pane's chips folded in, so the
    match % moves with the chips exactly as the order does."""
    p = dict(_safe_prefs(user_prefs_str))
    if categories:
        p["categories"] = list(categories)
    if org_types:
        p["org_types"] = list(org_types)
    if work_modes:
        p["modes"] = list(work_modes)
    if cities:
        p["cities"] = list(cities)
    if location_scopes:
        p["location_countries"] = list(location_scopes)
    return p


def _prefix_case(paths) -> tuple[str, list]:
    return "category_path = ANY(%s) OR category_path LIKE ANY(%s)", [list(paths), [x + "/%" for x in paths]]


# The feed's order, as points. Each layer outweighs the most every layer below it can add, so
# a better match on a higher layer always wins. Only a strict, exact match earns a layer's
# full points; looser and partial matches earn less; a posting silent on something earns 0
# for it and sinks, never disappears. Eligibility is decided before any of this (WHERE).
RANK_TRACKED = 5000      # a company you track
RANK_FIELD = 400         # in your field area at all (adjacent field or closer) ...
RANK_FIELD_STEP = {      # ... plus how close: your exact pick, its family, parent, top level
    "leaf": 40, "family": 30, "parent": 20, "top": 10, "adjacent": 0}
RANK_LEVEL = 150         # your level exactly, as the posting states it
RANK_LEVEL_WIDE = 100    # the widened level (trainee, entry full time), as stated
RANK_LEVEL_GUESS = 50    # a level the classifier guessed that fits: below any stated fit
GUESSED_LEVEL_SQL = "('seniority' = ANY(COALESCE(inferred_signals,'{}')))"
RANK_CHIP = 60           # each explicit chip matched (company, work mode, hours); 30 if unsaid
RANK_PLACE = 50          # your city or a country you chose, or remote; above field closeness,
                         # so related roles in Bengaluru come before your exact field elsewhere
RANK_UNPAID = -200       # a stated unpaid role, when Paid only is on
RANK_LOCAL_OFFICE = -300 # abroad, at an employer that already hires where you live
RANK_FINE = {"years": 5, "sponsor": 8, "home": 3}


def _field_groups(prefs: dict, categories=None) -> list:
    """[(paths, step)] from closest to loosest: the picks, their families, parents, top level,
    adjacent fields. Chips override the saved answer."""
    picks = [c for c in (categories or prefs.get("categories") or []) if c in taxonomy.CATEGORY_INDEX]
    if not picks:
        # Profiles from the older onboarding hold broad fields ("Sales", "Healthcare") rather
        # than categories; without this a sales profile ranked engineering first.
        picks = taxonomy.categories_for_fields(prefs.get("fields"))
    if not picks:
        return []
    leaves = sorted({c for c in picks if not any(o.startswith(c + "/") for o in picks)})
    wide = sorted(set(taxonomy.widen_leaves(picks)) - set(leaves))
    parents = sorted({c.rsplit("/", 1)[0] for c in leaves + wide if "/" in c}
                     - set(leaves) - set(wide))
    roots = {c.split("/", 1)[0] for c in picks}
    top = sorted(roots - set(leaves) - set(wide) - set(parents))
    adj = [r for r in taxonomy.adjacent_roots(picks) if r not in roots]
    return [(g, step) for g, step in ((leaves, "leaf"), (wide, "family"), (parents, "parent"),
                                      (top, "top"), (adj, "adjacent")) if g]


def _field_domains(prefs: dict) -> list:
    """Industry domains from the older broad "fields" answer, for profiles with no category."""
    doms = set()
    for f in (prefs.get("fields") or []):
        key = str(f).strip().lower()
        doms.update(PREF_FIELD_DOMAIN_MAP.get(key, FIELD_DOMAIN_MAP.get(key, [])))
    return sorted(doms)


def _city_scope(city: str):
    """The country a picked city is in (any of its spellings), or None if unknown."""
    key = str(city).strip().lower()
    for v in [key] + _CITY_VARIANTS.get(key, []):
        if v in taxonomy.CITY_TO_SCOPE:
            return taxonomy.CITY_TO_SCOPE[v]
    # Any other city in the world whose name points at one country.
    hit = sector_adapters.world_city(key)
    return hit[0] if hit else None


def _city_text_sql(cities) -> tuple[str, list]:
    """(SQL, params) true when the location names one of these cities. Short names match as
    whole words ("Cali" must not match "California"); longer ones anywhere."""
    pats = city_like_patterns(cities)
    long = [p for p in pats if len(p.strip("%")) > 4]
    short = sorted({p.strip("%") for p in pats if len(p.strip("%")) <= 4})
    parts, ps = [], []
    if long:
        parts.append("LOWER(COALESCE(location,'')) LIKE ANY(%s)")
        ps.append(long)
    if short:
        parts.append("LOWER(COALESCE(location,'')) ~ %s")
        ps.append(r"(^|[^a-z])(" + "|".join(re.escape(x) for x in short) + r")($|[^a-z])")
    return ("(" + " OR ".join(parts) + ")" if parts else ""), ps


def _place_match(prefs: dict, cities=None, location_scopes=None) -> tuple[str, list]:
    """(SQL, params) true for a row in a named city or chosen country, or remote; ("", [])
    when the person named no place. A city narrows its own country: "Bengaluru" with "India"
    (how most profiles read) means Bengaluru; the rest of India is home, not the place asked for.
    A city matches only inside its own country (or a row that names no country): Cambridge
    in the UK is not Cambridge, Massachusetts, and Hyderabad in India is not Hyderabad, Sindh."""
    city_list = [c for c in (cities or prefs.get("cities") or []) if str(c).strip()]
    by_scope = {}
    for c in city_list:
        by_scope.setdefault(_city_scope(c), []).append(c)
    covered = {sc for sc in by_scope if sc}
    scopes = sorted({taxonomy.COUNTRY_TO_SCOPE.get(str(c).lower(), str(c).lower())
                     for c in (location_scopes or prefs.get("location_countries") or [])} - covered)
    parts, ps = [], []
    for sc, cs in sorted(by_scope.items(), key=lambda kv: kv[0] or ""):
        text_sql, text_ps = _city_text_sql(cs)
        if not text_sql:
            continue
        if sc:
            parts.append(f"({text_sql} AND (LOWER(COALESCE(location_scope,'')) IN (%s, 'unspecified', 'multiple')"
                         " OR location_scopes && %s::text[]))")
            ps.extend(text_ps + [sc, [sc]])
        else:
            parts.append(text_sql)
            ps.extend(text_ps)
    if scopes:
        parts.append("(LOWER(COALESCE(location_scope,'')) = ANY(%s) OR location_scopes && %s::text[])")
        ps.extend([scopes, scopes])
    if not parts:
        return "", []
    parts.append("LOWER(COALESCE(location_scope,'')) = 'remote'"
                 " OR LOWER(COALESCE(work_arrangement,'')) = 'remote'")
    return "(" + " OR ".join(parts) + ")", ps


def feed_exact_sql(prefs: dict, categories=None, cities=None, location_scopes=None,
                   role_types=None, work_modes=None, org_types=None,
                   employment_kinds=None) -> tuple[str, list]:
    """(SQL, params) true for an exact match: within the parent of the field picked, in a
    place named (city, country, or remote), and answering every other chip switched on. The
    feed lists these first; the rest sit under a "similar roles" card, so a feed that runs past
    what was asked for never looks like the filters stopped working.

    Profile answers and filter-pane chips stack, and where both answer the same question the
    chip wins (the same precedence feed_rank_sql uses). Each chip added shrinks the exact set,
    so the card rises up the feed. ("", []) when the person picked nothing to match."""
    parts, ps = [], []
    near = [g for g, step in _field_groups(prefs, categories) if step in ("leaf", "family", "parent")]
    if near:
        paths = sorted({p for g in near for p in g})
        parts.append("(category_path = ANY(%s) OR category_path LIKE ANY(%s))")
        ps.extend([paths, [x + "/%" for x in paths]])
    elif not (categories or prefs.get("categories")):
        doms = _field_domains(prefs)
        if doms:
            parts.append("LOWER(COALESCE(industry_domain,'')) = ANY(%s)")
            ps.append(doms)
    place_sql, place_ps = _place_match(prefs, cities, location_scopes)
    if place_sql:
        parts.append(place_sql)
        ps.extend(place_ps)
    # Level, hours, work mode and company type: only what was actually asked for (a chip, or a
    # saved answer), never the full-time default feed_rank_sql assumes.
    # Level and hours as one condition, the same rule as feed_index.Engine.kind_mask:
    # internships, OR (the other levels AND the hours). Once levels are given only they count
    # (saved hours never re-admit other levels); with no level the hours alone decide. AND-ing
    # the two separately dropped internships for anyone who saved Internship + Full time.
    wanted = sorted(set(role_types or [])) or sorted(
        wanted_role_types(prefs.get("kinds"), prefs.get("employment_types"), prefs))
    saved = [str(k) for k in (prefs.get("employment_types") or [])]
    kinds = employment_kinds or [k for k in saved if k in feed_index.HOURS_KINDS]
    emp_sql, emp_params = employment_condition(kinds) if kinds else ("", [])
    jobs = [r for r in wanted if r != "internship"]
    if wanted:
        arms, arm_ps = [], []
        if "internship" in wanted:
            arms.append(role_type_condition(["internship"]))
            arm_ps.append(["internship"])
        if jobs:
            job_sql, job_ps = role_type_condition(jobs), [jobs]
            if emp_sql:
                job_sql, job_ps = f"({job_sql} AND {emp_sql})", job_ps + emp_params
            arms.append(job_sql)
            arm_ps.extend(job_ps)
        parts.append("(" + " OR ".join(arms) + ")")
        ps.extend(arm_ps)
    elif emp_sql:
        parts.append(emp_sql)
        ps.extend(emp_params)
    modes = set(feed_relax.normalize_work_modes(work_modes or prefs.get("modes") or []))
    if modes == {"remote"}:
        parts.append("(LOWER(COALESCE(work_arrangement,'')) = 'remote'"
                     " OR LOWER(COALESCE(location_scope,'')) = 'remote')")
    elif modes == {"office"}:
        parts.append("LOWER(COALESCE(work_arrangement,'')) IN ('on_site','hybrid')")
    picked = {str(o).strip().lower() for o in (org_types or prefs.get("org_types") or [])} & {"startup", "mnc"}
    if len(picked) == 1:
        parts.append("LOWER(COALESCE(org_type,'')) = %s")
        ps.append(picked.pop())
    if not parts:
        return "", []
    return "COALESCE(" + " AND ".join(parts) + ", FALSE)", ps


def feed_loosen_sql(prefs: dict, categories=None, cities=None, location_scopes=None) -> tuple[str, list, str, list]:
    """(field SQL, params, place SQL, params): how far a row sits from what was picked, as
    integers, 0 being on target. These order everything after the exact matches, so the feed
    loosens a step at a time instead of falling into an arbitrary order:

      field  0 inside the parent of the pick, 1 same top-level field, 2 an adjacent field,
             3/4 an unrelated field two / three hops away, 5 farther or unclassified
      place  0 the place named (or remote), 1 another city in a chosen city's country,
             2 a neighbouring country, 3 a neighbouring region, 4 anywhere else

    Profile answers and chips stack exactly as in feed_exact_sql. "0" when nothing was picked."""
    f_sql, f_ps = "0", []
    groups = _field_groups(prefs, categories)
    if groups:
        near = sorted({p for g, step in groups if step in ("leaf", "family", "parent") for p in g})
        picks = [c for c in (categories or prefs.get("categories") or []) if c in taxonomy.CATEGORY_INDEX]
        picks = picks or taxonomy.categories_for_fields(prefs.get("fields"))
        dist = taxonomy.root_distances(picks)
        root = "split_part(COALESCE(category_path,''), '/', 1)"
        cases = []
        if near:
            cases.append("WHEN category_path = ANY(%s) OR category_path LIKE ANY(%s) THEN 0")
            f_ps.extend([near, [x + "/%" for x in near]])
        for hops, d in ((0, 1), (1, 2), (2, 3), (3, 4)):
            roots = sorted(r for r, h in dist.items() if h == hops)
            if roots:
                cases.append(f"WHEN {root} = ANY(%s) THEN {d}")
                f_ps.append(roots)
        f_sql = "(CASE " + " ".join(cases) + " ELSE 5 END)"
    else:
        doms = _field_domains(prefs)
        if doms:
            f_sql = "(CASE WHEN LOWER(COALESCE(industry_domain,'')) = ANY(%s) THEN 0 ELSE 3 END)"
            f_ps = [doms]

    p_sql, p_ps = "0", []
    place_sql, place_ps = _place_match(prefs, cities, location_scopes)
    if place_sql:
        city_scopes = sorted({sc for sc in (_city_scope(c) for c in (cities or prefs.get("cities") or [])
                                            if str(c).strip()) if sc})
        chosen = {taxonomy.COUNTRY_TO_SCOPE.get(str(c).lower(), str(c).lower())
                  for c in (location_scopes or prefs.get("location_countries") or [])} | set(city_scopes)
        dist = taxonomy.scope_distances(chosen)

        def _in(scopes):
            return ("(LOWER(COALESCE(location_scope,'')) = ANY(%s) OR location_scopes && %s::text[])",
                    [scopes, scopes])
        cases, ps = [f"WHEN {place_sql} THEN 0"], list(place_ps)
        if city_scopes:
            sql, more = _in(city_scopes)
            cases.append(f"WHEN {sql} THEN 1")
            ps.extend(more)
        for level in (1, 2):
            scopes = sorted({taxonomy.COUNTRY_TO_SCOPE.get(k, k) for k, v in dist.items() if v == level})
            if scopes:
                sql, more = _in(scopes)
                cases.append(f"WHEN {sql} THEN {level + 1}")
                ps.extend(more)
        p_sql, p_ps = "(CASE " + " ".join(cases) + " ELSE 4 END)", ps
    return f_sql, f_ps, p_sql, p_ps


LOOSEN_BAND_SQL = ("(GREATEST(CASE WHEN fd = 0 THEN 0 WHEN fd <= 2 THEN 1 ELSE 2 END,"
                   " CASE WHEN pd = 0 THEN 0 WHEN pd <= 2 THEN 1 ELSE 2 END) * 100 + fd * 10 + pd)")
_FIELD_WHY = {1: "Same field, broader role", 2: "Related field", 3: "Different field",
              4: "Different field", 5: "Different field"}
_PLACE_WHY = {1: "Elsewhere in the country", 2: "Nearby country", 3: "Nearby region", 4: "Farther away"}


def loosen_band(fd: int, pd: int) -> tuple[int, str]:
    """(band, reason) for a row outside the exact matches. Band 1 is close (a related field or
    a nearby place), band 2 is further out (an unrelated field or far-off place); the reason
    names what loosened, so the card says why it is there."""
    band = max(0 if fd == 0 else 1 if fd <= 2 else 2, 0 if pd == 0 else 1 if pd <= 2 else 2, 1)
    why = [_FIELD_WHY[fd]] if fd else []
    if pd:
        why.append(_PLACE_WHY.get(pd, "Farther away"))
    return band, " · ".join(why) or "Outside some filters"


def feed_offbeat_sql(prefs: dict, categories=None) -> tuple[str, list]:
    """(SQL, params): how far a row's field is from what this person picked, 0 farthest.

    "I'm feeling lucky" orders by this: roles nobody with this profile would think to look
    at (a field unrelated to theirs) first, then adjacent fields, then their own; rows that
    state no field at all last, since nothing says they are offbeat. Eligibility is decided
    before any of this, so every one of them is a role they could apply to."""
    groups = _field_groups(prefs, categories)
    if groups:
        # Their own field is everything under the top level they picked from.
        own = sorted({p.split("/", 1)[0] for g, step in groups if step != "adjacent" for p in g})
        adj = sorted({p for g, step in groups if step == "adjacent" for p in g})
        return ("(CASE WHEN category_path IS NULL OR category_path = '' THEN 3"
                " WHEN category_path = ANY(%s) OR category_path LIKE ANY(%s) THEN 2"
                " WHEN category_path = ANY(%s) OR category_path LIKE ANY(%s) THEN 1 ELSE 0 END)",
                [own, [x + "/%" for x in own], adj, [x + "/%" for x in adj]])
    doms = _field_domains(prefs)
    if doms:
        return ("(CASE WHEN category_path IS NULL OR category_path = '' THEN 3"
                " WHEN LOWER(COALESCE(industry_domain,'')) = ANY(%s) THEN 2 ELSE 0 END)", [doms])
    return "(CASE WHEN category_path IS NULL OR category_path = '' THEN 3 ELSE 0 END)", []


def feed_rank_sql(prefs: dict, categories=None, role_types=None, employment_kinds=None,
                  cities=None, location_scopes=None, org_types=None, work_modes=None,
                  exclude_unpaid=False, routes=None, auth_scopes=None, tracked=None) -> tuple[str, list]:
    """(SQL expression, params) scoring how well a row answers what this person asked for.

    The feed shows every role a person is eligible for; this decides the order. Preferences
    and filter-pane chips only add points, never exclude: a TPM in Bengaluru first, product and
    business roles in Bengaluru next, then everything else in India they can take. Chips
    override the saved answer to the same question."""
    terms, params = [], []

    def add(sql, ps=()):
        terms.append(sql)
        params.extend(ps)

    # Field: the most specific picks, then their families, parents, top level, adjacent fields.
    groups = _field_groups(prefs, categories)
    if groups:
        cases, ps = [], []
        for group, step in groups:
            cases.append(f"WHEN category_path = ANY(%s) OR category_path LIKE ANY(%s)"
                         f" THEN {RANK_FIELD + RANK_FIELD_STEP[step]}")
            ps.extend([list(group), [x + "/%" for x in group]])
        add("(CASE " + " ".join(cases) + " ELSE 0 END)", ps)
    else:
        doms = _field_domains(prefs)
        if doms:
            add(f"(CASE WHEN LOWER(COALESCE(industry_domain,'')) = ANY(%s) THEN {RANK_FIELD} ELSE 0 END)",
                [doms])

    # Level: the Level chips if any, else the saved answer, else entry level for students.
    # A level the posting states outranks one the classifier guessed (two thirds of the
    # index: a posting silent on level is filed "mid, 2 years"), so a guess that happens to
    # match never reads as an exact match.
    def level_case(want):
        return (f"(CASE WHEN NOT {GUESSED_LEVEL_SQL} AND {role_type_condition(want)} THEN {RANK_LEVEL}"
                f" WHEN NOT {GUESSED_LEVEL_SQL} AND {role_type_condition(want, True)} THEN {RANK_LEVEL_WIDE}"
                f" WHEN {role_type_condition(want, True)} THEN {RANK_LEVEL_GUESS} ELSE 0 END)", [want] * 3)
    levels = sorted(set(role_types or []))
    wanted = levels or sorted(wanted_role_types(prefs.get("kinds"), prefs.get("employment_types"), prefs))
    if wanted:
        add(*level_case(wanted))
    elif still_studying(prefs):
        add(f"(CASE WHEN {ENTRY_LEVEL_SQL} AND NOT {GUESSED_LEVEL_SQL} THEN {RANK_LEVEL}"
            f" WHEN {ENTRY_LEVEL_SQL} THEN {RANK_LEVEL_GUESS} ELSE 0 END)")
    exp = prefs.get("exp") or []
    if isinstance(exp, list) and len(exp) > 1 and all(isinstance(x, (int, float)) for x in exp[:2]):
        add("(CASE WHEN COALESCE(yoe_min,-1) BETWEEN %s AND %s"
            f" AND NOT 'experience' = ANY(COALESCE(inferred_signals,'{{}}')) THEN {RANK_FINE['years']} ELSE 0 END)",
            [int(exp[0]), int(exp[1])])

    # Explicit chips (and the saved answers to the same questions). Nobody picked hours or a
    # contract anywhere: full time is the preference, since it is what most people want.
    # Not for someone still studying (internships are their main road) or who picked only a
    # level (Internship, New grad): the full-time test excludes internships.
    saved = [str(k) for k in (prefs.get("employment_types") or [])]
    hours = [k for k in saved if k not in ("internship", "new_grad")]
    kinds_wanted = (employment_kinds or hours
                    or ([] if (saved or still_studying(prefs)) else ["full_time"]))
    emp_sql, emp_params = employment_condition(kinds_wanted)
    if emp_sql:
        add(f"(CASE WHEN {emp_sql} THEN {RANK_CHIP} ELSE 0 END)", emp_params)
    modes = set(feed_relax.normalize_work_modes(work_modes or prefs.get("modes") or []))
    if len(modes) == 1:
        remote = ("(LOWER(COALESCE(work_arrangement,'')) = 'remote'"
                  " OR LOWER(COALESCE(location_scope,'')) = 'remote')")
        if modes == {"remote"}:
            add(f"(CASE WHEN {remote} THEN {RANK_CHIP} ELSE 0 END)")
        else:
            add(f"(CASE WHEN LOWER(COALESCE(work_arrangement,'')) IN ('on_site','hybrid') THEN {RANK_CHIP}"
                f" WHEN {remote} THEN 0 ELSE {RANK_CHIP // 2} END)")
    picked = {str(o).strip().lower() for o in (org_types or prefs.get("org_types") or [])} & {"startup", "mnc"}
    if len(picked) == 1:
        want = picked.pop()
        add(f"(CASE WHEN LOWER(COALESCE(org_type,'')) = %s THEN {RANK_CHIP}"
            f" WHEN LOWER(COALESCE(org_type,'')) = %s THEN 0 ELSE {RANK_CHIP // 2} END)",
            [want, "mnc" if want == "startup" else "startup"])
    if exclude_unpaid:
        add(f"(CASE WHEN pay_kind IS NOT NULL THEN {RANK_UNPAID} ELSE 0 END)")

    # Place: a named city or chosen country, or remote; then anywhere at home.
    home = list(auth_scopes or [])
    place_sql, place_ps = _place_match(prefs, cities, location_scopes)
    cases, ps = [], []
    if place_sql:
        cases.append(f"WHEN {place_sql} THEN {RANK_PLACE}")
        ps.extend(place_ps)
    if home:
        cases.append(f"WHEN LOWER(COALESCE(location_scope,'')) = ANY(%s) OR location_scopes && %s::text[]"
                     f" THEN {RANK_FINE['home']}")
        ps.extend([home, home])
    if cases:
        add("(CASE " + " ".join(cases) + " ELSE 0 END)", ps)

    # Abroad: a stated sponsor first; an employer that already hires where you live sends its
    # foreign roles to its local office, so those sink unless the posting says it sponsors.
    if home and "sponsored" in (routes or ELIGIBILITY_ROUTES):
        add("(CASE WHEN LOWER(COALESCE(location_scope,'')) <> ALL(%s)"
            " AND NOT COALESCE(location_scopes && %s::text[], FALSE)"
            " AND LOWER(COALESCE(location_scope,'')) NOT IN ('remote','unspecified') THEN"
            f"   (CASE WHEN visa_supported IS TRUE THEN {RANK_FINE['sponsor']}"
            "         WHEN company IN (SELECT company FROM jobs WHERE is_active"
            f"                          AND LOWER(COALESCE(location_scope,'')) = ANY(%s)) THEN {RANK_LOCAL_OFFICE}"
            "         ELSE 0 END)"
            " ELSE 0 END)", [home, home, home])
    if tracked:
        add(f"(CASE WHEN company = ANY(%s) THEN {RANK_TRACKED} ELSE 0 END)", [sorted(tracked)])
    return ("(" + " + ".join(terms) + ")" if terms else "0"), params


_company_index_cache = {"at": 0.0, "index": None}


def company_index(cur):
    """Live employer names for search (acronyms, squashed names), rebuilt hourly."""
    now = time.time()
    if _company_index_cache["index"] is None or now - _company_index_cache["at"] > 3600:
        cur.execute("SELECT DISTINCT company FROM jobs WHERE is_active AND company IS NOT NULL")
        _company_index_cache["index"] = feed_search.CompanyIndex(r[0] for r in cur.fetchall())
        _company_index_cache["at"] = now
    return _company_index_cache["index"]


def build_feed_relaxed(cur, args: dict, min_rows: int = FEED_MIN_ROWS, exact: bool = False,
                       searching: bool = False):
    """build_scored_jobs, never empty. Preferences and chips only rank, so the one thing left
    that can leave too few rows is work authorisation in a small market: then the routes stop
    excluding and rank instead (the roles you can take first, tier 0; the rest below, tier 1),
    and `.relaxed` says so."""
    first = build_scored_jobs(cur, **args)
    first.relaxed = []
    need = 1 if exact else min_rows
    if searching or first.match_total >= need:
        return first
    wide = build_scored_jobs(cur, **args, routes_as_rank=True)
    if wide.match_total <= first.match_total:
        return first
    wide.relaxed = ["where you can work (roles you can take first)"]
    return wide


def build_scored_jobs(cur, search_query: str, resume_text: str, user_prefs_str: str,
                      domain_filter: str = "all", role_type_filter: str = "all",
                      location_scope: str = "all", work_mode: str = "all",
                      visa_required: bool = False,
                      domains: list = None, role_types: list = None,
                      location_scopes: list = None, cities: list = None,
                      categories: list = None, org_types: list = None,
                      work_modes: list = None, employment_kinds: list = None,
                      exclude_aggregators: bool = False,
                      exclude_unpaid: bool = False,
                      excluded_sources: list = None,
                      auth_mode: str = "all", routes: list = None,
                      diag_stages: list = None, page: int = 0, page_size: int = FEED_PAGE,
                      sort_by: str = "match", tracked: list = None,
                      routes_as_rank: bool = False, match_total: int = None,
                      exact_total: int = None, min_id: int = None) -> list[dict]:
    """Fetch active jobs and score each against the résumé/prefs. This is the expensive
    part of /api/jobs (TF-IDF over up to 1500 rows) - callers should cache the result per
    (user, résumé, prefs, filters) rather than call this on every request. Returns dicts
    with leading-underscore keys (_domain/_role_level/_loc_scope) for the caller to filter
    on; strip those before sending a response (they're derived-but-internal, not job
    fields).

    Domain/role filters are applied in SQL, *before* the LIMIT, not in Python after it.
    That ordering is the whole point: with ~110k active rows, "newest 1500 then filter"
    meant every non-tech domain filter returned literally zero jobs (measured against
    production: business 8,986 rows in the DB -> 0 in the feed, and the same for finance,
    operations, design_media, consulting, law_policy, hardware_engineering, hr_people and
    life_sciences - ~19.5k real listings no user could reach). Filtering first spends the
    row budget on rows that can actually match."""
    conditions = ["is_active = TRUE"]
    # Aggregator rows (LinkedIn, Naukri, ...) are never re-checked by the per-target stale sweep,
    # so a posting that closed stays is_active forever. Only ones seen in the last 7 days show.
    conditions.append("NOT (is_aggregator IS TRUE AND COALESCE(last_seen_at, scraped_at) < NOW() - INTERVAL '7 days')")
    params = []

    # Diagnostic hook for /api/admin/diagnose-feed: a support question ("why is my feed
    # empty") used to mean reading this whole function by eye against one user's raw
    # preferences row. `_mark()` snapshots (label, conditions-so-far, params-so-far) at
    # each meaningful stage; the caller re-runs COUNT(*) at each snapshot to show exactly
    # which filter took the row count to zero, using the identical SQL this function
    # would actually run - not a second, hand-written approximation of it.
    def _mark(label: str):
        if diag_stages is not None:
            diag_stages.append((label, len(conditions), len(params)))

    _mark("active jobs")
    # Only rows newer than this (role_alerts.py: what arrived since the last alert).
    if min_id is not None:
        conditions.append("id > %s")
        params.append(int(min_id))
    # The search box, the feed's one literal filter (feed_search): every term must match,
    # in any field, under any of its spellings ("swe" = "software engineer", "bangalore" =
    # "bengaluru", "jpmc" = "JPMorgan Chase").
    if search_query:
        s_sql, s_params = feed_search.search_sql(search_query, company_index(cur), _CITY_VARIANTS)
        if s_sql:
            conditions.append(s_sql)
            params.extend(s_params)
    if domain_filter and domain_filter != "all":
        conditions.append("LOWER(COALESCE(industry_domain, 'tech')) = %s")
        params.append(domain_filter)
    if role_type_filter and role_type_filter != "all":
        conditions.append("LOWER(COALESCE(role_type, 'internship')) = %s")
        params.append(role_type_filter)

    # The API's explicit domain list (the public /v1 API and the audits filter by domain).
    if domains:
        conditions.append("LOWER(COALESCE(industry_domain, 'tech')) = ANY(%s)")
        params.append(sorted(set(domains)))
    # Legacy single-value filters, still sent by saved links and the API.
    if location_scope and location_scope != "all":
        conditions.append("LOWER(COALESCE(location_scope, 'unspecified')) = %s")
        params.append(location_scope)
    if work_mode and work_mode != "all":
        conditions.append("LOWER(COALESCE(work_arrangement, 'unspecified')) = %s")
        params.append(work_mode)
    if visa_required:
        conditions.append("visa_supported IS TRUE")

    # Everything below this point is eligibility: only what a posting STATES can exclude.
    # Preferences and filter-pane chips (field, city, country, level, hours, work mode,
    # company type, paid) never exclude; they order the feed (feed_rank_sql). A posting that
    # is silent about a requirement is not evidence that it rules anyone out: it shows, ranked
    # by what it does say. Anyone scrolling far enough sees every role they could apply to.
    _p = _safe_prefs(user_prefs_str)
    allowed_edu = education_reqs_allowed(_p.get("education") or "")
    if allowed_edu:
        # A stated degree requirement above the person's excludes; an inferred one never does
        # (31,218 rows carry an inferred education against ~2,700 that state one) - except
        # `education_field`: a field whose qualification is a gate (engineering, nursing,
        # law; see inference._FIELD_REQUIRES). Only the plain `education` marker bypasses,
        # so a school leaver looking for sales roles is no longer shown silent engineering ones.
        conditions.append(
            "(LOWER(COALESCE(education_req, 'unspecified')) = ANY(%s)"
            " OR 'education' = ANY(COALESCE(inferred_signals, '{}')))")
        params.append(sorted(allowed_edu))
    _mark("your education level")
    # Stated experience above the person's excludes: years the posting gave, or a level its
    # title states ("Senior", "Engineer III"). When the level and the years are both the
    # classifier's placeholders the row stays, ranked below the ones that fit.
    _exp = _p.get("exp") or []
    if isinstance(_exp, list) and len(_exp) > 1 and isinstance(_exp[1], (int, float)):
        conditions.append(
            "(yoe_min IS NULL OR yoe_min <= %s + %s"
            " OR ('experience' = ANY(COALESCE(inferred_signals,'{}'))"
            "     AND 'seniority' = ANY(COALESCE(inferred_signals,'{}')))"
            " OR (role_type = 'mid' AND yoe_min = 2"
            "     AND 'seniority' = ANY(COALESCE(inferred_signals,'{}'))))")
        params.extend([int(_exp[1]), 0 if int(_exp[1]) <= 1 else 1])   # no stretch slack at <= 1 year
        # At most two years in (and not studying): a title above entry is not a stretch,
        # whatever placeholder years the row carries (feed_index.Engine.eligibility).
        if int(_exp[1]) <= 2 and not still_studying(_p):
            conditions.append(
                "(LOWER(COALESCE(role_type,'')) = 'internship' OR"
                " (LOWER(COALESCE(role_type,'')) NOT IN ('senior','lead_exec','founding_engineer')"
                f"  AND COALESCE(title,'') !~* '{SENIOR_TITLE_SQL}'"
                f"  AND COALESCE(title,'') !~* '{feed_index.MANAGER_TITLE_SQL}'))")
    _mark("your years-of-experience range")

    # Still studying: no role whose posting states it is above entry level.
    if still_studying(_p):
        level_parts, level_params = [ENTRY_LEVEL_SQL, UNSTATED_LEVEL_SQL], []
        gigs = sorted({str(k).strip().lower() for k in
                       (employment_kinds or _p.get("employment_types") or [])}
                      & {"freelance", "volunteer"})
        if gigs:
            level_parts.append(STUDENT_GIG_SQL)
            level_params.append(gigs)
        conditions.append("(" + " OR ".join(level_parts) + ")")
        params.extend(level_params)
    _mark("no stated above-entry roles while still studying")

    # New-grad programmes require having graduated by the start date; internships are for
    # students. Each rule lifts when the person ticks that level themselves.
    asked = {str(r).strip().lower() for r in (role_types or [])}
    _lo_exp = _exp[0] if isinstance(_exp, list) and _exp else 0
    _experienced = isinstance(_lo_exp, (int, float)) and _lo_exp >= 2 and not still_studying(_p)
    if (_experienced or not new_grad_is_plausible(_p)) and "new_grad" not in asked:
        conditions.append("COALESCE(role_type,'') <> 'new_grad'")
    _mark("new-grad roles hidden until close to graduation")
    # Anyone past study with a year or more behind them, however they described themselves:
    # this keyed on stage == "professional" alone, so a profile saying "Already working" with
    # five years (and no stage) was still shown internships.
    if "internship" not in asked and not still_studying(_p):
        _exp_lo = _exp[0] if isinstance(_exp, list) and _exp else 0
        if isinstance(_exp_lo, (int, float)) and _exp_lo >= 1:
            conditions.append("COALESCE(role_type,'') <> 'internship'")
    _mark("internships hidden from experienced professionals")

    # Roles the person turned off on purpose (a source, aggregators).
    if exclude_aggregators:
        conditions.append("is_aggregator IS NOT TRUE")
    if excluded_sources:
        src_conditions, src_params = source_exclusion_conditions(excluded_sources)
        conditions.extend(src_conditions)
        params.extend(src_params)
    _mark("sources you turned off")

    # Work authorisation: the routes (where I may already work, abroad if they sponsor, remote
    # with no permission needed). Saved cities rank, they no longer narrow this.
    _auth_scopes = authorised_scopes(_p)
    _routes = routes if routes else LEGACY_AUTH_MODES.get(auth_mode, ELIGIBILITY_ROUTES)
    _route_sql, _route_params = eligibility_route_sql(_routes, _auth_scopes, None,
                                                      needs_sponsorship_everywhere(_p))
    tier_sql, tier_params = "0", []
    if _route_sql and routes_as_rank:
        tier_sql, tier_params = f"(CASE WHEN {_route_sql} THEN 0 ELSE 1 END)", list(_route_params)
    elif _route_sql:
        conditions.append(_route_sql)
        params.extend(_route_params)
    _mark("work authorisation")

    where_clause = " WHERE " + " AND ".join(conditions)

    # Exact matches (field within its parent, a place named) lead; the rest follow under the
    # feed's "similar roles" card, which sits at row exact_total. "TRUE" when nothing was picked.
    exact_sql, exact_params = feed_exact_sql(_p, categories, cities, location_scopes, role_types,
                                             work_modes, org_types, employment_kinds)
    if not exact_sql:
        exact_sql = "TRUE"
    # The count is a full pass over the eligible set (~0.85s on prod); page 2 onwards reuses
    # page 1's (the caller caches it), so scrolling costs only the ranked page itself.
    if match_total is None or diag_stages is not None:
        cur.execute(f"SELECT COUNT(*), COUNT(*) FILTER (WHERE {exact_sql} AND {tier_sql} = 0)"
                    f" FROM jobs {where_clause}", exact_params + tier_params + params)
        match_total, exact_total = cur.fetchone()

    # The funnel, from the exact conditions this call built.
    if diag_stages is not None:
        funnel = []
        for label, n_cond, n_param in diag_stages:
            stage_where = " WHERE " + " AND ".join(conditions[:n_cond])
            cur.execute(f"SELECT COUNT(*) FROM jobs {stage_where}", params[:n_param])
            funnel.append({"stage": label, "remaining": cur.fetchone()[0]})
        funnel.append({"stage": "final (all filters)", "remaining": match_total})
        diag_stages.clear()
        diag_stages.extend(funnel)

    rank_sql, rank_params = feed_rank_sql(
        _p, categories, role_types, employment_kinds, cities, location_scopes, org_types,
        work_modes, exclude_unpaid, _routes, _auth_scopes, tracked)
    # "I'm feeling lucky": the most offbeat roles they can still take (feed_offbeat_sql),
    # shuffled within each band. The shuffle is seeded per person per day, so pages agree with
    # each other and tomorrow brings a different set.
    offbeat_sql, offbeat_params, seed = "0", [], ""
    if sort_by == "lucky":
        offbeat_sql, offbeat_params = feed_offbeat_sql(_p, categories)
        seed = hashlib.sha1(f"{user_prefs_str}:{datetime.date.today()}".encode()).hexdigest()[:12]
    fd_sql, fd_params, pd_sql, pd_params = feed_loosen_sql(_p, categories, cities, location_scopes)
    order = {"fresh": "tier ASC, scraped_at DESC, id DESC",
             "lucky": "tier ASC, offbeat ASC, md5(id::text || %s), id"}.get(
                 sort_by, "tier ASC, is_exact DESC, loose ASC, rank DESC, scraped_at DESC, id DESC")
    order_params = [seed] if sort_by == "lucky" else []
    # The same order over the ranked page below, qualified so it reads the CTE's columns.
    order_outer = ", ".join(
        part.replace("md5(id", "md5(t.id") if part.startswith("md5(") else "t." + part
        for part in order.split(", "))
    page = max(0, int(page or 0))
    # Two phases. Ranking every eligible row while carrying all ~40 columns (arrays and
    # jsonb among them) into the top-N sort made the sort project and detoast ~480k wide
    # tuples to keep 20; measured on prod the default feed took 676ms that way and 385ms
    # ranking only id + sort keys, then reading the 20 winners by primary key. Same rows,
    # same order (verified id-for-id).
    cur.execute(
        f"""
        WITH u AS (
            SELECT id, scraped_at,
                   {rank_sql} AS rank, {tier_sql} AS tier, ({exact_sql} AND {tier_sql} = 0) AS is_exact,
                   {offbeat_sql} AS offbeat, {fd_sql} AS fd, {pd_sql} AS pd
            FROM jobs
            {where_clause}
        ), t AS (
            SELECT * FROM (SELECT u.*, {LOOSEN_BAND_SQL} AS loose FROM u) w
            ORDER BY {order}
            LIMIT %s OFFSET %s
        )
        SELECT {', '.join('j.' + c for c in CARD_COLUMNS)},
               t.rank, t.tier, t.is_exact, t.offbeat, t.fd, t.pd
        FROM t JOIN jobs j ON j.id = t.id
        ORDER BY {order_outer}
        """,
        rank_params + tier_params + exact_params + tier_params + offbeat_params
        + fd_params + pd_params + params
        + order_params + [page_size, page * page_size] + order_params
    )
    rows = cur.fetchall()

    user_prefs = scoring_prefs(user_prefs_str, categories, org_types, work_modes,
                               cities, location_scopes)

    now_ts = datetime.datetime.now(datetime.timezone.utc)
    jobs = ScoredJobs()
    jobs.match_total = match_total
    jobs.page = page
    jobs.has_more = page * page_size + len(rows) < match_total
    # Where the "similar roles" card goes; None when nothing was picked to match exactly.
    jobs.exact_total = exact_total if exact_sql != "TRUE" else None
    jobs.window_saturated = False

    ex = exact_sql != "TRUE"
    for row in rows:
        rank, tier, is_exact, _offbeat, fd, pd = row[len(CARD_COLUMNS):]
        jobs.append(_card(row, {
            "rank": int(rank or 0), "tier": int(tier or 0),
            "exact": bool(is_exact) if ex else None,
            # How far outside the exact matches (loosen_band): 0 exact, 1 close, 2 further out.
            "band": (0 if is_exact else loosen_band(int(fd or 0), int(pd or 0))[0]) if ex else None,
            "why": ("" if is_exact else loosen_band(int(fd or 0), int(pd or 0))[1]) if ex else "",
        }, user_prefs, _routes, resume_text, now_ts))

    return jobs


CARD_COLUMNS = ("id, target_id, company, title, url, location, job_id, posted_at, scraped_at, reviewed, "
                "applied, role_type, industry_domain, yoe_min, grad_year, tech_stack, education_req, "
                "clearance_req, employment_type, certifications, location_scope, work_arrangement, "
                "visa_supported, relocation_supported, category_path, seniority_label, leadership, org_type, "
                "is_campus, grad_years, visa_likelihood, visa_basis, inferred_signals, salary_min, salary_max, "
                "salary_currency, salary_period, pay_kind, requires_local_residence, hires_globally, "
                "is_aggregator, last_seen_at").split(", ")


def _card(row, meta: dict, user_prefs: dict, routes, resume_text: str, now_ts) -> dict:
    """One feed card from a jobs row (CARD_COLUMNS, in that order) and its place in the feed
    (`meta`: rank, tier, exact, band, why). Shared by the SQL feed and the in-memory index, so a
    card reads the same whichever built the order."""
    (job_id, target_id, company, title, url, location, ats_job_id, posted_at, scraped_at,
     reviewed, applied, rtype_raw, industry_domain, yoe_min, grad_year, tech_stack,
     education_req, clearance_req, employment_type, certifications, loc_scope_col,
     work_arrangement, visa_supported, relocation_supported,
     category_path, seniority_label, leadership, org_type, is_campus, grad_years,
     visa_likelihood, visa_basis, inferred_signals,
     salary_min, salary_max, salary_currency, salary_period, pay_kind,
     # Appended to the SELECT rather than inserted mid-list, and unpacked in the
     # same place: this is positional, so a column added in the middle of one and
     # the end of the other silently shifts every field after it.
     requires_local_residence, hires_globally, is_aggregator, last_seen_at) = row[:len(CARD_COLUMNS)]

    p_domain = industry_domain or "tech"
    r_level = rtype_raw or "internship"
    # Prefer the column written at ingest; fall back to classifying on the fly for
    # rows that predate it. Recomputing for every row of every request was pure waste
    # once the value became stable enough to store.
    m_loc = loc_scope_col or classify_market_location_scope(location or "")

    tracks = get_job_tracks(target_id)
    job_meta = {
        "yoe_min": yoe_min or 0,
        "grad_year": grad_year,
        "tech_stack": tech_stack or [],
        "education_req": education_req or "bachelors",
        "clearance_req": clearance_req or "none",
        "employment_type": employment_type or "full-time",
        "certifications": certifications or [],
        # Both of these were missing, and the scorer reads both. Without role_type it
        # fell back to a yoe_min proxy with a dead zone that scored mid-level roles as
        # a neutral match for internship-seekers; without location, the city and
        # work-mode preference bonuses read an absent key and could never fire at all.
        "role_type": r_level,
        "location": location or "",
        "work_arrangement": work_arrangement or "",
        # taxonomy axes. The scorer reads all of these; without them a user's
        # category, cohort and IC/manager answers would once again be preferences
        # that nothing acts on - the exact failure `kinds` had.
        "category_path": category_path or "",
        "leadership": leadership or "",
        "org_type": org_type or "unspecified",
        "grad_years": list(grad_years or []),
        "is_campus": bool(is_campus),
        "location_scope": m_loc,
        # How much of this row's matching is a stated fact versus a deduction. The
        # scorer discounts the latter so an explicit match always outranks a likely
        # one, rather than the two being indistinguishable in the list.
        "visa_likelihood": visa_likelihood,
        # "You must already live here" is a refusal for anyone asking for
        # sponsorship, and the scorer has to see it to rank it as one.
        "requires_local_residence": requires_local_residence,
        "visa_supported": visa_supported,
        "inferred_signals": list(inferred_signals or []),
    }
    if "sponsored" in routes:
        # Derived from the request, not stored: "needs sponsorship" is not a property
        # of the person, it is what they are asking for right now.
        #
        # Keyed on the route rather than the retired `auth_mode`, and this is not a
        # rename - it is what keeps the ranking working at all. The SQL admits rows
        # by likelihood because sponsorship is stated on under 2% of the index; this
        # hint is what then puts the stated ones on top. Left on `auth_mode` it would
        # have stopped firing for everyone using the new chip, and the sponsored feed
        # would have come back in arbitrary order with no visible error.
        user_prefs = dict(user_prefs, needs_sponsorship=True)
    # The employer's posting date where there is one (however old), else our first sighting.
    born = parse_posted_at(posted_at)
    if born is None or (now_ts - born).total_seconds() < -86400:
        born = scraped_at if scraped_at.tzinfo else scraped_at.replace(tzinfo=datetime.timezone.utc)
    job_meta["age_days"] = max(0, (now_ts - born).days)
    suitability = score_job_match(resume_text, title, "", tracks, job_meta, user_prefs)
    # The card says "Meets 3 of 4 asks" (design brief F3); `match` stays for sorting.
    asks = asks_met(job_meta, user_prefs)

    # Age is the employer's clock when we know it, ours only when we don't.
    #
    # This used to be `scraped_at` unconditionally, which answers a different
    # question than the one the card asks: "7d ago" meant "we crawled this row a
    # week ago", not "posted a week ago". Three separate symptoms came out of that
    # one substitution - the badge was meaningless, "fresh" (mins <= 240) read zero
    # against a feed full of jobs because it was measuring time since the last
    # crawl, and two rows of the same role showed different ages purely because
    # they were picked up in different scrape batches. `posted_at` was already
    # being selected and then thrown away.
    #
    # `posted_known` travels with it because the two are not interchangeable and
    # the UI must not imply otherwise: a real posting date is labelled "posted",
    # a fallback is labelled "first seen". Claiming a scrape time as a posting
    # date is the same class of mistake as the fabricated per-job metadata that
    # was already cut from this response.
    scraped_dt = scraped_at if scraped_at.tzinfo else scraped_at.replace(tzinfo=datetime.timezone.utc)
    # "Checked" is the last time the employer's board still listed this role (last_seen_at, set on
    # every sighting), NOT scraped_at, which is only the first insert. Using scraped_at made a role
    # re-confirmed an hour ago read "checked 20d ago".
    seen_dt = last_seen_at if last_seen_at else scraped_dt
    seen_dt = seen_dt if seen_dt.tzinfo else seen_dt.replace(tzinfo=datetime.timezone.utc)
    checked_mins = max(1, int((now_ts - seen_dt).total_seconds() / 60))
    first_seen_mins = max(1, int((now_ts - scraped_dt).total_seconds() / 60))

    posted_dt = parse_posted_at(posted_at)
    posted_known = posted_dt is not None
    mins_ago = first_seen_mins
    if posted_known:
        delta = (now_ts - posted_dt).total_seconds()
        # A posting dated in the future, or absurdly far back, is a parsing artefact
        # rather than a fact about the role; fall back rather than show "-3d ago".
        if 0 <= delta <= 400 * 86400:
            mins_ago = max(1, int(delta / 60))
        else:
            posted_known = False

    # Work mode from the stored tagger signal, which reads the description, not from
    # a substring check on the location string. That check produced 99.3% "Onsite" and
    # zero Hybrid across the live feed - it was a default wearing a classification's
    # clothes, and it made the Work-mode filter useless. "Unspecified" is a real answer
    # here for the same reason it is for location: most postings simply don't say.
    mode = {"remote": "Remote", "hybrid": "Hybrid", "on_site": "Onsite"}.get(
        work_arrangement or "", "")
    # Deduced from the field (a ward, a kitchen, a site), not stated: say so.
    if mode and "work_arrangement" in (inferred_signals or []):
        mode += " (likely)"
    if not mode:
        loc_lower = (location or "").lower()
        if "remote" in loc_lower:
            mode = "Remote"
        elif "hybrid" in loc_lower:
            mode = "Hybrid"
        else:
            # None, not the string "Unspecified". "Unspecified" is a real answer for
            # the FILTER (see the comment above - it must stay selectable and must
            # not be OR'd away), but a job CARD is prose read by a person, and
            # rendering a field's own absence as a labelled fact reads as data that
            # isn't there. Reported: "not specified" showing on cards where nothing
            # was actually known. Whitespace is honest here; a fabricated label is not.
            mode = None

    # "New grad" is its own kind, not a flavour of full-time. It is the single most
    # requested filter for this platform's core audience, and collapsing it into
    # "Full Time" meant a graduating student had no way to ask for the roles aimed at
    # them - they were mixed in with senior openings.
    # Derived from role_type alone. There used to be an override here -
    # `if "intern" in title.lower(): kind = "Internship"` - a bare substring test that
    # relabelled 969 live rows, among them 233 senior and 151 lead/exec roles:
    # "Internal Audit Manager", "Staff Product Manager, Tax International", "Search
    # International Jobs". It overrode a correctly-classified role_type with a
    # false positive, so the card said Internship while the level said Senior, and the
    # client-side kind filter believed the card.
    #
    # role_type is the single source of truth; EXP_LEVELS already matches intern forms
    # on word boundaries, which is exactly what this override failed to do.
    kind = ROLE_TYPE_KIND.get(r_level, "Full Time")
    level = ROLE_TYPE_LABEL.get(r_level, "Mid")
    field = DOMAIN_FIELD_MAP.get(p_domain.lower(), "Software")

    # Only ship fields we actually scraped or reliably derived from the scraped
    # title/location. No fabricated pay, CGPA cutoff, requirement checklist, or
    # "closing soon" urgency - we don't have real data for any of those and guessing
    # them read as bullshit metadata to users.
    return {
        "id": job_id,
        "role": title,
        "co": company,
        "brand": get_company_brand_color(company),
        # A job board's logo is never shown as the employer's (design brief T3): for a row
        # read from an aggregator the client draws the initial tile and says "via <board>".
        "logo_domain": ("" if is_aggregator else guess_logo_domain(company, extract_domain_host(url))),
        "via_board": bool(is_aggregator),
        # None when the source gave no location, not the fabricated string "Location
        # not specified" - that string was itself fabricated metadata of the exact
        # kind this codebase's own cards already refuse to show (see the "no
        # fields we didn't scrape" note just above). The client omits the segment
        # entirely rather than render an absence as a labelled fact.
        "city": location or None,
        # [lat, lng] for the map view, only when the location names a city that means one
        # place in the row's own country (geo.py); None keeps the role off the map.
        "geo": geo.job_geo(location, m_loc),
        "mode": mode,
        "match": suitability,
        "asks": asks,
        "mins": mins_ago,
        # True when `mins` is measured from the employer's own posting date. False
        # means we only know when we first saw it, and the card says so.
        "posted_known": posted_known,
        # When we last confirmed the row, which is a different fact from when the
        # employer posted it. "verified live · checked 2h ago" needs this one; using
        # `mins` there would claim we re-checked it the day it was posted.
        "checked_mins": checked_mins,
        "src": extract_domain_host(url),
        "url": url,
        "kind": kind,
        "level": level,
        # Hard eligibility gates. All of these were already being extracted at ingest
        # and thrown away at read time, so a seeker could not filter on the things
        # that actually decide whether they can take the job.
        # Tri-state: True sponsors, False explicitly doesn't, None never said.
        "visa": visa_supported,
        "relocation": bool(relocation_supported),
        "education": education_req or "unspecified",
        "clearance": clearance_req or "none",
        "employment": employment_type or "full-time",
        "grad_year": grad_year,
        "yoe_min": yoe_min or 0,
        # Real skills parsed out of the posting text. Already selected for the scorer
        # and then dropped before the response, so the detail pane had nothing
        # concrete to show and padded itself with a paragraph restating the company,
        # role, city and source already printed directly above it.
        "tech_stack": list(tech_stack or [])[:14],
        # Pay the employer STATED in the posting - never an estimate, never a
        # benchmark. Null on the ~74% of rows that say nothing, and the card shows
        # nothing for those rather than guessing (see compensation.py for why
        # levels.fyi is not a usable source). All four fields ship together: a
        # figure without its currency and period is not a salary.
        "salary": ({"min": float(salary_min), "max": float(salary_max),
                    "currency": salary_currency or "",
                    "period": salary_period or ""}
                   if salary_min is not None and salary_currency else None),
        # The fact a blank "salary" above cannot carry: this posting SAYS the role
        # pays nothing. Silence and "unpaid" both show no figure, and only one of
        # them is a reason not to spend an evening on the application.
        "pay_kind": pay_kind or "",
        "field": field,
        # The finer axis. `category` is the stored path; `category_name` is what the
        # card shows, resolved server-side so the browser never needs its own copy of
        # the 226-node tree just to label a chip.
        "category": category_path or "",
        "category_name": (taxonomy.CATEGORY_INDEX[category_path]["name"]
                          if category_path in taxonomy.CATEGORY_INDEX else ""),
        "seniority": seniority_label or "",
        "leadership": leadership or "",
        "org_type": org_type or "unspecified",
        "campus": bool(is_campus),
        "grad_years": list(grad_years or []),
        # Tri-state stays as-is for the "SPONSORS VISA" badge; the likelihood drives a
        # separate, visibly weaker "LIKELY SPONSORS" one. Conflating them would present
        # a deduction as a promise, which for a visa is the worst kind of wrong.
        "visa_odds": round(visa_likelihood, 2) if visa_likelihood is not None else None,
        "visa_basis": visa_basis or "",
        "inferred": list(inferred_signals or []),
        "loc_scope": m_loc,
        # Position in the feed's order, whether the row is an exact match, and how far outside
        # the exact matches it sits (band 0 exact, 1 close, 2 further out) with the reason.
        "rank": meta.get("rank", 0),
        "tier": meta.get("tier", 0),
        "exact": meta.get("exact"),
        "band": meta.get("band"),
        "why": meta.get("why", ""),
        "_domain": p_domain,
        "_role_level": r_level,
        "_loc_scope": m_loc,
    }


# --- the in-memory feed index (feed_index.py) -------------------------------------------------
# The feed's order, its exact matches and its counts come from numpy columns held in this
# process, so a filter-pane click costs tens of milliseconds and no feed query in Postgres.
# Postgres is read once for the visible cards, by primary key. Until the first build finishes
# (a few seconds after start), and for the legacy single-value parameters only the public API
# still sends, the SQL feed above answers instead.
FEED_INDEX_ON = os.getenv("FEED_INDEX", "1").strip().lower() not in ("0", "false", "no", "off")
# A full build re-reads every active row (a COPY of ~770k rows: 400-650 s on the edge, holding
# this process's GIL for much of it and loading Postgres). Rows added and rows deactivated
# reach the index every FEED_INDEX_DELTA_S anyway; a full build only picks up edits to existing
# rows (a retag, the refresh pass). Every 30 minutes kept the edge busy ~25% of the time for
# that, so since 2026-12-10 it is every 2 hours (docs/deployment/edge_node.md, "CPU budget").
FEED_INDEX_FULL_S = float(os.getenv("FEED_INDEX_FULL_S", "7200"))
# The last full build on disk, read back at start so a deploy does not leave the feed without
# its index for minutes (feed_index.LiveIndex.save_snapshot). Empty disables it.
FEED_INDEX_SNAPSHOT = os.getenv("FEED_INDEX_SNAPSHOT",
                                os.path.join(os.path.dirname(os.path.abspath(__file__)), ".cache",
                                             "feed_index.pkl"))
FEED_INDEX_SNAPSHOT_MAX_AGE_S = float(os.getenv("FEED_INDEX_SNAPSHOT_MAX_AGE_S", str(6 * 3600)))
FEED_INDEX_DELTA_S = float(os.getenv("FEED_INDEX_DELTA_S", "60"))
FEED_INDEX = None
FEED_ENGINE = None
# A run allocates a few dozen arrays the size of the person's eligible set (tens of MB at the
# widest); three at once keeps the container's memory flat under a burst.
_feed_index_slots = threading.BoundedSemaphore(int(os.getenv("FEED_INDEX_CONCURRENCY", "3")))
_index_companies = {"key": None, "index": None}


def _index_company_index(ix=None):
    """feed_search.CompanyIndex over the index's employer names, rebuilt with each full build.
    The warm-up passes the snapshot it is warming, so the first search after a build is warm."""
    if ix is None:
        ix = FEED_INDEX.current if FEED_INDEX else None
    # Rebuilt per full build, not per delta: rebuilding ~18k employer names every minute added
    # ~0.8 s to the next search. Employers first seen in a delta are found by name from the
    # next full build (FEED_INDEX_FULL_S) and by plain text matching before that.
    key = (id(ix.v_company), ix.built_at) if ix else None
    if _index_companies["key"] != key:
        _index_companies["index"] = feed_search.CompanyIndex(ix.v_company.values[:] if ix else [])
        _index_companies["key"] = key
    return _index_companies["index"]


def _warm_feed_index(ix):
    """Builds what a first click would otherwise pay for, on the refresh thread, before the
    snapshot goes live: the search columns as pyarrow arrays (the first search after a build
    took 1.8 s on prod), the per-city location tables (~2 ms a city) and the category tables.

    The city list is built by its own thread at start-up; on the first build it is usually not
    there yet (prod logged "warmed 0 cities" and a 2.9 s first feed), so wait for it, bounded."""
    t0 = time.time()
    for vocab in ("v_title", "v_company", "v_loc"):
        ix._pa_values(vocab)
    deadline = time.time() + 90
    while _CITY_OPTIONS.get("data") is None and time.time() < deadline:
        time.sleep(1)
    cities = _CITY_OPTIONS.get("data") or {}
    n = 0
    for sc, rows in cities.items():
        for c in rows[:60]:
            ix.loc_city_table([c["value"]], _CITY_VARIANTS)
            n += 1
            if n % 50 == 0:
                time.sleep(0.01)
    for path in taxonomy.CATEGORY_INDEX:
        ix.cat_table([path])
    feed_index.prewarm_search(ix)
    _warm_rows(ix)
    # One throwaway feed and search through the engine, so the one-time first-use costs of the
    # libraries and code paths (seconds, measured on prod after each restart) are paid here.
    try:
        probe = {"categories": ["engineering/software", "data_ai"], "cities": ["bengaluru"],
                 "location_countries": ["in", "us"], "work_auth": {"in": ["citizen"]},
                 "routes": ["sponsored", "borderless"], "employment_types": ["internship", "full_time"],
                 "stage": "in_college", "exp": [0, 2], "skills": ["python", "sql"], "field_of_study": "cs"}
        _index_company_index(ix)
        eng = feed_index.Engine(_CITY_VARIANTS, lambda: _index_company_index(ix), field_domains=_field_domains)
        eng.run(ix, probe, {"facet_options": {"categories": ["engineering/software"], "cities": ["bengaluru"],
                                              "places": ["india"]}})
        eng.run(ix, probe, {"search": "data analyst"})
        feed_index.correct_query(ix, "enginer")
        feed_index.suggest(ix, "data")
    except Exception as e:
        log.warning(f"[feed_index] warm-up probe failed: {e}")
    log.info(f"[feed_index] warmed {n} cities, {len(taxonomy.CATEGORY_INDEX)} categories, "
             f"common search words, busiest countries in {time.time() - t0:.1f}s")


def _warm_rows(ix):
    """The tables that depend on which rows exist (rebuilt for every snapshot, full or delta):
    the per-country overlap and local-office tables for the 25 busiest countries, and the
    search-suggestion vocabulary."""
    counts = np.bincount(ix.scope[ix.alive], minlength=len(ix.v_scope.values) + 1)
    for code in np.argsort(-counts)[:25]:
        if code < len(ix.v_scope.values) and counts[code]:
            sc = ix.v_scope.values[int(code)]
            if sc not in (feed_index.NULL, "remote", "unspecified", "multiple"):
                feed_index._scopes_any_full(ix, ix.scope_table([sc]))
                ix.company_scope_table([sc])
                time.sleep(0.002)          # let request threads in between countries
    feed_index.search_vocab(ix)            # carried over by a delta, so only a full build pays


def start_feed_index():
    """Start the background build (idempotent). No pool, no index: the SQL feed serves."""
    global FEED_INDEX, FEED_ENGINE
    if not FEED_INDEX_ON or not db_pool or FEED_INDEX is not None:
        return
    FEED_INDEX = feed_index.LiveIndex(db_pool, parse_posted_at, full_s=FEED_INDEX_FULL_S,
                                      delta_s=FEED_INDEX_DELTA_S, on_build=_warm_feed_index,
                                      on_delta=_warm_rows, snapshot_path=FEED_INDEX_SNAPSHOT or None,
                                      snapshot_max_age_s=FEED_INDEX_SNAPSHOT_MAX_AGE_S)
    FEED_ENGINE = feed_index.Engine(_CITY_VARIANTS, _index_company_index, field_domains=_field_domains)
    FEED_INDEX.start()


def feed_tree_paths(prefs: dict) -> dict:
    """The filter pane's Field tree for this profile: {"selectable": [paths], "headers": [paths]}.

    A broad field or a speciality the person picked shows with everything under it; a focus
    picked on its own shows alone, under its speciality as a plain header (not a chip: picking
    it would be the same as picking the focus areas already chosen, so it narrows nothing)."""
    picks = [c for c in (prefs.get("categories") or []) if c in taxonomy.CATEGORY_INDEX]
    if not picks:
        picks = taxonomy.categories_for_fields(prefs.get("fields"))
    sel, headers = [], []

    def add(path):
        if path not in sel:
            sel.append(path)
    for c in sorted(picks, key=lambda x: (x.count("/"), x)):
        if any(c.startswith(o + "/") for o in picks):
            # Covered by a broader pick: it shows as part of that branch.
            add(c)
            continue
        add(c)
        for kid in taxonomy.CATEGORY_INDEX[c]["children"]:
            kpath = kid if "/" in str(kid) else c + "/" + str(kid)
            if kpath in taxonomy.CATEGORY_INDEX:
                add(kpath)
                for gk in taxonomy.CATEGORY_INDEX[kpath]["children"]:
                    gpath = gk if "/" in str(gk) else kpath + "/" + str(gk)
                    if gpath in taxonomy.CATEGORY_INDEX:
                        add(gpath)
    for c in picks:
        parent = c.rsplit("/", 1)[0] if "/" in c else None
        if parent and parent not in sel and parent not in headers:
            headers.append(parent)
    return {"selectable": sel, "headers": headers}


def feed_place_options(prefs: dict) -> dict:
    """{"countries": [scopes], "cities": {scope: [city values]}} the Location group offers: the
    countries the profile names (else where they may work), each with its live cities, plus
    any city they picked in a country they did not name."""
    countries = [taxonomy.COUNTRY_TO_SCOPE.get(str(c).lower(), str(c).lower())
                 for c in (prefs.get("location_countries") or []) if str(c).strip()]
    countries = [c for c in countries if c != "remote"] or feed_index.authorised_scopes(prefs)
    live = _CITY_OPTIONS.get("data") or {}
    cities = {}
    for sc in countries:
        cities[sc] = [c["value"] for c in live.get(sc, [])[:40]]
    for c in prefs.get("cities") or []:
        v = str(c).strip().lower()
        if not v or v == "remote":
            continue
        sc = _city_scope(v)
        if sc in cities:
            if v not in cities[sc]:
                cities[sc].insert(0, v)
        else:
            cities.setdefault(sc or "other", []).append(v)
    return {"countries": countries, "cities": cities}


def _profile_shape(prefs_str: str) -> dict:
    """The shape of a profile for analytics, never its content: how many fields, countries,
    cities and skills, the stage, the field-of-study family, the routes. Lets a dashboard read
    a chip click against what the person had asked for, with nothing identifying in it."""
    try:
        p = _safe_prefs(prefs_str)
        fam, _sub = feed_index.study_field(p)
        return {
            "p_fields": len(p.get("categories") or p.get("fields") or []),
            "p_countries": len(p.get("location_countries") or []),
            "p_cities": len(p.get("cities") or []),
            "p_skills": len(p.get("skills") or []),
            "p_stage": str(p.get("stage") or p.get("status") or "")[:20],
            "p_study": fam or "",
            "p_levels": ",".join(sorted({str(k) for k in (p.get("employment_types") or [])}))[:120],
            "p_routes": ",".join(feed_index.profile_routes(p)) if authorised_scopes(p) else "none",
            "p_work_auth": bool(authorised_scopes(p)),
        }
    except Exception:
        return {}


def search_suggestions(q: str) -> dict:
    """/api/search/suggest: completions and a corrected spelling, from the in-memory index."""
    if not (FEED_INDEX and FEED_INDEX.ready()):
        return {"q": q, "suggestions": []}
    ix = FEED_INDEX.current
    cities = []
    for rows in (_CITY_OPTIONS.get("data") or {}).values():
        cities.extend((r["label"], r["count"]) for r in rows[:60])
    return {"q": q, "suggestions": feed_index.suggest(ix, q, cities)}


def feed_from_index(cur, *, prefs_str: str, resume_text: str, req: dict, page_no: int,
                    page_size: int) -> "ScoredJobs":
    """The feed page from the in-memory index, as the same ScoredJobs the SQL feed returns."""
    p = _safe_prefs(prefs_str)
    ix = FEED_INDEX.current
    tree = feed_tree_paths(p)
    places = feed_place_options(p)
    req = dict(req)
    req["facet_options"] = {
        "categories": tree["selectable"],
        "places": places["countries"],
        "cities": [c for cs in places["cities"].values() for c in cs][:120],
    }
    if not _feed_index_slots.acquire(timeout=FEED_BUILD_WAIT_S):
        raise FeedBusy()
    try:
        r = FEED_ENGINE.run(ix, p, req)
    finally:
        _feed_index_slots.release()
    start = page_no * page_size
    positions = r.order[start:start + page_size]
    ids = [int(x) for x in ix.id[positions]]
    by_id = {}
    if ids:
        cur.execute(f"SELECT {', '.join(CARD_COLUMNS)} FROM jobs WHERE id = ANY(%s) AND is_active",
                    (ids,))
        by_id = {row[0]: row for row in cur.fetchall()}
    user_prefs = scoring_prefs(prefs_str, req.get("categories"), req.get("org_types"),
                               req.get("work_modes"), req.get("cities"), req.get("location_scopes"))
    routes = req.get("routes") or feed_index.profile_routes(p)
    now_ts = datetime.datetime.now(datetime.timezone.utc)
    jobs = ScoredJobs()
    has_exact = r.exact_total is not None
    for k, jid in enumerate(ids):
        row = by_id.get(jid)
        if row is None:          # deactivated since the last index refresh
            continue
        i = start + k
        exact = bool(r.exact[i])
        jobs.append(_card(row, {
            "rank": int(r.rank[i]), "tier": int(r.tier[i]),
            "exact": exact if has_exact else None,
            "band": int(r.band[i]) if has_exact else None,
            "why": (feed_index.WHY_LABEL[int(r.why[i])] if has_exact and not exact else ""),
        }, user_prefs, routes, resume_text, now_ts))
    jobs.match_total = r.total
    jobs.exact_total = r.exact_total
    jobs.page = page_no
    jobs.has_more = start + len(positions) < r.total
    jobs.window_saturated = False
    jobs.relaxed = list(r.relaxed)
    jobs.facets = r.facets
    jobs.option_totals = r.option_totals
    jobs.sections = r.sections
    jobs.tree = tree
    jobs.places = places
    jobs.engine = "index"
    jobs.engine_ms = r.ms
    jobs.gated = getattr(r, "gated", 0) or 0
    jobs.index_version = int(ix.built_at)
    return jobs


# Cloudflare's published edge ranges (cloudflare.com/ips). Stable for years; a new range
# missing here degrades to "rate-limit by the edge IP", never to trusting a spoofer.
import ipaddress as _ipaddress
_CLOUDFLARE_NETS = tuple(_ipaddress.ip_network(n) for n in (
    "173.245.48.0/20", "103.21.244.0/22", "103.22.200.0/22", "103.31.4.0/22",
    "141.101.64.0/18", "108.162.192.0/18", "190.93.240.0/20", "188.114.96.0/20",
    "197.234.240.0/22", "198.41.128.0/17", "162.158.0.0/15", "104.16.0.0/13",
    "104.24.0.0/14", "172.64.0.0/13", "131.0.72.0/22",
    "2400:cb00::/32", "2606:4700::/32", "2803:f800::/32", "2405:b500::/32",
    "2405:8100::/32", "2a06:98c0::/29", "2c0f:f248::/32"))


def _is_trusted_proxy(peer: str) -> bool:
    try:
        ip = _ipaddress.ip_address(peer)
    except ValueError:
        return False
    if ip.is_loopback or ip.is_private:
        return True
    return any(ip in n for n in _CLOUDFLARE_NETS)


DASHBOARD_MAX_CONCURRENT_REQUESTS = int(os.getenv("DASHBOARD_MAX_CONCURRENT_REQUESTS", "48"))
DASHBOARD_ADMISSION_WAIT_S = float(os.getenv("DASHBOARD_ADMISSION_WAIT_S", "5"))
_request_slots = threading.BoundedSemaphore(DASHBOARD_MAX_CONCURRENT_REQUESTS)


# --- liveness at the moment of applying (liveness.py, docs/liveness.md) -------------------
# A role the employer took down must not cost anyone a minute. Before /go redirects, and when
# the feed's Apply button asks /api/job/<id>/live, a row that no scan has re-confirmed lately
# is checked against the employer's own page with a short timeout. Fresh rows skip the check,
# so the common case adds one primary-key read, not a network call.
LIVE_FRESH_SQL = """
SELECT j.url, j.company, j.title, j.is_active, j.closed_at,
       (j.last_seen_at > NOW() - INTERVAL '3 hours') AS seen_recently,
       (l.state = 'open' AND l.checked_at > NOW() - INTERVAL '6 hours') AS checked_recently
FROM jobs j LEFT JOIN job_liveness l ON l.job_id = j.id
WHERE j.id = %s
"""
LIVE_CHECK_ENABLED = os.getenv("LIVE_CHECK_ON_APPLY", "true").lower() in ("1", "true", "yes")


def job_liveness_gate(conn, job_id: int) -> dict:
    """{'url','company','title','state','checked'}; state is open | closed | unknown | missing.
    Never raises; an error reads as unknown, which still lets the person through."""
    try:
        with conn.cursor() as cur:
            cur.execute(LIVE_FRESH_SQL, (job_id,))
            row = cur.fetchone()
        if not row:
            return {"state": "missing"}
        url, company, title, active, closed_at, seen_recently, checked_recently = row
        out = {"url": url, "company": company, "title": title, "checked": False}
        if not active:
            return {**out, "state": "closed"}
        if seen_recently or checked_recently or not LIVE_CHECK_ENABLED:
            return {**out, "state": "open"}
        res = liveness.check_now(url)
        out["checked"] = True
        closed = liveness.record_click_check(conn, job_id, res)
        conn.commit()
        return {**out, "state": "closed" if closed else res.get("state", "unknown")}
    except Exception as e:
        try:
            conn.rollback()
        except Exception:
            pass
        log.warning(f"liveness gate failed for job {job_id}: {e}")
        return {"state": "unknown"}


TAKEN_DOWN_HTML = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex">
<title>This role was taken down</title>
<style>body{font:16px/1.6 system-ui,sans-serif;max-width:560px;margin:12vh auto;padding:0 20px;color:#14110F;background:#FFF9EC}
a{color:#6C3BF4}h1{font-size:24px;line-height:1.25}</style></head><body>
<h1>{company} has taken this role down</h1>
<p><b>{title}</b> is no longer on {company}'s careers site, so we removed it from Employed before you spent time on an application.</p>
<p><a href="/feed">Back to your feed</a></p></body></html>"""


class DashboardHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def log_message(self, format, *args):
        # The access log is written with the full request line, and the public API
        # accepts `?api_key=` - so keys landed in the container's log files verbatim.
        msg = format % args
        msg = re.sub(r"(api_key|token|key)=[^&\s\"]+", r"\1=[redacted]", msg)
        sys.stderr.write("%s - - [%s] %s\n" % (self.address_string(),
                                                self.log_date_time_string(), msg))
        # Each request is also one structured http event (Axiom), so the access log can be
        # queried by status and path, not only read as text.
        if len(args) >= 2 and str(args[1]).isdigit():
            import axiom_sink
            status = int(args[1])
            started = getattr(self, "_req_start_time", None)
            tx = getattr(self, "_tx", None)
            if tx is not None:
                tx.set_status(status)
            axiom_sink.send_event("http", {
                "method": self.command or "",
                "path": re.sub(r"(api_key|token|key|clerk_id|email)=[^&\s]+", r"\1=[redacted]",
                               self.path or ""),
                # Route groups /x/42 with /x/43; duration is admission to the response
                # status line (send_response), i.e. server time. Unsampled, so Axiom has
                # exact p50/p95/p99 per route; Sentry only sees a sampled fraction.
                "route": telemetry.route_name(self.path or ""),
                "status": status,
                "duration_ms": (round((time.perf_counter() - started) * 1000, 1)
                                if started is not None else None),
                "country": (self.headers.get("CF-IPCountry", "") if self.headers else ""),
                # Which crawler or AI agent this is ("" for a person). How AEO/GEO is
                # measured: are GPTBot, ClaudeBot, PerplexityBot... reaching /jobs, and
                # are the ChatGPT/Claude/Perplexity *user* fetchers (a live answer citing
                # us) growing.
                "agent": telemetry.agent_class(self.headers.get("User-Agent", "") if self.headers else ""),
                "client_ip": self.client_address[0] if self.client_address else "",
            })

    def _feed_owner(self, clerk_id: str) -> str:
        """Who a feed build belongs to, for latest-wins. A signed-in user is their clerk id;
        anyone else is their address plus browser, so two anonymous visitors behind one
        NAT don't cancel each other unless their browsers are identical too."""
        if clerk_id and clerk_id.startswith("user_"):
            return clerk_id
        ua = self.headers.get("User-Agent", "") if self.headers else ""
        return "anon:" + hashlib.sha1(f"{self.get_client_ip()}|{ua}".encode("utf-8")).hexdigest()[:20]

    def get_client_ip(self):
        peer = self.client_address[0]
        # Forwarding headers are only believed from something that can be our proxy: the
        # local tunnel (loopback), the LAN, or Cloudflare's own edge. From anyone else
        # they are just strings - a caller reaching the origin directly used to send
        # `CF-Connecting-IP: 127.0.0.1` and step around both the rate limiter and the
        # risk gate, and spoof CF-IPCountry into the cheaper price band.
        if not _is_trusted_proxy(peer):
            return peer
        cf_ip = self.headers.get("CF-Connecting-IP")
        if cf_ip:
            return cf_ip.strip()
        forwarded = self.headers.get("X-Forwarded-For")
        if forwarded:
            return forwarded.split(",")[0].strip()
        return peer

    def client_country(self) -> str:
        """Two-letter country for the request, from the edge, or "" if we don't know.

        Cloudflare's CF-IPCountry is the only trustworthy source here: it is added by our
        own edge, after the connection, so a client cannot set it - unlike a timezone or
        locale, which are just strings the browser volunteered. Everything downstream must
        treat "" as "unknown" and fall back to the higher price band rather than guessing
        a cheaper one.
        """
        cc = (self.headers.get("CF-IPCountry") or "").strip().upper()
        return cc if len(cc) == 2 and cc != "XX" else ""

    def _reserve_coin_discount(self, clerk_id: str, tier: str, interval: str):
        """Turn the caller's referral coins into a single-use Dodo code for this checkout.

        {"code", "bp", "coins"} or None (no coins, no DB, or Dodo refused): checkout then runs
        at full price. Coins are only reserved here; the webhook spends them."""
        if not db_pool or not clerk_id or clerk_id == "dev_admin":
            return None
        try:
            band = self.price_band()
            b = dodo_payments.PRICE_BANDS.get(band) or dodo_payments.PRICE_BANDS["high"]
            price = dodo_payments.interval_amount(band if band in dodo_payments.PRICE_BANDS else "high",
                                                  tier, interval)
            pid = dodo_payments.product_id(tier, interval)
            conn = db_pool.getconn()
            try:
                with conn.cursor() as cur:
                    row = canonical_user(cur, clerk_id)
                    if not row:
                        return None
                    cur.execute("UPDATE coin_redemptions SET status = 'expired' WHERE user_id = %s "
                                "AND status = 'pending' AND created_at < NOW() - make_interval(mins => %s);",
                                (row[0], referral_coins.RESERVATION_MINUTES))
                    cur.execute("SELECT COALESCE(coins,0) - COALESCE((SELECT SUM(coins) FROM coin_redemptions "
                                "WHERE user_id = %s AND status = 'pending'),0) FROM users WHERE id = %s;",
                                (row[0], row[0]))
                    free = int((cur.fetchone() or [0])[0] or 0)
                    pl = referral_coins.plan(free, price, b["precision"])
                    if not pl["bp"] or not pid:
                        conn.commit()
                        return None
                    code = referral_coins.new_code()
                    if not dodo_payments.create_discount_code(code, pl["bp"], pid):
                        conn.commit()
                        return None
                    cur.execute("INSERT INTO coin_redemptions (code, user_id, coins, bp) VALUES (%s,%s,%s,%s);",
                                (code, row[0], pl["coins"], pl["bp"]))
                conn.commit()
                return {"code": code, "bp": pl["bp"], "coins": pl["coins"]}
            finally:
                db_pool.putconn(conn)
        except Exception as e:
            log.warning("coin discount skipped: %s", e)
            return None

    def price_band(self) -> str:
        """"low"/"high" for this request. Server-derived; the client has no say."""
        ip = self.get_client_ip()
        # risk_engine already reverse-DNSes every caller to spot hosting networks, so the
        # VPN check is free here. A datacentre IP is not evidence of living anywhere.
        is_dc = False
        try:
            asn_org = _ASN_CACHE.get(ip, "")
            is_dc = bool(asn_org) and bool(risk_engine._DATACENTER_ORG.search(asn_org))
        except Exception:
            is_dc = False
        return dodo_payments.resolve_price_band(self.client_country(), is_dc)

    # ----------------------------------------------------------------------------------
    # /v1 - the programmatic API (HTTP, CLI and MCP all land here)
    # ----------------------------------------------------------------------------------
    def api_key_from_request(self, query) -> str:
        """`Authorization: Bearer`, `X-API-Key`, or `?api_key=`.

        The header is the right way and the query parameter is the one that works from a
        shell, a notebook and a browser tab. Both are accepted; the query form is logged
        the same as any other URL, which is why the docs lead with the header.
        """
        auth = self.headers.get("Authorization", "")
        if auth.startswith("Bearer "):
            return auth[7:].strip()
        return (self.headers.get("X-API-Key")
                or (query.get("api_key", [""])[0] if query else "")).strip()

    def send_mcp_challenge(self, path: str, error: str = "", description: str = ""):
        """401 for /mcp as the MCP authorization spec requires: a WWW-Authenticate header that
        points at the protected-resource metadata, which is how a client discovers it must run
        the OAuth flow at all (RFC 9728)."""
        suffix = "/v1/mcp" if path.startswith("/v1/") else "/mcp"
        challenge = f'Bearer resource_metadata="{PUBLIC_BASE_URL}/.well-known/oauth-protected-resource{suffix}"'
        if error:
            challenge += f', error="{error}"'
        body = json.dumps({"error": error or "unauthorized",
                           "error_description": description or "Authentication required. Sign in "
                           "through OAuth or send 'Authorization: Bearer <api key>'."}).encode("utf-8")
        self.send_response(401)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("WWW-Authenticate", challenge)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Expose-Headers", "WWW-Authenticate")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def mcp_bearer(self, path: str, query) -> str:
        """The caller's credential for /mcp, or "" after sending the 401 challenge. A stale or
        revoked OAuth token is refused here (not as a tool error) so the client refreshes it."""
        token = self.api_key_from_request(query)
        if not token:
            self.send_mcp_challenge(path)
            return ""
        if token.startswith("guaq_oauth_"):
            import oauth_flow
            if not oauth_flow.validate_oauth_token(token):
                self.send_mcp_challenge(path, "invalid_token", "The access token is expired or revoked.")
                return ""
        return token

    def v1_me_route(self, method: str, path: str, query: dict):
        """Map /v1/me/<x> onto the web handler that serves it, as the key's owner.

        Returns the internal path to dispatch, or None when a response was already sent.
        Sets self._key_identity (read by resolve_clerk_id) and, for the feed, puts the
        stored profile into `query` the way the browser sends its own copy. A profile
        POST gets self._me_body_patch, applied once the body has been read.
        """
        sub = path[len("/v1/me"):].strip("/")
        if method == "GET" and sub in ("", "options"):
            if sub == "":
                self.send_json({"endpoints": {k: v for k, v in api_index()["endpoints"].items()
                                              if " /v1/me" in k}})
            else:
                self.send_json(profile_options())
            return None
        target = V1_ME_ROUTES.get((method, sub))
        if not target:
            self.send_json({"error": f"Unknown endpoint {method} /v1/me/{sub}",
                            "endpoints": [k for k in api_index()["endpoints"] if " /v1/me" in k]},
                           status=404)
            return None
        if not db_pool:
            self.send_json({"error": "database unavailable"}, status=503)
            return None
        conn = db_pool.getconn()
        try:
            try:
                clerk_id = api_keys.identify(conn, self.api_key_from_request(query))
            except api_keys.AuthError as e:
                self.send_json(dict({"error": str(e)}, **e.extra), status=e.status)
                return None
            prefs, onboarded = {}, False
            if sub in ("feed", "profile"):
                with conn.cursor() as cur:
                    canon = canonical_user(cur, clerk_id)
                    loaded = load_profile_preferences(cur, canon[0]) if canon else None
                if loaded:
                    prefs, onboarded = loaded["preferences"], loaded["onboarding_completed"]
        finally:
            db_pool.putconn(conn)
        self._key_identity = clerk_id
        query["clerk_id"] = [clerk_id]
        if sub == "feed":
            query["user_prefs"] = [json.dumps(prefs, default=str)]
        if method == "POST" and sub == "profile":
            self._me_body_patch = lambda body: merge_profile_patch(prefs, onboarded, dict(body or {}))
        return target

    def handle_v1(self, path: str, query: dict):
        if not db_pool:
            self.send_json({"error": "database unavailable"}, status=503)
            return

        if path == "/v1" or path == "/v1/":
            self.send_json(api_index())
            return

        # The CLI and the MCP server run on the CUSTOMER's machine, so they have to be
        # downloadable from somewhere. Serving them here means "pip install nothing, save
        # two files" - and it is the only distribution channel that exists, since the
        # repository is private. Unauthenticated for the same reason as the index: they
        # are inert without a key, and gating the client behind the credential it is
        # meant to carry helps nobody.
        if path in ("/v1/cli", "/v1/mcp", "/v1/client"):
            name = {"/v1/cli": "guaq_cli.py", "/v1/mcp": "guaq_mcp.py",
                    "/v1/client": "guaq_client.py"}[path]
            try:
                body = (Path(__file__).parent / name).read_bytes()
            except OSError:
                self.send_json({"error": f"{name} is not available on this deployment"},
                               status=404)
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/x-python; charset=utf-8")
            self.send_header("Content-Disposition", f'attachment; filename="{name}"')
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Connection", "close")
            self.close_connection = True
            self.end_headers()
            self.wfile.write(body)
            return

        conn = None
        try:
            conn = db_pool.getconn()
            try:
                caller = api_keys.verify(conn, self.api_key_from_request(query))
            except api_keys.AuthError as e:
                payload = {"error": str(e)}
                payload.update(e.extra)
                payload["docs"] = "https://jobs.guaqai.me/v1"
                self.send_json(payload, status=e.status)
                return

            ent = caller["entitlements"]
            self.send_quota_headers(caller)
            sub = path[len("/v1/"):].strip("/")
            params = {k: v for k, v in (query or {}).items()}

            if sub == "jobs":
                payload = public_api.search_jobs(conn, params,
                                                 max_page_size=ent.get("max_page_size", 100))
            elif sub == "jobs/count":
                payload = public_api.count_jobs(conn, params)
            elif sub.startswith("jobs/"):
                payload = public_api.get_job(conn, int(sub.split("/", 1)[1]))
            elif sub == "companies":
                payload = public_api.companies(conn, params)
            elif sub.startswith("companies/"):
                name = urllib.parse.unquote(sub.split("/", 1)[1])
                payload = public_api.company_profile(conn, name)
            elif sub == "export":
                self.stream_export(conn, params, ent)
                return
            elif sub.startswith("signals"):
                if not ent.get("signals"):
                    self.send_json(
                        {"error": "Market signals are part of an organisation seat, not "
                                  "an individual plan. Contact hello@guaqai.me.",
                         "upgrade_required": True, "tier": ent.get("tier")}, status=403)
                    return
                payload = self.v1_signals(conn, sub[len("signals"):].strip("/"), params)
                if payload is None:
                    return
            elif sub == "intel" or sub.startswith("intel/"):
                if not ent.get("signals"):
                    self.send_json(
                        {"error": "Hiring intelligence is part of an organisation seat, not "
                                  "an individual plan. Contact hello@guaqai.me.",
                         "upgrade_required": True, "tier": ent.get("tier")}, status=403)
                    return
                status, payload = intel_api(conn, sub[len("intel"):].strip("/"), params, ent)
                if status != 200:
                    self.send_json(payload, status=status)
                    return
            elif sub == "datasets" or sub.startswith("datasets/"):
                if not ent.get("datasets"):
                    self.send_json(
                        {"error": "Bulk daily datasets (Parquet, also on S3-compatible storage) "
                                  "come with Team and Enterprise organisation plans. Contact "
                                  "hello@guaqai.me.", "upgrade_required": True,
                         "tier": ent.get("tier")}, status=403)
                    return
                out = datasets_api(sub[len("datasets"):].strip("/"), ent)
                if out[0] == "json":
                    self.send_json(out[2], status=out[1])
                elif out[0] == "redirect":
                    self.send_response(302)
                    self.send_header("Location", out[1])
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                else:
                    self.send_file_download(out[1], "application/vnd.apache.parquet")
                return
            elif sub == "meta":
                payload = {
                    "tier": ent.get("tier"), "scope": ent.get("scope"),
                    "entitlements": {k: v for k, v in ent.items()
                                     if k not in ("tier", "scope")},
                    "calls_today": caller["calls_today"], "quota": caller["quota"],
                    "job_fields": public_api.JOB_FIELDS,
                    "domains": sorted(d["id"] for d in SECTOR_DOMAINS),
                    "role_types": ["internship", "new_grad", "junior", "mid", "senior",
                                   "lead_exec", "founding_engineer"],
                    "employment_types": [e[0] for e in taxonomy.EMPLOYMENT_TYPES],
                    "cities": sorted(taxonomy.CITY_ALIASES),
                }
                # Data age per source, so a caller can tell how stale an answer may be.
                with conn.cursor() as _fc:
                    payload["freshness"] = freshness.get(_fc)
            else:
                self.send_json({"error": f"Unknown endpoint /v1/{sub}",
                                "endpoints": api_index()["endpoints"]}, status=404)
                return
            self.send_json(payload)
        except public_api.ApiError as e:
            self.send_json({"error": str(e)}, status=e.status)
        except ValueError as e:
            self.send_json({"error": str(e)}, status=400)
        except Exception as e:
            log.warning("v1 endpoint %s failed: %s", path, e)
            telemetry.capture(e, route=path)
            self.send_json({"error": "internal error"}, status=500)
        finally:
            if conn:
                db_pool.putconn(conn)

    def send_file_download(self, path, ctype: str):
        """Stream a file from disk as an attachment, 1 MB at a time."""
        size = path.stat().st_size
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(size))
        self.send_header("Content-Disposition", f'attachment; filename="{path.name}"')
        self.send_header("Cache-Control", "private, max-age=3600")
        self.end_headers()
        try:
            with open(path, "rb") as f:
                for chunk in iter(lambda: f.read(1 << 20), b""):
                    self.wfile.write(chunk)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass

    def v1_signals(self, conn, name: str, params: dict):
        """The market-intelligence half, over the same key. Returns None if it answered."""
        import signals as _sig
        one = lambda k, d="": (params.get(k, [d]) or [d])[0]
        if name in ("", "overview"):
            from market_panel import panel_health
            payload = _sig.market_overview(conn)
            payload["panel"] = panel_health(conn, days=14)
            return payload
        if name == "technologies":
            return {"technologies": _sig.technology_adoption(conn, limit=int(one("limit", "40")))}
        if name == "vendors":
            payload = _sig.category_share(conn, one("category", "data_platform"))
            from vendors import CATEGORY_MEMBERS
            payload["categories"] = sorted(CATEGORY_MEMBERS)
            return payload
        if name == "flow":
            return _sig.posting_flow(conn, company=one("company") or None,
                                     weeks=int(one("weeks", "8")))
        if name == "india":
            return _sig.india_overview(conn)
        if name == "gcc":
            return {"gcc": _sig.gcc_intensity(conn, limit=int(one("limit", "30")))}
        if name == "quant":
            return _sig.quant_talent_market(conn, city=one("city"))
        if name == "it_services":
            return {"it_services": _sig.it_services_headcount_proxy(conn)}
        if name == "semis":
            return _sig.semiconductor_cycle(conn)
        if name == "baskets":
            return _sig.nse_baskets(conn)
        if name == "sector":
            tickers = [t for t in one("tickers").split(",") if t]
            if not tickers:
                raise public_api.ApiError("sector needs ?tickers=A,B,C")
            return _sig.sector_index(conn, tickers, label=one("label"))
        if name == "function_mix":
            ticker = one("ticker")
            if not ticker:
                raise public_api.ApiError("function_mix needs ?ticker=")
            return _sig.function_mix_shift(conn, ticker)
        self.send_json({"error": f"Unknown signal '{name}'",
                        "signals": ["overview", "technologies", "vendors", "flow", "india",
                                    "gcc", "quant", "it_services", "semis", "baskets",
                                    "sector", "function_mix"]}, status=404)
        return None

    def stream_export(self, conn, params, ent):
        """Bulk pull, written straight to the socket as it comes off a server cursor."""
        if not ent.get("bulk_export"):
            self.send_json(
                {"error": "Bulk export is included with Ultimate and with every "
                          "organisation seat above trial. Your plan can page through "
                          "/v1/jobs with a cursor instead.",
                 "upgrade_required": True, "tier": ent.get("tier")}, status=403)
            return
        fmt = (params.get("format", ["jsonl"]) or ["jsonl"])[0]
        cap = ent.get("export_row_cap", public_api.MAX_EXPORT_ROWS_DEFAULT)
        chunks, ctype, filename = public_api.export(conn, params, fmt, max_rows=cap)

        # Pull the first chunk BEFORE sending a status. A generator body does not run
        # until it is iterated, so anything that can go wrong - a bad filter, a missing
        # optional dependency, a cursor the database refuses - surfaces here, where it
        # can still be a clean 4xx/5xx. Draining it after the 200 gives the client a
        # truncated file under a success status, which is the worst possible shape: no
        # error to notice, and a dataset quietly missing rows.
        chunks = iter(chunks)
        try:
            first = next(chunks)
        except StopIteration:
            first = b""
        except public_api.ApiError as e:
            self.send_json({"error": str(e)}, status=e.status)
            return

        # No Content-Length: the row count is unknown until the cursor is drained, and
        # counting first would double the query cost of every export. Chunked instead.
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.send_header("Transfer-Encoding", "chunked")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Connection", "close")
        self.close_connection = True
        self.end_headers()
        try:
            for chunk in itertools.chain([first] if first else [], chunks):
                self.wfile.write(b"%x\r\n" % len(chunk) + chunk + b"\r\n")
            self.wfile.write(b"0\r\n\r\n")
        except (BrokenPipeError, ConnectionResetError):
            # The caller hung up mid-download. Normal for a large export; not an error
            # worth a Sentry event.
            log.info("export aborted by client")

    def send_quota_headers(self, caller):
        """Stashed for send_json to emit - every response says where the caller stands
        against their quota, so a script can back off before it is refused."""
        self._quota = (caller.get("calls_today"), caller.get("quota"))

    def _oauth_userinfo(self):
        """OpenID UserInfo (GET or POST, Bearer access token): who the token belongs to.
        ChatGPT reads `email` here to enforce workspace domain restrictions."""
        import oauth_flow
        auth = (self.headers.get("Authorization") or "").strip()
        token = auth[7:].strip() if auth[:7].lower() == "bearer " else ""
        tok = oauth_flow.validate_oauth_token(token)
        if not tok:
            self.send_response(401)
            self.send_header("WWW-Authenticate", 'Bearer error="invalid_token"')
            self.send_header("Content-Type", "application/json")
            body = b'{"error": "invalid_token"}'
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        email = ""
        if db_pool:
            conn = None
            try:
                conn = db_pool.getconn()
                with conn.cursor() as cur:
                    cur.execute("SELECT email FROM users WHERE clerk_id = %s;", (tok["clerk_id"],))
                    row = cur.fetchone()
                email = (row[0] or "") if row else ""
            except Exception as e:
                log.warning("userinfo lookup failed: %s", e)
            finally:
                if conn:
                    db_pool.putconn(conn)
        self.send_json(oauth_flow.userinfo(tok["clerk_id"], email))

    def risk_gate(self, path: str) -> bool:
        """Score this request and enforce the tier's limits. False = already refused.

        This replaces the flat per-IP rate limit as the gate on /api/*: the budget a
        caller gets is now a function of how the caller looks, so a scraper running
        through a datacentre on a device shared by six accounts is throttled to 20/min
        while an ordinary user keeps the full 120 - where a single global number had to
        be loose enough for the latter and was therefore useless against the former.

        Deliberately fail-open: any error here scores nothing and the request proceeds.
        A bug in abuse detection must never take the product down.
        """
        ip = self.get_client_ip()
        # Same exemption is_rate_limited() already makes. Without it the E2E suites and
        # any local scripted run trip behaviour_scrape_rate against themselves.
        if ip in ("127.0.0.1", "::1", "localhost"):
            return True
        identity = self.resolve_clerk_id("")
        key_id = identity if identity != "dev_admin" else f"ip:{ip}"
        device_id = (self.headers.get("X-Device-Id") or "")[:64]

        behaviour = risk_engine.record_request(
            key_id, ui_event=self.headers.get("X-UI-Event") == "1")

        cached = RISK_CACHE.get((key_id, device_id, ip))
        now = time.time()
        if cached and cached[0] > now:
            a = cached[1]
        else:
            ctx = risk_engine.RiskContext(
                ip=ip,
                ip_country=(self.headers.get("CF-IPCountry") or "").upper(),
                asn_org=_ASN_CACHE.get(ip, ""),
                timezone=self.headers.get("X-Client-TZ", ""),
                is_paid=False,
                **behaviour,
            )
            _resolve_asn_async(ip)
            try:
                if db_pool and identity != "dev_admin":
                    conn = db_pool.getconn()
                    try:
                        for k, v in risk_engine.load_counts(conn, identity, device_id, ip).items():
                            setattr(ctx, k, v)
                        a = risk_engine.assess(ctx)
                        if a.tier in (risk_engine.VERIFY, risk_engine.RESTRICT, risk_engine.BLOCK):
                            risk_engine.log_event(conn, identity, ip, device_id, a, path)
                    finally:
                        db_pool.putconn(conn)
                else:
                    a = risk_engine.assess(ctx)
            except Exception as e:
                log.warning(f"risk gate failed open for {key_id}: {e}")
                return True
            RISK_CACHE[(key_id, device_id, ip)] = (now + RISK_CACHE_TTL, a)
            if len(RISK_CACHE) > 20000:
                for k in [k for k, v in RISK_CACHE.items() if v[0] < now]:
                    RISK_CACHE.pop(k, None)

        self._risk = a
        if a.tier == risk_engine.BLOCK:
            log.error(f"[RISK BLOCK] {key_id} score={a.score} {[r[0] for r in a.reasons]}")
            self.send_json({"error": "Forbidden", "risk": a.score,
                            "message": "This request was blocked by automated abuse "
                                       "protection. Contact support if this is wrong."}, status=403)
            return False
        if behaviour["requests_last_minute"] > a.limits["requests_per_min"]:
            self.send_json({"error": "Too Many Requests", "tier": a.tier,
                            "message": "Rate limit exceeded. Please wait 60 seconds."}, status=429)
            return False
        return True

    # --- the interactive map (map_pins.py, jobmap.js) ----------------------------------------
    def _map_index(self):
        return map_pins.get_index(db_pool, lambda c: guess_logo_domain(c, "")) if db_pool else None

    def _map_tier(self) -> str:
        """anon | free | paid, from the verified identity only (never a claimed id)."""
        cid = self.resolve_clerk_id(self.headers.get("X-Clerk-Id", "") or "dev_admin")
        if not cid or cid == "dev_admin":
            return "paid" if ENABLE_DEV_BYPASS else "anon"
        conn = db_pool.getconn() if db_pool else None
        if not conn:
            return "anon"
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT COALESCE(plan_tier,'free') FROM users WHERE id = COALESCE("
                            "(SELECT merged_into FROM users WHERE clerk_id = %s),"
                            "(SELECT id FROM users WHERE clerk_id = %s))", (cid, cid))
                row = cur.fetchone()
            conn.rollback()
        finally:
            db_pool.putconn(conn)
        if not row:
            return "anon"
        return "paid" if row[0] in ("pro", "ultimate") else "free"

    def _free_visible(self, clerk_id, rows, key="id", with_left=False, surface=""):
        """The rows a free or anonymous visitor may see: their ledger plus any free slots
        (free_reveals.py). Fails closed: when the ledger cannot be read, show nothing rather
        than ten fresh roles."""
        conn = db_pool.getconn() if db_pool else None
        if not conn:
            return ([], 0) if with_left else []
        try:
            vis = free_reveals.visitor_key(clerk_id, self.get_client_ip(), surface)
            ids, _, left = free_reveals.admit_left(conn, vis, [r.get(key) for r in rows],
                                                    rotate=not surface)
            keep = set(ids)
            out = [r for r in rows if r.get(key) in keep]
            return (out, left) if with_left else out
        except Exception as e:
            conn.rollback()
            log.warning(f"[free-ledger] {e}")
            return ([], 0) if with_left else []
        finally:
            db_pool.putconn(conn)

    def _handle_map_api(self, path, query):
        idx = self._map_index()
        if idx is None:
            self.send_json({"error": "index_not_ready"}, 503)
            return
        if path == "/api/map/home":
            # Per visitor (their edge-reported position), so never cached by a shared cache.
            def _f(h):
                try:
                    return float(self.headers.get(h) or "")
                except ValueError:
                    return None
            hm = map_pins.home(idx, (self.headers.get("CF-IPCountry") or "").strip(),
                               _f("CF-IPLatitude"), _f("CF-IPLongitude"))
            out = {"home": hm, "tier": self._map_tier()}
            if out["tier"] != "paid" and db_pool:
                # So the map can show the upgrade prompt at once when the ten are already used.
                conn = db_pool.getconn()
                try:
                    cid = self.resolve_clerk_id(self.headers.get("X-Clerk-Id", "") or "dev_admin")
                    out["left"] = free_reveals.left(conn, free_reveals.visitor_key(cid, self.get_client_ip(), "map"))
                except Exception as e:
                    conn.rollback()
                    log.warning(f"[free-ledger] {e}")
                finally:
                    db_pool.putconn(conn)
            self.send_json(out, cache_control="private, no-store")
            return
        if path == "/api/map/pins":
            # The same bytes for everyone, so the edge and the browser keep them: a viral link
            # sends thousands of visitors here and none of them reaches Postgres.
            body = idx["pins_gz"] if self.supports_gzip() else idx["pins"]
            etag = '"%x"' % int(idx["built"])
            if self.headers.get("If-None-Match") == etag:
                self.send_response(304); self.send_header("ETag", etag); self.end_headers(); return
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "public, max-age=900, s-maxage=3600, stale-while-revalidate=86400")
            self.send_header("ETag", etag)
            self.send_header("Vary", "Accept-Encoding")
            if self.supports_gzip():
                self.send_header("Content-Encoding", "gzip")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        key = query.get("k", [""])[0]
        co = query.get("co", [""])[0]
        p = map_pins.place(idx, key)
        if not p:
            self.send_json({"error": "unknown place"}, 404)
            return
        if path == "/api/map/place":
            self.send_json({k: v for k, v in p.items() if k != "locs"},
                           cache_control="public, max-age=900, s-maxage=3600")
            return
        # /api/map/jobs: the roles behind a pin. Per-visitor (the free limit), so never cached.
        tier = self._map_tier()
        try:
            offset = max(0, int(query.get("offset", ["0"])[0] or 0))
        except ValueError:
            offset = 0
        try:
            at = (float(query["lat"][0]), float(query["lng"][0])) if "lat" in query and "lng" in query else None
        except ValueError:
            at = None
        rows = map_pins.jobs(db_pool, idx, key, co, 20, offset, at) or []
        pin = None
        if co and at is not None:       # one building's pin: its own count, not the employer's whole city
            pin = next((x for x in p["pins"] if x["co"] == co and map_pins._pt4((x["lat"], x["lng"])) == map_pins._pt4(at)), None)
        total = (pin["n"] if pin else next((x["n"] for x in p["pins"] if x["co"] == co), p["n"])) if co else p["n"]
        gate, left = None, None
        if tier != "paid":
            # The map has its own ten a day, counted per visitor across every pin - not per
            # pin - so walking from company to company reveals nothing new. The feed and the
            # swipe stack share a separate ten, so using one never empties the other.
            # Every role listed here counts as viewed. The prompt appears only once the ten are
            # used up and something at this pin is being held back.
            cid = self.resolve_clerk_id(self.headers.get("X-Clerk-Id", "") or "dev_admin")
            seen = len(rows)
            rows, left = self._free_visible(cid, rows, key="id", with_left=True, surface="map")
            if left == 0 and (len(rows) < seen or total > offset + len(rows)):
                gate = "signin" if tier == "anon" else "upgrade"
        more = offset + len(rows) < total and (tier == "paid" or bool(left))
        self.send_json({"jobs": rows, "total": total, "gate": gate, "more": more,
                        **({"left": left} if left is not None else {})},
                       cache_control="private, no-store")

    def _serve_jobmap_js(self, path):
        d = _jobmap_asset()
        name = path[len("/assets/"):]
        short = name == "jobmap.js"          # the app asks for the unhashed name: revalidate often
        entry = d.get(d.get("current") if short else name)
        if not entry:
            self.send_error(404)
            return
        raw, gz = entry
        gzip_ok = self.supports_gzip()
        self.send_response(200)
        self.send_header("Content-Type", "application/javascript; charset=utf-8")
        self.send_header("Cache-Control", "public, max-age=300" if short else "public, max-age=31536000, immutable")
        self.send_header("Vary", "Accept-Encoding")
        body = gz if gzip_ok else raw
        if gzip_ok:
            self.send_header("Content-Encoding", "gzip")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def resolve_clerk_id(self, claimed_id: str) -> str:
        """Returns the clerk_id this request is actually allowed to act as.

        A valid `Authorization: Bearer <clerk session token>` always wins - its
        cryptographically verified `sub` claim is used, regardless of what `claimed_id`
        says. Without one, `claimed_id` is only trusted when it's the anonymous/guest
        identity ("dev_admin") or when ENABLE_DEV_BYPASS is on (local dev / CI, which
        exercise the API as arbitrary test users without a real Clerk session). In a
        real deployment (ENABLE_DEV_BYPASS off) an unverified claim of a specific user's
        identity is refused - that used to be exactly how one user could read another
        user's profile, résumé-matched jobs, or is_pro status by just knowing/guessing
        their clerk_id."""
        # Set only by v1_me_route, after the API key or OAuth token was verified; the
        # bearer is then ours, not a Clerk session, so it must not reach the check below.
        if getattr(self, "_key_identity", None):
            self.identity_downgraded = False
            return self._key_identity
        auth_header = self.headers.get("Authorization", "")
        token = auth_header[7:] if auth_header.startswith("Bearer ") else None
        verified = verify_clerk_session_token(token) if token else None
        self.identity_downgraded = False
        if verified and verified.get("sub"):
            return verified["sub"]
        if not claimed_id or claimed_id == "dev_admin" or ENABLE_DEV_BYPASS:
            return claimed_id or "dev_admin"
        # Refusing the claim is correct - an unverified assertion of someone's identity
        # is how one user could once read another's profile. But falling silently to the
        # anonymous identity is NOT: `dev_admin` has no user row, so /api/user/profile
        # then answers 200 with its own hardcoded defaults (Student, exp 0-3, every
        # array empty) and the client cannot tell that apart from a real saved profile.
        #
        # Reported as "suspending the account reset all my fields to empty, defaulting
        # yoe to 0-3 and level to working" - and the database row was completely intact
        # the whole time, with the college, CGPA, skills, categories and a July 2027
        # graduation still in it. A defaulted profile rendered as a real one, which is
        # the same class of error as a refusal rendering as an absence.
        #
        # Two things follow, and both matter: the flag, so the response can say the
        # identity was not established, and the log line, so this is diagnosable at all.
        # There was no record of it anywhere when it happened.
        self.identity_downgraded = True
        log.warning(
            "identity downgraded to anonymous: claimed=%s token=%s path=%s ip=%s - "
            "the caller will receive DEFAULT preferences, not their own",
            claimed_id[:24], "absent" if not token else "unverifiable",
            self.path.split("?")[0], self.get_client_ip())
        return "dev_admin"

    def _handle_unsubscribe(self, email: str, scope: str, token: str) -> None:
        """Public: anyone with the signed link (GET) or a mail client's one-click POST can use
        this, and that is the point - it proves itself from the token, not from a session."""
        ok = scope in ("campaign", "digest", "role_alerts", "intel_alerts") and email and email_unsubscribe.verify(email, scope, token)
        if ok and db_pool:
            conn = db_pool.getconn()
            try:
                with conn.cursor() as cur:
                    email_unsubscribe.unsubscribe(cur, email, scope)
                conn.commit()
            finally:
                db_pool.putconn(conn)
        what = {"campaign": "announcements like this one", "digest": "the job digest email",
                "role_alerts": "new-role alert emails",
                "intel_alerts": "hiring surge alert emails"}.get(scope, "this")
        msg = (f"You will not get {what} again." if ok
               else "That unsubscribe link is not valid. Write to privacy@guaqai.me and we will take care of it.")
        body = (f'<!doctype html><html lang="en"><head><meta charset="utf-8">'
               f'<meta name="viewport" content="width=device-width,initial-scale=1"><title>Unsubscribed</title></head>'
               f'<body style="font-family:sans-serif;background:#FFF9EC;color:#14110F;padding:40px 20px;text-align:center">'
               f'<h1 style="font-size:22px">{"Unsubscribed" if ok else "Link not valid"}</h1>'
               f'<p>{_esc(msg)}</p></body></html>')
        self.send_response(200 if ok else 400)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        encoded = body.encode("utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    def _send_employer_js(self):
        data = DASHBOARD_HTML_FILE.with_name("employer_workspace.js").read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", "application/javascript; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(data)

    def _employer_request(self, path, fields, write=False):
        token = self.headers.get("Authorization", "").removeprefix("Bearer ")
        actor = (verify_clerk_session_token(token) or {}).get("sub") if token else None
        if not actor:
            self.send_json({"error": "Sign in with your registered work email."}, 401, "no-store")
            return
        if not db_pool:
            self.send_json({"error": "The workspace is temporarily unavailable."}, 503, "no-store")
            return
        if not isinstance(fields, dict):
            self.send_json({"error": "Invalid request."}, 400, "no-store")
            return
        conn = None
        try:
            key = fields.get("org_key")
            if path == "/api/employers" and (not isinstance(key, str) or not key):
                raise ValueError("Select an organisation.")
            conn = db_pool.getconn()
            with conn.cursor() as cur:
                cur.execute("""SELECT 1 FROM users WHERE clerk_id=%s AND is_suspended
                               AND (suspended_until IS NULL OR suspended_until>NOW())""", (actor,))
                suspended = bool(cur.fetchone())
                email = "" if suspended else verified_email_for(cur, actor)
            conn.commit()
            if suspended:
                self.send_json({"error": "This account is suspended."}, 403, "no-store")
                return
            memberships = [seat for seat in orgs.memberships_for(conn, actor, email, key)
                           if not seat["trial_expired"]]
            if path == "/api/workspaces":
                result = {"workspaces": orgs.WORKSPACES, "organizations": [
                    {field: seat[field] for field in ("org_key", "name", "role", "clerk_org_id", "workspaces")}
                    for seat in memberships if seat["workspaces"]
                ]}
            elif not memberships or "employers" not in memberships[0]["workspaces"]:
                self.send_json({"error": "No Employers seat for this organisation."}, 403, "no-store")
                return
            elif write:
                seat = memberships[0]
                action = fields.get("action")
                roles = ("org_admin", "analyst") if action == "save-review" else ("org_admin",)
                if seat["role"] not in roles:
                    self.send_json({"error": "This seat cannot make this change."}, 403, "no-store")
                    return
                if action == "save-review":
                    employer_pilot.save_review(conn, seat, fields)
                elif action == "save-role":
                    employer_pilot.save_role(conn, seat["org_id"], fields)
                elif action == "sync":
                    employer_pilot.queue_sync(conn, seat, fields.get("ashby_job_id"), db_pool)
                elif action == "confirm-start":
                    employer_pilot.confirm_start(conn, seat, actor, fields)
                else:
                    raise ValueError("Unknown employer action.")
                result = {"ok": True}
            else:
                org_id = memberships[0]["org_id"]
                roles = employer_pilot.list_role_context(conn, org_id)
                active = [role["ashby_job_id"] for role in roles if role["active"]]
                job = fields.get("ashby_job_id") or (active[0] if active else None)
                if job and job not in active:
                    raise ValueError("Choose an active role for this organisation.")
                result = {"roles": roles, "active_job": job, "applications":
                          employer_pilot.list_applications(conn, org_id, job, memberships[0]["member_id"]) if job else [],
                          "review_metrics": employer_pilot.review_metrics(conn, org_id, job) if job else None}
            self.send_json(result, cache_control="no-store")
        except ValueError as exc:
            self.send_json({"error": str(exc)}, 400, "no-store")
        except employer_pilot.ProviderError as exc:
            self.send_json({"error": str(exc)}, 502, "no-store")
        except Exception:
            log.warning("Employer workspace request failed", exc_info=False)
            self.send_json({"error": "The workspace is temporarily unavailable."}, 500, "no-store")
        finally:
            if conn:
                conn.rollback()
                db_pool.putconn(conn)

    def _handle_go(self, job_part: str, query) -> None:
        """Public redirect for role links in emails and Telegram. The link's signature
        (person + job + surface) decides whether the click is recorded against that person;
        an unsigned or tampered link still redirects (it is someone's way to the job) but is
        recorded as anonymous. The destination is always the job's stored URL, never one
        from the query string, so this cannot be used as an open redirect."""
        try:
            job_id = int(job_part.strip("/").split("/")[0])
        except (TypeError, ValueError):
            job_id = None
        surface = (query.get("s", [""])[0] or "other")[:32]
        clerk = (query.get("c", [""])[0] or "")[:64]
        signed = bool(job_id) and apply_tracking.verify(clerk, job_id, surface, query.get("t", [""])[0])
        dest = None
        conn = None
        gone = None
        try:
            conn = db_pool.getconn() if (db_pool and job_id) else None
            if conn:
                gate = job_liveness_gate(conn, job_id)
                if gate.get("state") == "closed":
                    gone = gate
                with conn.cursor() as cur:
                    cur.execute("SELECT url,target_id FROM jobs WHERE id=%s", (job_id,))
                    original = cur.fetchone()
                    dest = original[0] if original and not gone else None
                    if dest:
                        cur.execute("SAVEPOINT apply_destination")
                        try:
                            cur.execute("""SELECT l.url,NULL::jsonb FROM employer_apply_links l
                                JOIN organizations o ON o.id=l.org_id
                                WHERE l.job_id=%s AND l.redirect_active AND o.is_active
                                  AND NOT o.suspended AND 'employers'=ANY(o.workspaces)
                                UNION ALL SELECT NULL, t.parameters FROM employer_target_apply_links t
                                JOIN organizations o ON o.id=t.org_id
                                WHERE t.target_id=%s AND o.is_active AND NOT o.suspended AND 'employers'=ANY(o.workspaces)""",
                                        (job_id, original[1]))
                            overrides = cur.fetchall()
                            exact = next((url for url, _ in overrides if url), None)
                            params = next((p for _, p in overrides if p), None)
                            if exact:
                                dest = exact
                            elif params:
                                dest = employer_pilot.apply_tracking_parameters(dest, params)
                        except (psycopg2.errors.UndefinedTable, psycopg2.errors.UndefinedColumn, ValueError):
                            cur.execute("ROLLBACK TO SAVEPOINT apply_destination")
                        cur.execute("RELEASE SAVEPOINT apply_destination")
                    if dest and (signed or surface != "feed"):
                        ev = apply_tracking.normalise({"job_id": job_id, "surface": surface,
                                                       "rank": query.get("r", [None])[0]})
                        apply_tracking.record(cur, clerk if signed else None, ev)
                conn.commit()
        except Exception as e:
            if conn:
                conn.rollback()
            log.warning(f"/go click not recorded for job {job_id}: {e}")
        finally:
            if conn:
                db_pool.putconn(conn)
        if gone:
            self.send_html(TAKEN_DOWN_HTML.replace("{company}", _html.escape(gone.get("company") or "The employer"))
                           .replace("{title}", _html.escape(gone.get("title") or "This role")), 410)
            return
        if dest and urllib.parse.urlparse(dest).scheme in ("http", "https"):
            if signed:
                analytics.capture("apply_recorded", clerk, job_id=job_id, surface=surface,
                                  section=None, rank=query.get("r", [None])[0])
            self.send_response(302)
            self.send_header("Location", dest)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Robots-Tag", "noindex")
            self.end_headers()
            return
        self.send_response(302)
        self.send_header("Location", "/feed")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

    def refuse_anonymous_write(self, clerk_id: str) -> bool:
        """True (and a 401 already sent) when this write has no verified owner.

        Without a verified Clerk identity every request resolves to the shared
        `dev_admin` row, which any visitor can also READ via GET /api/user/profile. So an
        unauthenticated write - or a real user's write whose token failed to verify -
        landed a person's answers, email and résumé in a row the whole internet could
        read, and anyone could overwrite what the anonymous feed is scored against.
        Local dev and CI (ENABLE_DEV_BYPASS) keep writing as test identities.
        """
        if getattr(self, "identity_downgraded", False) or (
                clerk_id in SYNTHETIC_IDENTITIES and not ENABLE_DEV_BYPASS):
            self.send_json({"error": "Your session has expired - sign in again to continue.",
                            "code": "auth_required"}, 401)
            return True
        return False

    def plan_tier_for(self, claimed_id: str) -> str:
        """The caller's real plan, resolved through the same identity gate as everything
        else. Never trust a tier the client sends - it is the thing being paid for."""
        clerk_id = self.resolve_clerk_id(claimed_id)
        if not db_pool:
            return "free"
        try:
            conn = db_pool.getconn()
            try:
                with conn.cursor() as cur:
                    # Follows `merged_into`: someone who paid on their email identity and
                    # arrives on their Google one is the same customer.
                    row = canonical_user(cur, clerk_id)
            finally:
                db_pool.putconn(conn)
        except Exception:
            return "free"
        if not row:
            return "free"
        _uid, _cid, tier, _is_pro = row
        # plan_tier is the only entitlement. is_pro is a stale legacy flag (see the feed).
        return tier or "free"

    def intel_role(self, conn, clerk_id: str):
        """`admin` / `analyst` when this caller may use hiring intelligence, else None.

        Staff roles, or an org_admin/analyst seat - exactly what /api/user/profile treats
        as an analyst, so the workspace is never shown to someone its data calls refuse.
        """
        return self.intel_gate(conn, clerk_id)[0]

    def intel_seat_checks(self, seat_ent, sub: str, query: dict):
        """The checks every workspace route runs after intel_gate, in one place so the GET
        route and the POST (long portfolio) route cannot drift apart: the audience gate
        (a seat reaches only its own workspace's endpoints, by URL as much as by tab;
        staff pass) and the trial history cap. Returns (query, None) when the request may
        go ahead, else (None, (status, body))."""
        ok_aud, st_aud, body_aud = audience_access.decide(
            None if seat_ent is None else {"audience": seat_ent.get("audience")}, sub)
        if not ok_aud:
            return None, (st_aud, body_aud)
        if seat_ent and seat_ent.get("intel_history_days"):
            # A trial seat sees what the /v1 API shows a trial: the last N days only.
            query = cap_intel_query(sub, query, seat_ent)
            if query is None:
                return None, (403, {"error": "upgrade_required",
                                    "message": f"{sub} spans the whole panel and is part of "
                                               "paid plans. Contact hello@guaqai.me.",
                                    "upgrade_required": True})
        return query, None

    def intel_gate(self, conn, clerk_id: str, org_key=None, workspace=None):
        """(role, seat_entitlements, trial_ended). `seat_entitlements` is the organisation
        tier's entitlement dict when access comes from a seat (staff get None: unlimited),
        so the web workspace can hold a trial seat to the same 30-day history the /v1 API
        does. `trial_ended` is True when the only route in was a trial that has expired."""
        with conn.cursor() as cur:
            role = self.platform_role(cur, clerk_id)
        conn.commit()
        if not (org_key or workspace) and role in ("admin", "analyst"):
            return role, None, False
        if clerk_id not in SYNTHETIC_IDENTITIES:
            by_workspace = {key: audience for audience, key in orgs.AUDIENCE_PERSONA.items()}
            scoped = bool(org_key or workspace)
            seat = org_membership(conn, clerk_id, org_key) if not scoped or org_key else None
            allowed = seat.get("workspaces", ()) if seat else ()
            audience = seat.get("audience") if seat else None
            if scoped:
                in_scope = bool(org_key and workspace in allowed and workspace in by_workspace)
                audience = by_workspace.get(workspace)
            else:
                in_scope = True
                if allowed and orgs.AUDIENCE_PERSONA.get(audience) not in allowed:
                    audience = next((by_workspace[key] for key in allowed if key in by_workspace), None)
                elif seat and not allowed and seat.get("seat_workspaces") is not None:
                    audience = None
            if in_scope and seat and seat.get("role") in ("org_admin", "analyst", "viewer"):
                if seat.get("trial_expired"):
                    return None, None, True
                # A seat (never staff) carries its org's audience: the endpoint gate in
                # audience_access reads it from here, and `seat_ent is None` means staff.
                return ("analyst", dict(seat.get("entitlements") or {}, audience=audience,
                                        seat=True), False)
        return ("analyst" if ENABLE_DEV_BYPASS and not (org_key or workspace) else None), None, False

    def platform_role(self, cur, clerk_id: str) -> str:
        """This account's role: member | analyst | admin. Resolved SERVER-side.

        ADMIN_EMAIL is authoritative and self-healing: the owner is an admin the first
        time they load a profile, whether or not anything ever wrote the column. Before
        this, ADMIN_EMAIL was consulted only by HTTP Basic Auth on /admin, so signing in
        as the owner produced an ordinary free consumer account and landed on the
        onboarding wizard.

        Matched against the Clerk-VERIFIED email only (verified_email_for). It used to
        take `users.email` - a column every profile POST writes from its request body -
        and an optional `?email=` query parameter, so any signed-in user could set their
        address to ADMIN_EMAIL and pass every /api/admin/* check.
        """
        if not clerk_id or clerk_id in SYNTHETIC_IDENTITIES:
            return "member"
        try:
            cur.execute("SELECT COALESCE(platform_role, 'member') FROM users WHERE clerk_id = %s;",
                        (clerk_id,))
            row = cur.fetchone()
            stored_role = (row[0] if row else "member") or "member"
            addr = verified_email_for(cur, clerk_id)

            if ADMIN_EMAIL and addr and addr == ADMIN_EMAIL.strip().lower():
                if stored_role != "admin":
                    cur.execute("UPDATE users SET platform_role = 'admin' WHERE clerk_id = %s;",
                                (clerk_id,))
                    log.info("platform_role: promoted %s to admin (matches ADMIN_EMAIL)", addr)
                return "admin"
            return stored_role
        except Exception as e:
            # A role lookup must never break sign-in. Failing closed to 'member' loses a
            # privilege for one request; failing open would grant one.
            log.warning("platform_role lookup failed for %s: %s", clerk_id, e)
            return "member"

    def cookies(self) -> dict:
        """Parsed Cookie header. `http.cookies` would do this too, but it raises on the
        malformed cookies real browsers occasionally send and this must never be the
        reason an admin cannot reach the console."""
        out = {}
        for part in (self.headers.get("Cookie", "") or "").split(";"):
            name, _, value = part.strip().partition("=")
            if name:
                out[name] = urllib.parse.unquote(value)
        return out

    def is_secure_request(self) -> bool:
        """Behind Cloudflare the origin connection is plain HTTP, so `Secure` has to be
        decided from the forwarded scheme or the cookie is dropped in production and set
        in local dev - exactly backwards."""
        return (self.headers.get("X-Forwarded-Proto", "").lower() == "https"
                or self.headers.get("CF-Visitor", "").find("https") >= 0)

    def admin_cookie_header(self, token: Optional[str]) -> str:
        """`token=None` clears the cookie. SameSite=Lax rather than Strict so that
        arriving at /admin from a link in another tab still carries the session - Strict
        would drop it on that first cross-site navigation and show a login form to
        someone who is already signed in."""
        flags = "Path=/; HttpOnly; SameSite=Lax"
        if self.is_secure_request():
            flags += "; Secure"
        if token is None:
            return f"adm_session=; {flags}; Max-Age=0"
        return f"adm_session={token}; {flags}; Max-Age={ADMIN_SESSION_TTL}"

    def require_admin_auth(self) -> bool:
        """True if this request may act as the platform admin.

        Three doors, all equivalent in strength because all three end at the same two
        facts (the ADMIN_EMAIL credential, or a Clerk identity whose stored
        platform_role is 'admin'):
          - `adm_session` cookie  - the browser path, revocable, see issue_admin_session
          - HTTP Basic            - scripts and curl, still accepted, no longer advertised
          - Clerk Bearer token    - the signed-in owner, no second password

        Callers must return immediately when this is False; the response is already sent.
        """
        if verify_admin_session(self.cookies().get("adm_session", "")):
            return True

        auth_header = self.headers.get("Authorization", "")
        if auth_header.startswith("Basic "):
            ip = self.get_client_ip()
            if admin_login_locked(ip):
                self.send_json({"error": "Too many failed admin sign-ins. Try again in "
                                         "15 minutes."}, 429)
                return False
            try:
                decoded = base64.b64decode(auth_header[6:]).decode("utf-8")
                email, _, password = decoded.partition(":")
                if (email.strip().lower() == (ADMIN_EMAIL or "").strip().lower()
                        and hmac.compare_digest(
                            admin_password_hash(password),
                            ADMIN_PASSWORD_HASH)):
                    return True
            except Exception:
                pass
            record_admin_failure(ip)

        # A Clerk session belonging to a platform admin is also sufficient. Without this,
        # an owner who has just signed in with Clerk still gets a browser Basic-Auth box
        # and has to type a second, separate password to reach their own ops console -
        # two credentials for one identity. The Bearer token is verified by
        # resolve_clerk_id (Clerk's JWKS, RS256) exactly as everywhere else, and the role
        # is then read from the database, so this is not a weaker door: it is the same
        # door the rest of the product uses.
        if auth_header.startswith("Bearer ") and db_pool:
            conn = None
            try:
                claimed = self.headers.get("X-Clerk-User-Id", "") or ""
                clerk_id = self.resolve_clerk_id(claimed) if claimed else ""
                if clerk_id and clerk_id != "dev_admin":
                    conn = db_pool.getconn()
                    with conn.cursor() as cur:
                        if self.platform_role(cur, clerk_id) == "admin":
                            return True
            except Exception as e:
                log.warning("admin session check failed: %s", e)
            finally:
                if conn:
                    db_pool.putconn(conn)

        # Deliberately NO `WWW-Authenticate: Basic` header. That header is the sole
        # reason the native OS password box appears, and the sole reason the browser
        # caches the credential it then cannot be made to forget. Sending it here is
        # what made "Log out" impossible for as long as this console has existed, and
        # what asked an owner already signed in with Google for a second password.
        # A browser navigating to /admin gets the login form instead (see the /admin
        # route); an XHR gets JSON it can act on.
        self.send_json({"error": "admin_auth_required",
                        "login_url": "/admin/login"}, status=401)
        return False

    def supports_gzip(self) -> bool:
        accept_encoding = self.headers.get("Accept-Encoding", "")
        return "gzip" in accept_encoding.lower()

    @staticmethod
    def _json_default(o):
        """Serialise what Postgres actually returns.

        psycopg2 hands back Decimal for every NUMERIC and datetime/date for timestamps,
        and json.dumps refuses both - so any endpoint returning a raw DB row 500s for
        EVERY input while the page around it looks fine. That has now happened three
        times in this file (the intel company drill-down, the market panel, the
        organisations admin API), each time fixed in the module that noticed it.

        Fixed here instead because send_json is the single point every response goes
        through: a fourth endpoint cannot reintroduce it. Decimal becomes float, not str,
        because these are quantities a client charts and compares.
        """
        from decimal import Decimal as _D
        from datetime import date as _date, datetime as _dt, timedelta as _td
        if isinstance(o, _D):
            return float(o)
        if isinstance(o, (_dt, _date)):
            return o.isoformat()
        if isinstance(o, _td):
            return o.total_seconds()
        if isinstance(o, (set, frozenset)):
            return sorted(o)
        if isinstance(o, bytes):
            return o.decode("utf-8", "replace")
        raise TypeError(f"{type(o).__name__} is not JSON serialisable")

    def send_error_json(self, status, message):
        """`{"error": message}` with `status`. Six handlers (OpenAPI, MCP, OAuth) called this
        before it existed, so each of their error paths crashed into a 502 instead."""
        self.send_json({"error": message}, status=status)

    def _is_cache_warm(self, query) -> bool:
        """Loopback-only flag kept for ops probes: ?_warm=1 forces a rebuild."""
        try:
            return bool(query.get("_warm")) and self.client_address[0] in ("127.0.0.1", "::1")
        except Exception:
            return False

    def send_json(self, data, status=200, cache_control=None):
        # About thirty handlers end in `send_json({"error": str(e)}, 500)`, which handed
        # raw psycopg2 text (column types, constraint names, SQL fragments) to whoever
        # made the request. Fixed here, where every handler routes, rather than at each
        # call site: the detail goes to the log under a reference the user can quote.
        if status >= 500 and isinstance(data, dict) and isinstance(data.get("error"), str):
            ref = secrets.token_hex(4)
            # "Try again shortly" answers are expected (the index builds for a minute after
            # every deploy), so they must not read as failures.
            expected = status == 503 and data["error"] in ("index_not_ready", "Busy")
            (log.warning if expected else log.error)("HTTP %s on %s %s [ref %s]: %s", status, self.command,
                      self.path.split("?")[0], ref, data["error"][:500])
            data = dict(data, error=("We just updated and are warming up. Try again in a few seconds."
                                     if expected else "Something went wrong on our side. Please try again."),
                        ref=ref)
            if expected:
                self._retry_after = 15
        body_bytes = json.dumps(data, ensure_ascii=False,
                                default=self._json_default).encode("utf-8")
        use_gzip = self.supports_gzip() and len(body_bytes) > 512
        etag = None
        if cache_control and status == 200:
            # A cacheable answer carries a validator, so a revalidation that finds the same
            # bytes costs a header, not the payload (intel cards re-ask on every tab open).
            etag = '"' + hashlib.sha1(body_bytes).hexdigest()[:20] + '"'
            if etag in (self.headers.get("If-None-Match") or ""):
                self.send_response(304)
                self.send_header("ETag", etag)
                self.send_header("Cache-Control", cache_control)
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Connection", "close")
                self.close_connection = True
                self.end_headers()
                return

        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        if etag:
            self.send_header("ETag", etag)
        icache = getattr(_intel_tls, "state", None)
        if icache:
            self.send_header("X-Intel-Cache", icache)
            _intel_tls.state = None
        if getattr(self, "_retry_after", None):
            self.send_header("Retry-After", str(self._retry_after))
            self._retry_after = None
        if cache_control and status == 200:
            self.send_header("Cache-Control", cache_control)
        else:
            self.send_header("Cache-Control", "no-cache, no-store, must-revalidate, max-age=0")
            self.send_header("Pragma", "no-cache")
            self.send_header("Expires", "0")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("X-XSS-Protection", "1; mode=block")
        self.send_security_headers()

        # Every API-key response says where the caller stands, so a script can slow down
        # before it gets a 429 rather than after.
        used, quota = getattr(self, "_quota", (None, None))
        if used is not None:
            self.send_header("X-RateLimit-Used", str(used))
            self.send_header("X-RateLimit-Limit", "unlimited" if quota is None else str(quota))

        if hasattr(self, "_req_start_time"):
            dur_ms = (time.perf_counter() - self._req_start_time) * 1000
            self.send_header("Server-Timing", f"total;dur={dur_ms:.1f}")

        self.send_header("Connection", "close")
        self.close_connection = True

        if use_gzip:
            # Level 6: within a few % of level 9's size at a fraction of the CPU, and
            # Cloudflare re-encodes to brotli for the browser anyway.
            compressed = gzip.compress(body_bytes, compresslevel=6)
            self.send_header("Content-Encoding", "gzip")
            self.send_header("Content-Length", str(len(compressed)))
            payload = compressed
        else:
            self.send_header("Content-Length", str(len(body_bytes)))
            payload = body_bytes
        self.end_headers()
        try:
            self.wfile.write(payload)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            # The client went away before the response finished. Nothing is broken on our
            # side, so it is not an error to report.
            log.info("client disconnected before %s %s response finished", self.command,
                     self.path.split("?")[0])

    # The app shell is ~570 KB and identical for every visitor between deploys; gzip at
    # level 9 on every request cost ~35 ms of GIL time on a 1-CPU box. Compressed once
    # per distinct page body instead (a handful of pages: shell, docs, legal, 404).
    _gzip_cache: dict = {}

    def send_html(self, html: str, status=200):
        if IS_BETA and "</body>" in html:
            html = html.replace("</body>", _BETA_BADGE + "</body>", 1)
        body_bytes = html.encode("utf-8")
        use_gzip = self.supports_gzip() and len(body_bytes) > 512
        key = hashlib.sha1(body_bytes).digest()
        # The page is the same for everyone until it changes, so its hash is its version.
        # A repeat visit revalidates and gets a 304 instead of ~240KB, and a deploy changes
        # the hash, so nobody is served a stale shell. Weak (W/) on purpose: Cloudflare strips
        # a strong ETag from any response it re-compresses, which is every HTML page here, so
        # a strong tag never reached a browser (verified on prod). Byte-identical bodies are
        # what we promise either way.
        etag = 'W/"' + key.hex()[:20] + '"'
        private = (self.path or "").startswith("/admin")
        if status == 200 and not private:
            sent = [t.strip().removeprefix("W/") for t in
                    (self.headers.get("If-None-Match", "") if self.headers else "").split(",")]
            if etag.removeprefix("W/") in sent:
                self.send_response(304)
                self.send_header("ETag", etag)
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Content-Length", "0")
                self.send_header("Connection", "close")
                self.close_connection = True
                self.end_headers()
                return
        if use_gzip:
            gz = DashboardHandler._gzip_cache.get(key)
            if gz is None:
                gz = gzip.compress(body_bytes, compresslevel=6)
                if len(DashboardHandler._gzip_cache) > 32:
                    DashboardHandler._gzip_cache.clear()
                DashboardHandler._gzip_cache[key] = gz
            self._precompressed = gz

        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        if private:
            self.send_header("Cache-Control", "no-cache, no-store, must-revalidate, max-age=0")
            self.send_header("Pragma", "no-cache")
            self.send_header("Expires", "0")
        else:
            # no-cache, not no-store: the browser keeps it but asks first (ETag above), and
            # the page becomes eligible for the back/forward cache, which no-store forbids.
            # Public pages that are the same for everyone (job hubs) may be cached outright.
            public = getattr(self, "_cache_public", 0)
            self.send_header("Cache-Control",
                             f"public, max-age={public}, stale-while-revalidate=86400"
                             if public and status == 200 else "no-cache")
            self.send_header("ETag", etag)
            preload = getattr(self, "_preload", None)
            if preload:
                self.send_header("Link", f"</static/{preload}>; rel=preload; as=script")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("X-XSS-Protection", "1; mode=block")
        self.send_security_headers()
        if hasattr(self, "_req_start_time"):
            dur_ms = (time.perf_counter() - self._req_start_time) * 1000
            self.send_header("Server-Timing", f"total;dur={dur_ms:.1f}")
        self.send_header("Connection", "close")
        self.close_connection = True

        try:
            if use_gzip:
                compressed = self._precompressed
                self.send_header("Content-Encoding", "gzip")
                self.send_header("Content-Length", str(len(compressed)))
                self.end_headers()
                self.wfile.write(compressed)
            else:
                self.send_header("Content-Length", str(len(body_bytes)))
                self.end_headers()
                self.wfile.write(body_bytes)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass

    def send_security_headers(self):
        """Headers every page and API response carries.

        HSTS: the site is HTTPS-only behind Cloudflare; without this a first visit over
        http:// can be intercepted before the redirect. The CSP deliberately does NOT
        restrict scripts yet - the app is one document with large inline scripts plus
        Clerk, PostHog and Google Fonts, and a wrong script-src takes sign-in down. It
        locks the parts that are safe to lock today: no framing (clickjacking on the
        admin console), no plugins, no <base> hijack, forms post only to us.
        """
        self.send_header("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        self.send_header("Content-Security-Policy",
                         "frame-ancestors 'none'; object-src 'none'; base-uri 'self'; "
                         "form-action 'self'")
        self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
        self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=(self), "
                                               "payment=(), usb=()")
        if IS_BETA:
            self.send_header("X-Robots-Tag", "noindex, nofollow, noarchive")
            self.send_header("X-App-Channel", "beta")

    def send_text(self, text: str, content_type: str, max_age: int = 0, allow_cors: bool = False):
        """Small public text resources (robots.txt, sitemap.xml, favicon, blog feeds). Cacheable,
        unlike send_html's deliberately uncached app shell - none of these change
        between deploys often enough to be worth a round trip on every page view."""
        body = text.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", f"public, max-age={max_age}" if max_age else "no-cache")
        self.send_header("X-Content-Type-Options", "nosniff")
        if allow_cors:
            self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        self.close_connection = True
        self.end_headers()
        self.wfile.write(body)

    # A fixed, small allowlist of static media the landing page embeds (real product
    # screenshots/demo clips - see docs, "replace screenshot placeholders"). Not a
    # general static-file server: only files actually shipped in scraper/assets/ are
    # servable, keyed by extension to a content type, so nothing else on disk is
    # reachable through this route regardless of what path a caller asks for.
    _ASSET_CONTENT_TYPES = {
        ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
        ".webp": "image/webp", ".mp4": "video/mp4", ".webm": "video/webm",
        ".svg": "image/svg+xml", ".ico": "image/x-icon", ".woff2": "font/woff2",
        ".woff": "font/woff", ".ttf": "font/ttf",
    }
    _ASSETS_DIR = Path(__file__).parent / "assets"

    def send_asset(self, filename: str):
        # Resolve safely inside _ASSETS_DIR to support subdirectories (like brand/)
        # while preventing path traversal (../../etc/passwd)
        try:
            clean_rel = Path(filename).as_posix().lstrip("/").replace("\\", "/")
            if ".." in clean_rel.split("/"):
                self.send_json({"error": "Not found"}, status=404)
                return
            target_path = (self._ASSETS_DIR / clean_rel).resolve()
            if not target_path.is_relative_to(self._ASSETS_DIR.resolve()) or not target_path.is_file():
                fallback_name = Path(filename).name
                if (self._ASSETS_DIR / fallback_name).is_file():
                    target_path = self._ASSETS_DIR / fallback_name
                elif (self._ASSETS_DIR / "brand" / fallback_name).is_file():
                    target_path = self._ASSETS_DIR / "brand" / fallback_name
                else:
                    self.send_json({"error": "Not found"}, status=404)
                    return
        except Exception:
            self.send_json({"error": "Not found"}, status=404)
            return

        ext = target_path.suffix.lower()
        content_type = self._ASSET_CONTENT_TYPES.get(ext)
        if not content_type:
            self.send_json({"error": "Not found"}, status=404)
            return
        path = target_path
        try:
            stat = path.stat()
            etag = f'"{int(stat.st_mtime):x}-{stat.st_size:x}"'
            if_none_match = self.headers.get("If-None-Match", "")
            if if_none_match and etag in if_none_match:
                self.send_response(304)
                self.send_header("ETag", etag)
                self.send_header("Cache-Control", "public, max-age=604800, immutable")
                self.end_headers()
                return

            data = path.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Cache-Control", "public, max-age=604800, immutable")
            self.send_header("ETag", etag)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass

    def send_cors_headers(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, DELETE, OPTIONS")
        # Browser-based MCP clients (the MCP Inspector, web connectors) send the protocol
        # version and session headers and read the OAuth challenge back.
        self.send_header("Access-Control-Allow-Headers",
                         "Content-Type, Authorization, Accept, Mcp-Protocol-Version, "
                         "Mcp-Session-Id, Last-Event-ID, X-API-Key")
        self.send_header("Access-Control-Expose-Headers", "WWW-Authenticate, Mcp-Session-Id")
        self.send_header("Cache-Control", "no-cache, no-store, must-revalidate, max-age=0")
        self.end_headers()

    def do_OPTIONS(self):
        self.send_response(200)
        self.send_cors_headers()

    def parse_body_json(self):
        try:
            content_length = int(self.headers.get("Content-Length", 0))
            if content_length > 0:
                raw = self.rfile.read(content_length)
                self._raw_body = raw  # stashed for callers that need exact bytes (e.g. webhook signature checks)
                # A Content-Length header with nothing (or only whitespace) behind it is
                # not a JSON parse failure - it's a scanner/bot/malformed proxy request
                # that claimed a body and didn't send one. json.loads on b"" always fails
                # with the same "Expecting value: line 1 column 1 (char 0)" message, which
                # was flooding Sentry as a real error on every one of those probes. Any
                # route that actually needs a body already 400s on the resulting {}, so
                # nothing downstream depends on this being logged as an error.
                if not raw.strip():
                    return {}
                # A form post is not a broken JSON body. RFC 6749 requires the OAuth token
                # and revoke endpoints to take application/x-www-form-urlencoded, and every
                # connector does: those callers read self._raw_body as a form when this
                # returns {}. Trying JSON first logged a warning on every token exchange.
                ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
                if ctype == "application/x-www-form-urlencoded":
                    return {}
                return _strip_nuls(json.loads(raw.decode("utf-8")))
        except Exception as exc:
            # Request bodies can contain credentials and applicant data.
            route = self.path.partition('?')[0]
            log.warning("Unparseable JSON body on %s (%s)", route, type(exc).__name__)
        return {}

    def do_HEAD(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-cache, no-store, must-revalidate, max-age=0")
        self.end_headers()

    def _release_pool(self):
        """Hand back anything this request borrowed. See _LeakProofPool."""
        if db_pool is not None:
            try:
                n = db_pool.release_thread()
                if n:
                    log.warning("released %d leaked DB connection(s) after %s %s",
                                n, self.command, self.path)
            except Exception:
                pass

    def _admit_request(self):
        """Admission control. Every request takes one of DASHBOARD_MAX_CONCURRENT_REQUESTS
        slots before doing any work. A request that cannot get one within
        DASHBOARD_ADMISSION_WAIT_S gets a fast 503 with Retry-After, rather than another
        thread piling onto a database pool that is already full. Under a launch spike this
        is what keeps the server answering at all."""
        self._req_start_time = time.perf_counter()
        if _request_slots.acquire(timeout=DASHBOARD_ADMISSION_WAIT_S):
            return True
        body = json.dumps({"error": "Busy",
                           "message": "The service is busy. Please retry in a few seconds."}).encode("utf-8")
        self.send_response(503)
        self.send_header("Content-Type", "application/json")
        self.send_header("Retry-After", "2")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
        return False

    def send_response(self, code, message=None):
        self._status_sent = True
        super().send_response(code, message)

    def _answer_crash(self):
        """A handler that raised used to just drop the connection: the visitor saw a gateway
        502 and nothing reached Axiom or Sentry."""
        log.exception("unhandled error on %s %s", self.command, self.path.split("?")[0])
        if not self._status_sent:
            try:
                path = self.path.split("?")[0]
                wants_page = ("text/html" in (self.headers.get("Accept") or "")
                              and not path.startswith(("/api/", "/v1/", "/mcp", "/oauth/")))
                if wants_page:
                    self.send_html(SERVER_ERROR_HTML, status=500)
                else:
                    self.send_json({"error": "unhandled error"}, 500)
            except OSError:
                pass
        self.close_connection = True

    def do_GET(self):
        if not self._admit_request():
            return
        try:
            self._status_sent = False
            with telemetry.transaction("GET", self.path) as self._tx:
                self._do_GET()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            self.close_connection = True
        except Exception:
            self._answer_crash()
        finally:
            self._release_pool()
            _request_slots.release()

    def do_POST(self):
        if not self._admit_request():
            return
        try:
            self._status_sent = False
            with telemetry.transaction("POST", self.path) as self._tx:
                self._do_POST()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            self.close_connection = True
        except Exception:
            self._answer_crash()
        finally:
            self._release_pool()
            _request_slots.release()

    def _do_GET(self):
        client_ip = self.get_client_ip()
        if is_rate_limited(client_ip):
            self.send_json({"error": "Too Many Requests", "message": "Rate limit exceeded. Please wait 60 seconds."}, status=429)
            return

        parsed_path = urllib.parse.urlparse(self.path)
        path = parsed_path.path
        query = _strip_nuls(urllib.parse.parse_qs(parsed_path.query))

        # A keep-alive connection reuses this handler object, so the identity is per request.
        self._key_identity = None
        if path == "/v1/me" or path.startswith("/v1/me/"):
            path = self.v1_me_route("GET", path, query)
            if not path:
                return

        # The flat limit above still backstops static/template requests; the risk gate
        # only governs the API, which is where the data worth scraping actually is. A
        # /v1/me call is a machine caller with a verified key: the gate's browser signals
        # say nothing about it (see handle_v1).
        if path.startswith("/api/") and not self._key_identity and not self.risk_gate(path):
            return

        # The programmatic API is authenticated by API key, not a Clerk session, and is
        # deliberately NOT put through risk_gate: that gate scores browser signals (a
        # device fingerprint, UI events) which a cron job or an MCP server has none of,
        # so every legitimate machine caller looks maximally suspicious to it. The key's
        # own per-day quota is the limit that applies here.
        if path in ("/api/workspaces", "/api/employers"):
            self._employer_request(path, {key: values[0] for key, values in query.items()})
            return

        if path == "/v1" or path.startswith("/v1/"):
            self.handle_v1(path, query)
            return

        # 1. Main Unified UI (Landing Page + Onboarding + App)
        # The app shell is one document with five screens, but each screen needs a real
        # URL: without one the browser has a single history entry, so Back leaves the site
        # entirely (a tester landed on Google from the Profile tab) and no screen can be
        # linked, bookmarked or reloaded in place. The client pushes these paths and the
        # server answers all of them with the same shell, which then opens the right
        # screen - the standard history-API arrangement, and the only server-side part of
        # it is not 404ing on a deep link.
        # A sign-in address people (and store reviewers' "Login URL" fields) can type.
        # Sign-in is Clerk's modal on the landing page, so these send the visitor there
        # with ?auth=, which opens it once Clerk has loaded (or enters the app when the
        # visitor is already signed in).
        if path in ("/sign-in", "/sign-up", "/login", "/signin"):
            mode = "sign-up" if path == "/sign-up" else "sign-in"
            self.send_response(302)
            self.send_header("Location", f"/?auth={mode}")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return

        if path == "/employers":
            page = DASHBOARD_HTML_FILE.with_name("employer_workspace.html").read_text(encoding="utf-8")
            self.send_html(page.replace("__CLERK_FRONTEND_API__", CLERK_FRONTEND_API)
                               .replace("__CLERK_PUBLISHABLE_KEY__", CLERK_PUBLISHABLE_KEY))
            return
        if path == "/assets/employer-workspace.js":
            self._send_employer_js()
            return
        if path == "/" or path in APP_SCREEN_PATHS or path in ONBOARDING_STEP_PATHS:
            html = get_dashboard_html()
            # Start the app script's fetch with the HTML (and let Cloudflare send it as a
            # 103 Early Hint) instead of when the parser reaches it ~180KB in.
            self._preload = _APP_JS.get("current")
            self.send_html(html)
            return

        elif path.startswith("/static/app.") and path.endswith(".js"):
            entry = _APP_JS.get(path[len("/static/"):])
            if entry is None:
                self.send_json({"error": "Not found"}, status=404)
                return
            raw, gz = entry
            payload = gz if self.supports_gzip() else raw
            self.send_response(200)
            self.send_header("Content-Type", "application/javascript; charset=utf-8")
            self.send_header("Cache-Control", "public, max-age=31536000, immutable")
            self.send_header("X-Content-Type-Options", "nosniff")
            if payload is gz:
                self.send_header("Content-Encoding", "gzip")
            self.send_header("Vary", "Accept-Encoding")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            try:
                self.wfile.write(payload)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass
            return

        # 2. Admin Market Intelligence Portal UI
        elif path == "/admin":
            # A browser gets a page either way - the console when authorised, the login
            # form when not. Never a 401 with a challenge header, which is what produced
            # the un-loggable-out native password box.
            if verify_admin_session(self.cookies().get("adm_session", "")):
                self.send_html(ADMIN_PORTAL_HTML)
            else:
                self.send_html(ADMIN_LOGIN_HTML, status=401)
            return

        elif path == "/admin/logout":
            # GET, because it is reached by a plain link as well as by the button, and
            # because there is nothing to protect against CSRF in *ending* a session -
            # the worst a forged request can do is sign the admin out.
            self.send_response(303)
            self.send_header("Location", "/?signed_out=1")
            self.send_header("Set-Cookie", self.admin_cookie_header(None))
            self.send_header("Content-Length", "0")
            self.end_headers()
            return

        # 2b. Public docs: the API reference and user guides. Unauthenticated, same
        # reasoning as /v1's own index - gating documentation behind the credential a
        # visitor is trying to decide whether to buy is a self-inflicted wound.
        elif path == "/docs" or path == "/docs/":
            self.send_html(DOCS_HTML)
            return

        # 2c. Footer legal pages. Public and unauthenticated for the same reason /docs
        # is: a visitor deciding whether to sign up is exactly who needs to read these.
        elif path in LEGAL_REDIRECTS:
            self.send_response(301)
            self.send_header("Location", LEGAL_REDIRECTS[path])
            self.send_header("Content-Length", "0")
            self.end_headers()
            return

        elif path.lstrip("/") in LEGAL_PAGES:
            self.send_html(render_legal_page(path.lstrip("/")))
            return

        # 2c-ii. Blog routes: Hub, tags, articles, raw markdown, RSS feed, JSON index
        elif path in ("/blogs", "/blogs/"):
            _track_blog_view(self, "hub")
            self.send_html(render_blog_hub())
            return

        elif path.startswith("/blogs/tag/"):
            tag = path[len("/blogs/tag/"):].strip("/")
            _track_blog_view(self, "tag", tag)
            self.send_html(render_blog_hub(active_tag=tag))
            return

        elif path == "/blogs/feed.xml":
            _track_blog_view(self, "feed")
            self.send_text(BLOG_FEED_XML, "application/rss+xml; charset=utf-8", max_age=3600, allow_cors=True)
            return

        elif path == "/blogs/index.json":
            _track_blog_view(self, "index_json")
            self.send_text(BLOG_INDEX_JSON, "application/json; charset=utf-8", max_age=3600, allow_cors=True)
            return

        elif path.startswith("/blogs/"):
            subpath = path[len("/blogs/"):]
            if subpath.endswith(".md"):
                slug = subpath[:-3]
                if slug in BLOG_POSTS:
                    _track_blog_view(self, "markdown", slug)
                    raw_md = BLOG_RAW_MARKDOWN.get(slug, "").encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "text/markdown; charset=utf-8")
                    self.send_header("Content-Length", str(len(raw_md)))
                    self.send_header("Access-Control-Allow-Origin", "*")
                    self.send_header("Link", f'<{PUBLIC_BASE_URL}/blogs/{slug}>; rel="canonical"')
                    self.send_header("Cache-Control", "public, max-age=3600")
                    self.send_header("X-Content-Type-Options", "nosniff")
                    self.end_headers()
                    self.wfile.write(raw_md)
                    return
                self.send_json({"error": "Blog post not found"}, status=404)
                return
            else:
                slug = subpath.strip("/")
                if slug in BLOG_POSTS:
                    # Content negotiation: if Accept has text/markdown and not text/html, serve raw markdown
                    accept = self.headers.get("Accept", "")
                    if "text/markdown" in accept and "text/html" not in accept:
                        _track_blog_view(self, "markdown", slug)
                        raw_md = BLOG_RAW_MARKDOWN.get(slug, "").encode("utf-8")
                        self.send_response(200)
                        self.send_header("Content-Type", "text/markdown; charset=utf-8")
                        self.send_header("Content-Length", str(len(raw_md)))
                        self.send_header("Access-Control-Allow-Origin", "*")
                        self.send_header("Link", f'<{PUBLIC_BASE_URL}/blogs/{slug}>; rel="canonical"')
                        self.send_header("Cache-Control", "public, max-age=3600")
                        self.send_header("X-Content-Type-Options", "nosniff")
                        self.end_headers()
                        self.wfile.write(raw_md)
                        return
                    _track_blog_view(self, "post", slug)
                    self.send_html(render_blog_post(slug))
                    return
                self.send_html(NOT_FOUND_HTML, status=404)
                return

        # The same page for a reader that is not a browser - an assistant being asked to
        # write the request, or an agent that would rather fetch one file than pick the
        # content out of 43KB of markup. Same URL shape as the page so it is guessable.
        # Cross-origin so a chat client can fetch it; it is the public docs either way.
        elif path == "/docs.md":
            body = docs_markdown().encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/markdown; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Connection", "close")
            self.close_connection = True
            self.end_headers()
            self.wfile.write(body)
            return

        # OpenAPI 3.1 schema for ChatGPT Custom GPT Actions, LibreChat, and API agents.
        elif path == "/openapi.json":
            openapi_file = SCRAPER_DIR / "openapi.json"
            if openapi_file.exists():
                body = openapi_file.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Connection", "close")
                self.close_connection = True
                self.end_headers()
                self.wfile.write(body)
                return
            self.send_error_json(404, "openapi.json not found")
            return

        # Remote MCP SSE endpoint (Model Context Protocol streaming transport)
        elif path in ("/mcp/sse", "/v1/mcp/sse"):
            import mcp_transport
            token = self.mcp_bearer(path, query)
            if not token:
                return
            port = getattr(self.server, "server_port", 8050)
            sess = mcp_transport.create_session(api_key=token, api_base=f"http://127.0.0.1:{port}")
            mcp_transport.run_sse_stream(self, sess, endpoint_prefix=path.rpartition('/')[0] or "/mcp")
            return

        # Streamable HTTP: a GET would open a server-to-client stream. This server has no
        # server-initiated messages, which the spec allows it to say with 405 (clients that
        # probe for the stream carry on with POST). Unauthenticated callers get the OAuth
        # challenge first, so a probe also discovers how to sign in.
        elif path == "/mcp":
            if not self.mcp_bearer(path, query):
                return
            self.send_response(405)
            self.send_header("Allow", "POST, OPTIONS")
            self.send_header("Content-Type", "application/json; charset=utf-8")
            body = b'{"error":"This MCP endpoint accepts POST (Streamable HTTP, JSON responses). See /connectors."}'
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        # OAuth / MCP discovery (RFC 9728 protected resource, RFC 8414 authorization server).
        # Path-suffixed forms are what clients derive from the MCP URL; bare forms are the
        # fallback. All unauthenticated and CORS-open on purpose: browser clients read them.
        elif path.startswith("/.well-known/oauth-protected-resource"):
            import oauth_flow
            rest = path[len("/.well-known/oauth-protected-resource"):]
            self.send_text(json.dumps(oauth_flow.protected_resource_metadata(
                PUBLIC_BASE_URL, "/v1/mcp" if rest.startswith("/v1") else "/mcp")),
                "application/json", max_age=3600, allow_cors=True)
            return

        elif path.startswith("/.well-known/oauth-authorization-server"):
            import oauth_flow
            self.send_text(json.dumps(oauth_flow.authorization_server_metadata(PUBLIC_BASE_URL)),
                           "application/json", max_age=3600, allow_cors=True)
            return

        elif path.startswith("/.well-known/openid-configuration"):
            import oauth_flow
            self.send_text(json.dumps(oauth_flow.openid_configuration(PUBLIC_BASE_URL)),
                           "application/json", max_age=3600, allow_cors=True)
            return

        elif path in ("/oauth/userinfo", "/v1/oauth/userinfo"):
            self._oauth_userinfo()
            return

        # Domain-ownership proofs for the marketplaces: the env var, else the constant next to
        # MICROSOFT_IDENTITY_ASSOCIATION; neither set means 404.
        elif path == "/.well-known/microsoft-identity-association.json":
            self.send_text(MICROSOFT_IDENTITY_ASSOCIATION, "application/json", max_age=3600, allow_cors=True)
            return

        elif path == "/.well-known/openai-apps-challenge":
            token = (os.getenv("OPENAI_APPS_CHALLENGE", "") or OPENAI_APPS_CHALLENGE_TOKEN).strip()
            if not token:
                self.send_json({"error": "Not found"}, status=404)
                return
            self.send_text(token, "text/plain; charset=utf-8", max_age=300)
            return

        elif path == "/.well-known/mcp-registry-auth":
            proof = (os.getenv("MCP_REGISTRY_AUTH", "") or MCP_REGISTRY_AUTH_PROOF).strip()
            if not proof:
                self.send_json({"error": "Not found"}, status=404)
                return
            if not proof.startswith("v=MCPv1"):
                proof = f"v=MCPv1; k=ed25519; p={proof}"
            self.send_text(proof, "text/plain; charset=utf-8", max_age=300)
            return

        elif path in ("/.well-known/security.txt", "/security.txt"):
            self.send_text(security_txt(), "text/plain; charset=utf-8", max_age=86400)
            return

        # The B2B page: /intel is canonical and /hiring-intelligence (its older URL, still linked
        # from outside) serves the same page with a canonical tag pointing at /intel. /b2b and
        # trailing-slash forms redirect to the canonical URL.
        elif path in ("/intel", "/intel/", "/hiring-intelligence", "/hiring-intelligence/", "/b2b", "/b2b/"):
            if path not in ("/intel", "/hiring-intelligence"):
                self.send_response(301)
                self.send_header("Location", "/intel")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            self._cache_public = 600
            self.send_html(render_b2b_page())
        elif (path.rstrip("/").startswith(("/intel/", "/hiring-intelligence/"))
              and path.rstrip("/").split("/")[-1] in b2b_pages.AUDIENCES):
            if path.endswith("/"):
                self.send_response(301)
                self.send_header("Location", "/intel/" + path.rstrip("/").split("/")[-1])
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            self._cache_public = 600
            self.send_html(render_b2b_page(path.split("/")[-1]))
            return

        # Help guides: public, no customer data (help_pages.py). /help/center.js is the in-product layer.
        elif path == "/help/center.js":
            self.send_text(help_pages.CENTER_JS, "application/javascript; charset=utf-8", max_age=300)
            return
        elif path.rstrip("/") == "/help" or (path.rstrip("/").startswith("/help/")
                                               and path.rstrip("/").split("/")[-1] in ("basics", *help_pages.slugs())):
            if path != "/help" and path.endswith("/"):
                self.send_response(301)
                self.send_header("Location", path.rstrip("/"))
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            self._cache_public = 600
            which = path.rstrip("/").split("/")[-1]
            self.send_html(render_help_page("" if which == "help" else which))
            return

        # Marketplace-facing pages: connector documentation and support. Public, like /docs.
        elif path in ("/connectors", "/connectors/", "/docs/mcp", "/docs/mcp/"):
            if path.startswith("/docs/"):
                self.send_response(301)
                self.send_header("Location", "/connectors")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            self.send_html(render_connector_page("connectors"))
            return

        elif path in ("/support", "/support/"):
            self.send_html(render_connector_page("support"))
            return

        elif path == "/demo" or path in ("/demo/", "/demo/assistant", "/demo/assistant/"):
            self.send_html(render_watch_page(path.strip("/")))
            return

        # Public OAuth 2.0 Authorization Endpoint (consent page)
        elif path in ("/oauth/authorize", "/v1/oauth/authorize"):
            import oauth_flow
            q = lambda k, d="": (query.get(k, [d])[0] if query else d)   # noqa: E731
            client_id, redirect_uri = q("client_id"), q("redirect_uri")
            # Never redirect on a bad client or redirect_uri: that is the open-redirect hole.
            if q("response_type", "code") != "code":
                self.send_html(oauth_flow.render_error_html("Unsupported response_type."), status=400)
                return
            if not client_id or not oauth_flow.check_redirect_uri(client_id, redirect_uri):
                self.send_html(oauth_flow.render_error_html(
                    "This application is not registered for that return address."), status=400)
                return
            challenge, method = q("code_challenge"), q("code_challenge_method", "S256")
            if oauth_flow.pkce_required(client_id, redirect_uri) and (not challenge or method != "S256"):
                self.send_html(oauth_flow.render_error_html(
                    "The application did not send a PKCE S256 code challenge."), status=400)
                return
            self.send_html(oauth_flow.render_authorize_html(
                client_id, redirect_uri, q("state"), q("scope", oauth_flow.DEFAULT_SCOPE),
                "", challenge, method, q("resource"),
                clerk_frontend_api=CLERK_FRONTEND_API, clerk_publishable_key=CLERK_PUBLISHABLE_KEY))
            return

        # Social profile retrieval via Clerk OAuth access token (getUserOauthAccessToken)
        elif path in ("/api/user/social-profile", "/v1/user/social-profile"):
            import clerk_oauth
            # resolve_clerk_id needs the claimed id (it crashed every call without one) and
            # answers "dev_admin" for anonymous, which is nobody's social profile.
            clerk_id = self.resolve_clerk_id(query.get("clerk_id", [""])[0])
            if clerk_id == "dev_admin":
                clerk_id = ""
            if not clerk_id:
                token = self.api_key_from_request(query)
                if token and token.startswith("guaq_oauth_"):
                    import oauth_flow
                    tok_data = oauth_flow.validate_oauth_token(token)
                    if tok_data:
                        clerk_id = tok_data.get("clerk_id", "")
            if not clerk_id:
                self.send_error_json(401, "Sign-in or OAuth authentication required")
                return
            profile = clerk_oauth.fetch_social_profile(clerk_id)
            self.send_json({"ok": True, "clerk_id": clerk_id, "profile": profile})
            return

        # 2c. Static product media the landing page embeds (real screenshots/demo
        # clips). See send_asset() for why this can't be tricked into serving anything
        # outside scraper/assets/.
        elif path.startswith("/assets/jobmap") and path.endswith(".js"):
            self._serve_jobmap_js(path)
            return
        elif path.startswith("/assets/"):
            self.send_asset(path[len("/assets/"):])
            return

        # 2d. Crawler and browser housekeeping. All three used to fall through to the
        # JSON 404 below: search engines had no sitemap and no signal to stay out of
        # /api and /admin, and Google cannot show a favicon that only exists as a data:
        # URI in <link rel="icon"> - it needs a crawlable URL.
        # Liveness that means something: the deploy smoke test used to curl `/`, which
        # is a static page and answers 200 with the database down. 200 here requires a
        # real round trip to Postgres.
        # The feed's map background (geo.land): static data, cached for a day.
        elif path == "/api/map/land":
            self.send_json(geo.land(), cache_control="public, max-age=86400")
        elif path in ("/api/map/pins", "/api/map/place", "/api/map/jobs", "/api/map/home"):
            self._handle_map_api(path, query)
            return
        elif path == "/healthz":
            ok, detail = False, "no database pool"
            if db_pool:
                conn = None
                try:
                    conn = db_pool.getconn()
                    with conn.cursor() as cur:
                        cur.execute("SELECT 1;")
                        ok = cur.fetchone()[0] == 1
                        detail = "ok"
                except Exception as e:
                    detail = type(e).__name__
                finally:
                    if conn:
                        db_pool.putconn(conn)
            self.send_json({"ok": ok, "db": detail,
                            "billing": dodo_payments.is_configured(),
                            "gen": handoff.worker_env()["gen"],
                            "supervised": handoff.worker_env()["fd"] is not None},
                           200 if ok else 503)
            return

        elif path == "/unsubscribe":
            # Public, no sign-in: the token in the link is what proves the click is genuine (see
            # email_unsubscribe.py). GET is a normal click; a mail client's one-click button also
            # lands here with the same query string, so one handler covers both reads.
            self._handle_unsubscribe(query.get("email", [""])[0], query.get("scope", [""])[0],
                                     query.get("token", [""])[0])
            return
        elif path.startswith("/go/"):
            # A role link in a digest / alert email or Telegram message (apply_tracking.go_url):
            # record the click, then redirect to the job's own stored URL.
            self._handle_go(path[len("/go/"):], query)
            return
        elif path == "/robots.txt":
            self.send_text("User-agent: *\nDisallow: /\n" if IS_BETA else ROBOTS_TXT,
                           "text/plain; charset=utf-8", max_age=0 if IS_BETA else 86400)
            return

        elif path == "/sitemap.xml":
            self.send_text(sitemap_xml(), "application/xml; charset=utf-8", max_age=3600)
            return

        elif path.startswith("/og/map") and path.endswith(".png"):
            index = map_hubs.get_index(db_pool) if db_pool else None
            png = map_hubs.render_png(path, index) if index else None
            if png is None:
                self.send_json({"error": "Not found"}, status=404)
                return
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Cache-Control", "public, max-age=86400")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Length", str(len(png)))
            self.send_header("Connection", "close")
            self.close_connection = True
            self.end_headers()
            self.wfile.write(png)
            return

        elif path in ("/index", "/index/", "/index.json", "/index.md", "/index/feed.xml", "/index/board.json"):
            snap = hiring_index.get_snapshot(db_pool, wait=False) if db_pool else None
            if snap is None:
                self.send_response(503)
                self.send_header("Retry-After", "300")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            if path == "/index/":
                self.send_response(301)
                self.send_header("Location", "/index")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            if path == "/index.json":
                self.send_text(hiring_index.to_json(snap), "application/json; charset=utf-8", max_age=3600)
                return
            if path == "/index/board.json":
                k = ("board.json", snap.get("built_at"))
                out = _IX_HTML.get(k)
                if out is None:
                    out = _IX_HTML[k] = hiring_index.board_json(snap)
                self.send_text(out, "application/json; charset=utf-8", max_age=3600)
                return
            if path == "/index/feed.xml":
                self.send_text(hiring_index.to_rss(snap, PUBLIC_BASE_URL), "application/rss+xml; charset=utf-8", max_age=3600)
                return
            if path == "/index.md":
                self.send_text(hiring_index.to_markdown(snap), "text/markdown; charset=utf-8", max_age=3600)
                return
            self._cache_public = 3600
            self.send_html(_ix_html("index", snap, lambda: hiring_index.render(snap, PUBLIC_BASE_URL)))
            return

        elif path.startswith("/index/") and path not in ("/index/feed.xml", "/index/board.json"):
            snap = hiring_index.get_snapshot(db_pool, wait=False) if db_pool else None
            seg = path[len("/index/"):].rstrip("/")
            html_out = None
            if snap is not None:
                if seg == "archive":
                    html_out = _ix_html("archive", snap, lambda: hiring_index.render_archive(snap, PUBLIC_BASE_URL))
                elif seg in hiring_index.SECTIONS:
                    html_out = _ix_html("section:" + seg, snap, lambda: hiring_index.render_section(snap, seg, PUBLIC_BASE_URL))
                elif re.fullmatch(r"20\d\d-(0[1-9]|1[0-2])", seg) and seg in (snap.get("issues") or {}):
                    html_out = _ix_html("issue:" + seg, snap, lambda: hiring_index.render_issue(snap, seg, PUBLIC_BASE_URL))
            if html_out is None:
                self.send_html(render_hub_404(), status=404)
                return
            self._cache_public = 3600
            self.send_html(html_out)
            return

        elif path == "/map" or path.startswith("/map/"):
            page = render_map_hub(path.rstrip("/") or "/map")
            if page is None:
                self.send_html(render_hub_404(), status=404)
                return
            if isinstance(page, dict):
                self.send_response(301)
                self.send_header("Location", page["redirect"])
                self.send_header("Cache-Control", "public, max-age=86400")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            self._cache_public = 600
            self.send_html(page)
            return

        elif path == "/jobs" or path.startswith("/jobs/"):
            page = render_job_hub(path.rstrip("/") or "/jobs")
            # Cookieless, like blog_view: the hub pages are where search traffic lands, and
            # they carry no PostHog script, so this is the only record of that channel.
            _track_blog_view(self, "hub", path, event="hub_view")
            if page is None:
                self.send_html(render_hub_404(), status=404)
                return
            self._cache_public = 600
            self.send_html(page)
            return

        elif path == "/llms.txt":
            self.send_text(llms_txt(), "text/plain; charset=utf-8", max_age=3600)
            return

        elif path == "/llms-full.txt":
            self.send_text(llms_full_markdown(), "text/markdown; charset=utf-8", max_age=3600)
            return

        elif path == f"/{INDEXNOW_KEY}.txt":
            self.send_text(INDEXNOW_KEY, "text/plain; charset=utf-8", max_age=86400)
            return

        elif path in ("/apple-touch-icon.png", "/apple-touch-icon-precomposed.png",
                      "/apple-touch-icon-120x120.png", "/apple-touch-icon-120x120-precomposed.png"):
            # iOS and several crawlers request these at the root without being told where the
            # icon lives; they were a steady 404 in the error log. One 180px brand PNG serves all.
            self.send_asset("brand/apple-touch-icon-180.png")
            return

        elif path in ("/favicon.svg", "/favicon.ico"):
            # Same mark as the inline tab icon. Served as SVG at both names: every
            # browser that requests /favicon.ico on its own accepts an SVG body there.
            self.send_text(FAVICON_SVG, "image/svg+xml", max_age=604800)
            return

        # 3. Live Stats API (for Landing Page ticker & marquee)
        elif path == "/api/stats/live":
            # No hardcoded fallback numbers here on purpose -- this endpoint was caught
            # doing exactly that (92408/4962/40217, a stale snapshot from whenever this
            # was last edited) as the silent result on any DB hiccup. That is the same
            # "fabricated metadata" bug this file's own history already fixed once for
            # the landing page's static copy; a query failure must read as absent, never
            # as a specific, confident, wrong number. The frontend already guards on
            # truthiness (see fetchLiveLandingStats), so 0/None here just keeps its
            # existing static placeholder text instead of asserting a fake count.
            #
            # Cached: every landing-page load hits this, and it was three uncached
            # full-table scans (COUNT DISTINCT company in particular) per request.
            # These numbers don't need to be fresher than a minute for a marketing
            # ticker.
            warm = self._is_cache_warm(query)
            cached = None if warm else get_cached_response("stats_live", ttl_seconds=900)
            if cached is not None:
                self.send_json(cached, cache_control=_PUBLIC_CACHE)
                return
            with _single_flight("stats_live"):
                cached = None if warm else get_cached_response("stats_live", ttl_seconds=900)
                if cached is None:
                    cached, ok = _build_stats_live()
                    # A failed read is returned (as absent, not as a number) but never cached.
                    if ok:
                        set_cached_response("stats_live", cached, ttl_seconds=900)
            self.send_json(cached, cache_control=_PUBLIC_CACHE)
            return

        elif path == "/api/landing/sample":
            cached = get_cached_response("landing_sample", ttl_seconds=3600)
            if cached is None:
                with _single_flight("landing_sample"):
                    cached = get_cached_response("landing_sample", ttl_seconds=3600)
                    if cached is None:
                        cached, ok = _build_landing_sample()
                        if ok:
                            set_cached_response("landing_sample", cached, ttl_seconds=3600)
            self.send_json(cached, cache_control=_PUBLIC_CACHE)
            return

        # 4. Feedback Ideas API
        elif path == "/api/feedback":
            clerk_id = self.resolve_clerk_id(query.get("clerk_id", ["dev_admin"])[0])
            try:
                ideas = []
                if db_pool:
                    conn = db_pool.getconn()
                    with conn.cursor() as cur:
                        # `v` used to be a hardcoded 0, so the arrow you had already
                        # pressed came back unlit after a reload and pressing it again
                        # added a second vote. It is the caller's own row or nothing.
                        cur.execute(
                            "SELECT i.id, i.title, i.description, i.tag, i.upvotes, "
                            "i.downvotes, COALESCE(v.direction, 0) "
                            "FROM feedback_ideas i "
                            "LEFT JOIN feedback_votes v "
                            "  ON v.idea_id = i.id AND v.clerk_id = %s "
                            "ORDER BY (i.upvotes - i.downvotes) DESC;", (clerk_id,))
                        rows = cur.fetchall()
                        ideas = [{
                            "id": r[0], "t": r[1], "d": r[2] or "", "tag": r[3],
                            "up": r[4], "down": r[5], "v": r[6]
                        } for r in rows]
                    db_pool.putconn(conn)
                self.send_json({"ideas": ideas})
            except Exception as e:
                self.send_json({"error": str(e)}, 500)
            return

        # 5. User Profile & Preferences API
        elif path == "/api/user/profile":
            clerk_id = self.resolve_clerk_id(query.get("clerk_id", ["dev_admin"])[0])
            try:
                user_info = {
                    "clerk_id": clerk_id,
                    "is_pro": ENABLE_DEV_BYPASS,
                    "plan_tier": "pro" if ENABLE_DEV_BYPASS else "free",
                    "referral_code": f"ref_{clerk_id[:8]}",
                    "coins": 0,
                    "friends_joined": 0,
                    "onboarding_completed": False,
                    "platform_role": "member",
                    # True when the caller claimed a specific identity and we could not
                    # verify it, so everything below this line is a DEFAULT rather than
                    # their saved answer. Without this the client had no way to tell the
                    # two apart, and rendered the defaults as though the profile had
                    # been wiped. See resolve_clerk_id.
                    "identity_unverified": bool(getattr(self, "identity_downgraded", False)),
                    "preferences": {
                        "status": "Student", "college": "", "branch": "", "cgpa": 7.5,
                        "exp": [0, 3], "skills": [], "fields": [], "cities": [],
                        "modes": [], "kinds": [], "pay": [0, 1000],
                        "stage": "", "field_of_study": "", "grad_month": None,
                        "grad_year": None, "categories": [], "work_auth": {},
                        "location_countries": [], "employment_types": [],
                        "leadership_track": "", "education": "", "routes": [],
                    }
                }
                # The shared anonymous row is never read back in production: before
                # writes to it were refused it collected at least one real person's
                # onboarding answers, and this route handed them to any visitor.
                _anonymous = clerk_id in SYNTHETIC_IDENTITIES and not ENABLE_DEV_BYPASS
                # No database means we do not know this person's profile. Answering with
                # the defaults above (onboarding_completed=False) sent every signed-in
                # user back into the wizard during the 2026-11-05 outage, and finishing
                # it would have written those answers over their saved profile the
                # moment the database came back. Say so instead; the client retries.
                if not db_pool and not _anonymous:
                    self.send_json({"error": "database unavailable", "unavailable": True}, 503)
                    return
                if db_pool and not _anonymous:
                    conn = db_pool.getconn()
                    with conn.cursor() as cur:
                        # Resolve through `merged_into` first: someone who signed up by
                        # email and later signed in with Google is one person, and must
                        # see one profile and one plan whichever identity they arrive on.
                        _canon = canonical_user(cur, clerk_id)
                        _lookup_id = _canon[0] if _canon else None
                        # Staff see the product they operate. Reported: the owner signed
                        # in and was sent to onboarding, because nothing linked their
                        # Clerk identity to ADMIN_EMAIL.
                        _role = self.platform_role(cur, clerk_id)
                        _verified_email = verified_email_for(cur, clerk_id)
                        # platform_role/verified_email_for may self-heal a column; without
                        # a commit the pool's putconn rolled that write back every time.
                        conn.commit()
                        user_info["platform_role"] = _role
                        cur.execute(
                            "SELECT id, is_pro, COALESCE(plan_tier, 'free'), referral_code, "
                            "COALESCE(coins, 0), (SELECT COUNT(*) FROM referral_rewards rr WHERE rr.referrer_user_id = users.id AND rr.reversed_at IS NULL), "
                            "COALESCE(is_suspended, FALSE), suspension_reason, suspended_until, "
                            "appeal_text, appeal_submitted_at FROM users WHERE "
                            + ("id = %s;" if _lookup_id else "clerk_id = %s;"),
                            (_lookup_id or clerk_id,))
                        u_row = cur.fetchone()
                        if u_row:
                            (user_id, is_pro, plan_tier, ref_code, coins, friends,
                             is_suspended, susp_reason, susp_until, appeal_text,
                             appeal_at) = u_row
                            user_info["is_pro"] = plan_tier in ("pro", "ultimate") or ENABLE_DEV_BYPASS
                            user_info["plan_tier"] = plan_tier if not ENABLE_DEV_BYPASS else "pro"
                            if not ref_code:
                                # Most accounts are created at sign-in with no code. Showing a
                                # made-up one meant every shared code matched nobody.
                                ref_code = f"ref_{__import__('uuid').uuid4().hex[:8]}"
                                cur.execute("UPDATE users SET referral_code = %s WHERE id = %s "
                                            "AND referral_code IS NULL RETURNING referral_code;",
                                            (ref_code, user_id))
                                _r = cur.fetchone()
                                if not _r:
                                    cur.execute("SELECT referral_code FROM users WHERE id = %s;", (user_id,))
                                    _r = cur.fetchone()
                                ref_code = _r[0]
                                conn.commit()
                            user_info["referral_code"] = ref_code
                            user_info["coins"] = coins
                            user_info["friends_joined"] = friends

                            # A suspension with an end date lifts itself here - no cron
                            # needed to flip the row back, same as risk_engine's deny
                            # registry. A NULL end date is a ban and never lifts on its own.
                            still_active = is_suspended and (
                                susp_until is None
                                or susp_until > datetime.datetime.now(datetime.timezone.utc))
                            if still_active:
                                user_info["suspended"] = {
                                    "reason": susp_reason or "Account suspended.",
                                    "until": susp_until.isoformat() if susp_until else None,
                                    "permanent": susp_until is None,
                                    "appeal_email": SUPPORT_EMAIL,
                                    "appeal_submitted": bool(appeal_text),
                                    "appeal_text": appeal_text or "",
                                }

                            loaded = load_profile_preferences(cur, user_id)
                            if loaded:
                                user_info["onboarding_completed"] = loaded["onboarding_completed"]
                                user_info["preferences"] = loaded["preferences"]
                    db_pool.putconn(conn)

                # Applied last, deliberately: the preferences load above sets
                # onboarding_completed from the row, and staff legitimately have no
                # consumer profile - which is exactly how the owner ended up in the
                # onboarding wizard. Entitlements follow the role, not a purchase.
                # An org seat grants access because the ORGANISATION pays. Applied here,
                # next to the staff override, so both entitlement sources land after the
                # preferences load rather than being overwritten by it.
                try:
                    if db_pool and clerk_id != "dev_admin":
                        _c = db_pool.getconn()
                        try:
                            with _c.cursor() as _vc:
                                _vemail = verified_email_for(_vc, clerk_id)
                            _c.commit()
                            _m = orgs.membership_for(_c, clerk_id, _vemail)
                        finally:
                            db_pool.putconn(_c)
                        if _m:
                            user_info["organization"] = {
                                "org_key": _m["org_key"], "name": _m["name"],
                                "tier": _m["tier"], "role": _m["role"],
                                "audience": orgs.clean_audience(_m.get("audience")),
                                "entitlements": _m["entitlements"],
                            }
                            # An analyst seat reaches the intelligence workspace; a viewer
                            # seat does not get write-scoped features.
                            if _m["role"] in ("org_admin", "analyst"):
                                user_info["platform_role"] = "analyst"
                            user_info["is_pro"] = True
                            user_info["onboarding_completed"] = True
                except Exception as e:
                    log.warning("org membership lookup failed for %s: %s", clerk_id, e)

                if user_info.get("platform_role") in ("admin", "analyst"):
                    user_info["is_pro"] = True
                    user_info["plan_tier"] = "ultimate"
                    user_info["onboarding_completed"] = True
                # Every profile-card value also rides inside `preferences`, the one object the
                # client rehydrates on each load. Top-level keys stay for older clients.
                # Only for onboarded users: a preferences object that exists but is empty
                # would make the client overwrite its defaults on a fresh account.
                if isinstance(user_info.get("preferences"), dict):
                    for _k in ("plan_tier", "is_pro", "referral_code", "coins", "friends_joined",
                               "onboarding_completed", "platform_role", "organization", "telegram"):
                        if _k in user_info:
                            user_info["preferences"].setdefault(_k, user_info[_k])
                self.send_json(user_info)
            except Exception as e:
                self.send_json({"error": str(e)}, 500)
            return

        # 6. Supported Domains API
        elif path == "/api/domains":
            # "fields" is the UI's chip vocabulary - served from the same map the feed
            # labels jobs with, so a new domain can't produce a label the filter panel
            # has no chip for (which would make those jobs unreachable by filtering).
            self.send_json({"domains": get_all_supported_domains(), "fields": UI_FIELD_LABELS,
                            "kinds": UI_KIND_LABELS, "levels": UI_LEVEL_LABELS,
                            "locations": _live_location_options(),
                            "education": [[v, lbl] for v, lbl in UI_EDUCATION_LEVELS]})
            return

        # 6b. The onboarding + filter vocabulary: the category tree, geography, fields of
        # study, employment types. Served rather than duplicated in the template because a
        # second hand-maintained copy of a 226-node tree is guaranteed to drift, and a
        # category the UI offers that the classifier can't emit returns zero rows for ever.
        elif path == "/api/taxonomy":
            warm = self._is_cache_warm(query)
            cached = None if warm else get_cached_response("taxonomy_payload", ttl_seconds=900)
            if cached is None:
                with _single_flight("taxonomy_payload"):
                    cached = None if warm else get_cached_response("taxonomy_payload", ttl_seconds=900)
                    if cached is None:
                        cached = _build_taxonomy_payload()
                        set_cached_response("taxonomy_payload", cached, ttl_seconds=900)
            self.send_json(cached, cache_control=_PUBLIC_CACHE)
            return

        # Click counts backing "sort onboarding cards by popularity". Nested
        # {step: {option: clicks}} rather than a flat table - the client looks up by
        # (step, option) at render time and a nested dict is one key lookup instead of a
        # linear scan over every row ever recorded. Cached briefly: this is read once per
        # onboarding step render, and a table that only grows on individual clicks does
        # not need to be re-summed on every single request.
        elif path == "/api/onboarding/popularity":
            cached = get_cached_response("onboarding_popularity", ttl_seconds=60)
            if cached is None:
                cached = {}
                try:
                    if db_pool:
                        conn = db_pool.getconn()
                        with conn.cursor() as cur:
                            cur.execute("SELECT step, option_key, clicks FROM onboarding_option_clicks;")
                            for step, option_key, clicks in cur.fetchall():
                                cached.setdefault(step, {})[option_key] = clicks
                        db_pool.putconn(conn)
                except Exception as e:
                    log.warning(f"onboarding popularity read failed: {e}")
                    cached = {}
                set_cached_response("onboarding_popularity", cached, ttl_seconds=60)
            self.send_json(cached)
            return

        # 7. Jobs Feed API
        elif path == "/api/search/suggest":
            q = (query.get("q", [""])[0] or "")[:80]
            try:
                self.send_json(search_suggestions(q))
            except Exception as e:
                log.warning(f"[feed_index] suggest failed: {e}")
                self.send_json({"q": q, "suggestions": []})
            return

        elif path == "/api/jobs":
            _t_req = time.perf_counter()
            search_query = query.get("search", [""])[0].lower()
            role_type_filter = query.get("role_type", ["all"])[0].lower()
            location_scope = query.get("location_scope", ["all"])[0].lower()
            work_mode = query.get("work_mode", ["all"])[0].lower()
            visa_required = query.get("visa", ["0"])[0].lower() in ("1", "true", "yes")
            domain_filter = query.get("domain", ["all"])[0].lower()
            # Multi-select chip filters. `fields` takes the UI's coarse labels ("Design",
            # "Legal") and maps them through FIELD_DOMAIN_MAP server-side, so the browser
            # never needs its own copy of that mapping to drift from.
            sel_fields = _csv(query.get("fields", []))
            sel_domains = []
            for f in sel_fields:
                sel_domains.extend(FIELD_DOMAIN_MAP.get(f, []))
            sel_domains.extend(_csv(query.get("domains", [])))
            sel_role_types = _csv(query.get("role_types", []))
            sel_scopes = []
            for sc in _csv(query.get("location_scopes", [])):
                sel_scopes.extend(LOCATION_GROUPS.get(sc, [sc]))
            sel_cities = _csv(query.get("cities", []))
            # The rebuilt filter pane. `categories` are taxonomy paths, validated against
            # the tree in category_prefix_conditions() before they reach a LIKE pattern.
            sel_categories = _csv(query.get("categories", []))
            sel_org_types = _csv(query.get("org_types", []))
            sel_work_modes = _csv(query.get("work_modes", []))
            sel_employment = _csv(query.get("employment_types", []))
            # "Direct from the employer only". Opt-in, never a default: an aggregator
            # row is a lower-quality result, not an invalid one, and 5,055 active rows
            # across ~2,700 employers sit behind this - most of them NOT duplicated by
            # a direct listing, so defaulting it on would quietly cost real coverage.
            exclude_aggregators = (
                (query.get("direct_only", ["0"])[0] or "0").lower()
                in ("1", "true", "yes"))
            # "Paid roles only". Opt-in for the same reason: an unpaid role is a real
            # role someone may well want - volunteer and non-profit work is a career
            # for a lot of people - so it is badged by default and removed on request,
            # never hidden on their behalf.
            exclude_unpaid = (
                (query.get("paid_only", ["0"])[0] or "0").lower()
                in ("1", "true", "yes"))
            # Source filter chips: which of "direct" / a SOURCE_PLATFORMS slug / "other"
            # the user has turned OFF. Absent (or empty) means everything is shown - see
            # the comment on source_exclusion_conditions()'s caller for why this axis is
            # inverted from every other multi-select filter here.
            sources_excluded = _csv(query.get("sources_excluded", []))
            # Eligibility routes - "how could I take this job", OR-ed. See
            # eligibility_route_sql for the model and why this is a separate axis from
            # work_arrangement. `?auth=` is the retired three-state form, still honoured
            # so saved links and the persona suites keep meaning what they meant.
            auth_mode = (query.get("auth", ["all"])[0] or "all").lower()
            if auth_mode not in LEGACY_AUTH_MODES:
                auth_mode = "all"
            sel_routes = [r for r in _csv(query.get("routes", []))
                          if r in ELIGIBILITY_ROUTES]
            # Relevance by default: the free tier is the first FREE_TIER_ROWS of this order, and
            # the upgrade prompt promises those are the best matches, not the newest.
            sort_by = query.get("sort_by", ["match"])[0].lower()
            posted_within_str = (query.get("posted_within", [""])[0] or "").strip()
            posted_within_hours = None
            if posted_within_str:
                try:
                    posted_within_hours = float(posted_within_str)
                except ValueError:
                    posted_within_hours = None
            user_clerk_id = self.resolve_clerk_id(query.get("clerk_id", ["dev_admin"])[0])
            user_prefs_str = query.get("user_prefs", ["{}"])[0]
            profile_fallback = False   # True when the saved profile replaced a blank one (feed_prefs_for_request)

            is_pro_access = ENABLE_DEV_BYPASS
            plan_tier = "pro" if ENABLE_DEV_BYPASS else "free"
            resume_text = ""
            try:
                conn = db_pool.getconn() if db_pool else None
                if conn:
                    with conn.cursor() as cur:
                        # Resolved through `merged_into`, exactly as /api/user/profile
                        # does. Looking the row up by clerk_id alone meant someone who
                        # signed up by email and later signed in with Google had two
                        # rows, and a suspension applied to one of them left the other
                        # one's feed working - the same one-person-two-identities bug
                        # canonical_user exists to close, just never applied here.
                        cur.execute(
                            "SELECT is_pro, resume_text, COALESCE(plan_tier,'free'), "
                            "COALESCE(is_suspended, FALSE), suspension_reason, suspended_until, id "
                            "FROM users WHERE id = COALESCE("
                            "  (SELECT merged_into FROM users WHERE clerk_id = %s),"
                            "  (SELECT id FROM users WHERE clerk_id = %s));",
                            (user_clerk_id, user_clerk_id))
                        u_row = cur.fetchone()
                        # The anonymous row's résumé is not a ranking input: anyone could
                        # write it until recently, which let one visitor re-rank (and
                        # CPU-load) every anonymous feed.
                        if u_row and user_clerk_id in SYNTHETIC_IDENTITIES and not ENABLE_DEV_BYPASS:
                            u_row = None
                        if u_row:
                            try:
                                _sent_prefs = user_prefs_str
                                user_prefs_str = feed_prefs_for_request(user_prefs_str, cur, u_row[6])
                                profile_fallback = user_prefs_str != _sent_prefs
                            except Exception as e:
                                conn.rollback()
                                log.warning(f"[feed] saved-profile fallback failed: {e}")
                            # Paid access follows plan_tier alone. The legacy is_pro column is
                            # not trusted here: the dev-bypass era set it for everyone, so
                            # free accounts still carry is_pro=TRUE and saw the whole feed.
                            # The payment webhook writes plan_tier and is_pro together, and
                            # reconcile_subscriptions.py re-checks the legacy rows with Dodo.
                            if (u_row[2] or "free") in ("pro", "ultimate"): is_pro_access = True
                            resume_text = _strip_nuls(u_row[1] or "")
                            if not ENABLE_DEV_BYPASS:
                                plan_tier = u_row[2] or "free"
                            _susp, _reason, _until = u_row[3], u_row[4], u_row[5]
                            if _susp and (_until is None or
                                          _until > datetime.datetime.now(datetime.timezone.utc)):
                                db_pool.putconn(conn)
                                self.send_json({
                                    "jobs": [], "total_count": 0, "match_total": 0,
                                    "suspended": {
                                        "reason": _reason or "Account suspended.",
                                        "until": _until.isoformat() if _until else None,
                                        "permanent": _until is None,
                                        "appeal_email": SUPPORT_EMAIL,
                                    },
                                }, status=403)
                                return

                        # Niche filters are a paid feature, enforced here before scoring so a
                        # hand-edited URL cannot widen a free feed. Field, source and company are
                        # gated; freshness is checked in the browser only (its rows are capped anyway).
                        if not is_pro_access:
                            sel_categories, sel_org_types, sources_excluded = [], [], []
                        # The expensive part of this endpoint is scoring every active job
                        # against the user's résumé/prefs (TF-IDF over up to 1500 rows).
                        # That score only changes when the résumé or prefs change, so cache
                        # the scored-but-not-yet-filtered list per (user, résumé, prefs) for
                        # a short TTL - cheap domain/role/location filtering and sorting still
                        # run fresh on every request. Skipped for text search, which narrows
                        # the underlying row set itself.
                        lucky_req = (query.get("lucky", ["0"])[0] or "0") == "1"
                        if lucky_req:
                            sort_by = "lucky"
                        if sort_by not in ("match", "fresh", "lucky"):
                            sort_by = "match"
                        # The feed is the whole eligible set in pages; the free tier only ever
                        # gets the first page's top rows.
                        try:
                            page_no = max(0, int(query.get("page", ["0"])[0] or 0))
                        except ValueError:
                            page_no = 0
                        try:
                            page_size = min(200, max(10, int(query.get("page_size", [FEED_PAGE])[0] or FEED_PAGE)))
                        except ValueError:
                            page_size = FEED_PAGE
                        if not is_pro_access:
                            page_no = 0
                        # Tracked-company roles (company_alerts.py) rank first, in SQL, so they
                        # lead the whole feed rather than one page of it. Free users have none.
                        tracked = []
                        if user_clerk_id and user_clerk_id != "dev_admin" and db_pool:
                            try:
                                raw_tracked = company_alerts.list_tracked(conn, user_clerk_id)
                                exp_tracked = []
                                for t in raw_tracked:
                                    exp_tracked.extend(company_alerts.company_variants(t))
                                tracked = sorted(set(exp_tracked))
                            except Exception:
                                tracked = []
                        scored_jobs = None
                        cache_key = None
                        # Searches are cached like everything else: the query is part of the
                        # feed's identity, so a changed profile, chip or query is a new key.
                        # Everything that changes the SQL or the order is part of the key.
                        # The feed's identity (everything that changes which rows and in what
                        # rank) and, for the cached page, its sort and page on top.
                        _feed_id = f"{user_clerk_id}:{resume_text}:{user_prefs_str}:{domain_filter}:{role_type_filter}:{location_scope}:{work_mode}:{visa_required}:{sorted(set(sel_domains))}:{sorted(set(sel_role_types))}:{sorted(set(sel_scopes))}:{sorted(set(sel_cities))}:{sorted(set(sel_categories))}:{sorted(set(sel_org_types))}:{sorted(set(sel_work_modes))}:{sorted(set(sel_employment))}:{auth_mode}:{sorted(set(sel_routes))}:{exclude_aggregators}:{exclude_unpaid}:{sorted(set(sources_excluded))}:{tracked}:{query.get('exact')}:{query.get('engine')}:{posted_within_hours}:{' '.join(search_query.split())}"
                        cache_key = "jobs_scored:" + hashlib.sha1(
                            f"{_feed_id}:{sort_by}:{page_no}:{page_size}".encode("utf-8")).hexdigest()
                        scored_jobs = get_cached_response(cache_key, ttl_seconds=20)
                        anonymous = (user_clerk_id in ("", "dev_admin")
                                     and not resume_text and not user_prefs_str)

                        # The in-memory index answers whenever it is built and the request is the
                        # app's own (the legacy single-value parameters still go to SQL).
                        use_index = (FEED_INDEX is not None and FEED_INDEX.ready()
                                     and (query.get("engine", [""])[0] or "") != "sql"
                                     and domain_filter == "all" and role_type_filter == "all"
                                     and location_scope == "all" and work_mode == "all"
                                     and not visa_required and not sel_domains and auth_mode == "all"
                                     and (query.get("exact", ["0"])[0] or "0") != "1")
                        # Misspelt words in the search box get the closest common word ("enginer",
                        # "analist"); the response says so and the box offers the original.
                        search_for, search_corrected = search_query, None
                        if scored_jobs is None and use_index and search_query:
                            try:
                                _ci = _index_company_index()
                                _known = {w for w in feed_search.terms(search_query, _ci) if _ci.find(w)}
                                _known |= set(_CITY_VARIANTS)
                                _fixed, _changed = feed_index.correct_query(FEED_INDEX.current, search_query, _known)
                                if _changed:
                                    search_for, search_corrected = _fixed, _fixed
                            except Exception as e:
                                log.warning(f"[feed_index] query correction failed: {e}")
                        if scored_jobs is None and use_index:
                            try:
                                scored_jobs = feed_from_index(cur, prefs_str=user_prefs_str, resume_text=resume_text,
                                    page_no=page_no, page_size=page_size, req={
                                        "categories": [c for c in sel_categories if c in taxonomy.CATEGORY_INDEX],
                                        "cities": sel_cities, "location_scopes": sel_scopes,
                                        "role_types": sel_role_types, "employment_kinds": sel_employment,
                                        "work_modes": sel_work_modes, "org_types": sel_org_types,
                                        "posted_within_hours": posted_within_hours, "routes": sel_routes,
                                        "exclude_aggregators": exclude_aggregators,
                                        "excluded_sources": sources_excluded, "search": search_for,
                                        "sort": sort_by, "seed": user_prefs_str, "tracked": tracked,
                                        "cache_key": f"{_feed_id}:{sort_by}"})
                                scored_jobs.search_corrected = search_corrected
                                set_cached_response(cache_key, scored_jobs, ttl_seconds=600 if anonymous else 60)
                            except FeedBusy:
                                conn.rollback()
                                db_pool.putconn(conn)
                                self.send_json({"error": "Busy", "message": "Busy building feeds; retry in a few seconds."}, 503)
                                return
                            except Exception as e:
                                # Never a broken feed because of the index: say so and use SQL.
                                log.warning(f"[feed_index] request failed, falling back to SQL: {e}")
                                telemetry.capture(e, route="/api/jobs:index", clerk_id=user_clerk_id)
                                conn.rollback()
                                scored_jobs = None

                        if scored_jobs is None:
                            try:
                                # Latest wins per person, and a bounded number of builds at once. See _feed_build.
                                # The onboarding match count asks /api/jobs too, often while the
                                # feed's own request is running: its own lane, so the two never
                                # cancel each other (each showed as a 409 "Couldn't load jobs").
                                _lane = ":ob" if (query.get("lane", [""])[0] or "") == "ob" else ""
                                with _feed_build(self._feed_owner(user_clerk_id) + _lane, conn):
                                    _args = dict(
                                        search_query=search_query, resume_text=resume_text,
                                        user_prefs_str=user_prefs_str, domain_filter=domain_filter,
                                        role_type_filter=role_type_filter, location_scope=location_scope,
                                        work_mode=work_mode, visa_required=visa_required,
                                        domains=sel_domains, role_types=sel_role_types,
                                        location_scopes=sel_scopes, cities=sel_cities,
                                        categories=sel_categories, org_types=sel_org_types,
                                        work_modes=sel_work_modes,
                                        employment_kinds=sel_employment, auth_mode=auth_mode,
                                        exclude_aggregators=exclude_aggregators,
                                        exclude_unpaid=exclude_unpaid,
                                        excluded_sources=sources_excluded, routes=sel_routes,
                                        page=page_no, page_size=page_size, sort_by=sort_by, tracked=tracked)
                                    # Same feed, any page: the count (and whether work authorisation had
                                    # to be loosened) is shared, so only page 0 pays for the COUNT.
                                    count_key = ("jobs_count:" + hashlib.sha1(_feed_id.encode("utf-8")).hexdigest()
                                                 if cache_key else None)
                                    known = get_cached_response(count_key, ttl_seconds=300) if (count_key and page_no) else None
                                    if known:
                                        scored_jobs = build_scored_jobs(cur, **_args, match_total=known[0],
                                                                        routes_as_rank=bool(known[1]),
                                                                        exact_total=known[2] if len(known) > 2 else None)
                                        scored_jobs.relaxed = list(known[1])
                                    else:
                                        scored_jobs = build_feed_relaxed(
                                            cur, _args, exact=query.get("exact", ["0"])[0] == "1",
                                            searching=bool(search_query))
                                        if count_key:
                                            set_cached_response(count_key, (scored_jobs.match_total,
                                                                            list(scored_jobs.relaxed),
                                                                            scored_jobs.exact_total), ttl_seconds=300)
                                    if cache_key:
                                        # A signed-out feed with no profile is the same for every
                                        # visitor and only changes when a scrape or refresh lands, so
                                        # it can live far longer than a personal one (whose applied/
                                        # hidden state moves under it). At 60s every landing visitor
                                        # after each minute paid the ~0.6s rebuild.
                                        set_cached_response(cache_key, scored_jobs,
                                                            ttl_seconds=600 if anonymous else 60)
                            except FeedSuperseded:
                                conn.rollback()
                                db_pool.putconn(conn)
                                self.send_json({"superseded": True,
                                                "error": "A newer request from you replaced this one."}, 409)
                                return
                            except FeedBusy:
                                conn.rollback()
                                db_pool.putconn(conn)
                                self.send_json({"error": "Busy", "message": "Busy building feeds; retry in a few seconds."}, 503)
                                return

                        jobs = []
                        for j in scored_jobs:
                            # New dict, never mutate the cached one - it's shared across requests.
                            jobs.append({k: v for k, v in j.items() if not k.startswith("_")})

                        # "I'm feeling lucky" is the same ranked feed reversed (sort_by=lucky in
                        # SQL): lowest match first. Turning it off restores the normal order.
                        # Lucky keeps the SQL order as it is: its shuffle is the point.
                        if sort_by == "match":
                            # The SQL order is the feed's order (rank, then newest). Within one
                            # rank, interleave companies so a tenant that posted 300 roles in one
                            # scrape does not take every slot, then let the card score break ties.
                            company_seen = {}
                            ranked = []
                            rung, last = 0, None
                            for i, j in enumerate(jobs):
                                # Exact matches stay above the "similar roles" card, best match
                                # score first (the figure on the card), companies interleaved where
                                # the score ties. Under the card the server's loosening ladder
                                # stands (closest first); only inside one rung (a run of rows with
                                # the same band and reason) does the match score decide.
                                if j.get("exact") is False:
                                    here = (j.get("band"), j.get("why"))
                                    if here != last:
                                        rung, last = rung + 1, here
                                    ranked.append(((j.get("tier", 0), 1, rung), 0, -j["match"], i, j))
                                    continue
                                key = (j.get("tier", 0), 0, -j["match"])
                                n = company_seen.get((key, j["co"]), 0)
                                company_seen[(key, j["co"])] = n + 1
                                ranked.append((key, n, -j.get("rank", 0), j["checked_mins"], j))
                            ranked.sort(key=lambda t: t[:4])
                            jobs = [t[4] for t in ranked]

                        # The index counts "Posted within" into the exact matches itself; only
                        # the SQL feed still needs the page-level pass.
                        if posted_within_hours is not None and getattr(scored_jobs, "engine", "") != "index":
                            max_mins = posted_within_hours * 60
                            strictly_fresh = [j for j in jobs if (j.get("mins") is not None and j.get("mins", 0) <= max_mins)]
                            if len(strictly_fresh) >= FREE_TIER_ROWS or is_pro_access:
                                jobs = strictly_fresh
                            elif strictly_fresh:
                                remaining = [j for j in jobs if j not in strictly_fresh]
                                jobs = strictly_fresh + remaining[:max(0, FREE_TIER_ROWS - len(strictly_fresh))]

                        # What the filter matches in the database, not what fitted in the
                        # scoring window. `len(jobs)` is capped at the 1500-row LIMIT, so
                        # it reported a flat "1500 jobs" for every broad filter while the
                        # city chips beside it counted the whole index. getattr keeps a
                        # cached plain list from a previous build working.
                        total_eligible = getattr(scored_jobs, "match_total", len(jobs))
                        window_saturated = False
                        # Captured before the free-tier slice below, or it would just
                        # repeat shown_count.
                        scored_count = len(jobs)
                        # The free tier is enforced HERE, by not sending the rows - it
                        # used to ship the whole list and merely hide the tail with
                        # `list.slice(0, 8)` in the browser, so the paid product was one
                        # devtools Network tab away for anyone who looked. A paywall the
                        # server does not enforce is not a paywall.
                        paywall_triggered = not is_pro_access and total_eligible > FREE_TIER_ROWS
                        free_locked = False
                        if not is_pro_access:
                            # One ledger per visitor, shared with the map: the same ten roles
                            # wherever they are asked for, never a fresh ten because a filter,
                            # sort, page or pin changed (free_reveals.py).
                            jobs = self._free_visible(user_clerk_id, jobs, key="id")
                            free_locked = len(jobs) < min(FREE_TIER_ROWS, total_eligible)

                        self.send_json({
                            "jobs": jobs,
                            # The true count stays, so the upgrade prompt can say how many
                            # are behind it. A count is not the data.
                            "total_count": total_eligible,
                            "shown_count": len(jobs),
                            "scored_count": scored_count,
                            "window_saturated": window_saturated,
                            "free_tier_rows": FREE_TIER_ROWS,
                            "is_pro": is_pro_access,
                            "plan_tier": plan_tier,
                            "paywall_triggered": paywall_triggered,
                            # True when the free ten were already shown for other filters, so
                            # this view holds fewer than ten of its own.
                            "free_locked": free_locked,
                            # Paging through the whole eligible set: the browser asks for
                            # page + 1 while has_more, as the reader scrolls.
                            "page": getattr(scored_jobs, "page", 0),
                            "page_size": page_size,
                            "has_more": bool(is_pro_access and getattr(scored_jobs, "has_more", False)),
                            # Exact matches (field within its parent, a place named) come first;
                            # the feed's "similar roles" card goes after this many. None: nothing
                            # was picked, so there is no line to draw.
                            "exact_total": getattr(scored_jobs, "exact_total", None),
                            # True when the exact filters matched too little and were loosened.
                            "widened": bool(getattr(scored_jobs, "relaxed", [])),
                            "relaxed": list(getattr(scored_jobs, "relaxed", [])),
                            # Work authorisation is the one onboarding answer that seeds a
                            # real filter, and it is the only one whose ABSENCE silently
                            # disables a legal safeguard rather than merely weakening
                            # ranking: with no countries recorded, `authorised_scopes()`
                            # returns [] and the whole gate is skipped. Measured: 14 of 42
                            # onboarded accounts are in exactly that state, and one of them
                            # is the report that "I chose Remote and got roles needing US
                            # citizenship". We cannot guess a nationality, and defaulting to
                            # one would hide roles from the people it is meant to help - so
                            # the honest move is the one this codebase already applies to
                            # onboarding itself: when it is not known, ask.
                            "work_auth_missing": not authorised_scopes(
                                _safe_prefs(user_prefs_str))
                                and not needs_sponsorship_everywhere(_safe_prefs(user_prefs_str)),
                            # The filter pane's options and counts, from the same pass that built
                            # the order: how many exact matches each chip would leave
                            # (facets), how many eligible roles carry it at all (option_totals),
                            # which answer each section is using (chip / profile / default), and
                            # the profile's Field tree and places to offer.
                            "facets": getattr(scored_jobs, "facets", None),
                            "option_totals": getattr(scored_jobs, "option_totals", None),
                            "sections": getattr(scored_jobs, "sections", None),
                            "field_tree": getattr(scored_jobs, "tree", None),
                            "place_options": getattr(scored_jobs, "places", None),
                            "profile_routes": feed_index.profile_routes(_safe_prefs(user_prefs_str))
                                if authorised_scopes(_safe_prefs(user_prefs_str)) else [],
                            "engine": getattr(scored_jobs, "engine", "sql"),
                            "engine_ms": getattr(scored_jobs, "engine_ms", None),
                            # The query the feed actually searched, when it corrected a misspelling.
                            "search_corrected": getattr(scored_jobs, "search_corrected", None),
                            # Roles left out because their field needs a qualification this profile
                            # does not show (feed_index.STRICT_GATES / SOFT_GATES).
                            "gated": getattr(scored_jobs, "gated", 0),
                            # Which full build answered: the browser drops its cached answers when
                            # this changes (a new index means new and closed roles).
                            "index_version": getattr(scored_jobs, "index_version", None),
                        })

                        # How big a real person's feed actually is, recorded where the
                        # number is true. The browser can only report what it was handed,
                        # which is capped by the scoring window - the same confusion that
                        # made every broad filter say exactly "1500 jobs". `match_total`
                        # is a COUNT(*) against the real predicate, so this is the one
                        # place a starved feed ("this filter combination returns four
                        # roles") is visible at all, and it is the metric that has driven
                        # nearly every coverage fix in this codebase.
                        #
                        # No résumé text, no query string, no location - event volume and
                        # shape only. Analytics must not become a second copy of the CV.
                        analytics.capture(
                            "feed_served", user_clerk_id,
                            match_total=total_eligible,
                            profile_fallback=profile_fallback,
                            shown=len(jobs),
                            window_saturated=window_saturated,
                            routes=",".join(sorted(sel_routes)) or "unrestricted",
                            has_work_auth=bool(authorised_scopes(
                                _safe_prefs(user_prefs_str))),
                            filtered=bool(sel_categories or sel_cities or sel_scopes
                                          or sel_work_modes or sel_employment or sel_role_types
                                          or sel_org_types or sel_routes or sources_excluded
                                          or posted_within_hours or exclude_aggregators),
                            # Which pane groups were narrowing this request (no values: shape only).
                            chips=",".join(k for k, v in (
                                ("field", sel_categories), ("city", sel_cities), ("country", sel_scopes),
                                ("level", sel_role_types), ("hours", sel_employment), ("mode", sel_work_modes),
                                ("org", sel_org_types), ("routes", sel_routes), ("sources", sources_excluded),
                                ("fresh", posted_within_hours)) if v) or "none",
                            exact_total=getattr(scored_jobs, "exact_total", None),
                            engine=getattr(scored_jobs, "engine", "sql"),
                            engine_ms=getattr(scored_jobs, "engine_ms", None),
                            duration_ms=round((time.perf_counter() - _t_req) * 1000, 1),
                            searched=bool(search_query),
                            search_corrected=bool(getattr(scored_jobs, "search_corrected", None)),
                            gated=getattr(scored_jobs, "gated", 0),
                            plan_tier=plan_tier,
                            paywall_triggered=paywall_triggered,
                            **_profile_shape(user_prefs_str),
                        )
                        # Feeds served per person per day and the largest exact / total
                        # counts they saw: the denominator for "applied to N of M exact
                        # matches" in the admin's usefulness panel. In memory only here;
                        # _flush_feed_daily_forever writes it once a minute.
                        if not search_query and (query.get("page", ["0"])[0] or "0") == "0":
                            apply_tracking.FEED_DAILY.note(
                                user_clerk_id, getattr(scored_jobs, "exact_total", None),
                                total_eligible, (query.get("tz", [""])[0] or None))
                        # One event per filter-pane change (the browser marks the request that a
                        # change caused): what was picked and how far the exact matches moved,
                        # against the shape of the profile. Feeds the Axiom "filters" dashboard.
                        _chg = (query.get("x_chg", [""])[0] or "")[:24]
                        if _chg:
                            try:
                                _prev = int(query.get("x_prev", [""])[0])
                            except ValueError:
                                _prev = None
                            _after = getattr(scored_jobs, "exact_total", None)
                            analytics.capture(
                                "filter_applied", user_clerk_id,
                                change=_chg, change_value=(query.get("x_val", [""])[0] or "")[:80],
                                change_on=(query.get("x_on", ["1"])[0] == "1"),
                                exact_before=_prev, exact_after=_after,
                                exact_delta=(_after - _prev) if (_after is not None and _prev is not None) else None,
                                total=total_eligible, engine=getattr(scored_jobs, "engine", "sql"),
                                engine_ms=getattr(scored_jobs, "engine_ms", None),
                                duration_ms=round((time.perf_counter() - _t_req) * 1000, 1),
                                chip_fields=",".join(sorted(set(sel_categories)))[:300],
                                chip_cities=",".join(sorted(set(sel_cities)))[:200],
                                chip_countries=",".join(sorted(set(sel_scopes)))[:120],
                                chip_levels=",".join(sorted(set(sel_role_types)))[:120],
                                chip_hours=",".join(sorted(set(sel_employment)))[:120],
                                chip_modes=",".join(sorted(set(sel_work_modes))),
                                chip_org=",".join(sorted(set(sel_org_types))),
                                chip_routes=",".join(sorted(set(sel_routes))),
                                posted_within_hours=posted_within_hours, plan_tier=plan_tier,
                                **_profile_shape(user_prefs_str),
                            )
                    db_pool.putconn(conn)
                else:
                    self.send_json({"jobs": [], "total_count": 0, "is_pro": is_pro_access, "paywall_triggered": False})
            except Exception as e:
                log.error(f"Database error in GET /api/jobs: {e}")
                # The feed failing is the single worst thing that can happen here, and
                # until now its only record was a line in a log file on the edge node.
                telemetry.capture(e, route="/api/jobs", clerk_id=user_clerk_id)
                self.send_json({"error": str(e)}, 500)
            return

        # Is this posting still open on the employer's site? Asked by the feed's Apply button
        # before it navigates (docs/liveness.md). Public: it reveals nothing a visit to the
        # posting would not, and a closed answer also retires the row for everyone.
        elif path.startswith("/api/job/") and path.endswith("/live"):
            parts = path.split("/")
            try:
                job_db_id = int(parts[3])
            except (IndexError, ValueError):
                self.send_json({"error": "bad job id"}, 400)
                return
            conn = db_pool.getconn() if db_pool else None
            if not conn:
                self.send_json({"state": "unknown"})
                return
            try:
                gate = job_liveness_gate(conn, job_db_id)
            finally:
                db_pool.putconn(conn)
            self.send_json({"id": job_db_id, "state": gate.get("state", "unknown"),
                            "checked": bool(gate.get("checked"))}, cache_control="no-store")
            return

        # 8. Referral Contacts & Cold DM Finder API
        elif path.startswith("/api/job/") and path.endswith("/referral-contacts"):
            parts = path.split("/")
            if len(parts) >= 5:
                job_db_id = parts[3]
                # Gated on the tier that sells it. The referral finder is the Ultimate
                # benefit and this endpoint checked nothing at all - anyone who found the
                # URL got the paid feature, whatever their plan said.
                # The caller is the verified session subject, never a query parameter: a
                # claimed clerk_id here let anyone read the contacts by naming an Ultimate user.
                caller = self.resolve_clerk_id(query.get("clerk_id", ["dev_admin"])[0])
                if not (ENABLE_DEV_BYPASS or tier_allows(self.plan_tier_for(caller), "referrals")):
                    self.send_json({"error": "Referral contacts are an Ultimate feature.",
                                    "upgrade_required": "ultimate"}, 402)
                    return
                try:
                    conn = db_pool.getconn() if db_pool else None
                    if conn:
                        with conn.cursor() as cur:
                            cur.execute("SELECT company, title, location, industry_domain, category_path, org_type,"
                                        " location_scope FROM jobs WHERE id = %s;", (job_db_id,))
                            row = cur.fetchone()
                            if row:
                                company, title, location, domain, cat, org, scope = row
                                # Company size (live roles) stands in for its stage; the
                                # seeker's own profile sets how senior the contacts should be.
                                cur.execute("SELECT COUNT(*) FROM jobs WHERE is_active AND company = %s;", (company,))
                                open_roles = cur.fetchone()[0]
                                seeker = {}
                                me = canonical_user(cur, caller) if caller and caller != "dev_admin" else None
                                if me:
                                    loaded = load_profile_preferences(cur, me[0])
                                    seeker = (loaded or {}).get("preferences") or {}
                                from referral_finder import get_referral_contacts_for_job
                                data = get_referral_contacts_for_job(
                                    company, title, location or "", domain or "tech", category_path=cat or "",
                                    org_type=org or "", location_scope=scope or "", seeker=seeker,
                                    open_roles=open_roles)
                                self.send_json({"success": True, "referral_data": data})
                            else:
                                self.send_json({"error": "Job not found"}, 404)
                        db_pool.putconn(conn)
                except Exception as e:
                    self.send_json({"error": str(e)}, 500)
            return

        # 9. B2B Organization Hiring Intelligence API (Clerk Organizations)
        # ---- Hiring intelligence (staff / org analysts) ----------------------------
        #
        # Guarded, unlike /api/org/hiring-intel which answers 200 to any anonymous curl
        # and ignores its own org_id. These re-check the role on the server every time:
        # the browser's copy is a routing hint, never an authorisation.
        elif path == "/api/help":
            # In-product help for the caller's own audience only. Staff pick one with ?persona=.
            clerk_id = self.resolve_clerk_id(query.get("clerk_id", ["dev_admin"])[0])
            conn = None
            try:
                if not db_pool:
                    self.send_json({"error": "database unavailable"}, status=503)
                    return
                conn = db_pool.getconn()
                role, seat_ent, _trial_ended = self.intel_gate(conn, clerk_id)
                if role is None and seat_ent is None:
                    self.send_json(INTEL_FORBIDDEN, status=403)
                    return
                if seat_ent is None:
                    persona = (query.get("persona", [""])[0] or "edu")
                    aud = {v: k for k, v in orgs.AUDIENCE_PERSONA.items()}.get(persona)
                else:
                    aud = seat_ent.get("audience")
                    if not aud:
                        self.send_json(dict(audience_access.decide({"audience": None}, "roles")[2]), status=403)
                        return
                if aud not in help_pages.C.GUIDES:
                    self.send_json({"error": "unknown audience"}, status=400)
                    return
                self.send_json(help_pages.payload(aud))
            finally:
                if conn is not None:
                    db_pool.putconn(conn)
            return
        elif path.startswith("/api/intel/"):
            clerk_id = self.resolve_clerk_id(query.get("clerk_id", ["dev_admin"])[0])
            conn = None
            if not seat_enter(clerk_id):
                self.send_json({"error": "busy", "retry_after": 2,
                                "message": "Too many requests at once from this account. Retry in a moment."},
                               status=429)
                return
            try:
                if not db_pool:
                    self.send_json({"error": "database unavailable"}, status=503)
                    return
                conn = db_pool.getconn()
                role, seat_ent, trial_ended = self.intel_gate(
                    conn, clerk_id, query.get("org", [None])[0], query.get("workspace", [None])[0])
                if role is None:
                    if trial_ended:
                        self.send_json({"error": "trial_ended", "message": orgs.TRIAL_ENDED_MESSAGE,
                                        "upgrade_required": True}, status=403)
                    else:
                        self.send_json(INTEL_FORBIDDEN, status=403)
                    return
                sub = path[len("/api/intel/"):].strip("/")
                if sub == "batch":
                    # Every card of one tab in a single request (iaGet coalesces them): the
                    # gate and the trial cap run per card, exactly as for a single read.
                    reqs = []
                    for raw in query.get("r", [])[:INTEL_BATCH_MAX]:
                        sub_i, _, qs_i = raw.partition("?")
                        sub_i = sub_i.strip("/")
                        if sub_i in ("batch", "settings") or sub_i not in INTEL_TTL:
                            continue
                        q_i = {k: v for k, v in urllib.parse.parse_qs(qs_i).items() if k != "clerk_id"}
                        q_i, refused_i = self.intel_seat_checks(seat_ent, sub_i, q_i)
                        reqs.append((raw, sub_i, q_i) if not refused_i else (raw, None, refused_i))
                    done = intel_batch([r for r in reqs if r[1]])
                    for raw, sub_i, refused_i in reqs:
                        if sub_i is None:
                            done[raw] = {"status": refused_i[0], "cache": "none", "data": refused_i[1]}
                    states = {v["cache"] for v in done.values()}
                    ok_all = all(v["status"] == 200 for v in done.values())
                    _note("hit" if states <= {"hit", "stale", "fast"} else "miss")
                    self.send_json({"items": done, "_role": role},
                                   cache_control="private, max-age=60, stale-while-revalidate=600" if ok_all else None)
                    return
                # Audience gate and trial cap, before anything is read (intel_seat_checks).
                query, refused = self.intel_seat_checks(seat_ent, sub, query)
                if refused:
                    self.send_json(refused[1], status=refused[0])
                    return
                if sub == "settings":
                    import intel as _intel
                    aud = (seat_ent or {}).get("audience")
                    self.send_json({"settings": _intel.get_settings(conn, clerk_id),
                                    "role": role,
                                    # What the workspace may show this caller. `locked` seats see
                                    # one audience; staff (locked False) keep every workspace.
                                    "audience": aud,
                                    "persona": orgs.AUDIENCE_PERSONA.get(aud),
                                    "audience_label": orgs.AUDIENCE_LABELS.get(aud),
                                    "locked": seat_ent is not None,
                                    "pending": seat_ent is not None and not aud,
                                    "pending_message": (audience_access.PENDING_MESSAGE
                                                        if seat_ent is not None and not aud else None)})
                    return
                status, payload = intel_cached(conn, sub, query)
                if status != 200:
                    self.send_json(payload, status=status)
                    return
                # Private: per-seat data. A reload within two minutes is served by the
                # browser; everything older is a server cache read (intel_cached).
                self.send_json(dict(payload, _role=role),
                               cache_control="private, max-age=300, stale-while-revalidate=1800")
            except Exception as e:
                log.warning("intel endpoint %s failed: %s", path, e)
                self.send_json({"error": str(e)}, status=500)
            finally:
                seat_leave(clerk_id)
                if conn:
                    db_pool.putconn(conn)
            return

        elif path == "/api/admin/coverage-requests":
            # Employers analysts asked us to cover, most-requested first (coverage_requests.py).
            if not self.require_admin_auth():
                return
            conn = None
            try:
                conn = db_pool.getconn()
                self.send_json(coverage_requests.admin_list(
                    conn, query.get("status", ["open"])[0],
                    int(query.get("limit", ["200"])[0] or 200)))
            except Exception as e:
                log.warning("admin coverage requests failed: %s", e)
                self.send_json({"error": str(e)}, 500)
            finally:
                if conn:
                    db_pool.putconn(conn)
            return

        elif path == "/api/admin/orgs":
            if not self.require_admin_auth():
                return
            conn = None
            try:
                conn = db_pool.getconn()
                key = query.get("org_key", [""])[0]
                if key:
                    payload = {"org_key": key, "seats": orgs.list_seats(conn, key),
                               "roles": list(orgs.ROLES), "tiers": orgs.TIERS}
                else:
                    payload = {"organizations": orgs.list_orgs(conn),
                               "roles": list(orgs.ROLES), "tiers": orgs.TIERS,
                               "audiences": [{"key": a, "label": orgs.AUDIENCE_LABELS[a]}
                                             for a in orgs.AUDIENCES]}
                self.send_json({**payload, "workspaces": orgs.WORKSPACES}, cache_control="no-store")
            except Exception as e:
                log.warning("admin orgs list failed: %s", e)
                self.send_json({"error": str(e)}, 500)
            finally:
                if conn:
                    db_pool.putconn(conn)
            return

        elif path == "/api/security/devices":
            # Readable even by a device that has just been REFUSED. Otherwise the only
            # way to clear "too many devices" would be from a device you are already
            # locked out of, which is a trap rather than a limit.
            clerk_id = self.resolve_clerk_id(query.get("clerk_id", ["dev_admin"])[0])
            current = query.get("device_id", [""])[0]
            if clerk_id == "dev_admin" or not db_pool:
                self.send_json({"devices": [], "limit": device_manager.DEVICE_LIMIT})
                return
            conn = None
            try:
                conn = db_pool.getconn()
                self.send_json({"devices": device_manager.list_devices(conn, clerk_id, current),
                                "limit": device_manager.DEVICE_LIMIT,
                                "idle_release_days": device_manager.DEVICE_IDLE_RELEASE_DAYS})
            except Exception as e:
                self.send_json({"error": str(e)}, 500)
            finally:
                if conn:
                    db_pool.putconn(conn)
            return

        elif path == "/api/user/api-keys":
            # Listing shows prefixes and usage, never a key: the plaintext existed once,
            # in the response that created it. A "reveal" button would require storing it.
            clerk_id = self.resolve_clerk_id(query.get("clerk_id", ["dev_admin"])[0])
            if clerk_id == "dev_admin" or not db_pool:
                self.send_json({"keys": [], "entitlements": None})
                return
            conn = None
            try:
                conn = db_pool.getconn()
                m = org_membership(conn, clerk_id)
                org_key = m["org_key"] if m else ""
                ent = api_keys.entitlements_for(conn, clerk_id, org_key)
                calls_today = api_keys.usage_for(conn, clerk_id, org_key, ent)
                quota = (ent or {}).get("api_calls_per_day")
                self.send_json({
                    "keys": api_keys.list_keys(conn, clerk_id, org_key),
                    "org_key": org_key,
                    "entitlements": ent,
                    "calls_today": calls_today,
                    "quota": quota,
                    "docs": "/v1",
                })
            except Exception as e:
                log.warning("api key list failed for %s: %s", clerk_id, e)
                self.send_json({"error": str(e)}, 500)
            finally:
                if conn:
                    db_pool.putconn(conn)
            return

        elif path == "/api/companies/search":
            # No auth: this is the autocomplete source for the "Interested in" card, and
            # the company list itself isn't sensitive - it's already visible on the feed.
            q = (query.get("q", [""])[0] or "").strip()
            if not q or not db_pool:
                self.send_json({"companies": []})
                return
            conn = None
            try:
                conn = db_pool.getconn()
                with conn.cursor() as _cur:
                    _idx = company_index(_cur)
                self.send_json({"companies": company_alerts.search_companies(conn, q, index=_idx)})
            except Exception as e:
                log.warning("company search failed: %s", e)
                self.send_json({"companies": []})
            finally:
                if conn:
                    db_pool.putconn(conn)
            return

        elif path == "/api/user/company-alerts":
            clerk_id = self.resolve_clerk_id(query.get("clerk_id", ["dev_admin"])[0])
            if clerk_id == "dev_admin" or not db_pool:
                self.send_json({"tracked": [], "tracked_details": [], "entitled": False, "max_tracked": company_alerts.MAX_TRACKED})
                return
            conn = None
            try:
                conn = db_pool.getconn()
                self.send_json({
                    "tracked": company_alerts.list_tracked(conn, clerk_id),
                    "tracked_details": company_alerts.list_tracked_details(conn, clerk_id),
                    "entitled": tier_allows(self.plan_tier_for(clerk_id), "company_alerts"),
                    "max_tracked": company_alerts.MAX_TRACKED,
                })
            except Exception as e:
                log.warning("company-alerts list failed for %s: %s", clerk_id, e)
                self.send_json({"error": str(e)}, 500)
            finally:
                if conn:
                    db_pool.putconn(conn)
            return

        elif path == "/api/user/email-alerts":
            clerk_id = self.resolve_clerk_id(query.get("clerk_id", ["dev_admin"])[0])
            if clerk_id == "dev_admin" or not db_pool:
                self.send_json({"enabled": False, "entitled": False, "cadence_days": None,
                                "last_sent_at": None, "pending": 0})
                return
            conn = None
            try:
                conn = db_pool.getconn()
                plan = self.plan_tier_for(clerk_id)
                state = email_alerts.get_state(conn, clerk_id)
                self.send_json({
                    "enabled": state["enabled"],
                    "entitled": tier_allows(plan, "company_alerts"),
                    "cadence_days": email_alerts.CADENCE_DAYS.get(plan),
                    "last_sent_at": state["last_sent_at"].isoformat() if state["last_sent_at"] else None,
                    "pending": email_alerts.pending_count(conn, clerk_id),
                })
            except Exception as e:
                log.warning("email-alerts state failed for %s: %s", clerk_id, e)
                self.send_json({"error": str(e)}, 500)
            finally:
                if conn:
                    db_pool.putconn(conn)
            return

        elif path == "/api/user/payout":
            # Where to pay this user's referral rewards. Account numbers come back masked.
            clerk_id = self.resolve_clerk_id(query.get("clerk_id", ["dev_admin"])[0])
            if clerk_id == "dev_admin" or not db_pool:
                self.send_json({"error": "Sign in required."}, 401)
                return
            conn = db_pool.getconn()
            try:
                with conn.cursor() as cur:
                    row = canonical_user(cur, clerk_id)
                    if not row:
                        self.send_json({"payout": None, "reward": referral_payouts.REWARD_NOTE}, 200)
                        return
                    cur.execute("SELECT country, method, currency, upi_id, paypal_email, account_holder, "
                                "bank_name, swift_bic, iban, account_number, routing, bank_country "
                                "FROM referral_payout_details WHERE user_id = %s;", (row[0],))
                    rec = cur.fetchone()
                    cols = ["country", "method", "currency", "upi_id", "paypal_email", "account_holder",
                            "bank_name", "swift_bic", "iban", "account_number", "routing", "bank_country"]
                    payout = referral_payouts.mask(referral_payouts.unseal_record(dict(zip(cols, rec)))) if rec else None
                    self.send_json({"payout": payout, "reward": referral_payouts.REWARD_NOTE}, 200)
            finally:
                db_pool.putconn(conn)
            return
        elif path == "/api/user/notification-prefs":
            # Which channels (email, telegram, in-app) get which category (digest, campaign).
            # Never covers account, billing, auth or security notices - those are not optional.
            clerk_id = self.resolve_clerk_id(query.get("clerk_id", ["dev_admin"])[0])
            if clerk_id == "dev_admin" or not db_pool:
                self.send_json({"error": "Sign in required."}, 401)
                return
            conn = db_pool.getconn()
            try:
                with conn.cursor() as cur:
                    row = canonical_user(cur, clerk_id)
                    if not row:
                        self.send_json({"prefs": None}, 200)
                        return
                    cur.execute("SELECT email FROM users WHERE id = %s;", (row[0],))
                    email = (cur.fetchone() or [""])[0] or ""
                    cur.execute("SELECT telegram_chat_id, COALESCE(telegram_enabled, FALSE) "
                                "FROM user_preferences WHERE user_id = %s;", (row[0],))
                    tg = cur.fetchone()
                    self.send_json({
                        "prefs": notification_prefs.all_prefs(cur, row[1], email=email),
                        "telegram_connected": bool(tg and tg[0] and tg[1]),
                    }, 200)
            finally:
                db_pool.putconn(conn)
            return
        elif path == "/api/user/feed-layout":
            # The account's feed layout and page size (Profile tab), so every device agrees.
            clerk_id = self.resolve_clerk_id(query.get("clerk_id", ["dev_admin"])[0])
            if clerk_id == "dev_admin" or not db_pool:
                self.send_json({"layout": None, "page_size": None}, 200)
                return
            conn = db_pool.getconn()
            try:
                with conn.cursor() as cur:
                    row = canonical_user(cur, clerk_id)
                    got = None
                    if row:
                        cur.execute("SELECT feed_layout, feed_page_size FROM user_preferences WHERE user_id = %s;",
                                    (row[0],))
                        got = cur.fetchone()
                    self.send_json({"layout": got[0] if got else None,
                                    "page_size": got[1] if got else None}, 200)
            finally:
                db_pool.putconn(conn)
            return
        elif path == "/api/user/notifications":
            clerk_id = self.resolve_clerk_id(query.get("clerk_id", ["dev_admin"])[0])
            if clerk_id == "dev_admin" or not db_pool:
                self.send_json({"notifications": [], "unread": 0})
                return
            conn = None
            try:
                conn = db_pool.getconn()
                company_alerts.sync_notifications(conn, clerk_id)
                with conn.cursor() as _c:
                    _alerts_on = notification_prefs.is_enabled(_c, clerk_id, "in_app", "role_alerts")
                self.send_json({
                    "notifications": company_alerts.list_notifications(conn, clerk_id, include_alerts=_alerts_on),
                    "unread": company_alerts.unread_count(conn, clerk_id, include_alerts=_alerts_on),
                })
            except Exception as e:
                log.warning("notifications list failed for %s: %s", clerk_id, e)
                self.send_json({"error": str(e)}, 500)
            finally:
                if conn:
                    db_pool.putconn(conn)
            return

        elif path == "/api/org/hiring-intel":
            org_id = query.get("org_id", ["org_default"])[0]
            # Was public: B2B market aggregates for anyone, and ~7 full-table aggregates
            # per call made it a cheap way to load the database. Same gate as
            # /api/intel/*: staff roles, or a seat in a paying organisation.
            clerk_id = self.resolve_clerk_id(query.get("clerk_id", ["dev_admin"])[0])
            if not ENABLE_DEV_BYPASS:
                allowed = False
                if db_pool and clerk_id not in SYNTHETIC_IDENTITIES:
                    _gc = db_pool.getconn()
                    try:
                        with _gc.cursor() as _cur:
                            allowed = self.platform_role(_cur, clerk_id) in ("admin", "analyst")
                        _gc.commit()
                        if not allowed:
                            # Market aggregates are the public-markets workspace's data.
                            _m = org_membership(_gc, clerk_id)
                            allowed = bool(_m) and _m.get("audience") == "public_markets"
                    finally:
                        db_pool.putconn(_gc)
                if not allowed:
                    self.send_json({"error": "forbidden",
                                    "message": "Hiring intelligence requires an organisation seat."},
                                   status=403)
                    return
            _cached_intel = get_cached_response("org_hiring_intel", ttl_seconds=60)
            if _cached_intel is not None:
                self.send_json(dict(_cached_intel, org_id=org_id))
                return
            try:
                # Every field here is either a direct count/aggregate over real scraped
                # rows, or explicitly omitted (null) when there isn't enough data to
                # compute it honestly - no hardcoded placeholder numbers or permanently
                # empty collections dressed up as live stats.
                intel_data = {
                    "org_id": org_id,
                    "active_seats": 1,
                    "candidate_pool_size": 0,
                    "distinct_companies": 0,
                    "sector_velocity": {},
                    "top_in_demand_skills": [],
                    "avg_time_to_fill_days": None,
                    "ats_market_share": {},
                    "experience_spread": {},
                    "role_types": {}
                }
                if db_pool:
                    conn = db_pool.getconn()
                    with conn.cursor() as cur:
                        cur.execute("SELECT COUNT(*) FROM jobs WHERE is_active = TRUE;")
                        intel_data["candidate_pool_size"] = cur.fetchone()[0]

                        cur.execute("SELECT COUNT(DISTINCT company) FROM jobs WHERE is_active = TRUE;")
                        intel_data["distinct_companies"] = cur.fetchone()[0]

                        cur.execute("""
                        SELECT COALESCE(industry_domain, 'unclassified'), COUNT(*) as cnt
                        FROM jobs GROUP BY industry_domain ORDER BY cnt DESC LIMIT 5;
                        """)
                        for row in cur.fetchall():
                            intel_data["sector_velocity"][row[0]] = f"{row[1]} active roles"

                        cur.execute("""
                        SELECT
                            CASE
                                WHEN yoe_min = 0 OR yoe_min IS NULL THEN 'Entry (0-1 YOE)'
                                WHEN yoe_min BETWEEN 1 AND 2 THEN 'Junior (1-2 YOE)'
                                WHEN yoe_min BETWEEN 3 AND 5 THEN 'Mid (3-5 YOE)'
                                ELSE 'Senior (5+ YOE)'
                            END as exp_bracket, COUNT(*) as cnt
                        FROM jobs GROUP BY exp_bracket ORDER BY cnt DESC;
                        """)
                        intel_data["experience_spread"] = {row[0]: row[1] for row in cur.fetchall()}

                        cur.execute("""
                        SELECT COALESCE(role_type, 'unclassified'), COUNT(*) as cnt
                        FROM jobs GROUP BY role_type ORDER BY cnt DESC;
                        """)
                        intel_data["role_types"] = {row[0]: row[1] for row in cur.fetchall()}

                        # Top in-demand skills: unnest the real tech_stack[] column
                        # across active postings and count occurrences.
                        cur.execute("""
                        SELECT skill, COUNT(*) as cnt FROM (
                            SELECT unnest(tech_stack) as skill FROM jobs
                            WHERE is_active = TRUE AND tech_stack IS NOT NULL
                        ) s
                        GROUP BY skill ORDER BY cnt DESC LIMIT 10;
                        """)
                        intel_data["top_in_demand_skills"] = [{"skill": row[0], "count": row[1]} for row in cur.fetchall()]

                        # Avg time-to-fill: real proxy from actual scrape timestamps - how
                        # long a posting stayed active (first seen -> went inactive) for
                        # roles that have actually closed in the last 90 days. Not "how
                        # long until someone was hired" (we don't scrape that), but a
                        # genuine measurement, not a made-up constant. Null if we don't
                        # have enough closed postings yet to say anything meaningful.
                        cur.execute("""
                        SELECT AVG(EXTRACT(EPOCH FROM (last_seen_at - scraped_at)) / 86400.0)
                        FROM jobs
                        WHERE is_active = FALSE AND last_seen_at > NOW() - INTERVAL '90 days'
                          AND last_seen_at > scraped_at;
                        """)
                        avg_ttf = cur.fetchone()[0]
                        intel_data["avg_time_to_fill_days"] = round(float(avg_ttf), 1) if avg_ttf is not None else None

                        # ATS market share: targets.json is the only place scrape method
                        # (Greenhouse/Lever/Ashby/...) lives - join it in Python since it's
                        # not persisted per-row in the jobs table.
                        cur.execute("""
                        SELECT target_id, COUNT(*) as cnt FROM jobs
                        WHERE is_active = TRUE GROUP BY target_id;
                        """)
                        ats_counts: dict[str, int] = {}
                        for t_id, cnt in cur.fetchall():
                            ats = get_target_ats(t_id)
                            ats_counts[ats] = ats_counts.get(ats, 0) + cnt
                        intel_data["ats_market_share"] = dict(sorted(ats_counts.items(), key=lambda kv: -kv[1])[:8])

                    db_pool.putconn(conn)
                    set_cached_response("org_hiring_intel", intel_data, ttl_seconds=60)
                self.send_json(intel_data)
            except Exception as e:
                self.send_json({"error": str(e)}, 500)
            return

        # Release notes: scraper/data/changelog.json, written by the production promotion PR
        # (docs/releasing.md). Public - it is what the changelog panel in the app shows.
        elif path == "/api/changelog":
            self.send_json(changelog_payload(), cache_control="public, max-age=300, s-maxage=900")
            return

        # 10. Launch Week PPP Pricing API
        elif path == "/api/pricing":
            # The band is derived server-side, from the request IP and whether that IP is
            # a hosting/VPN network - never from a country the client sends. The old
            # /api/pricing/ppp route took `country` straight off the query string, so any
            # visitor could ask for Indian pricing by typing ?country=IN.
            #
            # This still only decides what the page *shows*. The amount actually charged
            # is resolved by Dodo from the billing country of the payment method, which is
            # the one part of this a VPN cannot reach. See dodo_payments.py.
            table = dodo_payments.pricing_table(self.price_band())
            # The edge's view of where this request came from, reported so the language
            # suggestion has a third signal. It rides on this endpoint because the app
            # shell HTML is cached for 60s globally and cannot carry a per-request value,
            # and because this route already resolves the same header.
            #
            # Deliberately the WEAKEST of the three signals the client weighs (see
            # detectLang): it is the only one a VPN defeats, which is precisely why the
            # price band it also feeds is display-only and the real charge is resolved by
            # Dodo from the billing country instead.
            table["country"] = (self.headers.get("CF-IPCountry", "") or "").upper()[:2]
            self.send_json(table)
            return

        elif path == "/api/pricing/ppp":
            # Kept for any client still calling it. Same server-derived band, reported in
            # the older response shape.
            band = self.price_band()
            table = dodo_payments.pricing_table(band)
            plans = {p["tier"]: p["amount"] for p in table["plans"]}
            self.send_json({
                "eligible_for_ppp": dodo_payments.PRICE_BANDS.get(band, {}).get("tier", "high") != "high",
                "country": self.client_country() or "",
                "currency": table["currency"],
                "pro_monthly": plans.get("pro"),
                "ultimate_monthly": plans.get("ultimate"),
                "note": table["note"],
            })
            return

        # 11. Admin: Registered Users List (backs the /admin portal's user table)
        elif path == "/api/admin/users":
            if not self.require_admin_auth():
                return
            # `q` searches email/name/clerk_id - added because a support question always
            # names a person, and the previous version returned only the latest 500 rows
            # with no way to find anyone further back than that.
            q = (query.get("q", [""])[0] or "").strip()
            try:
                conn = db_pool.getconn() if db_pool else None
                if conn:
                    with conn.cursor() as cur:
                        if q:
                            cur.execute("""
                                SELECT id, email, name, clerk_id, COALESCE(plan_tier, 'free'),
                                       COALESCE(is_suspended, FALSE), suspension_reason,
                                       suspended_until, appeal_submitted_at
                                FROM users
                                WHERE LOWER(email) LIKE %s OR LOWER(name) LIKE %s
                                   OR LOWER(clerk_id) LIKE %s
                                ORDER BY id DESC LIMIT 200;
                            """, tuple([f"%{q.lower()}%"] * 3))
                        else:
                            cur.execute("""
                                SELECT id, email, name, clerk_id, COALESCE(plan_tier, 'free'),
                                       COALESCE(is_suspended, FALSE), suspension_reason,
                                       suspended_until, appeal_submitted_at
                                FROM users ORDER BY id DESC LIMIT 500;
                            """)
                        users = [
                            {"id": r[0], "email": r[1], "name": r[2], "clerk_id": r[3],
                             "plan_tier": r[4], "is_suspended": r[5],
                             "suspension_reason": r[6],
                             "suspended_until": r[7].isoformat() if r[7] else None,
                             "has_pending_appeal": r[8] is not None}
                            for r in cur.fetchall()
                        ]
                    db_pool.putconn(conn)
                    self.send_json({"users": users})
                else:
                    self.send_json({"users": []})
            except Exception as e:
                log.error(f"Database error in GET /api/admin/users: {e}")
                self.send_json({"error": str(e)}, 500)
            return

        # Admin: accounts with a pending appeal - the review queue. Separate from the
        # main user list rather than a client-side filter, because it needs to stay
        # small and fast to check even once the user table is thousands of rows.
        elif path == "/api/admin/appeals":
            if not self.require_admin_auth():
                return
            try:
                conn = db_pool.getconn() if db_pool else None
                if conn:
                    with conn.cursor() as cur:
                        cur.execute("""
                            SELECT id, email, name, suspension_reason, appeal_text,
                                   appeal_submitted_at, suspended_until
                            FROM users WHERE appeal_text IS NOT NULL
                            ORDER BY appeal_submitted_at ASC LIMIT 200;
                        """)
                        appeals = [{
                            "id": r[0], "email": r[1], "name": r[2],
                            "suspension_reason": r[3], "appeal_text": r[4],
                            "appeal_submitted_at": r[5].isoformat() if r[5] else None,
                            "permanent": r[6] is None,
                        } for r in cur.fetchall()]
                    db_pool.putconn(conn)
                    self.send_json({"appeals": appeals})
                else:
                    self.send_json({"appeals": []})
            except Exception as e:
                self.send_json({"error": str(e)}, 500)
            return

        # Saved + applied roles - the "Saved" tab's real data source. Joined against
        # jobs for display fields so the client doesn't need a second round trip per
        # row; a job that has since been purged/deactivated still returns its tracked
        # status with whatever fields survive (LEFT JOIN, not INNER) rather than the
        # user's own application history silently losing entries.
        elif path == "/api/user/applications":
            clerk_id = self.resolve_clerk_id(query.get("clerk_id", ["dev_admin"])[0])
            if clerk_id == "dev_admin" and not ENABLE_DEV_BYPASS:
                self.send_json({"error": "Sign in to view your saved roles."}, 401)
                return
            try:
                conn = db_pool.getconn() if db_pool else None
                if conn:
                    with conn.cursor() as cur:
                        cur.execute("""
                            SELECT a.job_id, a.status, a.history, a.created_at, a.updated_at,
                                   j.company, j.title, j.url, j.location
                            FROM user_job_applications a
                            JOIN users u ON u.id = a.user_id
                            LEFT JOIN jobs j ON j.id = a.job_id
                            WHERE u.clerk_id = %s
                            ORDER BY a.updated_at DESC LIMIT 500;
                        """, (clerk_id,))
                        apps = [{
                            "job_id": r[0], "status": r[1],
                            "status_label": APPLICATION_STATUS_LABEL.get(r[1], r[1]),
                            "history": r[2] or [],
                            "created_at": r[3].isoformat() if r[3] else None,
                            "updated_at": r[4].isoformat() if r[4] else None,
                            "company": r[5], "title": r[6], "url": r[7], "location": r[8],
                        } for r in cur.fetchall()]
                    db_pool.putconn(conn)
                    # The ladder the Saved tab offers as a manual status change. `saved`
                    # and `visited` are not rungs on it - they are what the app recorded
                    # on a bookmark and an Apply click, and the card asks about `visited`
                    # directly ("did you apply?") rather than burying the answer in a
                    # dropdown of interview stages.
                    self.send_json({"applications": apps,
                                    "statuses": [{"value": s, "label": APPLICATION_STATUS_LABEL[s]}
                                                 for s in APPLICATION_STATUSES
                                                 if s not in ("saved", "visited")]})
                else:
                    self.send_json({"applications": [], "statuses": []})
            except Exception as e:
                self.send_json({"error": str(e)}, 500)
            return

        # Support tickets - user side. Scoped to the caller's OWN clerk_id, resolved
        # server-side exactly like every other identity-sensitive route: the client
        # cannot list someone else's tickets by naming their clerk_id in the query string.
        elif path == "/api/support/tickets":
            clerk_id = self.resolve_clerk_id(query.get("clerk_id", ["dev_admin"])[0])
            if clerk_id == "dev_admin" and not ENABLE_DEV_BYPASS:
                self.send_json({"error": "Sign in to view your support tickets."}, 401)
                return
            try:
                conn = db_pool.getconn() if db_pool else None
                if conn:
                    with conn.cursor() as cur:
                        cur.execute("""
                            SELECT t.id, t.subject, t.status, t.created_at, t.updated_at,
                                   (SELECT COUNT(*) FROM support_ticket_replies r
                                    WHERE r.ticket_id = t.id) AS reply_count
                            FROM support_tickets t WHERE t.clerk_id = %s
                            ORDER BY t.updated_at DESC LIMIT 100;
                        """, (clerk_id,))
                        tickets = [{
                            "id": r[0], "subject": r[1], "status": r[2],
                            "created_at": r[3].isoformat() if r[3] else None,
                            "updated_at": r[4].isoformat() if r[4] else None,
                            "reply_count": r[5],
                        } for r in cur.fetchall()]
                    db_pool.putconn(conn)
                    self.send_json({"tickets": tickets})
                else:
                    self.send_json({"tickets": []})
            except Exception as e:
                self.send_json({"error": str(e)}, 500)
            return

        # One ticket + its thread. Ownership is checked on the row, not assumed from the
        # URL - the id alone is not authorisation, same principle as revoke() in
        # api_keys.py refusing a key id without checking who owns it.
        elif path.startswith("/api/support/tickets/"):
            clerk_id = self.resolve_clerk_id(query.get("clerk_id", ["dev_admin"])[0])
            ticket_id = path[len("/api/support/tickets/"):].strip("/")
            if not ticket_id.isdigit():
                self.send_json({"error": "Not found"}, 404)
                return
            try:
                conn = db_pool.getconn() if db_pool else None
                if conn:
                    with conn.cursor() as cur:
                        cur.execute("""
                            SELECT id, subject, message, status, email, phone,
                                   created_at, clerk_id
                            FROM support_tickets WHERE id = %s;
                        """, (ticket_id,))
                        row = cur.fetchone()
                        if not row or row[7] != clerk_id:
                            db_pool.putconn(conn)
                            self.send_json({"error": "Not found"}, 404)
                            return
                        cur.execute("""
                            SELECT author, author_label, message, created_at
                            FROM support_ticket_replies WHERE ticket_id = %s
                            ORDER BY created_at ASC;
                        """, (ticket_id,))
                        replies = [{"author": r[0], "author_label": r[1],
                                   "message": r[2],
                                   "created_at": r[3].isoformat() if r[3] else None}
                                  for r in cur.fetchall()]
                    db_pool.putconn(conn)
                    self.send_json({
                        "id": row[0], "subject": row[1], "message": row[2],
                        "status": row[3], "email": row[4], "phone": row[5],
                        "created_at": row[6].isoformat() if row[6] else None,
                        "replies": replies,
                    })
                else:
                    self.send_json({"error": "database unavailable"}, 503)
            except Exception as e:
                self.send_json({"error": str(e)}, 500)
            return

        # Admin: every support ticket, newest-active first. `status` narrows to one
        # bucket (open/in_progress/resolved/closed); omitted, everything except closed -
        # a closed ticket is done, and defaulting to "everything" would put a growing
        # pile of resolved history above the handful that actually need attention.
        elif path == "/api/admin/tickets":
            if not self.require_admin_auth():
                return
            status_filter = (query.get("status", [""])[0] or "").strip().lower()
            try:
                conn = db_pool.getconn() if db_pool else None
                if conn:
                    with conn.cursor() as cur:
                        if status_filter:
                            cur.execute("""
                                SELECT t.id, t.subject, t.status, t.email, t.phone,
                                       t.clerk_id, t.created_at, t.updated_at,
                                       (SELECT COUNT(*) FROM support_ticket_replies r
                                        WHERE r.ticket_id = t.id) AS reply_count
                                FROM support_tickets t WHERE t.status = %s
                                ORDER BY t.updated_at DESC LIMIT 300;
                            """, (status_filter,))
                        else:
                            cur.execute("""
                                SELECT t.id, t.subject, t.status, t.email, t.phone,
                                       t.clerk_id, t.created_at, t.updated_at,
                                       (SELECT COUNT(*) FROM support_ticket_replies r
                                        WHERE r.ticket_id = t.id) AS reply_count
                                FROM support_tickets t WHERE t.status <> 'closed'
                                ORDER BY t.updated_at DESC LIMIT 300;
                            """)
                        tickets = [{
                            "id": r[0], "subject": r[1], "status": r[2], "email": r[3],
                            "phone": r[4], "clerk_id": r[5],
                            "created_at": r[6].isoformat() if r[6] else None,
                            "updated_at": r[7].isoformat() if r[7] else None,
                            "reply_count": r[8],
                        } for r in cur.fetchall()]
                    db_pool.putconn(conn)
                    self.send_json({"tickets": tickets})
                else:
                    self.send_json({"tickets": []})
            except Exception as e:
                self.send_json({"error": str(e)}, 500)
            return

        # Admin: one ticket's full thread, plus the contact details a rep needs to call
        # or email the person back on - the whole reason `email`/`phone` are columns and
        # not tucked inside the message body.
        elif path.startswith("/api/admin/tickets/"):
            if not self.require_admin_auth():
                return
            ticket_id = path[len("/api/admin/tickets/"):].strip("/")
            if not ticket_id.isdigit():
                self.send_json({"error": "Not found"}, 404)
                return
            try:
                conn = db_pool.getconn() if db_pool else None
                if conn:
                    with conn.cursor() as cur:
                        cur.execute("""
                            SELECT id, subject, message, status, email, phone,
                                   clerk_id, created_at
                            FROM support_tickets WHERE id = %s;
                        """, (ticket_id,))
                        row = cur.fetchone()
                        if not row:
                            db_pool.putconn(conn)
                            self.send_json({"error": "Not found"}, 404)
                            return
                        cur.execute("""
                            SELECT author, author_label, message, created_at
                            FROM support_ticket_replies WHERE ticket_id = %s
                            ORDER BY created_at ASC;
                        """, (ticket_id,))
                        replies = [{"author": r[0], "author_label": r[1],
                                   "message": r[2],
                                   "created_at": r[3].isoformat() if r[3] else None}
                                  for r in cur.fetchall()]
                    db_pool.putconn(conn)
                    self.send_json({
                        "id": row[0], "subject": row[1], "message": row[2],
                        "status": row[3], "email": row[4], "phone": row[5],
                        "clerk_id": row[6],
                        "created_at": row[7].isoformat() if row[7] else None,
                        "replies": replies,
                    })
                else:
                    self.send_json({"error": "database unavailable"}, 503)
            except Exception as e:
                self.send_json({"error": str(e)}, 500)
            return

        elif path == "/api/admin/reports/roles":
            if not self.require_admin_auth():
                return
            reports = []
            try:
                conn = db_pool.getconn() if db_pool else None
                if conn:
                    with conn.cursor() as cur:
                        cur.execute("""
                            SELECT r.id, r.job_id, r.role_title, r.company, r.url,
                                   r.reason, r.reason_label, r.suggested_tags, r.notes,
                                   r.reporter_clerk_id, r.reporter_email, r.status,
                                   r.action_taken, r.action_notes, r.actioned_at, r.created_at,
                                   j.is_active, j.target_id, j.scraped_at
                            FROM reported_roles r
                            LEFT JOIN jobs j ON j.id = r.job_id
                            ORDER BY r.created_at DESC LIMIT 100;
                        """)
                        for row in cur.fetchall():
                            reports.append({
                                "id": row[0], "job_id": row[1], "role_title": row[2],
                                "company": row[3], "url": row[4], "reason": row[5],
                                "reason_label": row[6], "suggested_tags": row[7], "notes": row[8],
                                "reporter_clerk_id": row[9], "reporter_email": row[10],
                                "status": row[11], "action_taken": row[12], "action_notes": row[13],
                                "actioned_at": row[14].isoformat() if row[14] else None,
                                "created_at": row[15].isoformat() if row[15] else None,
                                "is_active": row[16] if row[16] is not None else True,
                                "target_id": row[17] or "",
                                "scraped_at": row[18].isoformat() if row[18] else None,
                            })
                    db_pool.putconn(conn)
                else:
                    with _inmem_reports_lock:
                        reports = list(_inmem_reported_roles)
                self.send_json({"reports": reports})
            except Exception as e:
                self.send_json({"error": str(e)}, 500)
            return

        elif path == "/api/admin/reports/feedback":
            if not self.require_admin_auth():
                return
            reports = []
            try:
                conn = db_pool.getconn() if db_pool else None
                if conn:
                    with conn.cursor() as cur:
                        cur.execute("""
                            SELECT r.id, r.feedback_id, r.feedback_title, r.feedback_description,
                                   r.reason, r.reason_label, r.notes, r.reporter_clerk_id,
                                   r.reporter_email, r.status, r.ignore_reason, r.actioned_at,
                                   r.created_at, f.title, f.description, f.upvotes, f.downvotes
                            FROM reported_feedback r
                            LEFT JOIN feedback_ideas f ON f.id = r.feedback_id
                            ORDER BY r.created_at DESC LIMIT 100;
                        """)
                        for row in cur.fetchall():
                            reports.append({
                                "id": row[0], "feedback_id": row[1], "feedback_title": row[2],
                                "feedback_description": row[3], "reason": row[4], "reason_label": row[5],
                                "notes": row[6], "reporter_clerk_id": row[7], "reporter_email": row[8],
                                "status": row[9], "ignore_reason": row[10],
                                "actioned_at": row[11].isoformat() if row[11] else None,
                                "created_at": row[12].isoformat() if row[12] else None,
                                "current_title": row[13] or row[2],
                                "current_desc": row[14] or row[3],
                                "up": row[15] or 0, "down": row[16] or 0,
                            })
                    db_pool.putconn(conn)
                else:
                    with _inmem_reports_lock:
                        reports = list(_inmem_reported_feedback)
                self.send_json({"reports": reports})
            except Exception as e:
                self.send_json({"error": str(e)}, 500)
            return

        elif path == "/api/admin/diagnose-role":
            if not self.require_admin_auth():
                return
            rep_id = query.get("report_id", [""])[0]
            j_id = query.get("job_id", [""])[0]
            job_info, rep_info = {}, {}
            conn = db_pool.getconn() if db_pool else None
            try:
                if conn:
                    with conn.cursor() as cur:
                        if rep_id and rep_id.isdigit():
                            cur.execute("SELECT id, job_id, role_title, company, url, reason, suggested_tags, notes, reporter_clerk_id, reporter_email, status, created_at FROM reported_roles WHERE id = %s;", (int(rep_id),))
                            r = cur.fetchone()
                            if r:
                                rep_info = {"id": r[0], "job_id": r[1], "role_title": r[2], "company": r[3], "url": r[4], "reason": r[5], "suggested_tags": r[6], "notes": r[7], "reporter_clerk_id": r[8], "reporter_email": r[9], "status": r[10], "created_at": r[11].isoformat() if hasattr(r[11], "isoformat") else (str(r[11]) if r[11] else None)}
                                if not j_id: j_id = str(r[1])
                        if j_id and j_id.isdigit():
                            cur.execute("SELECT id, fingerprint, target_id, company, title, url, location, posted_at, scraped_at, last_seen_at, is_active, role_type, industry_domain, yoe_min, grad_year, tech_stack FROM jobs WHERE id = %s;", (int(j_id),))
                            j = cur.fetchone()
                            if j:
                                job_info = {"id": j[0], "fingerprint": j[1], "target_id": j[2], "company": j[3], "title": j[4], "url": j[5], "location": j[6], "posted_at": j[7].isoformat() if hasattr(j[7], "isoformat") else (str(j[7]) if j[7] else None), "scraped_at": j[8].isoformat() if hasattr(j[8], "isoformat") else (str(j[8]) if j[8] else None), "last_seen_at": j[9].isoformat() if hasattr(j[9], "isoformat") else (str(j[9]) if j[9] else None), "is_active": j[10], "role_type": j[11], "industry_domain": j[12], "yoe_min": j[13], "grad_year": j[14], "tech_stack": j[15]}
                    db_pool.putconn(conn)
            except Exception as e:
                if conn: db_pool.putconn(conn)
                log.warning("diagnose-role db query error: %s", e)
            if not rep_info and rep_id and rep_id.isdigit():
                with _inmem_reports_lock:
                    for item in _inmem_reported_roles:
                        if item.get("id") == int(rep_id):
                            rep_info = dict(item)
                            if not j_id: j_id = str(item.get("job_id", ""))
                            break
            if not job_info and rep_info:
                job_info = {"id": rep_info.get("job_id"), "company": rep_info.get("company"), "title": rep_info.get("role_title"), "url": rep_info.get("url")}
            # Not named `telemetry`: assigning that name anywhere in _do_GET makes it local
            # to the whole method, and every `telemetry.capture()` error path in GET then
            # crashed with UnboundLocalError instead of answering (seen live: /api/jobs
            # gave 502s instead of 500s after a Postgres restart).
            role_telemetry = ops_integrations.diagnose_role_telemetry(job_info or rep_info)
            debug_trace = {
                "diagnosis_timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                "report": rep_info, "role": job_info, "telemetry": role_telemetry
            }
            self.send_json({"report": rep_info, "role": job_info, "telemetry": role_telemetry, "debug_trace": json.dumps(debug_trace, indent=2)})
            return




        # Admin: referral ledger - every referrer/referred pair, when they joined,
        # whether/when they converted to paying, and the coins granted for it. One
        # query per row's worth of context rather than N+1: the join carries both
        # users' identity alongside the grant, or NULL for a referral that hasn't
        # converted (LEFT JOIN referral_rewards) or has no grant row at all yet.
        elif path == "/api/admin/referrals":
            if not self.require_admin_auth():
                return
            try:
                conn = db_pool.getconn() if db_pool else None
                if not conn:
                    self.send_json({"referrals": []})
                    return
                with conn.cursor() as cur:
                    cur.execute("""
                        SELECT rr.id, ru.email, ru.clerk_id, du.email, du.clerk_id,
                               du.created_at, du.plan_tier, rr.coins_granted,
                               rr.reward_currency, rr.reward_amount_minor,
                               rr.price_band, rr.status, rr.created_at,
                               rr.paid_at, rr.paid_by,
                               (SELECT COUNT(*) FROM referral_rewards x WHERE x.referrer_user_id = ru.id AND x.reversed_at IS NULL),
                               (SELECT COUNT(*) FROM users f WHERE f.referred_by_code = ru.referral_code),
                               (SELECT row_to_json(pd) FROM referral_payout_details pd WHERE pd.user_id = ru.id)
                        FROM referral_rewards rr
                        JOIN users ru ON ru.id = rr.referrer_user_id
                        JOIN users du ON du.id = rr.referred_user_id
                        ORDER BY rr.created_at DESC LIMIT 500;
                    """)
                    granted = [{
                        "id": r[0], "referrer_email": r[1], "referrer_clerk_id": r[2],
                        "referred_email": r[3], "referred_clerk_id": r[4],
                        "referred_joined_at": r[5].isoformat() if r[5] else None,
                        "referred_plan_tier": r[6], "coins_granted": r[7],
                        "reward_currency": r[8], "reward_amount_minor": r[9],
                        "price_band": r[10], "status": r[11],
                        "converted_at": r[12].isoformat() if r[12] else None,
                        "paid_at": r[13].isoformat() if r[13] else None,
                        "paid_by": r[14] or "",
                        # Repeat referrers: how many they have referred in total, and how many signed up.
                        "referrer_paid_count": r[15],
                        "referrer_signups": r[16],
                        # Where to pay the referrer, in full. This route is admin-only; it is never
                        # returned to the user, who sees masked details on their own profile.
                        "referrer_payout": ({k: v for k, v in referral_payouts.unseal_record(r[17]).items()
                                             if k not in ("user_id", "updated_at")}
                                            if r[17] else None),
                    } for r in cur.fetchall()]

                    # Signed-up-but-not-converted referrals too, since "coins granted"
                    # and "friends joined" are no longer the same event - an admin
                    # reviewing referral data needs the pending half, not just payouts.
                    cur.execute("""
                        SELECT du.id, du.email, du.clerk_id, du.created_at,
                               du.plan_tier, du.referred_by_code, ru.email, ru.clerk_id
                        FROM users du
                        JOIN users ru ON ru.referral_code = du.referred_by_code
                        WHERE du.referred_by_code IS NOT NULL
                          AND du.id NOT IN (SELECT referred_user_id FROM referral_rewards)
                        ORDER BY du.created_at DESC LIMIT 500;
                    """)
                    pending = [{
                        "referred_email": r[1], "referred_clerk_id": r[2],
                        "referred_joined_at": r[3].isoformat() if r[3] else None,
                        "referred_plan_tier": r[4], "referral_code": r[5],
                        "referrer_email": r[6], "referrer_clerk_id": r[7],
                    } for r in cur.fetchall()]
                db_pool.putconn(conn)
                self.send_json({"granted": granted, "pending": pending})
            except Exception as e:
                self.send_json({"error": str(e)}, 500)
            return

        # Admin: diagnose why a specific person's feed looks the way it does. Turns "why
        # is my feed empty" from reading build_scored_jobs by eye against a raw
        # preferences row into one request that runs the exact same filter pipeline and
        # shows which stage took the count to zero.
        elif path == "/api/admin/diagnose-feed":
            if not self.require_admin_auth():
                return
            ident = (query.get("email", [""])[0] or query.get("clerk_id", [""])[0]).strip()
            if not ident:
                self.send_json({"error": "pass ?email= or ?clerk_id="}, 400)
                return
            conn = None
            try:
                conn = db_pool.getconn() if db_pool else None
                if not conn:
                    self.send_json({"error": "database unavailable"}, 503)
                    return
                with conn.cursor() as cur:
                    if "@" in ident:
                        cur.execute("SELECT id, clerk_id, is_pro, resume_text FROM users "
                                    "WHERE LOWER(email) = LOWER(%s) LIMIT 1;", (ident,))
                    else:
                        cur.execute("SELECT id, clerk_id, is_pro, resume_text FROM users "
                                    "WHERE clerk_id = %s LIMIT 1;", (ident,))
                    u_row = cur.fetchone()
                    if not u_row:
                        self.send_json({"error": f"No account matches {ident!r}"}, 404)
                        return
                    user_id, clerk_id, is_pro, resume_text = u_row

                    cur.execute(
                        "SELECT status, college, branch, cgpa, exp_min, exp_max, skills, "
                        "fields, cities, modes, kinds, pay_min, pay_max, onboarding_completed, "
                        "education_level, stage, field_of_study, grad_month, grad_year, "
                        "categories, work_auth, location_countries, employment_types, "
                        "leadership_track, eligibility_routes FROM user_preferences WHERE user_id = %s;",
                        (user_id,))
                    p_row = cur.fetchone()
                    if not p_row:
                        self.send_json({
                            "clerk_id": clerk_id, "onboarded": False,
                            "diagnosis": "This account has never completed onboarding - "
                                        "there is no preferences row at all, so the feed "
                                        "runs with no narrowing and should show the "
                                        "newest active postings.",
                        })
                        return
                    (status, college, branch, cgpa, exp_min, exp_max, skills, fields,
                     cities, modes, kinds, pay_min, pay_max, ob_done, edu_level, stage,
                     field_of_study, grad_month, grad_year, categories, work_auth,
                     location_countries, employment_types, leadership_track,
                     eligibility_routes) = p_row
                    prefs = {
                        "status": status or "Student", "exp": [exp_min or 0, exp_max or 3],
                        "fields": fields or [], "cities": cities or [], "kinds": kinds or [],
                        "education": edu_level or "", "stage": stage or "",
                        "field_of_study": field_of_study or "", "grad_month": grad_month,
                        "grad_year": grad_year, "categories": categories or [],
                        "work_auth": work_auth or {},
                        "location_countries": location_countries or [],
                        "employment_types": employment_types or [],
                        "leadership_track": leadership_track or "",
                        "routes": eligibility_routes or [],
                    }
                    stages = []
                    build_scored_jobs(cur, "", resume_text or "", json.dumps(prefs),
                                      diag_stages=stages)
                    self.send_json({
                        "clerk_id": clerk_id, "onboarded": bool(ob_done),
                        "has_resume_text": bool(resume_text),
                        "preferences": prefs,
                        "funnel": stages,
                        "diagnosis": _diagnose_feed_verdict(ob_done, stages),
                    })
            except Exception as e:
                log.warning(f"diagnose-feed failed for {ident}: {e}")
                self.send_json({"error": str(e)}, 500)
            finally:
                if conn:
                    db_pool.putconn(conn)
            return

        # 12b. Admin: full system observability. One endpoint rather than a dozen, because
        # the panels are read together and every query here is an aggregate - issuing them
        # separately would mean a dozen round trips for one page load. Cached briefly:
        # these scan the whole jobs table and the page is read by humans, not polled.
        elif path == "/api/admin/integrations":
            if not self.require_admin_auth():
                return
            self.send_json(ops_integrations.collect(force=query.get("refresh", ["0"])[0] == "1"))
            return

        elif path == "/api/admin/usefulness":
            # Is the core loop working: apply clicks by surface / section / hour, the tracker
            # funnel, and per person (apply_tracking.report). Admin accounts are left out by
            # default so testing does not read as usage; ?include_admins=1 keeps them.
            if not self.require_admin_auth():
                return
            try:
                days = int(query.get("days", ["30"])[0] or 30)
            except ValueError:
                days = 30
            conn = None
            try:
                conn = db_pool.getconn() if db_pool else None
                if not conn:
                    self.send_json({"error": "no database"}, 503)
                    return
                with conn.cursor() as cur:
                    excl = ["dev_admin"]
                    if query.get("include_admins", ["0"])[0] != "1":
                        cur.execute("SELECT clerk_id FROM users WHERE platform_role = 'admin';")
                        excl += [r[0] for r in cur.fetchall()]
                    out = apply_tracking.report(cur, days, excl)
                conn.commit()
                self.send_json(out)
            except Exception as e:
                if conn:
                    conn.rollback()
                log.warning(f"usefulness report failed: {e}")
                self.send_json({"error": str(e)}, 500)
            finally:
                if conn:
                    db_pool.putconn(conn)
            return

        elif path == "/api/admin/observability":
            if not self.require_admin_auth():
                return
            cached = get_cached_response("observability", ttl_seconds=15)
            if cached is not None:
                self.send_json(cached)
                return
            try:
                conn = db_pool.getconn() if db_pool else None
                if not conn:
                    self.send_json({"error": "no database"}, 503)
                    return
                out = {}
                with conn.cursor() as cur:
                    def rows(sql, params=None):
                        cur.execute(sql, params or ())
                        return cur.fetchall()

                    def one(sql):
                        r = rows(sql)
                        return (r[0][0] or 0) if r else 0

                    out["totals"] = {
                        "active_jobs": one("SELECT COUNT(*) FROM jobs WHERE is_active"),
                        "all_jobs": one("SELECT COUNT(*) FROM jobs"),
                        "companies": one("SELECT COUNT(DISTINCT company) FROM jobs WHERE is_active"),
                        "targets_configured": len(target_tracks or {}) - len(unresolvable_targets),
                        "added_24h": one("SELECT COUNT(*) FROM jobs WHERE scraped_at > NOW() - INTERVAL '24 hours'"),
                        "added_7d": one("SELECT COUNT(*) FROM jobs WHERE scraped_at > NOW() - INTERVAL '7 days'"),
                        "users": one("SELECT COUNT(*) FROM users"),
                        "pro_users": one("SELECT COUNT(*) FROM users WHERE is_pro"),
                        "onboarded": one("SELECT COUNT(*) FROM user_preferences WHERE onboarding_completed"),
                    }

                    # How much the index actually *knows* about its own rows. This is the
                    # number that decides whether a user's filters can mean anything, and
                    # it was invisible while sponsorship and education sat empty on 99%
                    # of the catalogue.
                    total = max(out["totals"]["active_jobs"], 1)
                    # Stated and defaulted are separate rows on purpose: a default (US roles
                    # don't sponsor, an engineering role needs a degree, a ward is on site)
                    # gives every row an answer, but it is not the posting saying so.
                    # Clearance is "none unless the posting names one", so every row with
                    # a value is decided; the stated count is the rows that require one.
                    cov = rows(
                        "SELECT "
                        " COUNT(*) FILTER (WHERE visa_supported IS NOT NULL),"
                        " COUNT(*) FILTER (WHERE visa_supported IS NOT NULL OR visa_likelihood IS NOT NULL),"
                        " COUNT(*) FILTER (WHERE COALESCE(education_req,'unspecified') <> 'unspecified'"
                        "   AND NOT COALESCE(inferred_signals,'{}') && ARRAY['education','education_field']),"
                        " COUNT(*) FILTER (WHERE COALESCE(education_req,'unspecified') <> 'unspecified'),"
                        " COUNT(*) FILTER (WHERE tech_stack IS NOT NULL AND cardinality(tech_stack) > 0),"
                        " COUNT(*) FILTER (WHERE COALESCE(work_arrangement,'unspecified') <> 'unspecified'"
                        "   AND NOT 'work_arrangement' = ANY(COALESCE(inferred_signals,'{}'))),"
                        " COUNT(*) FILTER (WHERE COALESCE(work_arrangement,'unspecified') <> 'unspecified'),"
                        " COUNT(*) FILTER (WHERE COALESCE(location_scope,'unspecified') <> 'unspecified'),"
                        " COUNT(*) FILTER (WHERE COALESCE(industry_domain,'unspecified') <> 'unspecified'),"
                        " COUNT(*) FILTER (WHERE COALESCE(clearance_req,'none') <> 'none'),"
                        " COUNT(*) FILTER (WHERE clearance_req IS NOT NULL),"
                        " COUNT(*) FILTER (WHERE yoe_min IS NOT NULL)"
                        " FROM jobs WHERE is_active")[0]
                    labels = ["Visa sponsorship (stated)", "Visa sponsorship (stated or default)",
                              "Education requirement (stated)",
                              "Education requirement (stated or inferred)", "Skills",
                              "Work arrangement (stated)",
                              "Work arrangement (stated or inferred)", "Location scope", "Domain",
                              "Security clearance required", "Security clearance (none unless stated)",
                              "Years of experience"]
                    out["signal_coverage"] = [
                        {"signal": lbl, "known": int(n or 0),
                         "pct": round((n or 0) / total * 100, 1)}
                        for lbl, n in zip(labels, cov)]

                    def dist(col, limit=25):
                        return [{"key": k or "unknown", "n": n} for k, n in rows(
                            "SELECT COALESCE(" + col + "::text,'unknown'), COUNT(*) FROM jobs"
                            " WHERE is_active GROUP BY 1 ORDER BY 2 DESC LIMIT " + str(limit))]

                    out["by_domain"] = dist("industry_domain")
                    out["by_location"] = dist("location_scope")
                    out["by_role_type"] = dist("role_type")
                    out["by_work_mode"] = dist("work_arrangement")
                    out["by_education"] = dist("education_req")

                    # Targets marked `unresolvable` in targets.json (an ambiguous acronym
                    # shared by many real organisations, or a domain that turned out to be
                    # an employer already covered elsewhere) are excluded from every count
                    # below. scraper.py skips them before any network call, so a stale
                    # target_health row from before they were marked is the only way one
                    # could still appear here - and the whole point of this page is that
                    # "failing" means "a target we are actually attempting and it isn't
                    # working", not "a target we already know we can't place".
                    _excl = sorted(unresolvable_targets)
                    out["target_status"] = [{"key": k or "never run", "n": n} for k, n in rows(
                        "SELECT COALESCE(status,'never run'), COUNT(*) FROM target_health"
                        " WHERE target_id != ALL(%s) GROUP BY 1 ORDER BY 2 DESC", [_excl])]
                    out["by_method"] = [
                        {"method": m or "?", "targets": t, "ok": ok, "roles": int(roles or 0)}
                        for m, t, ok, roles in rows(
                            "SELECT scrape_method, COUNT(*),"
                            " COUNT(*) FILTER (WHERE status = 'ok'),"
                            " SUM(COALESCE(jobs_found,0))"
                            " FROM target_health WHERE target_id != ALL(%s)"
                            " GROUP BY 1 ORDER BY 4 DESC NULLS LAST LIMIT 30", [_excl])]
                    out["worst_targets"] = [
                        {"target": t, "method": m, "status": st, "fails": f or 0,
                         "found": fo or 0, "error": (err or "")[:120]}
                        for t, m, st, f, fo, err in rows(
                            "SELECT target_id, scrape_method, status, consecutive_failures,"
                            " jobs_found, error_message FROM target_health"
                            " WHERE status IN ('error','timeout') AND target_id != ALL(%s)"
                            " ORDER BY consecutive_failures DESC NULLS LAST LIMIT 40", [_excl])]
                    out["degraded"] = [
                        {"target": t, "reason": (r or "")[:140], "found": f or 0,
                         "peak": mx or 0}
                        for t, r, f, mx in rows(
                            "SELECT target_id, degraded_reason, jobs_found, jobs_found_max"
                            " FROM target_health WHERE status = 'degraded' AND target_id != ALL(%s)"
                            " ORDER BY jobs_found_max DESC NULLS LAST LIMIT 30", [_excl])]
                    out["unresolvable_count"] = len(unresolvable_targets)
                    out["repairs"] = [{"key": o or "pending", "n": n} for o, n in rows(
                        "SELECT outcome, COUNT(*) FROM target_repairs GROUP BY 1 ORDER BY 2 DESC")]

                    # Bucketed by `last_seen_at` (last confirmed on the employer board), NOT
                    # `scraped_at`: that is the first-insert time, so a role listed for months and
                    # re-confirmed every scan read as "over 30 days" and the console showed ~410k
                    # stale rows when ~53k were genuinely unconfirmed (staleness audit, 2026-12).
                    out["freshness"] = [{"key": b, "n": n} for b, n in rows(
                        "SELECT CASE"
                        "   WHEN seen > NOW() - INTERVAL '24 hours' THEN 'under 24h'"
                        "   WHEN seen > NOW() - INTERVAL '3 days'  THEN '1-3 days'"
                        "   WHEN seen > NOW() - INTERVAL '7 days'  THEN '3-7 days'"
                        "   WHEN seen > NOW() - INTERVAL '30 days' THEN '7-30 days'"
                        "   ELSE 'over 30 days' END, COUNT(*)"
                        " FROM (SELECT COALESCE(last_seen_at, scraped_at) AS seen FROM jobs WHERE is_active) t"
                        " GROUP BY 1 ORDER BY 2 DESC")]
                    # Rows nothing is confirming, by why: the board diff only retires a row when its
                    # own target scraped cleanly, so these sit active until something else acts.
                    out["unconfirmed"] = [{"key": k, "n": n} for k, n in rows(
                        "SELECT CASE WHEN h.target_id IS NULL THEN 'target not scanned (orphaned)'"
                        "            WHEN h.status = 'ok' THEN 'target healthy (diff will retire)'"
                        "            ELSE 'target failing (' || COALESCE(h.status, '?') || ')' END, COUNT(*)"
                        " FROM jobs j LEFT JOIN target_health h ON h.target_id = j.target_id"
                        " WHERE j.is_active AND COALESCE(j.last_seen_at, j.scraped_at) < NOW() - INTERVAL '7 days'"
                        " GROUP BY 1 ORDER BY 2 DESC")]
                    out["read_freshness"] = freshness.get(cur)
                    lr = rows("SELECT MAX(last_run_at) FROM target_health")
                    out["last_scrape"] = lr[0][0].isoformat() if lr and lr[0][0] else None

                    out["risk_tiers"] = [{"key": k or "?", "n": n} for k, n in rows(
                        "SELECT tier, COUNT(*) FROM risk_events"
                        " WHERE created_at > NOW() - INTERVAL '7 days'"
                        " GROUP BY 1 ORDER BY 2 DESC")]
                    out["risk_totals"] = {
                        "denylisted": one("SELECT COUNT(*) FROM risk_denylist"
                                          " WHERE expires_at IS NULL OR expires_at > NOW()"),
                        "devices": one("SELECT COUNT(DISTINCT device_id) FROM device_profiles"),
                        "shared_devices": one(
                            "SELECT COUNT(*) FROM (SELECT device_id FROM device_profiles"
                            " GROUP BY 1 HAVING COUNT(DISTINCT clerk_id) > 1) t"),
                    }

                    out["top_companies"] = [{"key": c, "n": n} for c, n in rows(
                        "SELECT company, COUNT(*) FROM jobs WHERE is_active"
                        " GROUP BY 1 ORDER BY 2 DESC LIMIT 20")]

                    # --- product metrics --------------------------------------------
                    # The funnel a SaaS actually runs on, computed from our own rows
                    # rather than an analytics vendor: PostHog and Sentry each need their
                    # own API credentials to query, and neither is in this process's
                    # environment - what they collect is real, it just isn't reachable
                    # from here, so nothing below pretends to be it.
                    out["signups"] = [{"key": str(d), "n": n} for d, n in rows(
                        "SELECT DATE(created_at), COUNT(*) FROM users"
                        " WHERE created_at > NOW() - INTERVAL '30 days'"
                        " GROUP BY 1 ORDER BY 1")]
                    signups_total = one("SELECT COUNT(*) FROM users")
                    onboarded_total = one(
                        "SELECT COUNT(*) FROM user_preferences WHERE onboarding_completed")
                    paid_total = one("SELECT COUNT(*) FROM users WHERE is_pro")
                    out["funnel"] = [
                        {"key": "signed up", "n": signups_total},
                        {"key": "completed onboarding", "n": onboarded_total},
                        {"key": "on a paid plan", "n": paid_total},
                    ]
                    out["totals"]["activation_pct"] = round(
                        onboarded_total / max(signups_total, 1) * 100, 1)
                    out["totals"]["paid_pct"] = round(
                        paid_total / max(signups_total, 1) * 100, 1)

                    out["by_plan"] = [{"key": k or "free", "n": n} for k, n in rows(
                        "SELECT COALESCE(plan_tier,'free'), COUNT(*) FROM users"
                        " GROUP BY 1 ORDER BY 2 DESC")]

                    # API consumption, from the keys issued for /v1. Zero rows here means
                    # nobody is using the programmatic surface yet - which is a fact worth
                    # seeing, not an empty panel to hide.
                    try:
                        out["api_usage"] = [{"key": str(d), "n": n} for d, n in rows(
                            "SELECT day, SUM(calls) FROM api_usage"
                            " WHERE day > CURRENT_DATE - 14 GROUP BY 1 ORDER BY 1")]
                        out["totals"]["api_keys"] = one(
                            "SELECT COUNT(*) FROM api_keys WHERE revoked_at IS NULL")
                    except Exception:
                        out["api_usage"] = []

                    # THE metric this console was missing, and the one that would have
                    # caught samvidghosh@gmail.com before he reported it: how many
                    # onboarded accounts would see an EMPTY feed right now. An account
                    # whose saved preferences match nothing is a silent, total product
                    # failure for that person - they see "Nothing matches that yet" and
                    # no reason why. Counted by replaying each profile's own category and
                    # employment-type narrowing against the live index, which is the pair
                    # that does almost all of the narrowing in practice.
                    try:
                        cur.execute("""
                            SELECT COUNT(*) FROM user_preferences p
                            WHERE p.onboarding_completed
                              AND COALESCE(cardinality(p.categories), 0) > 0
                              AND NOT EXISTS (
                                SELECT 1 FROM jobs j
                                WHERE j.is_active
                                  AND EXISTS (
                                    SELECT 1 FROM unnest(p.categories) c
                                    WHERE j.category_path = c
                                       OR j.category_path LIKE c || '/%'
                                  )
                              );
                        """)
                        starved = cur.fetchone()[0]
                    except Exception as e:
                        log.warning("starved-profile count failed: %s", e)
                        starved = None
                    out["totals"]["starved_profiles"] = starved

                    # One person, two accounts. Clerk links a social sign-in to an
                    # existing account only when the instance is configured to, and when
                    # it isn't, signing in with Google after having signed up by email
                    # creates a second user - with its own preferences, its own onboarding
                    # and its own plan. Someone who paid on one identity is on the free
                    # tier on the other, and neither they nor we would see why.
                    #
                    # Surfaced as data rather than fixed here: merging accounts on a
                    # matching email is only safe for *verified* addresses, and the right
                    # place to enforce that is Clerk's own account-linking setting.
                    out["duplicate_accounts"] = [
                        {"key": e, "n": n} for e, n in rows(
                            "SELECT LOWER(email), COUNT(*) FROM users"
                            " WHERE email IS NOT NULL AND email <> ''"
                            " GROUP BY 1 HAVING COUNT(*) > 1 ORDER BY 2 DESC LIMIT 25")]
                    out["totals"]["duplicate_identities"] = sum(
                        d["n"] - 1 for d in out["duplicate_accounts"])
                # Every panel comes from one aggregate query pass, cached for 15s (down
                # from 60s - this page is checked precisely when something looks wrong,
                # and a minute-old "everything's fine" is the worst moment to be stale).
                # `generated_at` lets the page itself say how fresh its numbers are
                # instead of leaving that to be assumed.
                out["generated_at"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
                db_pool.putconn(conn)
                set_cached_response("observability", out, ttl_seconds=15)
                self.send_json(out)
            except Exception as e:
                log.error(f"Database error in GET /api/admin/observability: {e}")
                self.send_json({"error": str(e)}, 500)
            return

        # 12a. Admin: live operations - running scrape progress, retag/backfill status and
        # container resource use. Deliberately NOT behind the 15s observability cache: the
        # console polls this every few seconds to animate a progress bar. Everything it
        # reads is a handful of single-row lookups, except the backfill coverage counts,
        # which scan `jobs` and are cached for a minute.
        elif path == "/api/admin/ops/live":
            if not self.require_admin_auth():
                return
            conn = None
            try:
                conn = db_pool.getconn() if db_pool else None
                if not conn:
                    self.send_json({"error": "no database"}, 503)
                    return
                out = {"generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat()}
                with conn.cursor() as cur:
                    cur.execute("SELECT run_id, kind, label, status, started_at, updated_at, finished_at,"
                                " total, done, detail, EXTRACT(EPOCH FROM (NOW() - updated_at))"
                                " FROM ops_runs ORDER BY started_at DESC LIMIT 12")
                    runs = []
                    for r in cur.fetchall():
                        status, age = r[3], float(r[10] or 0)
                        # A run that stopped reporting without finishing was killed (a
                        # restart, an OOM), not slow: say so instead of animating forever.
                        if status == "running" and age > 600:
                            status = "stalled"
                        end = r[6] or (r[5] if status == "stalled" else datetime.datetime.now(datetime.timezone.utc))
                        elapsed = max(0.0, (end - r[4]).total_seconds())
                        runs.append({
                            "run_id": r[0], "kind": r[1], "label": r[2], "status": status,
                            "started_at": r[4].isoformat(), "updated_at": r[5].isoformat(),
                            "finished_at": r[6].isoformat() if r[6] else None,
                            "total": r[7] or 0, "done": r[8] or 0, "elapsed_secs": round(elapsed),
                            "eta_secs": (round(e) if (e := ops_progress.eta_seconds(r[8] or 0, r[7] or 0, elapsed))
                                         is not None and status == "running" else None),
                            "detail": r[9] or {}, "age_secs": round(age)})
                    out["runs"] = runs
                    cur.execute("SELECT source, data, EXTRACT(EPOCH FROM (NOW() - updated_at))"
                                " FROM ops_resources")
                    out["resources"] = {r[0]: {"data": r[1], "age_secs": round(float(r[2] or 0))}
                                        for r in cur.fetchall()}
                cached = get_cached_response("ops_live_backfill", ttl_seconds=60)
                if cached is None:
                    with conn.cursor() as cur:
                        cur.execute("SELECT COUNT(*), COUNT(refreshed_at), COUNT(description_fetched_at)"
                                    " FROM jobs WHERE is_active = TRUE")
                        a, b, c = cur.fetchone()
                    cached = {"active": a, "reread": b, "with_description": c}
                    set_cached_response("ops_live_backfill", cached, ttl_seconds=60)
                out["backfill"] = cached
                self.send_json(out)
            except Exception as e:
                log.error(f"Database error in GET /api/admin/ops/live: {e}")
                self.send_json({"error": str(e)}, 500)
            finally:
                if conn:
                    db_pool.putconn(conn)
            return

        # 12. Admin: Risk review queue - what the scoring actually flagged, and the
        # current deny registry. Nothing here bans anyone by itself; a human reads this
        # and calls /api/admin/risk-action.
        elif path == "/api/admin/risk":
            if not self.require_admin_auth():
                return
            try:
                conn = db_pool.getconn() if db_pool else None
                if not conn:
                    self.send_json({"events": [], "denylist": [], "shared_devices": []})
                    return
                with conn.cursor() as cur:
                    cur.execute("""
                        SELECT clerk_id, ip, device_id, score, tier, reasons, path, created_at
                        FROM risk_events WHERE created_at > NOW() - INTERVAL '7 days'
                        ORDER BY score DESC, created_at DESC LIMIT 200;
                    """)
                    events = [{"clerk_id": r[0], "ip": r[1], "device_id": r[2] or "",
                               "score": r[3], "tier": r[4], "reasons": r[5], "path": r[6],
                               "at": r[7].isoformat() if r[7] else None} for r in cur.fetchall()]
                    cur.execute("""
                        SELECT kind, identifier, reason, score, created_at, expires_at
                        FROM risk_denylist ORDER BY created_at DESC LIMIT 200;
                    """)
                    denylist = [{"kind": r[0], "identifier": r[1], "reason": r[2],
                                 "score": r[3], "created_at": r[4].isoformat() if r[4] else None,
                                 "expires_at": r[5].isoformat() if r[5] else None}
                                for r in cur.fetchall()]
                    # The account-sharing view: one piece of hardware, several accounts.
                    cur.execute("""
                        SELECT device_id, COUNT(DISTINCT clerk_id) AS n,
                               ARRAY_AGG(DISTINCT clerk_id), MAX(last_seen_at)
                        FROM device_profiles GROUP BY device_id
                        HAVING COUNT(DISTINCT clerk_id) > 1
                        ORDER BY n DESC LIMIT 100;
                    """)
                    shared = [{"device_id": r[0], "accounts": r[1], "clerk_ids": r[2],
                               "last_seen": r[3].isoformat() if r[3] else None}
                              for r in cur.fetchall()]
                db_pool.putconn(conn)
                self.send_json({"events": events, "denylist": denylist,
                                "shared_devices": shared})
            except Exception as e:
                log.error(f"Database error in GET /api/admin/risk: {e}")
                self.send_json({"error": str(e)}, 500)
            return

        else:
            # A person who follows a stale or mistyped link gets a page with a way home,
            # not a raw JSON blob. API and machine callers keep the JSON shape they parse.
            wants_html = "text/html" in (self.headers.get("Accept") or "")
            if wants_html and not path.startswith(("/api/", "/v1")):
                self.send_html(NOT_FOUND_HTML, status=404)
            else:
                self.send_json({"error": "Endpoint not found"}, 404)

    def _do_POST(self):
        client_ip = self.get_client_ip()
        parsed_path = urllib.parse.urlparse(self.path)
        path = parsed_path.path

        self._key_identity = None
        self._me_body_patch = None
        if path == "/v1/me" or path.startswith("/v1/me/"):
            path = self.v1_me_route(
                "POST", path, _strip_nuls(urllib.parse.parse_qs(parsed_path.query)))
            if not path:
                return

        if path == "/unsubscribe":
            # RFC 8058 one-click: the mail client POSTs here with the same query string the link
            # carries, body "List-Unsubscribe=One-Click", and expects no further confirmation.
            query = _strip_nuls(urllib.parse.parse_qs(parsed_path.query))
            self._handle_unsubscribe(query.get("email", [""])[0], query.get("scope", [""])[0],
                                     query.get("token", [""])[0])
            return

        # Remote MCP POST message delivery: POST /mcp/messages?sessionId=<session_id>
        if path in ("/mcp/messages", "/v1/mcp/messages"):
            import mcp_transport
            query = _strip_nuls(urllib.parse.parse_qs(parsed_path.query))
            session_id = query.get("sessionId", [""])[0]
            msg = self.parse_body_json()
            ok, status, text = mcp_transport.handle_post_message(session_id, msg)
            if not ok:
                self.send_error_json(status, text)
                return
            self.send_response(status)
            self.send_cors_headers()
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.end_headers()
            self.wfile.write(b'{"status":"accepted"}')
            return

        # Remote MCP direct Streamable HTTP: POST /mcp or POST /v1/mcp
        if path in ("/mcp", "/v1/mcp"):
            import mcp_transport
            from guaq_client import Guaq
            query = _strip_nuls(urllib.parse.parse_qs(parsed_path.query))
            auth_key = self.mcp_bearer(path, query)
            if not auth_key:
                return
            msg = self.parse_body_json()
            port = getattr(self.server, "server_port", 8050)
            client = Guaq(auth_key, f"http://127.0.0.1:{port}")
            res = mcp_transport.handle_direct_http_mcp(client, msg)
            if res is None:
                # Only notifications or responses in the body: 202 Accepted, no body.
                self.send_response(202)
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            self.send_json(res)
            return

        # Public OAuth 2.0 endpoints: dynamic client registration, token, revoke, consent.
        if path in ("/oauth/register", "/v1/oauth/register"):
            import oauth_flow
            body = self.parse_body_json()
            body = body if isinstance(body, dict) else {}
            if not oauth_flow.registration_allowed(client_ip, body.get("redirect_uris")):
                self.send_json({"error": "too_many_requests",
                                "error_description": "Too many client registrations from this address. Try again later."},
                               status=429)
                return
            try:
                out = oauth_flow.register_client(body)
            except ValueError as e:
                code = "invalid_redirect_uri" if "redirect_uris" in str(e) else "invalid_client_metadata"
                self.send_json({"error": code, "error_description": str(e)}, status=400)
                return
            self.send_json(out, status=201)
            return

        if path in ("/oauth/userinfo", "/v1/oauth/userinfo"):
            self._oauth_userinfo()
            return

        if path in ("/oauth/revoke", "/v1/oauth/revoke"):
            import oauth_flow
            body = self.parse_body_json()
            if not body:
                raw = (getattr(self, "_raw_body", b"") or b"").decode("utf-8", "replace")
                body = {k: v[0] for k, v in urllib.parse.parse_qs(raw).items()}
            oauth_flow.revoke_oauth_token((body.get("token") or "").strip())
            self.send_json({})     # RFC 7009: 200 whether or not the token was live
            return

        if path in ("/oauth/token", "/v1/oauth/token"):
            import oauth_flow
            body = self.parse_body_json()
            if not body:
                raw = (getattr(self, "_raw_body", b"") or b"").decode("utf-8", "replace")
                form = urllib.parse.parse_qs(raw)
                body = {k: v[0] for k, v in form.items()}
            client_id = (body.get("client_id") or "").strip()
            client_secret = (body.get("client_secret") or "").strip()
            basic = (self.headers.get("Authorization") or "").strip()
            if basic[:6].lower() == "basic ":
                # client_secret_basic (RFC 6749 2.3.1): form-urlencoded id:secret in base64.
                try:
                    pair = base64.b64decode(basic[6:].strip()).decode("utf-8")
                    bid, _, bsecret = pair.partition(":")
                    client_id = client_id or urllib.parse.unquote_plus(bid)
                    client_secret = urllib.parse.unquote_plus(bsecret)
                except (ValueError, UnicodeDecodeError):
                    self.send_json({"error": "invalid_client"}, status=401)
                    return
            if not oauth_flow.check_client_secret(client_id, client_secret):
                self.send_json({"error": "invalid_client",
                                "error_description": "Client authentication failed."}, status=401)
                return
            try:
                if (body.get("grant_type") or "") == "refresh_token":
                    tokens = oauth_flow.refresh_access_token((body.get("refresh_token") or "").strip(), client_id)
                else:
                    tokens = oauth_flow.exchange_auth_code(
                        (body.get("code") or "").strip(), client_id,
                        (body.get("redirect_uri") or "").strip(),
                        (body.get("code_verifier") or "").strip())
                self.send_json(tokens)
            except ValueError as e:
                self.send_json({"error": "invalid_grant", "error_description": str(e)}, status=400)
            return

        # Public OAuth 2.0 User Consent: POST /oauth/authorize. Called by the consent page's
        # script with the signed-in user's Clerk session token; answers JSON {redirect}.
        if path in ("/oauth/authorize", "/v1/oauth/authorize"):
            import oauth_flow
            body = self.parse_body_json()
            if not body:
                raw = (getattr(self, "_raw_body", b"") or b"").decode("utf-8", "replace")
                form = urllib.parse.parse_qs(raw)
                body = {k: v[0] for k, v in form.items()}
            g = lambda k, d="": str(body.get(k) or d).strip()   # noqa: E731
            client_id, redirect_uri, state = g("client_id"), g("redirect_uri"), g("state")
            scope = g("scope", oauth_flow.DEFAULT_SCOPE)
            if not client_id or not oauth_flow.check_redirect_uri(client_id, redirect_uri):
                self.send_json({"error": "invalid_request",
                                "error_description": "Unknown client or return address."}, status=400)
                return
            challenge, method = g("code_challenge"), g("code_challenge_method", "S256")
            if oauth_flow.pkce_required(client_id, redirect_uri) and (not challenge or method != "S256"):
                self.send_json({"error": "invalid_request",
                                "error_description": "PKCE S256 code_challenge is required."}, status=400)
                return
            # Only a verified identity may approve. resolve_clerk_id answers the anonymous
            # "dev_admin" for a caller with no verifiable session; outside local dev that is
            # nobody, and issuing it a token would be handing out a real account's access.
            clerk_id = self.resolve_clerk_id("")
            if not clerk_id or (clerk_id == "dev_admin" and not ENABLE_DEV_BYPASS):
                self.send_json({"error": "login_required",
                                "error_description": "Sign in to Employed to authorize this application."},
                               status=401)
                return
            sep = "&" if "?" in redirect_uri else "?"
            if body.get("authorized") in ("1", "true", True):
                code = oauth_flow.issue_auth_code(clerk_id, client_id, redirect_uri, scope,
                                                  challenge, method, g("resource"))
                loc = f"{redirect_uri}{sep}code={urllib.parse.quote(code)}&state={urllib.parse.quote(state)}"
            else:
                loc = f"{redirect_uri}{sep}error=access_denied&state={urllib.parse.quote(state)}"
            if "application/json" in (self.headers.get("Accept") or ""):
                self.send_json({"redirect": loc})
                return
            self.send_response(302)
            self.send_header("Location", loc)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return

        # Every webhook we receive is signed, arrives from the vendor's own
        # infrastructure rather than from a user, and is retried on any non-2xx. None of
        # our abuse controls can say anything useful about such a request, and all of
        # them can do harm:
        #
        #   * the flat 15/min sensitive limiter is per-IP, and a vendor posts every
        #     event in a burst from a small pool of addresses - a busy minute would 429
        #     real payment events;
        #   * risk_gate scores browser signals (a device fingerprint, UI events) that a
        #     server-to-server POST has none of, and additionally penalises datacentre
        #     IPs, which is the only kind a webhook ever comes from.
        #
        # The signature is the authentication here, and it is checked in the handler. A
        # dropped upgrade means a customer paid and got nothing, so this is the one path
        # where a false positive is worse than a false negative.
        #
        # Clerk's was already exempt from the risk gate; Dodo's was not, and was subject
        # to the rate limiter too.
        is_signed_webhook = path in ("/api/webhooks/clerk", "/webhook/clerk", "/api/webhooks/dodo",
                                     "/webhook/dodo", "/api/webhooks/resend", "/webhook/resend",
                                     "/api/webhooks/posthog", "/webhook/posthog",
                                     "/api/webhooks/telegram")

        if not is_signed_webhook and is_rate_limited(client_ip, MAX_SENSITIVE_PER_MINUTE):
            self.send_json({"error": "Too Many Requests", "message": "Rate limit exceeded. Please wait 60 seconds."}, status=429)
            return

        # Checked BEFORE reading: parse_body_json read Content-Length bytes with no cap,
        # so ten concurrent 100 MB POSTs (Cloudflare's own ceiling) exhausted the 1.5 GB
        # container. A résumé upload is base64 (≈4/3 of a 15 MB file); nothing else sends
        # more than a few KB.
        try:
            _declared = int(self.headers.get("Content-Length", 0) or 0)
        except ValueError:
            _declared = -1
        _limit = 21 * 1024 * 1024 if path in ("/api/onboarding/import-resume", "/api/intel/syllabus/parse") else 1024 * 1024
        if _declared < 0 or _declared > _limit:
            self.send_json({"error": "Request body too large."}, status=413)
            return

        if path == "/admin/login":
            self._raw_body = self.rfile.read(_declared)
            body = {}
        else:
            body = self.parse_body_json()
        if self._me_body_patch:
            try:
                body = self._me_body_patch(body)
            except ValueError as e:
                self.send_json({"error": str(e)}, status=400)
                return

        if not is_signed_webhook and not self._key_identity and not self.risk_gate(path):
            return

        if path == "/api/employers":
            self._employer_request(path, body, write=True)
            return

        # 0. Admin sign-in. A form POST, not JSON - it is submitted by a plain <form> so
        # that the console stays reachable with JavaScript broken, which is a state the
        # ops console specifically needs to survive. Rate-limited by the sensitive-route
        # limiter above (15/min) like every other credential-taking endpoint.
        if path == "/admin/login":
            if admin_login_locked(client_ip):
                log.warning("admin login refused (locked out) from %s", client_ip)
                self.send_html(ADMIN_LOGIN_HTML.replace(
                    "<!--ERR-->",
                    '<p class="err" role="alert">Too many attempts. Try again in 15 minutes.</p>'
                ), status=429)
                return
            raw = (getattr(self, "_raw_body", b"") or b"").decode("utf-8", "replace")
            form = urllib.parse.parse_qs(raw)
            email = (form.get("email", [""])[0] or "").strip()
            password = form.get("password", [""])[0] or ""
            ok = (email.lower() == (ADMIN_EMAIL or "").strip().lower()
                  and hmac.compare_digest(
                      admin_password_hash(password),
                      ADMIN_PASSWORD_HASH))
            if not ok:
                # Same message for a wrong address and a wrong password: which of the two
                # was right is not something an unauthenticated caller gets to learn.
                log.warning("admin login failed from %s", self.get_client_ip())
                record_admin_failure(client_ip)
                self.send_html(ADMIN_LOGIN_HTML.replace(
                    "<!--ERR-->",
                    '<p class="err" role="alert">That email and password did not match.</p>'
                ), status=401)
                return
            log.info("admin login succeeded from %s", self.get_client_ip())
            self.send_response(303)
            self.send_header("Location", "/admin")
            self.send_header("Set-Cookie",
                             self.admin_cookie_header(issue_admin_session()))
            self.send_header("Content-Length", "0")
            self.end_headers()
            return

        # 0b. Resume import - pre-fills onboarding fields from an uploaded resume or a
        # public Google Doc link. Regex/dictionary extraction only (resume_parser.py),
        # no AI - see docs/resume_import_feasibility.md. The client treats every
        # returned field as a PRE-FILL, never a silent answer (still shows the step).
        if path == "/api/onboarding/import-resume":
            # Parsing a PDF/DOCX is the most CPU-expensive thing a request can make this
            # server do; it was open to anyone. The wizard only ever calls it signed in.
            if self.refuse_anonymous_write(
                    self.resolve_clerk_id(body.get("clerk_id", "dev_admin"))):
                return
            try:
                if body.get("google_doc_url"):
                    text = resume_parser.fetch_google_doc_text(body["google_doc_url"])
                else:
                    filename = body.get("filename", "")
                    data_b64 = body.get("data_base64", "")
                    if not filename or not data_b64:
                        self.send_json({"error": "No file provided."}, status=400)
                        return
                    data = base64.b64decode(data_b64)
                    text = resume_parser.extract_text(data, filename)
                fields = resume_parser.parse_profile_fields(text)
                self.send_json({"fields": fields})
            except ValueError as e:
                self.send_json({"error": str(e)}, status=400)
            except Exception as e:
                log.error(f"Error in /api/onboarding/import-resume: {e}")
                self.send_json({"error": "Could not read that resume."}, status=400)
            return

        # 1. Onboarding Completion API
        if path == "/api/admin/referral-paid":
            # Admin marks one referral reward as paid out. Notifies the referrer in the app,
            # by email and by Telegram. Only the first mark writes; repeats change nothing.
            if not self.require_admin_auth():
                return
            reward_id = body.get("id")
            if not str(reward_id).isdigit():
                self.send_json({"error": "A referral reward id is required."}, 400)
                return
            clerk = None
            conn = db_pool.getconn()
            try:
                with conn.cursor() as cur:
                    cur.execute("""
                        UPDATE referral_rewards SET paid_at = NOW(), paid_by = %s
                        WHERE id = %s AND paid_at IS NULL
                        RETURNING referrer_user_id, reward_currency, reward_amount_minor;
                    """, (getattr(self, "admin_email", "admin"), int(reward_id)))
                    row = cur.fetchone()
                    if not row:
                        conn.commit()
                        self.send_json({"success": True, "already_paid": True}, 200)
                        return
                    cur.execute("SELECT clerk_id FROM users WHERE id = %s;", (row[0],))
                    clerk_row = cur.fetchone()
                    amount = referral_payouts.amount_text(row[1], row[2])
                    contact = user_notify.contact_for(cur, row[0])
                    if clerk_row:
                        clerk = clerk_row[0]
                        company_alerts.add_notice(
                            cur, clerk, "referral", "Referral payout sent",
                            f"We have paid you {amount} for a friend who subscribed.", "")
                conn.commit()
            finally:
                db_pool.putconn(conn)
            if clerk:
                user_notify.deliver(contact[0], contact[1], "Referral payout sent",
                                    f"We have paid you {amount} for a friend who subscribed.")
            self.send_json({"success": True, "already_paid": False}, 200)
            return
        if path == "/api/user/export-data":
            # Not destructive, so no DELETE confirmation - just bundle and email what's there.
            clerk_id = self.resolve_clerk_id(body.get("clerk_id", "dev_admin"))
            if self.refuse_anonymous_write(clerk_id):
                return
            conn = db_pool.getconn()
            try:
                with conn.cursor() as cur:
                    row = canonical_user(cur, clerk_id)
                    if not row:
                        self.send_json({"error": "Complete onboarding first."}, 400)
                        return
                    user_id = row[0]
                    cur.execute("SELECT email FROM users WHERE id = %s;", (user_id,))
                    email_row = cur.fetchone()
                    data = data_export.collect(cur, user_id, clerk_id)
            finally:
                db_pool.putconn(conn)
            to_email = (email_row or [""])[0] or ""
            if not to_email:
                self.send_json({"error": "No email on file to send the export to."}, 400)
                return
            try:
                data_export.send(to_email, data_export.build_zip(data))
            except Exception as e:
                log.warning("data export email failed for %s: %s", clerk_id, e)
                self.send_json({"error": "Could not send the export email. Try again, or write to "
                                         + SUPPORT_EMAIL + "."}, 502)
                return
            self.send_json({"success": True}, 200)
            return
        if path == "/api/user/delete-account":
            # Deletion is irreversible, so it needs an explicit DELETE confirmation in the body.
            clerk_id = self.resolve_clerk_id(body.get("clerk_id", "dev_admin"))
            if self.refuse_anonymous_write(clerk_id):
                return
            if str(body.get("confirm", "")).strip() != "DELETE":
                self.send_json({"error": "Type DELETE to confirm."}, 400)
                return
            conn = db_pool.getconn()
            try:
                with conn.cursor() as cur:
                    row = canonical_user(cur, clerk_id)
                    if not row:
                        self.send_json({"success": True, "already_gone": True}, 200)
                        return
                    user_id = row[0]
                    # Account deletion: cancel any live subscription first. If Dodo refuses, stop:
                    # deleting the account must never leave someone billed.
                    cur.execute("SELECT dodo_subscription_id, COALESCE(plan_tier, 'free') "
                                "FROM users WHERE id = %s;", (user_id,))
                    sub_id, tier = cur.fetchone()
                    if sub_id and tier in ("pro", "ultimate"):
                        try:
                            dodo_payments.cancel_subscription(sub_id, "Account deleted by the user")
                        except Exception as e:
                            log.warning("account delete: could not cancel %s: %s", sub_id, e)
                            self.send_json({"error": "We could not cancel your subscription, so your "
                                                     "account is still active. Try again, or write to "
                                                     + SUPPORT_EMAIL + "."}, 502)
                            return
                    account_deletion.tombstone(cur, user_id, clerk_id)
                    conn.commit()
            finally:
                db_pool.putconn(conn)
            # The Clerk user goes last, after the local tombstone commits. If Clerk refuses, the
            # local account is already gone and the user is told so support can finish it.
            clerk_deleted = account_deletion.delete_clerk_user(clerk_id)
            posthog_erased = account_deletion.erase_posthog_person(clerk_id)
            self.send_json({"success": True, "clerk_deleted": clerk_deleted,
                            "posthog_erased": posthog_erased}, 200)
            return
        if path == "/api/user/notification-prefs":
            clerk_id = self.resolve_clerk_id(body.get("clerk_id", "dev_admin"))
            if self.refuse_anonymous_write(clerk_id):
                return
            channel, category = str(body.get("channel", "")), str(body.get("category", ""))
            if channel not in notification_prefs.CHANNELS or category not in notification_prefs.CATEGORIES:
                self.send_json({"error": "Unknown channel or category."}, 400)
                return
            conn = db_pool.getconn()
            try:
                with conn.cursor() as cur:
                    row = canonical_user(cur, clerk_id)
                    if not row:
                        self.send_json({"error": "Complete onboarding first."}, 400)
                        return
                    cur.execute("SELECT email FROM users WHERE id = %s;", (row[0],))
                    email = (cur.fetchone() or [""])[0] or ""
                    notification_prefs.set_enabled(cur, row[1], channel, category,
                                                   bool(body.get("enabled", True)), email=email)
                conn.commit()
                with conn.cursor() as cur:
                    prefs = notification_prefs.all_prefs(cur, row[1], email=email)
                self.send_json({"success": True, "prefs": prefs}, 200)
            finally:
                db_pool.putconn(conn)
            return
        if path == "/api/intel/coverage-status":
            # Where each of this seat's coverage requests stands: queued / searching / found board /
            # live with N roles / no public board (coverage_worker.py moves them along).
            clerk_id = self.resolve_clerk_id(body.get("clerk_id", "dev_admin"))
            conn = db_pool.getconn()
            try:
                role, seat_ent, _ended = self.intel_gate(conn, clerk_id)
                if role is None:
                    self.send_json(INTEL_FORBIDDEN, 403)
                    return
                self.send_json(coverage_requests.my_requests(conn, clerk_id, (body.get("names") or [])[:500]), 200)
            finally:
                db_pool.putconn(conn)
            return
        if path == "/api/intel/coverage-request":
            # "Request coverage" for names portfolio mode could not find (coverage_requests.py).
            clerk_id = self.resolve_clerk_id(body.get("clerk_id", "dev_admin"))
            if self.refuse_anonymous_write(clerk_id):
                return
            conn = db_pool.getconn()
            try:
                role, seat_ent, _ended = self.intel_gate(conn, clerk_id)
                if role is None:
                    self.send_json(INTEL_FORBIDDEN, 403)
                    return
                seat = None if clerk_id in SYNTHETIC_IDENTITIES else org_membership(conn, clerk_id)
                try:
                    res = coverage_requests.record(
                        conn, clerk_id, body.get("names") or [], org_key=(seat or {}).get("org_key"),
                        persona=str(body.get("persona") or "")[:12] or None, note=body.get("note"))
                except ValueError as e:
                    self.send_json({"error": str(e)}, 400)
                    return
                self.send_json(res, 200)
            finally:
                db_pool.putconn(conn)
            return
        if path.startswith("/api/intel/lm_") and path[len("/api/intel/"):] in ("lm_portfolio", "lm_resolve",
                                                                               "lm_portfolio_skills", "lm_radar"):
            # Long portfolios do not fit a query string: the same read with the names in the body.
            clerk_id = self.resolve_clerk_id(body.get("clerk_id", "dev_admin"))
            conn = db_pool.getconn()
            try:
                role, seat_ent, ended = self.intel_gate(conn, clerk_id)
                if role is None:
                    if ended:
                        self.send_json({"error": "trial_ended", "message": orgs.TRIAL_ENDED_MESSAGE,
                                        "upgrade_required": True}, status=403)
                    else:
                        self.send_json(INTEL_FORBIDDEN, 403)
                    return
                sub = path[len("/api/intel/"):]
                q = {str(k): [str(x) for x in (v if isinstance(v, list) else [v])]
                     for k, v in (body.get("params") or {}).items() if v not in (None, "")}
                names = body.get("companies") or []
                if isinstance(names, str):
                    names = names.splitlines()
                q["companies_nl"] = ["\n".join(str(n) for n in names[:500])]
                # Same audience gate and trial cap as the GET route: without them any seat
                # could reach another workspace's portfolio endpoints by POSTing to them.
                q, refused = self.intel_seat_checks(seat_ent, sub, q)
                if refused:
                    self.send_json(refused[1], status=refused[0])
                    return
                status, payload = intel_cached(conn, sub, q)
                self.send_json(payload, status=status)
            finally:
                db_pool.putconn(conn)
            return
        if path == "/api/admin/coverage-requests":
            if not self.require_admin_auth():
                return
            conn = db_pool.getconn()
            try:
                try:
                    self.send_json(coverage_requests.set_status(conn, str(body.get("name") or ""),
                                                                str(body.get("status") or "")), 200)
                except ValueError as e:
                    self.send_json({"error": str(e)}, 400)
                except LookupError as e:
                    self.send_json({"error": str(e).strip("'\"")}, 404)
            finally:
                db_pool.putconn(conn)
            return
        if path == "/api/intel/syllabus/parse":
            clerk_id = self.resolve_clerk_id(body.get("clerk_id", "dev_admin"))
            if self.refuse_anonymous_write(clerk_id):
                return
            conn = db_pool.getconn()
            try:
                role, _seat, _trial = self.intel_gate(conn, clerk_id)
            finally:
                db_pool.putconn(conn)
            if role is None:
                if _trial:
                    self.send_json({"error": "trial_ended", "message": orgs.TRIAL_ENDED_MESSAGE,
                                    "upgrade_required": True}, status=403)
                else:
                    self.send_json(INTEL_FORBIDDEN, 403)
                return
            # University workspace only: the same audience rule as the lm_programme* endpoints.
            _q, _refused = self.intel_seat_checks(_seat, "lm_programmes", {})
            if _refused:
                self.send_json(_refused[1], status=_refused[0])
                return
            try:
                _fname, _data = decode_syllabus_upload(body)
            except ValueError as e:
                self.send_json({"error": str(e)}, 400)
                return
            _digest = hashlib.sha256(_data).hexdigest()
            _hit = syllabus_cache_get(clerk_id, _digest)
            if _hit is not None:
                _hit["cached"] = True
                self.send_json(_hit, 200, cache_control="no-store")
                return
            if syllabus_rate_limited(clerk_id):
                self.send_json({"error": "rate_limited", "message": "Too many uploads. Wait a few minutes and try again."}, 429)
                return
            if not SYLLABUS_SLOTS.acquire(blocking=False):
                self.send_json(dict(_INTEL_BUSY, message="Other documents are being read. Retry in a few seconds."), 503)
                return
            try:
                result = parse_syllabus_upload(body, (_fname, _data))
                syllabus_cache_put(clerk_id, _digest, result)
            except ValueError as e:
                self.send_json({"error": str(e)}, 400)
                return
            except Exception as e:
                log.warning("syllabus parse failed: %s", type(e).__name__)
                self.send_json({"error": "Could not read that document. Try a PDF with selectable text, or DOCX."}, 400)
                return
            finally:
                SYLLABUS_SLOTS.release()
            self.send_json(result, 200, cache_control="no-store")
            return
        if path == "/api/intel/settings":
            clerk_id = self.resolve_clerk_id(body.get("clerk_id", "dev_admin"))
            if self.refuse_anonymous_write(clerk_id):
                return
            query = _strip_nuls(urllib.parse.parse_qs(parsed_path.query))
            conn = db_pool.getconn()
            try:
                if self.intel_gate(conn, clerk_id, query.get("org", [None])[0],
                                   query.get("workspace", [None])[0])[0] is None:
                    self.send_json(INTEL_FORBIDDEN, 403)
                    return
                import intel as _intel
                try:
                    saved = _intel.save_settings(conn, clerk_id, body.get("settings"))
                except ValueError as e:
                    self.send_json({"error": str(e)}, 400)
                    return
                self.send_json({"settings": saved}, 200)
            finally:
                db_pool.putconn(conn)
            return
        if path == "/api/user/feed-layout":
            clerk_id = self.resolve_clerk_id(body.get("clerk_id", "dev_admin"))
            if self.refuse_anonymous_write(clerk_id):
                return
            layout = body.get("layout")
            size = body.get("page_size")
            if layout not in ("scroll", "pages") or size not in (25, 50, 100, 200):
                self.send_json({"error": "layout must be scroll or pages; page_size 25, 50, 100 or 200."}, 400)
                return
            conn = db_pool.getconn()
            try:
                with conn.cursor() as cur:
                    row = canonical_user(cur, clerk_id)
                    if not row:
                        self.send_json({"error": "Complete onboarding first."}, 400)
                        return
                    cur.execute("INSERT INTO user_preferences (user_id, feed_layout, feed_page_size) "
                                "VALUES (%s, %s, %s) ON CONFLICT (user_id) DO UPDATE SET "
                                "feed_layout = EXCLUDED.feed_layout, feed_page_size = EXCLUDED.feed_page_size;",
                                (row[0], layout, size))
                conn.commit()
                self.send_json({"success": True, "layout": layout, "page_size": size}, 200)
            finally:
                db_pool.putconn(conn)
            return
        if path == "/api/user/referral-code":
            # Lets a user pick the code in their referral link. The old code stops working, so the
            # people already attached to it are moved to the new one in the same transaction.
            clerk_id = self.resolve_clerk_id(body.get("clerk_id", "dev_admin"))
            if self.refuse_anonymous_write(clerk_id):
                return
            code, err = referral_payouts.validate_code(body.get("code"))
            if err:
                self.send_json({"error": err}, 400)
                return
            conn = db_pool.getconn()
            try:
                with conn.cursor() as cur:
                    row = canonical_user(cur, clerk_id)
                    if not row:
                        self.send_json({"error": "Complete onboarding first."}, 400)
                        return
                    cur.execute("SELECT referral_code FROM users WHERE id = %s;", (row[0],))
                    old = (cur.fetchone() or [None])[0]
                    cur.execute("SELECT 1 FROM users WHERE referral_code = %s AND id <> %s;", (code, row[0]))
                    if cur.fetchone():
                        self.send_json({"error": "That code is already taken. Pick another."}, 409)
                        return
                    cur.execute("UPDATE users SET referral_code = %s WHERE id = %s;", (code, row[0]))
                    if old and old != code:
                        cur.execute("UPDATE users SET referred_by_code = %s WHERE referred_by_code = %s;", (code, old))
                        cur.execute("UPDATE referral_rewards SET referral_code = %s WHERE referral_code = %s;", (code, old))
                conn.commit()
                self.send_json({"success": True, "referral_code": code}, 200)
            except psycopg2.errors.UniqueViolation:
                conn.rollback()
                self.send_json({"error": "That code is already taken. Pick another."}, 409)
            finally:
                db_pool.putconn(conn)
            return
        if path == "/api/user/payout":
            clerk_id = self.resolve_clerk_id(body.get("clerk_id", "dev_admin"))
            if self.refuse_anonymous_write(clerk_id):
                return
            record, err = referral_payouts.validate(body)
            if err:
                self.send_json({"error": err}, 400)
                return
            conn = db_pool.getconn()
            try:
                with conn.cursor() as cur:
                    row = canonical_user(cur, clerk_id)
                    if not row:
                        self.send_json({"error": "Complete onboarding first."}, 400)
                        return
                    cols = ["country", "method", "currency", "upi_id", "paypal_email", "account_holder",
                            "bank_name", "swift_bic", "iban", "account_number", "routing", "bank_country"]
                    try:
                        sealed = referral_payouts.seal_record(record)
                    except RuntimeError:
                        # No SECRETS_ENC_KEY: refuse rather than keep bank details in plaintext.
                        self.send_json({"error": "Payout details cannot be stored right now. "
                                                 "Please try again later."}, 503)
                        return
                    vals = [sealed.get(c, "") or None for c in cols]
                    cur.execute(
                        "INSERT INTO referral_payout_details (user_id, " + ", ".join(cols) + ", updated_at) "
                        "VALUES (%s, " + ", ".join(["%s"] * len(cols)) + ", NOW()) "
                        "ON CONFLICT (user_id) DO UPDATE SET " +
                        ", ".join(f"{c} = EXCLUDED.{c}" for c in cols) + ", updated_at = NOW();",
                        [row[0]] + vals)
                conn.commit()
                self.send_json({"success": True, "payout": referral_payouts.mask(record)}, 200)
            finally:
                db_pool.putconn(conn)
            return
        if path == "/api/user/onboarding":
            clerk_id = self.resolve_clerk_id(body.get("clerk_id", "dev_admin"))
            if self.refuse_anonymous_write(clerk_id):
                return
            status_val = body.get("status", "Student")
            college = body.get("college", "")
            branch = body.get("branch", "")
            cgpa = body.get("cgpa", 7.5)
            exp = body.get("exp", [0, 3])
            skills = body.get("skills", [])
            fields = body.get("fields", [])
            cities = body.get("cities", [])
            modes = body.get("modes", [])
            kinds = body.get("kinds", [])
            pay = body.get("pay", [0, 1000])
            education_level = (body.get("education") or "").strip().lower() or None
            # Deliberately NOT fed into education_reqs_allowed(): a final-year student
            # still applies to degree-required roles. It records where they are, not
            # what they qualify for.
            education_status = (body.get("education_status") or "").strip().lower()
            if education_status not in ("pursuing", "completed"):
                education_status = None

            # --- rebuilt onboarding axes ---------------------------------------------
            # Validated here, at the trust boundary. `categories` in particular becomes a
            # SQL LIKE prefix later, so anything not in the tree is dropped rather than
            # stored and reasoned about downstream.
            stage = (body.get("stage") or "").strip().lower()
            if stage not in ("in_college", "professional"):
                stage = "in_college" if status_val == "Student" else "professional"
            field_of_study = (body.get("field_of_study") or "").strip()[:120] or None
            categories = [c for c in (body.get("categories") or [])
                          if isinstance(c, str) and c in taxonomy.CATEGORY_INDEX]
            work_auth_raw = body.get("work_auth") or {}
            work_auth = {}
            if isinstance(work_auth_raw, dict):
                for code, statuses in list(work_auth_raw.items())[:40]:
                    code = str(code).strip().lower()
                    if code not in taxonomy.COUNTRY_TO_SCOPE:
                        continue
                    keep = [s for s in (statuses or [])
                            if isinstance(s, str) and s in taxonomy.VISA_LABEL]
                    if keep:
                        work_auth[code] = keep
            location_countries = [c for c in (body.get("location_countries") or [])
                                  if isinstance(c, str)
                                  and c.lower() in taxonomy.COUNTRY_TO_SCOPE][:40]
            _valid_emp = {v for v, _l, _g in taxonomy.EMPLOYMENT_TYPES}
            employment_types = [e for e in (body.get("employment_types") or [])
                                if isinstance(e, str) and e in _valid_emp]
            # Validated against the server's own list, never trusted as sent: this
            # value reaches a SQL filter, and an unknown route would silently widen the
            # feed rather than narrow it.
            eligibility_routes = [r for r in (body.get("routes") or [])
                                  if r in ELIGIBILITY_ROUTES]
            leadership_track = (body.get("leadership_track") or "").strip().lower()
            if leadership_track not in ("ic", "manager"):
                leadership_track = None
            # The wizard now autosaves this same payload after every step (not just at
            # the end) so a browser-back or an abandoned tab doesn't lose progress -
            # but every prior write to this endpoint unconditionally set
            # onboarding_completed=TRUE, which would have marked someone "done" after
            # answering just their first question. Defaults True so any OLD cached
            # client (or another caller) that never sends this field keeps the
            # original behavior; only the wizard's own mid-flight autosave explicitly
            # sends False.
            onboarding_completed = bool(body.get("completed", True))
            try:
                grad_month = int(body.get("grad_month") or 0) or None
                if grad_month is not None and not (1 <= grad_month <= 12):
                    grad_month = None
            except (TypeError, ValueError):
                grad_month = None
            try:
                grad_year = int(body.get("grad_year") or 0) or None
                if grad_year is not None and not (2000 <= grad_year <= 2100):
                    grad_year = None
            except (TypeError, ValueError):
                grad_year = None
            ref_info = {"submitted": bool((body.get("referred_by_code") or "").strip())}
            # Bound before the branch: with no pool the old code skipped the assignment
            # and crashed on `if signup_notice` below, answering 500 - and before that it
            # claimed success for a write that never happened. 64 of those on 2026-11-05
            # while Postgres was down after a reboot.
            signup_notice = None
            if not db_pool:
                self.send_json({"error": "database unavailable", "unavailable": True}, 503)
                return

            try:
                if db_pool:
                    conn = db_pool.getconn()
                    with conn.cursor() as cur:
                        import uuid
                        # Try to get existing user first to not overwrite their existing code
                        cur.execute("SELECT id, referral_code, referred_by_code, created_at > NOW() - INTERVAL '24 hours', COALESCE(plan_tier, 'free') = 'free' AND NOT COALESCE(is_pro, FALSE) FROM users WHERE clerk_id = %s", (clerk_id,))
                        existing = cur.fetchone()
                        ref_code = existing[1] if existing and existing[1] else f"ref_{uuid.uuid4().hex[:8]}"

                        raw_referred_by = (body.get("referred_by_code") or "").strip()
                        ref_info = {"submitted": bool(raw_referred_by)}
                        referred_by = raw_referred_by.lower() if raw_referred_by else None
                        own_id = existing[0] if existing else None
                        already_referred = bool(existing and existing[2])
                        fresh_account = bool((not existing) or existing[3])
                        is_free = bool((not existing) or existing[4])

                        if raw_referred_by:
                            cur.execute("SELECT id FROM users WHERE LOWER(referral_code) = %s", (referred_by,))
                            referrer = cur.fetchone()
                            if not referrer:
                                ref_info.update({
                                    "status": "invalid_code",
                                    "message": f"Referral code '{raw_referred_by}' was not found. Please verify the code and try again."
                                })
                                referred_by = None
                            elif own_id and referrer[0] == own_id:
                                ref_info.update({
                                    "status": "self_referral",
                                    "message": "You cannot use your own referral code."
                                })
                                referred_by = None
                            elif already_referred:
                                ref_info.update({
                                    "status": "already_used",
                                    "message": "A referral code has already been applied to your account."
                                })
                                referred_by = None
                            elif not fresh_account or not is_free:
                                ref_info.update({
                                    "status": "account_too_old",
                                    "message": "Referral codes can only be applied to newly created accounts (within 24 hours of signup)."
                                })
                                referred_by = None
                            else:
                                ref_info.update({
                                    "status": "accepted",
                                    "message": "Referral code accepted! Thank you for joining through your friend."
                                })
                        else:
                            referred_by = None

                        # Captured here, not at checkout: onboarding is the one
                        # authenticated request almost every account makes, and it's
                        # what lets a referral reward months later be converted into
                        # the currency THIS person actually saw pricing in.
                        my_band = dodo_payments.resolve_price_band(self.client_country())
                        cur.execute(
                            """
                            INSERT INTO users (clerk_id, email, name, is_pro, referral_code, referred_by_code, price_band)
                            VALUES (%s, %s, %s, %s, %s, %s, %s)
                            ON CONFLICT (clerk_id) DO UPDATE SET
                                email = COALESCE(EXCLUDED.email, users.email),
                                name = COALESCE(EXCLUDED.name, users.name),
                                referred_by_code = COALESCE(users.referred_by_code, EXCLUDED.referred_by_code),
                                referral_code = COALESCE(users.referral_code, EXCLUDED.referral_code),
                                price_band = COALESCE(users.price_band, EXCLUDED.price_band)
                            RETURNING id, is_pro, referral_code;
                            """,
                            (clerk_id, body.get("email", "dev@local"), body.get("name", "User"), ENABLE_DEV_BYPASS, ref_code, referred_by, my_band)
                        )
                        user_id, is_pro, u_ref_code = cur.fetchone()

                        # Tell the referrer their friend signed up. The notice is written in this
                        # transaction; email and Telegram go out after the commit below.
                        signup_notice = None
                        if referred_by:
                            cur.execute("SELECT id, clerk_id FROM users WHERE referral_code = %s;", (referred_by,))
                            _rr = cur.fetchone()
                            if _rr:
                                company_alerts.add_notice(
                                    cur, _rr[1], "referral", "A friend signed up with your link",
                                    "They have joined. You'll be paid when they subscribe to Pro or Ultimate. "
                                    "Add your payout details on your profile so we can pay you.", "")
                                signup_notice = (_rr[1], user_notify.contact_for(cur, _rr[0]))

                        cur.execute(
                            """
                            INSERT INTO user_preferences (
                                user_id, status, college, branch, cgpa, exp_min, exp_max,
                                skills, fields, cities, modes, kinds, pay_min, pay_max,
                                education_level, education_status, stage, field_of_study,
                                grad_month, grad_year, categories, work_auth,
                                location_countries, employment_types, leadership_track,
                                eligibility_routes, onboarding_completed
                            )
                            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                                    %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                            ON CONFLICT (user_id) DO UPDATE SET
                                status = EXCLUDED.status,
                                college = EXCLUDED.college,
                                branch = EXCLUDED.branch,
                                cgpa = EXCLUDED.cgpa,
                                exp_min = EXCLUDED.exp_min,
                                exp_max = EXCLUDED.exp_max,
                                skills = EXCLUDED.skills,
                                fields = EXCLUDED.fields,
                                cities = EXCLUDED.cities,
                                modes = EXCLUDED.modes,
                                kinds = EXCLUDED.kinds,
                                education_level = EXCLUDED.education_level,
                                education_status = EXCLUDED.education_status,
                                pay_min = EXCLUDED.pay_min,
                                pay_max = EXCLUDED.pay_max,
                                stage = EXCLUDED.stage,
                                field_of_study = EXCLUDED.field_of_study,
                                grad_month = EXCLUDED.grad_month,
                                grad_year = EXCLUDED.grad_year,
                                categories = EXCLUDED.categories,
                                work_auth = EXCLUDED.work_auth,
                                location_countries = EXCLUDED.location_countries,
                                employment_types = EXCLUDED.employment_types,
                                leadership_track = EXCLUDED.leadership_track,
                                eligibility_routes = EXCLUDED.eligibility_routes,
                                onboarding_completed = EXCLUDED.onboarding_completed;
                            """,
                            (user_id, status_val, college, branch, cgpa, exp[0] if len(exp)>0 else 0, exp[1] if len(exp)>1 else 3,
                             skills, fields, cities, modes, kinds, pay[0] if len(pay)>0 else 0, pay[1] if len(pay)>1 else 1000,
                             education_level, education_status, stage, field_of_study,
                             grad_month, grad_year, categories,
                             # work_auth is jsonb (a country -> statuses map); the arrays
                             # beside it are text[] and take bare lists. Same distinction
                             # as tech_stack vs certifications on the jobs table.
                             psycopg2.extras.Json(work_auth),
                             location_countries, employment_types, leadership_track,
                             eligibility_routes, onboarding_completed)
                        )
                        record_preference_write(cur, user_id, "onboarding",
                                                self.get_client_ip(),
                                                self.headers.get("User-Agent", ""))
                        if onboarding_completed:  # completing onboarding is the notice-and-accept step
                            cur.execute("UPDATE users SET consent_version = %s, consent_at = NOW() "
                                        "WHERE id = %s AND consent_at IS NULL;",
                                        (PRIVACY_NOTICE_VERSION, user_id))
                        conn.commit()
                    db_pool.putconn(conn)
                if signup_notice:
                    user_notify.deliver(signup_notice[1][0], signup_notice[1][1],
                                        "A friend signed up with your link",
                                        "They have joined. You'll be paid when they subscribe to Pro or Ultimate.")
                self.send_json({"success": True, "message": "Onboarding completed successfully", "referral": ref_info})
            except Exception as e:
                log.error(f"Error in /api/user/onboarding: {e}")
                self.send_json({"error": str(e)}, 500)
            return

        # 2. User Profile Sync API
        elif path == "/api/user/profile":
            clerk_id = self.resolve_clerk_id(body.get("clerk_id", "dev_admin"))
            if self.refuse_anonymous_write(clerk_id):
                return
            # Display/contact only. Nothing authorises on users.email any more (see
            # verified_email); capped so it can't be used to store arbitrary blobs.
            email = str(body.get("email", "") or "")[:254]
            name = str(body.get("name", "User") or "User")[:200]
            # Scored against on every feed request - bounded so one account can't make
            # its own feed (and the shared worker) do unbounded tokenising.
            resume_text = str(body.get("resume_text", "") or "")[:50000]
            try:
                if db_pool:
                    conn = db_pool.getconn()
                    with conn.cursor() as cur:
                        import uuid
                        cur.execute("SELECT id, referral_code FROM users WHERE clerk_id = %s", (clerk_id,))
                        existing = cur.fetchone()
                        ref_code = existing[1] if existing and existing[1] else f"ref_{uuid.uuid4().hex[:8]}"

                        cur.execute(
                            """
                            INSERT INTO users (clerk_id, email, name, is_pro, referral_code, resume_text)
                            VALUES (%s, %s, %s, %s, %s, %s)
                            ON CONFLICT (clerk_id) DO UPDATE SET 
                                email = EXCLUDED.email, 
                                name = EXCLUDED.name,
                                resume_text = COALESCE(EXCLUDED.resume_text, users.resume_text)
                            RETURNING id, is_pro, referral_code;
                            """,
                            (clerk_id, email, name, ENABLE_DEV_BYPASS, ref_code, resume_text)
                        )
                        user_id, is_pro, u_ref_code = cur.fetchone()

                        # Check onboarding status
                        cur.execute("SELECT onboarding_completed FROM user_preferences WHERE user_id = %s;", (user_id,))
                        p_row = cur.fetchone()
                        ob_done = bool(p_row[0]) if p_row else False
                        conn.commit()

                        self.send_json({
                            "success": True, 
                            "user_id": user_id, 
                            "referral_code": u_ref_code,
                            "is_pro": is_pro or ENABLE_DEV_BYPASS,
                            "onboarding_completed": ob_done
                        })
                    db_pool.putconn(conn)
                else:
                    self.send_json({"success": True, "user_id": 1, "referral_code": ref_code, "is_pro": True, "onboarding_completed": True})
            except Exception as e:
                self.send_json({"error": str(e)}, 500)
            return

        # 2b. Telegram alert delivery settings.
        # `user_preferences` has carried telegram_chat_id / telegram_enabled since the
        # schema was written, telegram_bot.py is complete, and the upgrade sheet sells
        # "instant Telegram alerts" as a paid benefit - but there was no route and no UI,
        # so the columns were never populated and the promise was unkeepable.
        elif path == "/api/user/appeal":
            # Self-service, deliberately NOT behind require_admin_auth: a suspended
            # person's only way back is this, and gating it on admin auth would mean the
            # one control they can reach is one they're locked out of using. Scoped to
            # the caller's OWN account via resolve_clerk_id - verified session identity,
            # never a user_id the client could name to affect someone else's account.
            clerk_id = self.resolve_clerk_id(body.get("clerk_id", "dev_admin"))
            appeal_text = (body.get("appeal_text") or "").strip()
            if clerk_id == "dev_admin":
                self.send_json({"error": "Sign in to submit an appeal."}, 401)
                return
            if not appeal_text:
                self.send_json({"error": "Tell us why this suspension should be reviewed."}, 400)
                return
            if len(appeal_text) > 4000:
                appeal_text = appeal_text[:4000]
            conn = None
            try:
                conn = db_pool.getconn() if db_pool else None
                if not conn:
                    self.send_json({"error": "database unavailable"}, 503)
                    return
                with conn.cursor() as cur:
                    cur.execute("SELECT id, COALESCE(is_suspended, FALSE) FROM users "
                                "WHERE clerk_id = %s;", (clerk_id,))
                    row = cur.fetchone()
                if not row or not row[1]:
                    self.send_json({"error": "This account is not currently suspended."}, 400)
                    return
                result = admin_manage_user(conn, "submit_appeal", row[0],
                                           {"appeal_text": appeal_text})
                self.send_json({"submitted": True, "appeal_email": SUPPORT_EMAIL}
                               if result.get("success") else result,
                               200 if result.get("success") else 500)
            except Exception as e:
                log.warning(f"appeal submission failed for {clerk_id}: {e}")
                self.send_json({"error": str(e)}, 500)
            finally:
                if conn:
                    db_pool.putconn(conn)
            return

        elif path == "/api/events/apply":
            # One Apply click, with where it happened (apply_tracking.py). Sent with
            # fetch keepalive from doApply(), so it survives the tab switch the click
            # causes. Never fails the click: every error is a 204 with a log line.
            clerk_id = self.resolve_clerk_id(body.get("clerk_id", "dev_admin"))
            if clerk_id == "dev_admin" and not ENABLE_DEV_BYPASS:
                self.send_json({"recorded": False}, 200)
                return
            ev = apply_tracking.normalise(body)
            if not ev["job_id"]:
                self.send_json({"error": "job_id is required."}, 400)
                return
            conn = None
            try:
                conn = db_pool.getconn() if db_pool else None
                if not conn:
                    self.send_json({"recorded": False}, 200)
                    return
                with conn.cursor() as cur:
                    apply_tracking.record(cur, clerk_id, ev)
                conn.commit()
                analytics.capture("apply_recorded", clerk_id, job_id=ev["job_id"], surface=ev["surface"],
                                  section=ev["section"], band=ev["band"], rank=ev["rank"],
                                  exact_total=ev["exact_total"], feed_total=ev["feed_total"])
                self.send_json({"recorded": True})
            except Exception as e:
                if conn:
                    conn.rollback()
                log.warning(f"apply event not recorded for {clerk_id}: {e}")
                self.send_json({"recorded": False}, 200)
            finally:
                if conn:
                    db_pool.putconn(conn)
            return

        elif path == "/api/user/applications":
            # Upserts the tracked status for one job - used both for the automatic
            # "Apply -> mark as Applied" on every real apply-click, and for a manual
            # status update (with optional remarks) from the Saved tab. `history` is
            # appended to, never overwritten, so updating status a second time doesn't
            # erase what was written about the first one.
            clerk_id = self.resolve_clerk_id(body.get("clerk_id", "dev_admin"))
            if self.refuse_anonymous_write(clerk_id):
                return
            try:
                job_id = int(body.get("job_id"))
            except (TypeError, ValueError):
                self.send_json({"error": "job_id is required."}, 400)
                return
            status = (body.get("status") or "saved").strip().lower()
            if status not in APPLICATION_STATUSES:
                self.send_json({"error": "Unknown status."}, 400)
                return
            remarks = (body.get("remarks") or "").strip()[:4000] or None
            # Which control wrote this status (APPLICATION_SOURCES): the automatic row an
            # Apply click creates, the tracker's dropdown, the "why not" dialog, a Save
            # button. Kept on each history entry so "did they update the tracker after
            # applying" is answerable; unknown values are stored as "other".
            source = (body.get("source") or "other").strip().lower()[:24]
            if source not in APPLICATION_SOURCES:
                source = "other"
            try:
                conn = db_pool.getconn() if db_pool else None
                if not conn:
                    self.send_json({"error": "database unavailable"}, 503)
                    return
                with conn.cursor() as cur:
                    cur.execute("SELECT id FROM users WHERE clerk_id = %s;", (clerk_id,))
                    row = cur.fetchone()
                    if not row:
                        db_pool.putconn(conn)
                        self.send_json({"error": "Profile not found - reload and try again."}, 400)
                        return
                    user_id = row[0]
                    cur.execute("SELECT status FROM user_job_applications WHERE user_id = %s AND job_id = %s;",
                                (user_id, job_id))
                    prev = cur.fetchone()
                    from_status = prev[0] if prev else None
                    entry = psycopg2.extras.Json([{
                        "status": status, "remarks": remarks, "source": source,
                        "at": datetime.datetime.utcnow().isoformat() + "Z",
                    }])
                    cur.execute("""
                        INSERT INTO user_job_applications (user_id, job_id, status, history)
                        VALUES (%s, %s, %s, %s)
                        ON CONFLICT (user_id, job_id) DO UPDATE SET
                            status = EXCLUDED.status,
                            history = user_job_applications.history || EXCLUDED.history,
                            updated_at = NOW()
                        RETURNING history, updated_at;
                    """, (user_id, job_id, status, entry))
                    history, updated = cur.fetchone()
                conn.commit()
                db_pool.putconn(conn)
                analytics.capture("application_status_updated", clerk_id, job_id=job_id, status=status,
                                  from_status=from_status, source=source,
                                  manual=source not in ("apply_click",))
                self.send_json({"success": True, "status": status, "history": history,
                               "updated_at": updated.isoformat() if updated else None})
            except Exception as e:
                log.warning(f"application status update failed for {clerk_id}: {e}")
                self.send_json({"error": str(e)}, 500)
            return

        elif path == "/api/user/applications/remove":
            # Untracks a role entirely - "remove from applied under saved tab... and
            # remove other saved roles as well" is one action regardless of which
            # state the row is in, not a separate control per status.
            clerk_id = self.resolve_clerk_id(body.get("clerk_id", "dev_admin"))
            if clerk_id == "dev_admin" and not ENABLE_DEV_BYPASS:
                self.send_json({"error": "Sign in to manage saved roles."}, 401)
                return
            try:
                job_id = int(body.get("job_id"))
            except (TypeError, ValueError):
                self.send_json({"error": "job_id is required."}, 400)
                return
            try:
                conn = db_pool.getconn() if db_pool else None
                if not conn:
                    self.send_json({"error": "database unavailable"}, 503)
                    return
                with conn.cursor() as cur:
                    # Ownership enforced by the JOIN, not a separate check-then-delete -
                    # a job_id belonging to someone else's row simply matches nothing.
                    cur.execute("""
                        DELETE FROM user_job_applications a USING users u
                        WHERE u.id = a.user_id AND u.clerk_id = %s AND a.job_id = %s;
                    """, (clerk_id, job_id))
                    removed = cur.rowcount > 0
                conn.commit()
                db_pool.putconn(conn)
                self.send_json({"success": True, "removed": removed})
            except Exception as e:
                self.send_json({"error": str(e)}, 500)
            return

        elif path == "/api/support/tickets":
            # Self-service, same shape as /api/user/appeal: scoped to the caller's OWN
            # verified session, never a clerk_id the client could name for someone else.
            # Requires sign-in - this route is reached from the Profile screen, which
            # already sits behind one, so a genuinely signed-out visitor is directed to
            # the enterprise mailto or support@ instead of a form that would silently
            # write clerk_id=NULL and then have no "my tickets" view able to find it
            # again.
            clerk_id = self.resolve_clerk_id(body.get("clerk_id", "dev_admin"))
            if clerk_id == "dev_admin" and not ENABLE_DEV_BYPASS:
                self.send_json({"error": "Sign in to raise a support ticket."}, 401)
                return
            email = (body.get("email") or "").strip()
            phone = (body.get("phone") or "").strip()
            subject = (body.get("subject") or "").strip()
            message = (body.get("message") or "").strip()
            if not email or "@" not in email:
                self.send_json({"error": "A valid contact email is required."}, 400)
                return
            if not subject:
                self.send_json({"error": "Subject is required."}, 400)
                return
            if not message:
                self.send_json({"error": "Tell us what's going on."}, 400)
                return
            subject, message = subject[:200], message[:4000]
            phone = phone[:40]
            try:
                conn = db_pool.getconn() if db_pool else None
                if not conn:
                    self.send_json({"error": "database unavailable"}, 503)
                    return
                with conn.cursor() as cur:
                    cur.execute("""
                        INSERT INTO support_tickets (clerk_id, email, phone, subject, message)
                        VALUES (%s, %s, %s, %s, %s) RETURNING id, created_at;
                    """, (clerk_id, email, phone or None, subject, message))
                    tid, created = cur.fetchone()
                conn.commit()
                db_pool.putconn(conn)
                analytics.capture("support_ticket_created", clerk_id, ticket_id=tid)
                self.send_json({"success": True, "id": tid,
                               "created_at": created.isoformat() if created else None})
            except Exception as e:
                log.warning(f"support ticket creation failed for {clerk_id}: {e}")
                self.send_json({"error": str(e)}, 500)
            return

        elif path.startswith("/api/support/tickets/") and path.endswith("/reply"):
            # A user following up on their own ticket - the one write path here that is
            # NOT behind require_admin_auth, for the same reason /api/user/appeal isn't:
            # the one control this screen offers must still work for the person it is
            # for. Ownership is re-checked on the row, exactly like the read side.
            clerk_id = self.resolve_clerk_id(body.get("clerk_id", "dev_admin"))
            ticket_id = path[len("/api/support/tickets/"):-len("/reply")].strip("/")
            message = (body.get("message") or "").strip()[:4000]
            if not ticket_id.isdigit():
                self.send_json({"error": "Not found"}, 404)
                return
            if not message:
                self.send_json({"error": "Message is empty."}, 400)
                return
            try:
                conn = db_pool.getconn() if db_pool else None
                if not conn:
                    self.send_json({"error": "database unavailable"}, 503)
                    return
                with conn.cursor() as cur:
                    cur.execute("SELECT clerk_id, status FROM support_tickets WHERE id = %s;",
                               (ticket_id,))
                    row = cur.fetchone()
                    if not row or row[0] != clerk_id:
                        db_pool.putconn(conn)
                        self.send_json({"error": "Not found"}, 404)
                        return
                    # A reply from the user re-opens a resolved ticket - the fact that
                    # they had to write back at all means "resolved" was wrong or the
                    # issue came back, and leaving it marked resolved would bury it at
                    # the bottom of the admin queue's default filter.
                    cur.execute("""
                        INSERT INTO support_ticket_replies (ticket_id, author, message)
                        VALUES (%s, 'user', %s);
                    """, (ticket_id, message))
                    new_status = "open" if row[1] in ("resolved", "closed") else row[1]
                    cur.execute("""
                        UPDATE support_tickets SET status = %s, updated_at = NOW()
                        WHERE id = %s;
                    """, (new_status, ticket_id))
                conn.commit()
                db_pool.putconn(conn)
                self.send_json({"success": True})
            except Exception as e:
                self.send_json({"error": str(e)}, 500)
            return

        elif path.startswith("/api/admin/tickets/") and path.endswith("/reply"):
            if not self.require_admin_auth():
                return
            ticket_id = path[len("/api/admin/tickets/"):-len("/reply")].strip("/")
            message = (body.get("message") or "").strip()[:4000]
            # Optional in the same call, so a rep can answer and close a resolved
            # question in one action instead of two round trips.
            new_status = (body.get("status") or "").strip().lower()
            if not ticket_id.isdigit():
                self.send_json({"error": "Not found"}, 404)
                return
            if not message and not new_status:
                self.send_json({"error": "Nothing to do - send a message or a status."}, 400)
                return
            if new_status and new_status not in ("open", "in_progress", "resolved", "closed"):
                self.send_json({"error": "Unknown status."}, 400)
                return
            try:
                conn = db_pool.getconn() if db_pool else None
                if not conn:
                    self.send_json({"error": "database unavailable"}, 503)
                    return
                with conn.cursor() as cur:
                    cur.execute("SELECT id FROM support_tickets WHERE id = %s;", (ticket_id,))
                    if not cur.fetchone():
                        db_pool.putconn(conn)
                        self.send_json({"error": "Not found"}, 404)
                        return
                    if message:
                        cur.execute("""
                            INSERT INTO support_ticket_replies
                                (ticket_id, author, author_label, message)
                            VALUES (%s, 'admin', %s, %s);
                        """, (ticket_id, ADMIN_EMAIL, message))
                        # Replying without an explicit status marks it in progress -
                        # the honest default. Leaving it "open" after a reply reads as
                        # nobody has looked at it yet, which is no longer true.
                        if not new_status:
                            new_status = "in_progress"
                    cur.execute("""
                        UPDATE support_tickets SET status = %s, updated_at = NOW()
                        WHERE id = %s;
                    """, (new_status, ticket_id))
                    cur.execute("SELECT clerk_id, subject FROM support_tickets WHERE id = %s;", (ticket_id,))
                    _t = cur.fetchone()
                    if _t and _t[0]:
                        company_alerts.add_notice(cur, _t[0], "support", "Support ticket updated",
                            f"Your ticket \"{_t[1]}\" is now {new_status.replace('_', ' ')}.")
                conn.commit()
                db_pool.putconn(conn)
                analytics.capture("support_ticket_replied", "staff",
                                  ticket_id=int(ticket_id), status=new_status)
                self.send_json({"success": True, "status": new_status})
            except Exception as e:
                self.send_json({"error": str(e)}, 500)
            return

        elif path == "/api/user/telegram":
            clerk_id = self.resolve_clerk_id(body.get("clerk_id", "dev_admin"))
            # Anonymous callers used to be able to store a chat_id in the shared row and
            # make the bot message any chat that had ever pressed Start.
            if self.refuse_anonymous_write(clerk_id):
                return
            disconnect = bool(body.get("disconnect", False))
            send_test = bool(body.get("send_test", False))
            # `chat_id` is OPTIONAL on this request now. A "Manage alerts" panel's disable
            # toggle sends only {enabled: false} - no chat_id - because the user is not
            # re-entering their ID to turn alerts off. The old contract treated "no
            # chat_id in the body" the same as "clear the chat_id", so toggling the
            # switch off silently forgot who to message and toggling it back on demanded
            # the ID again. `chat_id_given` distinguishes "wasn't sent" from "sent empty".
            chat_id_given = "chat_id" in body
            chat_id = str(body.get("chat_id", "")).strip()
            enabled = bool(body.get("enabled", bool(chat_id))) if not disconnect else False
            if disconnect:
                chat_id_given = True
                chat_id = ""
            try:
                if db_pool:
                    conn = db_pool.getconn()
                    with conn.cursor() as cur:
                        cur.execute("SELECT id FROM users WHERE clerk_id = %s;", (clerk_id,))
                        row = cur.fetchone()
                        if not row:
                            db_pool.putconn(conn)
                            self.send_json({"error": "Complete onboarding first."}, 400)
                            return
                        if not chat_id_given:
                            # Preserve whatever is already stored - this request is only
                            # touching `enabled`.
                            cur.execute("SELECT telegram_chat_id FROM user_preferences WHERE user_id = %s;", (row[0],))
                            existing = cur.fetchone()
                            chat_id = (existing[0] if existing and existing[0] else "")
                        if enabled and not chat_id:
                            db_pool.putconn(conn)
                            self.send_json({"error": "A Telegram chat ID is required to enable alerts."}, 400)
                            return
                        cur.execute(
                            """
                            INSERT INTO user_preferences (user_id, telegram_chat_id, telegram_enabled)
                            VALUES (%s, %s, %s)
                            ON CONFLICT (user_id) DO UPDATE SET
                                telegram_chat_id = EXCLUDED.telegram_chat_id,
                                telegram_enabled = EXCLUDED.telegram_enabled;
                            """,
                            (row[0], chat_id or None, enabled)
                        )
                        conn.commit()
                    db_pool.putconn(conn)

                test_sent = None
                delivery = "not_attempted"
                if send_test and chat_id:
                    # Confirming delivery here is the whole point - a chat ID that silently
                    # doesn't work is worse than none, because the user stops checking.
                    # Three outcomes, not two: sent, failed, or "this server has no bot
                    # token so nothing was even attempted". That last one used to report
                    # itself as success.
                    import asyncio as _asyncio
                    from telegram_bot import send_user_test_notification
                    try:
                        test_sent = _asyncio.run(send_user_test_notification(chat_id))
                        if test_sent is None:
                            delivery = "not_configured"
                        else:
                            delivery = "sent" if test_sent else "failed"
                    except Exception as te:
                        log.warning(f"Telegram test send failed for {clerk_id}: {te}")
                        test_sent = False
                        delivery = "failed"
                # chat_id in the response so a toggle-only request (which never sent one)
                # can still confirm what's connected, without a second round trip.
                self.send_json({"success": True, "enabled": enabled, "chat_id": chat_id,
                                "test_sent": bool(test_sent), "delivery": delivery})
            except Exception as e:
                log.error(f"Error in /api/user/telegram: {e}")
                self.send_json({"error": str(e)}, 500)
            return

        # 2c. Onboarding popularity tracking. One row per (step, option) in
        # onboarding_option_clicks, incremented every time a real user picks that option.
        # Backs "sort onboarding cards by popularity" - the client fetches the counts via
        # GET /api/onboarding/popularity and reorders each step's cards itself; this route
        # only records the click. Fire-and-forget from the client's side: a dropped click
        # here costs nothing but one count, so it must never be allowed to slow down or
        # break the onboarding flow it is instrumenting.
        elif path == "/api/onboarding/click":
            # These counts reorder every user's onboarding options, so only people
            # actually going through onboarding may add to them.
            if self.refuse_anonymous_write(self.resolve_clerk_id(body.get("clerk_id", "dev_admin"))):
                return
            step = str(body.get("step", "")).strip()[:64]
            option = str(body.get("option", "")).strip()[:200]
            if not step or not option:
                self.send_json({"ok": False}, 400)
                return
            try:
                if db_pool:
                    conn = db_pool.getconn()
                    with conn.cursor() as cur:
                        cur.execute(
                            """
                            INSERT INTO onboarding_option_clicks (step, option_key, clicks)
                            VALUES (%s, %s, 1)
                            ON CONFLICT (step, option_key) DO UPDATE SET
                                clicks = onboarding_option_clicks.clicks + 1;
                            """,
                            (step, option)
                        )
                        conn.commit()
                    db_pool.putconn(conn)
            except Exception as e:
                # Never let a tracking failure surface as an onboarding error - the click
                # itself already happened and the user's answer is already recorded in
                # their profile; this is purely a secondary, best-effort statistic.
                log.warning(f"onboarding click tracking failed ({step}/{option}): {e}")
            self.send_json({"ok": True})
            return

        # 3. Feedback Creation API
        elif path == "/api/feedback":
            # A public board every user sees: signed-in posters only, and bounded, or it
            # is an anonymous defacement surface at the flat rate limit.
            if self.refuse_anonymous_write(self.resolve_clerk_id(body.get("clerk_id", "dev_admin"))):
                return
            title = str(body.get("title", "") or "").strip()[:200]
            description = str(body.get("description", "") or "").strip()[:4000]
            tag = str(body.get("tag", "Feature request") or "Feature request").strip()[:40]

            if not title:
                self.send_json({"error": "Title required"}, 400)
                return

            try:
                if db_pool:
                    conn = db_pool.getconn()
                    with conn.cursor() as cur:
                        cur.execute(
                            "INSERT INTO feedback_ideas (title, description, tag, upvotes, downvotes) VALUES (%s, %s, %s, 1, 0) RETURNING id;",
                            (title, description, tag)
                        )
                        new_id = cur.fetchone()[0]
                        conn.commit()
                    db_pool.putconn(conn)
                    self.send_json({"success": True, "id": new_id})
                else:
                    self.send_json({"success": True, "id": int(time.time())})
            except Exception as e:
                self.send_json({"error": str(e)}, 500)
            return

        # 4. Feedback Vote API
        elif path == "/api/feedback/vote":
            # One vote per person per idea. Pressing the arrow you already pressed
            # takes it back; pressing the other one moves it. The request says which
            # arrow was pressed, never what the count should become - the transition
            # is worked out here from the row that is already stored, so a replayed
            # or duplicated request lands on the same state instead of stacking.
            idea_id = body.get("id")
            want = 1 if body.get("direction", "up") == "up" else -1
            clerk_id = self.resolve_clerk_id(body.get("clerk_id", "dev_admin"))
            # Every anonymous visitor is the same `dev_admin` voter, so an unsigned vote
            # was one shared ballot anyone could flip.
            if self.refuse_anonymous_write(clerk_id):
                return
            try:
                up = down = 0
                if db_pool:
                    conn = db_pool.getconn()
                    with conn.cursor() as cur:
                        # Lock the idea, not the vote: read-then-write only holds
                        # together if the lock exists before the first vote does,
                        # and a double-click would otherwise have both requests
                        # read "no vote yet" and both add one to the count.
                        # ponytail: serialises every voter on one idea; a feature
                        # board sees a vote a minute, so split it per (idea, user)
                        # with an advisory lock only if that ever stops being true.
                        cur.execute("SELECT id FROM feedback_ideas WHERE id = %s "
                                    "FOR UPDATE;", (idea_id,))
                        if not cur.fetchone():
                            conn.rollback()
                            db_pool.putconn(conn)
                            self.send_json({"error": "No such idea"}, 404)
                            return
                        cur.execute("SELECT direction FROM feedback_votes "
                                    "WHERE idea_id = %s AND clerk_id = %s;",
                                    (idea_id, clerk_id))
                        row = cur.fetchone()
                        had = row[0] if row else 0
                        new = 0 if had == want else want
                        if new == 0:
                            cur.execute("DELETE FROM feedback_votes WHERE idea_id = %s "
                                        "AND clerk_id = %s;", (idea_id, clerk_id))
                        else:
                            cur.execute(
                                "INSERT INTO feedback_votes (idea_id, clerk_id, direction) "
                                "VALUES (%s, %s, %s) ON CONFLICT (idea_id, clerk_id) "
                                "DO UPDATE SET direction = EXCLUDED.direction;",
                                (idea_id, clerk_id, new))
                        # Only this caller's own contribution moves, so the seeded
                        # counts the board launched with are left alone.
                        cur.execute(
                            "UPDATE feedback_ideas SET upvotes = upvotes + %s, "
                            "downvotes = downvotes + %s WHERE id = %s "
                            "RETURNING upvotes, downvotes;",
                            ((new == 1) - (had == 1), (new == -1) - (had == -1), idea_id))
                        got = cur.fetchone()
                        if got:
                            up, down = got
                        conn.commit()
                    db_pool.putconn(conn)
                    self.send_json({"success": True, "up": up, "down": down, "v": new})
                    return
                self.send_json({"success": True})
            except Exception as e:
                self.send_json({"error": str(e)}, 500)
            return

        elif path == "/api/reports/role":
            job_id = body.get("job_id")
            role_title = str(body.get("role_title", "") or "").strip()[:300]
            company = str(body.get("company", "") or "").strip()[:200]
            url = str(body.get("url", "") or "").strip()[:2000]
            reason = str(body.get("reason", "") or "").strip()[:100]
            reason_label = str(body.get("reason_label", "") or reason)[:200]
            suggested_tags = str(body.get("suggested_tags", "") or "").strip()[:500]
            notes = str(body.get("notes", "") or "").strip()[:2000]
            reporter_clerk_id = self.resolve_clerk_id(str(body.get("clerk_id", "") or "").strip())
            reporter_email = str(body.get("email", "") or "").strip()[:255]
            if reporter_clerk_id == "dev_admin" and not reporter_email:
                reporter_email = "anonymous@community"
            if not job_id or not reason:
                self.send_json({"error": "job_id and reason are required"}, 400)
                return
            new_id = int(time.time() * 1000) % 2147483647
            try:
                conn = db_pool.getconn() if db_pool else None
                if conn:
                    with conn.cursor() as cur:
                        cur.execute("""
                            INSERT INTO reported_roles
                            (job_id, role_title, company, url, reason, reason_label, suggested_tags, notes, reporter_clerk_id, reporter_email)
                            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                            RETURNING id;
                        """, (int(job_id), role_title, company, url, reason, reason_label, suggested_tags, notes, reporter_clerk_id, reporter_email))
                        new_id = cur.fetchone()[0]
                        conn.commit()
                    db_pool.putconn(conn)
                else:
                    with _inmem_reports_lock:
                        _inmem_reported_roles.append({
                            "id": new_id, "job_id": int(job_id), "role_title": role_title,
                            "company": company, "url": url, "reason": reason,
                            "reason_label": reason_label, "suggested_tags": suggested_tags,
                            "notes": notes, "reporter_clerk_id": reporter_clerk_id,
                            "reporter_email": reporter_email, "status": "pending",
                            "created_at": datetime.datetime.now(datetime.timezone.utc).isoformat()
                        })
                self.send_json({"success": True, "id": new_id, "report_id": new_id})
            except Exception as e:
                self.send_json({"error": str(e)}, 500)
            return

        elif path == "/api/reports/feedback":
            fb_id = body.get("feedback_id") or body.get("id")
            fb_title = str(body.get("feedback_title", "") or "").strip()[:300]
            fb_desc = str(body.get("feedback_description", "") or "").strip()[:4000]
            reason = str(body.get("reason", "") or "").strip()[:100]
            reason_label = str(body.get("reason_label", "") or reason)[:200]
            notes = str(body.get("notes", "") or "").strip()[:2000]
            reporter_clerk_id = self.resolve_clerk_id(str(body.get("clerk_id", "") or "").strip())
            reporter_email = str(body.get("email", "") or "").strip()[:255]
            if not fb_id or not reason:
                self.send_json({"error": "feedback_id and reason are required"}, 400)
                return
            new_id = int(time.time() * 1000) % 2147483647
            try:
                conn = db_pool.getconn() if db_pool else None
                if conn:
                    with conn.cursor() as cur:
                        cur.execute("""
                            INSERT INTO reported_feedback
                            (feedback_id, feedback_title, feedback_description, reason, reason_label, notes, reporter_clerk_id, reporter_email)
                            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                            RETURNING id;
                        """, (int(fb_id), fb_title, fb_desc, reason, reason_label, notes, reporter_clerk_id, reporter_email))
                        new_id = cur.fetchone()[0]
                        conn.commit()
                    db_pool.putconn(conn)
                else:
                    with _inmem_reports_lock:
                        _inmem_reported_feedback.append({
                            "id": new_id, "feedback_id": int(fb_id), "feedback_title": fb_title,
                            "feedback_description": fb_desc, "reason": reason,
                            "reason_label": reason_label, "notes": notes,
                            "reporter_clerk_id": reporter_clerk_id, "reporter_email": reporter_email,
                            "status": "pending", "created_at": datetime.datetime.now(datetime.timezone.utc).isoformat()
                        })
                self.send_json({"success": True, "id": new_id, "report_id": new_id})
            except Exception as e:
                self.send_json({"error": str(e)}, 500)
            return



        # 5. Dev Bypass Pro
        elif path == "/api/dev/bypass-pro":
            # This grants is_pro to any clerk_id with no verification at all - that's the
            # point in dev/CI, but must not be reachable in a real deployment.
            if not ENABLE_DEV_BYPASS:
                self.send_json({"error": "Not found"}, 404)
                return
            clerk_id = body.get("clerk_id", "dev_admin")
            enable = body.get("enable", True)
            try:
                if db_pool:
                    conn = db_pool.getconn()
                    with conn.cursor() as cur:
                        cur.execute(
                            "INSERT INTO users (clerk_id, email, name, is_pro) VALUES (%s, 'dev@local', 'Dev Admin', %s) ON CONFLICT (clerk_id) DO UPDATE SET is_pro = EXCLUDED.is_pro;",
                            (clerk_id, enable)
                        )
                        conn.commit()
                    db_pool.putconn(conn)
                self.send_json({"success": True, "is_pro": enable})
            except Exception as e:
                self.send_json({"error": str(e)}, 500)
            return

        # 6. Admin: Manage User (suspend/unsuspend/warn/tier/appeal/delete - see security_engine.admin_manage_user)
        elif path == "/api/admin/manage-feedback":
            # UGC moderation for the public feedback/idea board: correct a submission
            # that names a real user by handle, or remove one entirely. Hard-deletes
            # rather than soft-hiding - feedback_ideas carries no flag column and no
            # audit trail is expected here the way one is for account suspensions.
            if not self.require_admin_auth():
                return
            action = body.get("action", "")
            idea_id = body.get("id")
            if not idea_id or action not in ("update", "delete"):
                self.send_json({"error": "id and action (update|delete) are required"}, 400)
                return
            conn = None
            try:
                conn = db_pool.getconn() if db_pool else None
                if not conn:
                    self.send_json({"error": "database unavailable"}, 503)
                    return
                with conn.cursor() as cur:
                    if action == "delete":
                        cur.execute("DELETE FROM feedback_ideas WHERE id = %s;", (idea_id,))
                    else:
                        title = (body.get("title") or "").strip()
                        description = (body.get("description") or "").strip()
                        tag = (body.get("tag") or "").strip()
                        if not title:
                            self.send_json({"error": "title is required"}, 400)
                            return
                        cur.execute(
                            "UPDATE feedback_ideas SET title = %s, description = %s, "
                            "tag = COALESCE(NULLIF(%s, ''), tag) WHERE id = %s;",
                            (title, description, tag, idea_id))
                    changed = cur.rowcount
                    conn.commit()
                self.send_json({"success": True, "changed": changed})
            except Exception as e:
                self.send_json({"error": str(e)}, 500)
            finally:
                if conn:
                    db_pool.putconn(conn)
            return

        elif path == "/api/admin/reports/role-action":
            if not self.require_admin_auth():
                return
            rep_id = body.get("report_id") or body.get("id")
            action = str(body.get("action", "resolve") or "").strip()
            comments = str(body.get("comments", "") or "").strip()[:2000]
            if not rep_id:
                self.send_json({"error": "report_id is required"}, 400)
                return
            conn = None
            try:
                conn = db_pool.getconn() if db_pool else None
                if conn:
                    with conn.cursor() as cur:
                        cur.execute("SELECT id, job_id, role_title, company, reporter_clerk_id, reporter_email FROM reported_roles WHERE id = %s;", (int(rep_id),))
                        row = cur.fetchone()
                        if not row:
                            self.send_json({"error": "Report not found"}, 404)
                            return
                        r_id, j_id, r_title, r_co, r_clerk, r_email = row
                        status = "actioned" if action in ("resolve", "deactivate") else "dismissed"
                        cur.execute("UPDATE reported_roles SET status = %s, action_taken = %s, action_notes = %s, actioned_at = NOW() WHERE id = %s;", (status, action, comments, int(rep_id)))
                        if action == "deactivate":
                            cur.execute("UPDATE jobs SET is_active = false WHERE id = %s;", (j_id,))
                        target_clerk = r_clerk if r_clerk and r_clerk != "dev_admin" else None
                        if not target_clerk and r_email:
                            cur.execute("SELECT clerk_id FROM users WHERE LOWER(email) = LOWER(%s) LIMIT 1;", (r_email,))
                            u = cur.fetchone()
                            if u: target_clerk = u[0]
                        if target_clerk:
                            notif_title = f"Update on reported role: {r_title}"
                            action_desc = "deactivated from feed" if action == "deactivate" else ("resolved by ops team" if action == "resolve" else "reviewed by team")
                            body_text = f"Thank you for reporting this role at {r_co}! Our ops team has {action_desc}."
                            if comments: body_text += f" Note: {comments}"
                            company_alerts.add_notice(cur, target_clerk, "report", notif_title, body_text)
                        conn.commit()
                else:
                    with _inmem_reports_lock:
                        for item in _inmem_reported_roles:
                            if item["id"] == int(rep_id):
                                item["status"] = "actioned" if action in ("resolve", "deactivate") else "dismissed"
                                item["action_taken"] = action
                                item["action_notes"] = comments
                self.send_json({"success": True})
            except Exception as e:
                self.send_json({"error": str(e)}, 500)
            finally:
                if conn: db_pool.putconn(conn)
            return

        elif path == "/api/admin/reports/feedback-action":
            if not self.require_admin_auth():
                return
            rep_id = body.get("report_id") or body.get("id")
            action = str(body.get("action", "delete") or "").strip()
            comments = str(body.get("comments", "") or body.get("reason", "") or "").strip()[:2000]
            if not rep_id:
                self.send_json({"error": "report_id is required"}, 400)
                return
            conn = None
            try:
                conn = db_pool.getconn() if db_pool else None
                if conn:
                    with conn.cursor() as cur:
                        cur.execute("SELECT id, feedback_id, feedback_title, reporter_clerk_id, reporter_email FROM reported_feedback WHERE id = %s;", (int(rep_id),))
                        row = cur.fetchone()
                        if not row:
                            self.send_json({"error": "Report not found"}, 404)
                            return
                        r_id, fb_id, fb_title, r_clerk, r_email = row
                        status = "deleted" if action == "delete" else "ignored"
                        cur.execute("UPDATE reported_feedback SET status = %s, ignore_reason = %s, actioned_at = NOW() WHERE id = %s;", (status, comments, int(rep_id)))
                        if action == "delete":
                            cur.execute("DELETE FROM feedback_votes WHERE idea_id = %s;", (fb_id,))
                            cur.execute("DELETE FROM feedback_ideas WHERE id = %s;", (fb_id,))
                        target_clerk = r_clerk if r_clerk and r_clerk != "dev_admin" else None
                        if not target_clerk and r_email:
                            cur.execute("SELECT clerk_id FROM users WHERE LOWER(email) = LOWER(%s) LIMIT 1;", (r_email,))
                            u = cur.fetchone()
                            if u: target_clerk = u[0]
                        if target_clerk:
                            notif_title = "Update on feedback report"
                            act_desc = "removed the violating content" if action == "delete" else "reviewed and kept the content"
                            body_text = f"Thank you for reporting '{fb_title}'. Moderation team {act_desc}."
                            if comments: body_text += f" Reason: {comments}"
                            company_alerts.add_notice(cur, target_clerk, "report", notif_title, body_text)
                        conn.commit()
                else:
                    with _inmem_reports_lock:
                        for item in _inmem_reported_feedback:
                            if item["id"] == int(rep_id):
                                item["status"] = "deleted" if action == "delete" else "ignored"
                                item["ignore_reason"] = comments
                self.send_json({"success": True})
            except Exception as e:
                self.send_json({"error": str(e)}, 500)
            finally:
                if conn: db_pool.putconn(conn)
            return



        # Admin: edit or delete a referral-reward grant. Delete must undo the coins it
        # granted - not just remove the ledger row, or the referrer keeps coins with no
        # record of why. Update only touches coins_granted (the field an admin would
        # actually be correcting); id, referrer and referred stay fixed to keep the
        # ledger's identity intact.
        elif path == "/api/admin/manage-referral":
            if not self.require_admin_auth():
                return
            action = body.get("action", "")
            reward_id = body.get("id")
            if not reward_id or action not in ("update", "delete"):
                self.send_json({"error": "id and action (update|delete) are required"}, 400)
                return
            conn = None
            try:
                conn = db_pool.getconn() if db_pool else None
                if not conn:
                    self.send_json({"error": "database unavailable"}, 503)
                    return
                with conn.cursor() as cur:
                    cur.execute("SELECT referrer_user_id, coins_granted FROM referral_rewards "
                                "WHERE id = %s;", (reward_id,))
                    row = cur.fetchone()
                    if not row:
                        self.send_json({"error": "no such referral grant"}, 404)
                        return
                    referrer_id, old_coins = row
                    if action == "delete":
                        cur.execute("UPDATE users SET coins = coins - %s WHERE id = %s;",
                                    (old_coins, referrer_id))
                        cur.execute("DELETE FROM referral_rewards WHERE id = %s;", (reward_id,))
                    else:
                        new_coins = body.get("coins_granted")
                        if new_coins is None or int(new_coins) < 0:
                            self.send_json({"error": "coins_granted must be >= 0"}, 400)
                            return
                        new_coins = int(new_coins)
                        cur.execute("UPDATE users SET coins = coins + %s WHERE id = %s;",
                                    (new_coins - old_coins, referrer_id))
                        cur.execute("UPDATE referral_rewards SET coins_granted = %s WHERE id = %s;",
                                    (new_coins, reward_id))
                    changed = cur.rowcount
                    conn.commit()
                self.send_json({"success": True, "changed": changed})
            except Exception as e:
                self.send_json({"error": str(e)}, 500)
            finally:
                if conn:
                    db_pool.putconn(conn)
            return

        # Admin: safe, idempotent maintenance operations that only need the DB
        # connection this process already holds - no shell/SSH access to the edge node
        # required. Extend the dispatch dict below for future one-click maintenance
        # actions rather than adding a new endpoint per task.
        elif path == "/api/admin/run-maintenance":
            if not self.require_admin_auth():
                return
            task = body.get("task", "")
            conn = None
            try:
                conn = db_pool.getconn() if db_pool else None
                if not conn:
                    self.send_json({"error": "database unavailable"}, 503)
                    return
                if task == "update_repair_outcomes":
                    import repair_targets
                    results = repair_targets.update_repair_outcomes_on(conn)
                    self.send_json({"task": task, "updated": len(results),
                                    "results": results})
                else:
                    self.send_json({"error": f"unknown task {task!r}",
                                    "tasks": ["update_repair_outcomes"]}, 404)
            except Exception as e:
                log.warning(f"run-maintenance task {task} failed: {e}")
                self.send_json({"error": str(e)}, 500)
            finally:
                if conn:
                    db_pool.putconn(conn)
            return

        elif path == "/api/admin/manage-user":
            if not self.require_admin_auth():
                return
            action = body.get("action", "")
            target_user_id = body.get("user_id")
            if not action or not target_user_id:
                self.send_json({"error": "action and user_id are required"}, 400)
                return
            try:
                conn = db_pool.getconn() if db_pool else None
                if conn:
                    result = admin_manage_user(conn, action, target_user_id, body)
                    db_pool.putconn(conn)
                    if result.get("success"):
                        # Staff acting on somebody else's account: by definition invisible
                        # to that account's own client-side analytics, and the actions
                        # most worth having an independent trail of. The reason text is
                        # NOT sent - it is written by staff about a named user and
                        # belongs in the database, not in an analytics product.
                        analytics.capture("admin_user_action", "staff",
                                          action=action,
                                          target_user_id=target_user_id)
                    self.send_json(result, 200 if result.get("success") else 500)
                else:
                    self.send_json({"error": "Database unavailable"}, 500)
            except Exception as e:
                self.send_json({"error": str(e)}, 500)
            return

        # 7. Clerk Billing Webhook - the only thing that keeps users.is_pro/plan_tier in
        # sync with what a user actually paid for in Clerk. Without this, upgrading in
        # Clerk's checkout has zero effect on the platform (real bug, real money).
        elif path.startswith("/api/admin/orgs"):
            # Every one of these is an entitlement change, so they all sit behind the same
            # admin gate as the rest of /api/admin/* - and behind it on the SERVER, not on
            # whether the admin console happened to render the button.
            if not self.require_admin_auth():
                return
            action = path[len("/api/admin/orgs"):].strip("/")
            conn = None
            try:
                conn = db_pool.getconn()
                if action == "" or action == "create":
                    org = orgs.create_org(
                        conn,
                        name=body.get("name", ""),
                        tier=body.get("tier", "trial"),
                        billing_email=body.get("billing_email", ""),
                        created_by=ADMIN_EMAIL,
                        seats=body.get("seats"),
                        deal_ref=body.get("deal_ref", ""),
                            slug=body.get("slug", ""),
                            workspaces=body.get("workspaces"), audience=body.get("audience", ""))
                    self.send_json({"organization": org})
                elif action == "audience":
                    if not orgs.set_audience(conn, body.get("org_key", ""), body.get("audience", "")):
                        self.send_json({"error": "organisation not found"}, 404)
                    else:
                        self.send_json({"organizations": orgs.list_orgs(conn)})
                elif action == "seats":
                    org_key = body.get("org_key", "")
                    if body.get("suspend") is not None:
                        orgs.set_seat_suspended(conn, org_key, body.get("email", ""),
                                                bool(body.get("suspend")))
                        self.send_json({"seats": orgs.list_seats(conn, org_key)})
                    elif body.get("remove"):
                        ok = orgs.remove_seat(conn, org_key, body.get("email", ""))
                        self.send_json({"removed": ok,
                                        "seats": orgs.list_seats(conn, org_key)})
                    else:
                        orgs.add_seat(conn, org_key, body.get("email", ""),
                                      body.get("role", "analyst"), invited_by=ADMIN_EMAIL or "ops",
                                      workspaces=body.get("workspaces"))
                        self.send_json({"seats": orgs.list_seats(conn, org_key)})
                elif action == "workspaces":
                    orgs.set_workspaces(conn, body.get("org_key", ""), body.get("workspaces"))
                    self.send_json({"organizations": orgs.list_orgs(conn)})
                elif action == "apply-link":
                    org_key = body.get("org_key", "")
                    if body.get("target_id"):
                        employer_pilot.save_target_link(conn, org_key, body)
                    else:
                        employer_pilot.save_link(conn, org_key, ADMIN_EMAIL or "ops", body)
                    self.send_json({"saved": True})
                elif action in ("commissions", "settle"):
                    rows = employer_pilot.settlement(conn, body.get("org_key", ""),
                                                     body if action == "settle" else None)
                    self.send_json({"commissions": rows}, cache_control="no-store")
                elif action == "tier":
                    orgs.set_tier(conn, body.get("org_key", ""), body.get("tier", "trial"),
                                  body.get("seats"))
                    self.send_json({"organizations": orgs.list_orgs(conn)})
                elif action == "extend-trial":
                    ok = orgs.extend_trial(conn, body.get("org_key", ""), int(body.get("days", 14)))
                    if not ok:
                        self.send_json({"error": "only an active trial organisation has a trial "
                                                 "to extend"}, 400)
                    else:
                        self.send_json({"organizations": orgs.list_orgs(conn)})
                elif action in ("suspend", "reinstate"):
                    orgs.set_org_suspended(conn, body.get("org_key", ""),
                                           action == "suspend", body.get("reason", ""))
                    self.send_json({"organizations": orgs.list_orgs(conn)})
                elif action == "remove":
                    result = orgs.remove_org(conn, body.get("org_key", ""))
                    self.send_json({**result, "organizations": orgs.list_orgs(conn)})
                else:
                    self.send_json({"error": "unknown org action"}, 404)
            except ValueError as e:
                # Seat limits and last-admin protection surface as a message the operator
                # can act on, not a 500 they have to read the logs to understand.
                self.send_json({"error": str(e)}, 400)
            except employer_pilot.ProviderError as e:
                self.send_json({"error": str(e)}, 502)
            except Exception as e:
                log.warning("admin orgs action %s failed: %s", action, e)
                self.send_json({"error": str(e)}, 500)
            finally:
                if conn:
                    db_pool.putconn(conn)
            return

        elif path == "/api/user/api-keys":
            clerk_id = self.resolve_clerk_id(body.get("clerk_id", "dev_admin"))
            if clerk_id == "dev_admin" or not db_pool:
                self.send_json({"error": "Sign in to manage API keys."}, 401)
                return
            conn = None
            try:
                conn = db_pool.getconn()
                m = org_membership(conn, clerk_id)
                org_key = m["org_key"] if m else ""
                if body.get("revoke"):
                    ok = api_keys.revoke(conn, int(body["revoke"]), clerk_id, org_key)
                    ent = api_keys.entitlements_for(conn, clerk_id, org_key)
                    calls_today = api_keys.usage_for(conn, clerk_id, org_key, ent)
                    self.send_json({"revoked": ok,
                                    "keys": api_keys.list_keys(conn, clerk_id, org_key),
                                    "calls_today": calls_today,
                                    "quota": (ent or {}).get("api_calls_per_day"),
                                    "entitlements": ent})
                    return
                ent = api_keys.entitlements_for(conn, clerk_id, org_key)
                # Refused here rather than at first use: a key that exists but answers 403
                # to everything is a worse experience than being told why up front.
                # None = unlimited, 0 = no access. A truthiness check here locks out the
                # enterprise tier, which is the one with the most access.
                if not ent or ent.get("api_calls_per_day") == 0:
                    self.send_json(
                        {"error": "The API is available on Pro and Ultimate, and on every "
                                  "organisation seat.", "upgrade_required": True,
                         "tier": (ent or {}).get("tier", "free")}, 403)
                    return
                if api_keys.active_key_count(conn, clerk_id, org_key) >= 10:
                    self.send_json({"error": "You already have 10 keys. Revoke one first."},
                                   400)
                    return
                created = api_keys.issue(conn, clerk_id, org_key,
                                         (body.get("name") or "default")[:60])
                self.send_json({"created": created,
                                "warning": "This is the only time the key is shown. "
                                           "Store it now - it is not recoverable."})
            except Exception as e:
                log.warning("api key issue failed for %s: %s", clerk_id, e)
                self.send_json({"error": str(e)}, 500)
            finally:
                if conn:
                    db_pool.putconn(conn)
            return

        elif path == "/api/user/company-alerts":
            clerk_id = self.resolve_clerk_id(body.get("clerk_id", "dev_admin"))
            if clerk_id == "dev_admin" or not db_pool:
                self.send_json({"error": "Sign in to track companies."}, 401)
                return
            conn = None
            try:
                conn = db_pool.getconn()
                if not tier_allows(self.plan_tier_for(clerk_id), "company_alerts"):
                    self.send_json(
                        {"error": "Company alerts are available on Pro and Ultimate.",
                         "upgrade_required": True}, 403)
                    return
                if body.get("untrack"):
                    tracked = company_alerts.untrack(conn, clerk_id, body["untrack"])
                    self.send_json({"tracked": tracked, "tracked_details": company_alerts.list_tracked_details(conn, clerk_id)})
                    return
                if body.get("track"):
                    fields = body.get("fields")
                    tracked = company_alerts.track(conn, clerk_id, body["track"], fields)
                    self.send_json({"tracked": tracked, "tracked_details": company_alerts.list_tracked_details(conn, clerk_id)})
                    return
                if body.get("update_fields"):
                    details = company_alerts.update_tracked_fields(conn, clerk_id, body["update_fields"], body.get("fields", []))
                    self.send_json({"tracked": company_alerts.list_tracked(conn, clerk_id), "tracked_details": details})
                    return
                self.send_json({"error": "track, untrack, or update_fields required"}, 400)
            except ValueError as e:
                self.send_json({"error": str(e)}, 400)
            except Exception as e:
                log.warning("company-alerts update failed for %s: %s", clerk_id, e)
                self.send_json({"error": str(e)}, 500)
            finally:
                if conn:
                    db_pool.putconn(conn)
            return

        elif path == "/api/user/email-alerts":
            clerk_id = self.resolve_clerk_id(body.get("clerk_id", "dev_admin"))
            if clerk_id == "dev_admin" or not db_pool:
                self.send_json({"error": "Sign in to turn on email alerts."}, 401)
                return
            conn = None
            try:
                conn = db_pool.getconn()
                plan = self.plan_tier_for(clerk_id)
                if not tier_allows(plan, "company_alerts"):
                    self.send_json({"error": "Email alerts are available on Pro and Ultimate.",
                                    "upgrade_required": True}, 403)
                    return
                enabled = bool(body.get("enabled"))
                email_alerts.set_enabled(conn, clerk_id, enabled)
                self.send_json({"enabled": enabled,
                                "cadence_days": email_alerts.CADENCE_DAYS.get(plan)})
            except Exception as e:
                log.warning("email-alerts update failed for %s: %s", clerk_id, e)
                self.send_json({"error": str(e)}, 500)
            finally:
                if conn:
                    db_pool.putconn(conn)
            return

        elif path == "/api/user/notifications":
            clerk_id = self.resolve_clerk_id(body.get("clerk_id", "dev_admin"))
            if clerk_id == "dev_admin" or not db_pool:
                self.send_json({"error": "Sign in required."}, 401)
                return
            conn = None
            try:
                conn = db_pool.getconn()
                notif_id = body.get("mark_read")
                # "a:<id>" / "n:<id>" keys from list_notifications; a bare number is a company alert.
                company_alerts.mark_read(conn, clerk_id,
                                         notif_id if notif_id not in (None, "") else None)
                with conn.cursor() as _c:
                    _alerts_on = notification_prefs.is_enabled(_c, clerk_id, "in_app", "role_alerts")
                self.send_json({
                    "notifications": company_alerts.list_notifications(conn, clerk_id, include_alerts=_alerts_on),
                    "unread": company_alerts.unread_count(conn, clerk_id, include_alerts=_alerts_on),
                })
            except Exception as e:
                log.warning("notifications update failed for %s: %s", clerk_id, e)
                self.send_json({"error": str(e)}, 500)
            finally:
                if conn:
                    db_pool.putconn(conn)
            return

        elif path == "/api/security/devices/revoke":
            # Self-service, deliberately: a seat limit a user cannot clear without support
            # is the failure the deleted predecessor was built out of.
            clerk_id = self.resolve_clerk_id(body.get("clerk_id", "dev_admin"))
            target = (body.get("device_id") or "").strip()
            if clerk_id == "dev_admin" or not db_pool or not target:
                self.send_json({"error": "device_id required"}, 400)
                return
            conn = None
            try:
                conn = db_pool.getconn()
                changed = device_manager.revoke(conn, clerk_id, target)
                self.send_json({"revoked": changed,
                                "devices": device_manager.list_devices(conn, clerk_id)})
            except Exception as e:
                self.send_json({"error": str(e)}, 500)
            finally:
                if conn:
                    db_pool.putconn(conn)
            return

        elif path == "/api/security/device":
            # The browser posts its fingerprint components once per page load; the server
            # derives the id so the hashing algorithm can change without shipping new JS,
            # and so a client can't invent an id that collides with someone else's.
            #
            # A caller can of course lie about the components - but a rotating liar never
            # accumulates a device history, and "hardware first seen today" is itself one
            # of the signals, so evasion costs score rather than saving it.
            clerk_id = self.resolve_clerk_id(body.get("clerk_id", "dev_admin"))
            comps = body.get("components") or {}
            device_id = risk_engine.stable_device_id(comps)
            if not device_id:
                self.send_json({"error": "no usable fingerprint components"}, 400)
                return
            try:
                # Seat limit. Refuses THIS DEVICE and nothing else - the account keeps
                # working everywhere it already worked, and the user clears it themselves
                # by revoking a device they no longer use. The predecessor suspended the
                # whole account on a third device, which cost paying customers their
                # access for buying a laptop.
                #
                # Asked BEFORE the device is recorded. touch_device inserts the row, and
                # authorize() waves through any device it already knows, so recording
                # first made every device "known" and the limit could never refuse one.
                auth = {"allowed": True, "reason": "unchecked", "devices": [], "limit": device_manager.DEVICE_LIMIT}
                if db_pool and clerk_id != "dev_admin":
                    _c = db_pool.getconn()
                    try:
                        auth = device_manager.authorize(_c, clerk_id, device_id)
                    finally:
                        db_pool.putconn(_c)
                if db_pool and clerk_id != "dev_admin" and auth.get("allowed", True):
                    conn = db_pool.getconn()
                    try:
                        risk_engine.touch_device(
                            conn, clerk_id, device_id,
                            risk_engine.volatile_signature(comps),
                            self.get_client_ip(), _ASN_CACHE.get(self.get_client_ip(), ""))
                    finally:
                        db_pool.putconn(conn)
                self.send_json({"device_id": device_id,
                                "device_authorized": auth.get("allowed", True),
                                "device_limit": auth.get("limit"),
                                "device_message": auth.get("message"),
                                "devices": auth.get("devices", []),
                                "tier": getattr(self, "_risk", None).tier if getattr(self, "_risk", None) else "allow"})
            except Exception as e:
                log.error(f"Error in /api/security/device: {e}")
                self.send_json({"error": str(e)}, 500)
            return

        elif path == "/api/security/signup-check":
            # Called before the sign-up form is shown, so a serial abuser is turned away
            # at the door rather than after they've collected another free tier. The
            # webhook branch on user.created is the non-bypassable backstop.
            comps = body.get("components") or {}
            ip = self.get_client_ip()
            ctx = risk_engine.RiskContext(
                ip=ip, ip_country=(self.headers.get("CF-IPCountry") or "").upper(),
                asn_org=_ASN_CACHE.get(ip, ""), device_components=comps,
                timezone=body.get("timezone", ""), email=body.get("email", ""),
                account_age_days=0.0)
            _resolve_asn_async(ip)
            hits = {}
            try:
                if db_pool:
                    conn = db_pool.getconn()
                    try:
                        hits = risk_engine.check_denylist(
                            conn, risk_engine.identifier_hashes(ctx))
                        counts = risk_engine.load_counts(
                            conn, "", risk_engine.stable_device_id(comps), ip)
                        ctx.accounts_on_device = counts["accounts_on_device"]
                        ctx.accounts_on_ip_subnet = counts["accounts_on_ip_subnet"]
                    finally:
                        db_pool.putconn(conn)
            except Exception as e:
                log.warning(f"signup-check degraded (no registry lookup): {e}")
            a = risk_engine.assess_signup(ctx, hits)
            if a.tier == risk_engine.BLOCK:
                log.error(f"[RISK SIGNUP BLOCK] ip={ip} score={a.score} {[r[0] for r in a.reasons]}")
            self.send_json({"allowed": a.tier != risk_engine.BLOCK, "tier": a.tier,
                            "step_up": a.limits.get("step_up", [])})
            return

        elif path == "/api/admin/risk-action":
            if not self.require_admin_auth():
                return
            action = body.get("action", "")
            try:
                conn = db_pool.getconn()
                try:
                    if action == "deny":
                        # `days` is required and bounded here: an admin can make an entry
                        # permanent by passing 0, but nothing automated can.
                        days = body.get("days", 90)
                        days = None if days == 0 else max(1, min(int(days), 3650))
                        n = risk_engine.add_denylist(
                            conn, {body["kind"]: body["identifier"]},
                            body.get("reason", "manual"), 100, days)
                        self.send_json({"success": True, "added": n})
                    elif action == "clear":
                        n = risk_engine.clear_denylist(conn, body["kind"], body["identifier"])
                        self.send_json({"success": True, "cleared": n})
                    else:
                        self.send_json({"error": "unknown action"}, 400)
                finally:
                    db_pool.putconn(conn)
            except Exception as e:
                log.error(f"Error in /api/admin/risk-action: {e}")
                self.send_json({"error": str(e)}, 500)
            return

        # Start a Dodo Payments checkout. The client names a *tier*, never a product id
        # or an amount - if it could name either, it could name a cheaper one. The price
        # itself is resolved by Dodo from the billing country of the payment method.
        elif path == "/api/billing/checkout":
            clerk_id = self.resolve_clerk_id(body.get("clerk_id", "dev_admin"))
            tier = str(body.get("tier", "")).strip().lower()
            # Same rule as `tier`: a NAME, never an amount or a product id. An unknown or
            # unconfigured interval is refused in create_checkout rather than quietly
            # billed monthly.
            interval = str(body.get("interval", "monthly")).strip().lower()
            if clerk_id == "dev_admin" and not ENABLE_DEV_BYPASS:
                self.send_json({"error": "Sign in to upgrade."}, 401)
                return
            # One subscription per account. Checkout used to sell a second subscription
            # on top of an active one (a Pro user pressing "Get Ultimate"), so the person
            # paid twice and each subscription's renewals/cancellations fought over the
            # plan. An existing subscriber either changes plan in place or is sent to
            # the billing portal.
            email = ""
            existing_sub, current_tier = "", "free"
            if db_pool:
                conn = db_pool.getconn()
                try:
                    with conn.cursor() as cur:
                        row = canonical_user(cur, clerk_id)
                        if row:
                            current_tier = row[2] or "free"
                            cur.execute("SELECT dodo_subscription_id FROM users WHERE id = %s;",
                                        (row[0],))
                            r = cur.fetchone()
                            existing_sub = (r[0] if r else "") or ""
                        # The checkout's customer email comes from the verified identity,
                        # not the request body.
                        email = verified_email_for(cur, clerk_id)
                    conn.commit()
                finally:
                    db_pool.putconn(conn)
            if current_tier in ("pro", "ultimate"):
                if existing_sub and tier in ("pro", "ultimate") and tier != current_tier:
                    result = dodo_payments.change_plan(
                        existing_sub, tier, interval, return_url=f"{PUBLIC_BASE_URL}/?upgraded=1")
                    log.info("billing upgrade clerk=%s %s->%s interval=%s sub=%s changed=%s "
                             "link=%s err=%s", clerk_id, current_tier, tier, interval,
                             existing_sub, bool(result.get("changed")),
                             bool(result.get("payment_link")), result.get("error", ""))
                    analytics.capture("upgrade_attempted", clerk_id, from_tier=current_tier,
                                      to_tier=tier, interval=interval,
                                      ok=bool(result.get("changed")),
                                      via_link=bool(result.get("payment_link")),
                                      error=result.get("error", ""))
                    self.send_json(result, 200 if result.get("changed") else 400)
                    return
                self.send_json({"error": "You already have an active plan. Use Manage "
                                         "billing to change or cancel it.",
                                "code": "already_subscribed"}, 409)
                return
            coin_discount = self._reserve_coin_discount(clerk_id, tier, interval)
            result = dodo_payments.create_checkout(
                tier, clerk_id,
                email=email,
                coin_discount=coin_discount,
                name=str(body.get("name", ""))[:120],
                # Fixed origin, not the request's Origin/Host header.
                return_url=f"{PUBLIC_BASE_URL}/?upgraded=1",
                cancel_url=f"{PUBLIC_BASE_URL}/",
                interval=interval,
                # Server-derived, same header the price band reads. Never from the body:
                # a client that could name its country could name a payment surface we
                # do not intend to offer it.
                country=self.client_country(),
            )
            self.send_json(result, 200 if "checkout_url" in result else 400)
            return

        # Dodo's hosted customer portal: cancel, change card, download invoices. The
        # refund policy always promised "cancel any time from your billing portal" and
        # there was no way to reach one - a customer who can't cancel files a chargeback.
        elif path == "/api/billing/portal":
            clerk_id = self.resolve_clerk_id(body.get("clerk_id", "dev_admin"))
            if self.refuse_anonymous_write(clerk_id):
                return
            customer_id = ""
            if db_pool:
                conn = db_pool.getconn()
                try:
                    with conn.cursor() as cur:
                        row = canonical_user(cur, clerk_id)
                        if row:
                            cur.execute("SELECT dodo_customer_id FROM users WHERE id = %s;",
                                        (row[0],))
                            r = cur.fetchone()
                            customer_id = (r[0] if r else "") or ""
                finally:
                    db_pool.putconn(conn)
            if not customer_id:
                self.send_json({"error": "No billing account found. If you paid recently, "
                                         f"it can take a minute - or write to {SUPPORT_EMAIL}."},
                               404)
                return
            try:
                link = dodo_payments.customer_portal_link(customer_id, f"{PUBLIC_BASE_URL}/profile")
            except Exception as e:
                log.warning("billing portal session failed for %s: %s", clerk_id, e)
                link = ""
            if not link:
                self.send_json({"error": "Could not open billing right now. Please try again."}, 502)
                return
            self.send_json({"url": link})
            return

        # The only thing that may change a plan. A client claiming it paid is not payment,
        # which is why nothing else in this file writes plan_tier.
        # `/webhook/dodo` is the URL actually registered in the Dodo dashboard; the
        # `/api/...` form is what this file originally shipped. Both are served rather
        # than picking one, because the endpoint URL lives in a third-party console
        # nobody here can see from the code, and a webhook that 404s fails the way this
        # one would hurt most: silently, on the request that says a customer has paid.
        elif path in ("/api/webhooks/dodo", "/webhook/dodo"):
            evt = verify_dodo_webhook(getattr(self, "_raw_body", b""), self.headers)
            if evt is None:
                # Logged, because a signature mismatch is indistinguishable from an
                # attack and from a mis-copied signing secret, and the second is far
                # more likely - it took a 400 with no explanation to notice last time.
                log.warning("Dodo webhook rejected: signature did not verify "
                            "(DODO_WEBHOOK_KEY set: %s)", bool(dodo_payments.WEBHOOK_KEY))
                self.send_json({"error": "Verification failed"}, 400)
                return
            ident = dodo_payments.event_identity(evt)
            if ident["type"] in ("payment.failed", "subscription.failed", "subscription.on_hold"):
                _d = evt.get("data") or {}
                log.warning("Dodo %s sub=%s payment=%s clerk=%s amount=%s %s method=%s "
                            "charge_type=%s error_code=%s error=%s", ident["type"],
                            ident["subscription_id"], ident["payment_id"], ident["clerk_id"],
                            _d.get("total_amount"), _d.get("currency"),
                            _d.get("payment_method"), _d.get("charge_type"),
                            _d.get("error_code"), _d.get("error_message"))
                analytics.capture("payment_failed", ident["clerk_id"] or ident["customer_id"] or "dodo",
                                  dodo_event=ident["type"], error_code=_d.get("error_code"),
                                  payment_method=_d.get("payment_method"),
                                  charge_type=_d.get("charge_type"),
                                  amount=_d.get("total_amount"), currency=_d.get("currency"))
            # Every verified Dodo event is recorded, including the ones we don't act on yet
            # (payment.succeeded / payment.failed / subscription.past_due). That gives a
            # per-event audit trail, and a retry is recognised by its webhook-id.
            _wid = self.headers.get("webhook-id", "") or ""
            _first_delivery = False
            if _wid and db_pool:
                _rc = db_pool.getconn()
                try:
                    _first_delivery = webhook_handlers.record_event(_rc, "dodo", _wid, ident["type"])
                finally:
                    db_pool.putconn(_rc)
            # Dunning (#342): tell the customer a renewal failed, once per webhook-id so Dodo's
            # retries of the same delivery are not mailed again. Never fails the webhook.
            if _first_delivery and ident["type"] in dunning.EVENTS:
                dunning.notify(ident, evt)
            if ident["type"] == "subscription.past_due" and db_pool and ident["subscription_id"]:
                # Grace window open: access stays on. Record the deadline; on_hold revokes.
                _pd = (evt.get("data") or {}).get("past_due_ends_at", "")
                _rc = db_pool.getconn()
                try:
                    webhook_handlers.record_past_due(_rc, ident["subscription_id"],
                                                     ident["customer_id"], _pd)
                finally:
                    db_pool.putconn(_rc)
                self.send_json({"received": True, "applied": False, "grace": True})
                return
            if ident["type"] not in dodo_payments.RELEVANT_EVENTS:
                # Acknowledge anything we don't act on, or Dodo retries it for ever.
                self.send_json({"received": True, "applied": False})
                return
            # 503, not a silent 200: with no database the write below cannot happen, and
            # acknowledging would tell Dodo never to retry a customer's upgrade.
            if not db_pool:
                self.send_json({"error": "database unavailable"}, 503)
                return
            try:
                result = apply_dodo_event(ident)
            except Exception as e:
                log.error(f"Dodo webhook could not apply {ident['type']}: {e}")
                telemetry.capture(e, route="dodo-webhook", event_type=ident["type"])
                # 500 so Dodo retries - a dropped upgrade is a customer who paid and got
                # nothing, which is the one failure here that must not be silent.
                self.send_json({"error": "could not apply"}, 500)
                return
            if result is None:
                self.send_json({"received": True, "applied": False})
                return
            clerk_id, new_tier, direction = result
            log.info(f"Dodo webhook {ident['type']}: {clerk_id} -> {new_tier}")
            # The conversion the browser never sees. The page can report a click on
            # Upgrade; only this knows whether money changed hands, and it arrives
            # minutes later on a different connection.
            analytics.capture("plan_changed", clerk_id, plan_tier=new_tier,
                              source="dodo", direction=direction)
            analytics.identify(clerk_id, plan_tier=new_tier, billing="dodo")
            self.send_json({"received": True, "applied": True})
            return

        elif path in ("/api/webhooks/resend", "/webhook/resend"):
            evt = verify_resend_webhook(getattr(self, "_raw_body", b""), self.headers)
            if evt is None:
                self.send_json({"error": "Verification failed"}, 400)
                return
            if not db_pool:
                self.send_json({"error": "database unavailable"}, 503)
                return
            _rc = db_pool.getconn()
            try:
                result = webhook_handlers.handle_resend(_rc, self.headers.get("svix-id", "") or "", evt)
                self.send_json({"success": True, **result})
            except Exception as e:
                _rc.rollback()
                log.error(f"Error in /webhook/resend: {e}")
                self.send_json({"error": "processing failed"}, 500)  # 500 makes Resend retry
            finally:
                db_pool.putconn(_rc)
            return

        elif path == "/api/webhooks/telegram":
            # Messages sent to the bot (/start, /status, /alerts off, /unsubscribe...).
            # Authenticated by the secret Telegram echoes back; without one configured,
            # nothing here is reachable.
            import hmac as _hmac
            import telegram_bot as _tb
            got = self.headers.get("X-Telegram-Bot-Api-Secret-Token", "") or ""
            if not _tb.WEBHOOK_SECRET or not _hmac.compare_digest(got, _tb.WEBHOOK_SECRET):
                self.send_json({"error": "Verification failed"}, 401)
                return
            msg = (body or {}).get("message") or {}
            chat_id = (msg.get("chat") or {}).get("id")
            text = msg.get("text") or ""
            if not chat_id or not db_pool:
                self.send_json({"ok": True})
                return
            _tc = db_pool.getconn()
            try:
                with _tc.cursor() as cur:
                    reply = _tb.handle_command(cur, chat_id, text)
                _tc.commit()
            except Exception as e:
                _tc.rollback()
                log.error(f"Error in telegram webhook: {e}")
                reply = "Something went wrong on our side. Try again in a minute."
            finally:
                db_pool.putconn(_tc)
            # Answered in the webhook response itself (Telegram's documented shortcut): one
            # round trip, and no outbound call to fail.
            self.send_json({"method": "sendMessage", "chat_id": chat_id, "text": reply,
                            "parse_mode": "HTML", "disable_web_page_preview": True})
            return

        elif path in ("/api/webhooks/posthog", "/webhook/posthog"):
            if not webhook_handlers.verify_posthog(self.headers):
                self.send_json({"error": "Verification failed"}, 401)
                return
            if not db_pool:
                self.send_json({"error": "database unavailable"}, 503)
                return
            _rc = db_pool.getconn()
            try:
                result = webhook_handlers.handle_posthog(_rc, getattr(self, "_raw_body", b""))
                self.send_json({"success": True, **result})
            except Exception as e:
                _rc.rollback()
                log.error(f"Error in /webhook/posthog: {e}")
                self.send_json({"error": "processing failed"}, 500)
            finally:
                db_pool.putconn(_rc)
            return

        elif path in ("/api/webhooks/clerk", "/webhook/clerk"):
            evt = verify_clerk_webhook(getattr(self, "_raw_body", b""), self.headers)
            if evt is None:
                self.send_json({"error": "Verification failed"}, 400)
                return
            svix_id = self.headers.get("svix-id", "") or ""
            if svix_id and db_pool:
                _rc = db_pool.getconn()
                try:
                    webhook_handlers.record_event(_rc, "clerk", svix_id, evt.get("type", ""))
                finally:
                    db_pool.putconn(_rc)
            try:
                evt_type = evt.get("type", "")
                data = evt.get("data", {})
                # Clerk Billing `subscription.*` / `subscriptionItem.*` events are NOT
                # acted on. Billing is Dodo's (see dodo_payments.py) and the ToS promises
                # the tier is changed only by Dodo's webhook. These branches used to write
                # plan_tier too - as a Clerk plan slug like "free_user" - so any Clerk
                # Billing event could silently overwrite a Dodo-paid plan.
                if evt_type in ("user.created", "user.updated"):
                    # The only place a *verified* email reaches us from a source the user
                    # cannot forge: this event is signed by Clerk. The email in a profile
                    # POST is whatever the browser sent, which is not something to merge
                    # accounts on.
                    merged = _merge_from_clerk_event(data)
                    if merged:
                        log.info(f"Clerk webhook: merged {merged['merged']} into "
                                 f"{merged['canonical']} at tier={merged['tier']}")

                if evt_type == "user.created":
                    # The authoritative half of the signup gate. /api/security/signup-check
                    # gives the browser an answer before it shows Clerk's form, but that
                    # check runs on the client's side of the wire and is bypassable; this
                    # one runs on a signed event Clerk sends us directly.
                    #
                    # Clerk owns account creation, so we can't refuse it - we suspend
                    # immediately instead, which is the same outcome one request later.
                    clerk_id = data.get("id")
                    emails = data.get("email_addresses") or []
                    email = emails[0].get("email_address", "") if emails else ""
                    if clerk_id and db_pool:
                        conn = db_pool.getconn()
                        try:
                            hashes = risk_engine.identifier_hashes(
                                risk_engine.RiskContext(email=email))
                            hits = risk_engine.check_denylist(
                                conn, {"email": hashes["email"]})
                            if hits.get("email"):
                                with conn.cursor() as cur:
                                    cur.execute(
                                        "INSERT INTO users (clerk_id, email, name, is_suspended, suspension_reason) "
                                        "VALUES (%s, %s, 'User', TRUE, %s) "
                                        "ON CONFLICT (clerk_id) DO UPDATE SET is_suspended = TRUE, "
                                        "suspension_reason = EXCLUDED.suspension_reason;",
                                        (clerk_id, email, "Signup blocked: identifier on deny registry"))
                                    conn.commit()
                                log.error(f"[RISK SIGNUP BLOCK] {clerk_id} ({email}) matched deny registry")
                        finally:
                            db_pool.putconn(conn)
                elif evt_type == "user.deleted":
                    # The person deleted their account in Clerk. Our copy of their data
                    # goes with it (erase_user_data) - the privacy policy says so, and
                    # nothing did it before. Payment records are kept, detached, as books.
                    clerk_id = data.get("id")
                    if clerk_id and clerk_id not in SYNTHETIC_IDENTITIES:
                        if not db_pool:
                            self.send_json({"error": "database unavailable"}, 503)
                            return
                        conn = db_pool.getconn()
                        try:
                            affected = erase_user_data(conn, clerk_id)
                        except Exception:
                            conn.rollback()
                            raise
                        finally:
                            db_pool.putconn(conn)
                        log.info("Clerk webhook: erased %s (%s)", clerk_id,
                                 ", ".join(f"{k}={v}" for k, v in affected.items() if v))
                if evt_type.startswith("organization") and db_pool:
                    _oc = db_pool.getconn()
                    try:
                        # `orgs`, the name it is imported under: `organizations.` raised
                        # NameError on every organization webhook (Sentry PYTHON-2P, 64x).
                        orgs.sync_clerk_event(_oc, evt_type, data)
                    finally:
                        db_pool.putconn(_oc)
                # Other events aren't acted on - add a branch when one needs behaviour.
                self.send_json({"success": True})
            except Exception as e:
                log.error(f"Error in /api/webhooks/clerk: {e}")
                self.send_json({"error": str(e)}, 500)
            return

        else:
            self.send_json({"error": "Endpoint not found"}, 404)


# ==============================================================================
# ADMIN PORTAL HTML (Minimal Dark SaaS)
# ==============================================================================
DOCS_HTML = '<!DOCTYPE html>\n<html lang="en">\n<head>\n<meta charset="UTF-8">\n<meta name="viewport" content="width=device-width, initial-scale=1">\n<script>(function(){try{var t=localStorage.getItem("guaq.theme");if(!t)return;document.documentElement.setAttribute("data-theme",t);document.addEventListener("DOMContentLoaded",function(){var m=document.querySelector("meta[name=theme-color]");if(m)m.setAttribute("content",t==="dark"?"#14110F":"#FFF9EC");});}catch(e){}})();</script>\n<title>API &amp; User Docs - Employed by Guaq AI</title>\n<meta name="description" content="Full API reference, filters, fields, client libraries, and user guides for jobs.guaqai.me.">\n<meta name="theme-color" content="#FFF9EC">\n<link rel="preconnect" href="https://fonts.googleapis.com">\n<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>\n<link href="https://fonts.googleapis.com/css2?family=Bricolage+Grotesque:opsz,wdth,wght@12..96,75..100,200..800&family=Hanken+Grotesk:wght@400..800&family=JetBrains+Mono:wght@400;500;700&display=swap" rel="stylesheet">\n<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns=\'http://www.w3.org/2000/svg\' viewBox=\'0 0 32 32\'%3E%3Cg transform=\'rotate(-4 16 16)\'%3E%3Crect x=\'4\' y=\'5\' width=\'24\' height=\'23\' fill=\'%2314110F\'/%3E%3Crect x=\'2.5\' y=\'3\' width=\'24\' height=\'23\' fill=\'%23CCFF33\' stroke=\'%2314110F\' stroke-width=\'2.5\'/%3E%3Ctext x=\'14.5\' y=\'21.5\' font-family=\'Georgia,serif\' font-size=\'19\' font-weight=\'bold\' fill=\'%2314110F\' text-anchor=\'middle\'%3EE%3C/text%3E%3C/g%3E%3C/svg%3E">\n<style>\n:root{\n  --ink:#14110F;--cream:#FFF9EC;--violet:#6C3BF4;--lime:#CCFF33;--turq:#1DE9B6;--muted:#544F47;\n  --bg:#FFF9EC;--surface:#FFFFFF;--surface-2:#F3EFE3;--line:#14110F;--text:#14110F;\n  --line-soft:rgba(20,17,15,.62);\n  --sh:3px 3px 0 rgba(20,17,15,.16);--sh-lg:5px 5px 0 rgba(20,17,15,.16);\n  --bd:1.5px solid var(--line-soft);\n  --lime-soft:#EDF7C8;\n  --ok:#0E8A5F;--warn:#9C6317;--bad:#B23A2E;\n}\n:root[data-theme="dark"]{\n  --bg:#14110F;--surface:#211D19;--surface-2:#2C2721;--line:#FFF9EC;--text:#FFF9EC;--muted:#BDB4A6;\n  --line-soft:rgba(255,249,236,.42);\n  --sh:3px 3px 0 rgba(255,249,236,.13);--sh-lg:5px 5px 0 rgba(255,249,236,.13);\n  --bd:1.5px solid var(--line-soft);\n  --lime-soft:rgba(204,255,51,.16);\n  --ok:#4FD69B;--warn:#E0A548;--bad:#E86A5C;\n}\n@media (prefers-color-scheme: dark){\n  :root:not([data-theme="light"]){\n    --bg:#14110F;--surface:#211D19;--surface-2:#2C2721;--line:#FFF9EC;--text:#FFF9EC;--muted:#BDB4A6;\n    --line-soft:rgba(255,249,236,.42);\n    --sh:3px 3px 0 rgba(255,249,236,.13);--sh-lg:5px 5px 0 rgba(255,249,236,.13);\n    --bd:1.5px solid var(--line-soft);--lime-soft:rgba(204,255,51,.16);\n    --ok:#4FD69B;--warn:#E0A548;--bad:#E86A5C;\n  }\n}\n*{margin:0;padding:0;box-sizing:border-box}\nhtml{scroll-behavior:smooth}\nbody{background:var(--bg);color:var(--text);font-family:\'Hanken Grotesk\',system-ui,sans-serif;\n  font-size:15px;line-height:1.6}\nh1,h2,h3,.disp{font-family:\'Bricolage Grotesque\',system-ui,sans-serif;font-weight:800;\n  letter-spacing:-.01em;text-wrap:balance}\ncode,pre,.mono{font-family:\'JetBrains Mono\',ui-monospace,monospace}\na{color:var(--violet)}\n.wrap{max-width:1180px;margin:0 auto;padding:0 22px}\n.shell{display:grid;grid-template-columns:250px 1fr;gap:0;min-height:100vh}\nheader.top{position:sticky;top:0;z-index:20;background:var(--bg);border-bottom:var(--bd);\n  padding:14px 22px;display:flex;align-items:center;gap:14px;flex-wrap:wrap;grid-column:1/-1}\n/* Same wordmark as the landing page and the app shell, down to the border weight,\n   the offset shadow and the -4deg tilt. It was a separate 17px rounded-corner\n   variant with a 1.5px border and no shadow -- close enough to pass until the two\n   are seen in one session, which is exactly what clicking Docs does. */\n.logo{display:inline-flex;align-items:baseline;gap:0;text-decoration:none;color:var(--text);\n  font-family:\'Bricolage Grotesque\',sans-serif;font-weight:800;font-size:21px;\n  letter-spacing:-.04em;white-space:nowrap}\n.emp-box{background:var(--lime);border:2px solid var(--ink);color:var(--ink);\n  padding:0 5px;box-shadow:2px 2px 0 var(--ink);transform:rotate(-4deg);\n  display:inline-block;margin-right:-1px;line-height:1.1;font-size:23px}\nheader.top .navr{margin-left:auto;display:flex;gap:10px;align-items:center;flex-wrap:wrap}\n.btn{display:inline-flex;align-items:center;gap:6px;padding:8px 14px;border-radius:9px;\n  border:var(--bd);background:var(--surface);color:var(--text);text-decoration:none;\n  font-weight:700;font-size:13px;box-shadow:var(--sh);white-space:nowrap}\n.btn.primary{background:var(--lime);border-color:var(--ink)}\n:root[data-theme="dark"] .btn.primary,\n@media (prefers-color-scheme: dark){:root:not([data-theme="light"]) .btn.primary{border-color:var(--line)}}\n\nnav.side{border-right:var(--bd);padding:22px 14px;position:sticky;top:57px;\n  align-self:start;height:calc(100vh - 57px);overflow-y:auto}\nnav.side .grp{margin-bottom:18px}\nnav.side .grp-h{font-size:11px;text-transform:uppercase;letter-spacing:.08em;color:var(--muted);\n  font-weight:700;padding:0 10px;margin-bottom:6px}\nnav.side a{display:block;padding:6px 10px;border-radius:7px;color:var(--text);\n  text-decoration:none;font-size:13.5px;font-weight:600}\nnav.side a:hover{background:var(--surface-2)}\n\n/* min-width:0 overrides the grid item\'s default min-width:auto, which otherwise sizes\n   this column to fit the WIDEST unbreakable content inside it (a `pre` code sample\'s\n   longest line) rather than shrinking to the actual track width - the classic CSS Grid\n   overflow trap. Without it, every `overflow-x:auto` below is dead code: the box that\n   was supposed to scroll internally never gets narrow enough to need to, and the whole\n   page scrolls sideways instead. Found on this exact page at 390px. */\nmain{padding:32px 0 100px;min-width:0}\nmain .wrap{max-width:none;margin:0;padding:0 clamp(16px,3.2vw,44px)}\nsection{margin-bottom:52px;scroll-margin-top:70px}\nsection h2{font-size:26px;margin-bottom:6px}\nsection h3{font-size:18px;margin:24px 0 8px}\nsection > p.lede{color:var(--muted);font-size:15.5px;margin-bottom:18px;max-width:none}\np{margin-bottom:12px;max-width:none}\nul,ol{margin:0 0 14px 22px}\nli{margin-bottom:5px}\n\n.card{border:var(--bd);border-radius:12px;background:var(--surface);box-shadow:var(--sh);\n  padding:18px 20px;margin-bottom:16px}\n.hero-card{background:var(--surface);border:var(--bd);border-radius:14px;box-shadow:var(--sh-lg);\n  padding:26px 24px;margin-bottom:30px}\n\npre{background:var(--ink);color:var(--cream);border-radius:10px;padding:16px 18px;\n  overflow-x:auto;font-size:13px;line-height:1.55;margin:12px 0;max-width:100%}\n:root[data-theme="dark"] pre,\n@media (prefers-color-scheme: dark){:root:not([data-theme="light"]) pre{background:#0A0908;border:1px solid var(--line-soft)}}\ncode:not(pre code){background:var(--surface-2);border-radius:4px;padding:1px 6px;font-size:13px;\n  overflow-wrap:anywhere}\n\n.endpoint{border:var(--bd);border-radius:12px;margin-bottom:22px;overflow:hidden}\n.endpoint-h{display:flex;align-items:center;gap:10px;padding:12px 16px;background:var(--surface-2);\n  flex-wrap:wrap}\n.method{font-family:\'JetBrains Mono\',monospace;font-weight:700;font-size:12px;padding:3px 9px;\n  border-radius:6px;background:var(--lime);color:var(--ink);border:1.5px solid var(--ink)}\n.endpoint-path{font-family:\'JetBrains Mono\',monospace;font-weight:600;font-size:14px}\n.endpoint-body{padding:16px}\n.tier-pill{font-size:12px;font-weight:700;padding:2px 8px;border-radius:999px;\n  border:1.5px solid var(--line-soft);margin-left:auto}\n.tier-pill.pro{color:var(--warn);border-color:var(--warn)}\n.tier-pill.ultimate{color:var(--violet);border-color:var(--violet)}\n.tier-pill.org{color:#0B6E58;border-color:var(--turq)}\n:root[data-theme=dark] .tier-pill.org{color:var(--turq)}\n@media (prefers-color-scheme:dark){:root:not([data-theme=light]) .tier-pill.org{color:var(--turq)}}\n\ntable.reftable{width:100%;border-collapse:collapse;font-size:13.5px;margin:10px 0 18px}\ntable.reftable th{text-align:left;font-size:11px;text-transform:uppercase;letter-spacing:.05em;\n  color:var(--muted);padding:7px 10px;border-bottom:1.5px solid var(--line-soft)}\ntable.reftable td{padding:8px 10px;border-bottom:1px solid var(--line-soft);vertical-align:top}\ntable.reftable td.f{font-family:\'JetBrains Mono\',monospace;font-weight:600;white-space:nowrap}\n.req{color:var(--bad);font-weight:700;font-size:11px}\n.opt{color:var(--muted);font-size:11px}\n.tblwrap{overflow-x:auto;max-width:100%}\n\n.callout{border-left:3px solid var(--violet);background:var(--surface-2);border-radius:0 10px 10px 0;\n  padding:12px 16px;margin:14px 0;font-size:14px}\n.callout.warn{border-left-color:var(--warn)}\n.callout.ok{border-left-color:var(--ok)}\n\n.plancards{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:14px;margin:16px 0}\n.plancard{border:var(--bd);border-radius:12px;padding:16px;background:var(--surface)}\n.plancard h3{font-family:\'Bricolage Grotesque\',sans-serif;font-size:15px;margin-bottom:6px}\n.plancard .n{font-size:22px;font-weight:800;font-family:\'Bricolage Grotesque\',sans-serif}\n.plancard ul{margin:8px 0 0 18px;font-size:12.5px;color:var(--muted)}\n\nfooter.docsfoot{border-top:var(--bd);padding:26px 0;margin-top:40px;font-size:13px;color:var(--muted)}\n\n@media (max-width:880px){\n  .shell{grid-template-columns:1fr}\n  nav.side{position:static;height:auto;border-right:none;border-bottom:var(--bd)}\n}\n/* header.top already wraps (flex-wrap) as the backstop that actually prevents overflow -\n   this just keeps it tidy at very narrow widths, matching the app shell\'s own header,\n   which hides its lower-priority buttons below a breakpoint for the same reason. */\n@media (max-width:480px){\n  /* These were display:none, which is why the copy/download/enterprise buttons were missing on a phone. Copy-as-Markdown is arguably MORE useful there, not less: it is how the page gets into an assistant. The header already wraps, so they only need to be small enough to wrap tidily. */\n  .navr{gap:8px}\n  .navr .btn{padding:7px 10px;font-size:12.5px}\n}\n</style>\n</head>\n<body>\n<div class="shell">\n  <header class="top">\n    <a href="/" class="logo"><span class="emp-box">E</span>mployed docs</a>\n    <div class="navr">\n      <a class="btn" href="/#enterprise">For enterprise</a>\n      <a class="btn" id="copymd" href="/docs.md">Copy as Markdown</a>\n      <a class="btn" id="dlmd" href="/docs.md" download="employed-docs.md">Download .md</a>\n      <button class="btn" id="themeBtn" type="button" aria-label="Switch theme" style="cursor:pointer"><svg viewBox="0 0 24 24" width="14" height="14" style="fill:none;stroke:currentColor;stroke-width:2.2"><path d="M21 12.8A9 9 0 1111.2 3a7 7 0 009.8 9.8z"/></svg></button>\n      <a class="btn primary" href="/">Open the app ↗</a>\n    </div>\n  </header>\n\n  <nav class="side">\n    <div class="grp">\n      <div class="grp-h">Guides</div>\n      <a href="#getting-started">Getting started</a>\n      <a href="#how-matching-works">How matching works</a>\n      <a href="#eligibility">Remote &amp; visa eligibility</a>\n      <a href="#dates">Posted vs. seen</a>\n      <a href="#alerts">Telegram alerts</a>\n    </div>\n    <div class="grp">\n      <div class="grp-h">Agents</div>\n      <a href="#agents">Overview &amp; Connectors</a>\n      <a href="#marketplaces">Marketplaces &amp; Browse UIs</a>\n      <a href="#apply-pipeline">Tailor &amp; apply</a>\n      <a href="#prompts">Example Prompts</a>\n    </div>\n    <div class="grp">\n      <div class="grp-h">API reference</div>\n      <a href="#api-overview">Overview</a>\n      <a href="#auth">Authentication</a>\n      <a href="#plans">Plans &amp; quota</a>\n      <a href="#filters">Filter reference</a>\n      <a href="#ep-jobs">GET /v1/jobs</a>\n      <a href="#ep-jobs-count">GET /v1/jobs/count</a>\n      <a href="#ep-jobs-id">GET /v1/jobs/{id}</a>\n      <a href="#ep-companies">GET /v1/companies</a>\n      <a href="#ep-companies-name">GET /v1/companies/{name}</a>\n      <a href="#ep-export">GET /v1/export</a>\n      <a href="#ep-signals">GET /v1/signals/{name}</a>\n      <a href="#ep-intel">GET /v1/intel/{name}</a>\n      <a href="#ep-datasets">GET /v1/datasets</a>\n      <a href="#ep-meta">GET /v1/meta</a>\n      <a href="#fields">Job field reference</a>\n      <a href="#errors">Errors</a>\n    </div>\n    <div class="grp">\n      <div class="grp-h">Support</div>\n      <a href="#support">Get help</a>\n    </div>\n  </nav>\n\n  <main>\n   <div class="wrap">\n\n    <div class="hero-card">\n      <h1 style="font-size:34px;margin-bottom:8px">Docs</h1>\n      <p class="lede" style="margin-bottom:0">Everything for using the product day to day, and everything\n      for building against the API - one live index, updated continuously from real employer\n      career pages.</p>\n    </div>\n\n    <section id="getting-started">\n      <h2>Getting started</h2>\n      <p class="lede">The web app needs nothing beyond signing in. The API needs a Pro or Ultimate plan\n      and a key.</p>\n      <ol>\n        <li>Sign in at <a href="/">jobs.guaqai.me</a> and complete onboarding - your work\n        authorisation, categories and location answers drive matching and eligibility filtering\n        automatically; nothing else on this page is required to use the feed.</li>\n        <li>For API access: upgrade to Pro or Ultimate from your Profile screen.</li>\n        <li>Open <b>Profile → API access</b> and click <b>Create key</b>. The key\n        (<code>guaq_sk_...</code>) is shown exactly once - copy it immediately. Losing it means\n        revoking and issuing a new one; the plaintext is never stored, so nobody, including us,\n        can show it to you again.</li>\n        <li>Send it as <code>Authorization: Bearer guaq_sk_...</code> on every request.</li>\n      </ol>\n      <pre tabindex="0">curl -H "Authorization: Bearer guaq_sk_..." \\\n  "https://jobs.guaqai.me/v1/jobs?domain=tech&location_scope=india&limit=10"</pre>\n    </section>\n\n    <section id="how-matching-works">\n      <h2>How matching works</h2>\n      <p class="lede">The feed you see in the app is scored per-person against your résumé and profile\n      answers. The API is not - it is a plain filtered read of the same underlying rows, with no\n      similarity score, because a script or a notebook has no résumé to score against.</p>\n      <p>In the app, seniority and category preferences carry real weight in ranking - much more than\n      a raw keyword match - because they are things you stated explicitly, and a title alone (with no\n      description text behind most listings) is a thin, noisy signal on its own. A stated fact always\n      outranks a deduced one.</p>\n    </section>\n\n    <section id="eligibility">\n      <h2>Remote &amp; visa eligibility</h2>\n      <p class="lede">"Remote" is not one thing, and the feed does not treat it as one. Two independent\n      questions decide whether a role is actually reachable for you:</p>\n      <ul>\n        <li><b>Where the work happens</b> - on-site, hybrid, or remote (<code>work_mode</code> /\n        <code>work_arrangement</code>).</li>\n        <li><b>What makes you allowed to take it</b> - one of three routes, all of which can apply at\n        once and are chosen as checkboxes in the app, never a single either/or toggle:\n          <ul>\n            <li><b>Authorized</b> - countries you are already permitted to work in (your onboarding\n            answer). A stated refusal to hire outside your country is respected even on a remote\n            posting: "US Remote" still requires US work authorisation.</li>\n            <li><b>Sponsored</b> - abroad, if the employer sponsors a visa. Ranked by how explicitly\n            the posting says so, never by a guess dressed as a fact: a posting that <i>states</i>\n            sponsorship always outranks one merely judged likely, and a stated refusal is always\n            excluded outright.</li>\n            <li><b>Borderless</b> - remote for a foreign employer with no visa involved at all (an\n            employer-of-record or contractor arrangement). Deliberately narrow: this requires the\n            posting to actually say it hires globally, never just "remote" plus a contract role - a\n            great many ordinary remote-but-domestic contract postings would otherwise be\n            miscategorised as visa-free.</li>\n          </ul>\n        </li>\n      </ul>\n      <div class="callout">Via the API, use <code>visa=stated</code> for postings that explicitly say\n      they sponsor, <code>visa=likely</code> to widen to ones judged probable from context (an inferred\n      signal, never presented as a fact), or <code>visa=refused</code> for postings that explicitly\n      rule it out. Omit it and every row is returned regardless of what it says about visas.</div>\n    </section>\n\n    <section id="dates">\n      <h2>Posted vs. seen</h2>\n      <p class="lede">Two different clocks, both preserved rather than collapsed into one.</p>\n      <p><code>posted_at</code> is the employer\'s own stated date, when the posting states one -\n      <code>null</code> when it does not, never defaulted to "today". <code>scraped_at</code> is when\n      this platform first found the row; <code>last_seen_at</code> is the most recent time it was\n      re-confirmed still live on the employer\'s board. A posting can be freshly re-confirmed\n      (<code>last_seen_at</code> just now) while having been originally posted weeks ago\n      (<code>posted_at</code>) - that is normal, and the two should not be read as contradicting each\n      other.</p>\n    </section>\n\n    <section id="alerts">\n      <h2>Telegram alerts</h2>\n      <p class="lede">Connect a Telegram chat from <b>Profile → Manage alerts</b> to get new matches\n      pushed to you instead of checking the feed. Provide your chat ID (message\n      <a href="https://t.me/userinfobot" target="_blank" rel="noopener">@userinfobot</a> to get it,\n      after pressing Start on our bot first - Telegram refuses to message a chat that has never\n      started a conversation with the bot), send a test, and toggle alerts on. Disabling alerts keeps\n      your chat ID on file so turning them back on needs no re-entry.</p>\n    </section>\n\n    <hr style="border:none;border-top:var(--bd);margin:40px 0">\n\n    <section id="agents">\n      <h2>Agents</h2>\n      <div id="clients"></div>\n      <p class="lede">Choose your setup: Remote MCP (Server-Sent Events &amp; Streamable HTTP), Public OAuth 2.0 Code Flow, Universal Agent Skill, Claude Code Plugin Marketplace, Google Antigravity, Cursor, Windsurf, Cline/Roo, or CLI.</p>\n      <div class="callout ok"><b>Why Bundled Connectors (Skills + CLI) Beat Raw MCP:</b><br>      • <b>Zero Parameter Hallucination:</b> Raw MCP only exposes parameter names; LLMs guess invalid values like <code>visa=yes</code> (must be <code>stated</code>, <code>likely</code>, or <code>refused</code>) or <code>location_scope=in</code> (must be <code>india</code>). The bundled Skill teaches the exact filter taxonomy.<br>      • <b>Zero Permission Hangs:</b> Project-scoped (<code>.mcp.json</code>) configurations require interactive approval prompts that silently stall if opened from subfolders. User-scoped connectors and Skills run immediately.<br>      • <b>Execution Fallback:</b> When JSON-RPC bridges disconnect or time out, agents with terminal tools execute <code>npx -y employed-mcp</code> CLI seamlessly without failing the user request.</div>\n      <pre tabindex="0">curl -o guaq_client.py https://jobs.guaqai.me/v1/client\ncurl -o guaq_cli.py    https://jobs.guaqai.me/v1/cli\n# both saved beside each other - the CLI imports the shared client\nexport GUAQ_API_KEY=guaq_sk_...\npython guaq_cli.py jobs --domain tech --location-scope india --limit 10</pre>\n      <h3>1. Remote MCP Server: SSE &amp; Streamable HTTP</h3>\n      <p>Connect directly over the web without installing Python or local node dependencies. Compatible with Claude Desktop, Claude for Work, and remote agent hosts:</p>\n      <pre tabindex="0"># Server-Sent Events (SSE) Transport:\nURL:    https://jobs.guaqai.me/mcp/sse\nHeader: Authorization: Bearer guaq_sk_... (or OAuth Bearer token)\n\n# Streamable HTTP (Stateless JSON-RPC):\nPOST:   https://jobs.guaqai.me/mcp</pre>\n      <p>In <code>claude_desktop_config.json</code> or any remote MCP client config:</p>\n      <pre tabindex="0">{\n  "mcpServers": {\n    "employed-remote": {\n      "url": "https://jobs.guaqai.me/mcp/sse",\n      "transport": "sse",\n      "headers": { "Authorization": "Bearer guaq_sk_..." }\n    }\n  }\n}</pre>\n\n      <h3>2. Public OAuth 2.0 Authorization Code Flow</h3>\n      <p>For applications, Claude Connectors, or agent platforms requiring standard OAuth 2.0 authentication alongside direct API keys:</p>\n      <pre tabindex="0">Authorization URL: https://jobs.guaqai.me/oauth/authorize\nToken URL:         https://jobs.guaqai.me/oauth/token\nScopes:            read:jobs\n\n# Social Profile &amp; Connected Accounts (via Clerk getUserOauthAccessToken):\nGET /api/user/social-profile   # Returns verified GitHub, Google, or LinkedIn profile data</pre>\n\n      <h3>3. Universal Agent Skills (Claude Code, Codex, Cursor, Antigravity)</h3>\n      <p>Install the universal Agent Skill teaching any LLM the exact ATS query taxonomy:</p>\n      <pre tabindex="0"># Universal Skills CLI (Claude Code, Cursor, Windsurf, etc.)\nnpx skills add buddywhitman/resume-cv --skill employed-jobs\n\n# OpenAI Codex\nnpx agent-skills-cli add buddywhitman/resume-cv --agent codex --skill employed-jobs</pre>\n\n      <h3>4. Claude Code Plugin Marketplace (Recommended)</h3>\n      <p>Install both the MCP tools and Agent Skill in one step via Claude Code\'s plugin manager:</p>\n      <pre tabindex="0"># Add our official marketplace, then install the employed plugin:\n/plugin marketplace add buddywhitman/resume-cv\n/plugin install employed@employed-marketplace\n\n# Or run globally via user scope (zero approval prompts everywhere):\nclaude mcp add --scope user employed --env GUAQ_API_KEY=guaq_sk_... -- npx -y employed-mcp\n# (Windows PowerShell: quote the "--" separator: claude mcp add --scope user employed ... "--" npx -y employed-mcp)</pre>\n\n      <h3>5. Google Antigravity (AGY) Plugin</h3>\n      <p>Antigravity automatically discovers the bundled plugin in your workspace under <code>.agents/plugins/employed/</code>. To install globally across all workspaces:</p>\n      <pre tabindex="0"># Symlink or copy to Antigravity global plugins:\n# macOS/Linux:  ~/.gemini/config/plugins/employed\n# Windows:      %USERPROFILE%\\.gemini\\config\\plugins\\employed</pre>\n\n      <h3>6. Cursor Rules &amp; MCP</h3>\n      <p>Cursor automatically reads our bundled rule in <code>.cursor/rules/employed.mdc</code>. To enable native MCP tool calling, add to <code>~/.cursor/mcp.json</code>:</p>\n      <pre tabindex="0">{\n  "mcpServers": {\n    "employed": {\n      "command": "npx",\n      "args": ["-y", "employed-mcp"],\n      "env": { "GUAQ_API_KEY": "guaq_sk_..." }\n    }\n  }\n}</pre>\n\n      <h3>7. Windsurf Cascade Rules &amp; MCP</h3>\n      <p>Windsurf reads <code>.windsurfrules</code> from the workspace. Add MCP server to <code>~/.codeium/windsurf/mcp_config.json</code>:</p>\n      <pre tabindex="0">{\n  "mcpServers": {\n    "employed": {\n      "command": "npx",\n      "args": ["-y", "employed-mcp"],\n      "env": { "GUAQ_API_KEY": "guaq_sk_..." }\n    }\n  }\n}</pre>\n\n      <h3>8. Cline &amp; Roo Code (VS Code Extensions)</h3>\n      <p>Add to <code>cline_mcp_settings.json</code> or <code>roo_code_mcp_settings.json</code>:</p>\n      <pre tabindex="0">{\n  "mcpServers": {\n    "employed": {\n      "command": "npx",\n      "args": ["-y", "employed-mcp"],\n      "env": { "GUAQ_API_KEY": "guaq_sk_..." },\n      "disabled": false,\n      "autoApprove": ["api_meta", "search_jobs", "count_jobs", "get_job", "list_companies", "company_profile", "market_signal"]\n    }\n  }\n}</pre>\n\n      <h3>9. ChatGPT &amp; Custom GPTs (OpenAPI 3.1 Actions)</h3>\n      <p>Import our public OpenAPI 3.1 specification directly into ChatGPT Builder Actions:</p>\n      <pre tabindex="0">Schema URL:  https://jobs.guaqai.me/openapi.json\nAuth Type:   API Key -> Bearer (Header: Authorization: Bearer guaq_sk_...)\nPrivacy URL: https://jobs.guaqai.me/privacy</pre>\n\n      <h3>10. Standalone CLI &amp; Smithery / Multi-Client Installer</h3>\n      <p>Query live postings directly from your shell or configure any client interactively:</p>\n      <pre tabindex="0"># Smithery automated installer:\nnpx -y @smithery/cli mcp add employed-mcp\n\n# Interactive multi-client installer:\nnpx -y mcp-add employed-mcp\n\n# Standalone CLI execution:\nexport GUAQ_API_KEY=guaq_sk_...\nnpx -y employed-mcp jobs --domain tech --location-scope india --limit 10\nnpx -y employed-mcp count --company "Jane Street" --role-type new_grad\nnpx -y employed-mcp company "Stripe"\nnpx -y employed-mcp signals gcc</pre>\n\n      <h3>11. Direct Python (Stdlib-Only, No Node)</h3>\n      <p>On locked-down environments without Node or npm registry access, download the Python files directly:</p>\n      <pre tabindex="0">mkdir -p ~/guaq &amp;&amp; cd ~/guaq\ncurl -o guaq_client.py https://jobs.guaqai.me/v1/client\ncurl -o guaq_mcp.py    https://jobs.guaqai.me/v1/mcp\nclaude mcp add --scope user employed --env GUAQ_API_KEY=guaq_sk_... -- python3 /Users/you/guaq/guaq_mcp.py\n# Windows: "command": "python", "args": ["C:/Users/you/guaq/guaq_mcp.py"]\n# Either way: paths must be absolute - MCP hosts do not start in your folder.\n# Restart the host after editing its config.</pre>\n    </section>\n\n    <section id="marketplaces">\n      <h2>Marketplaces &amp; Browse UIs</h2>\n      <p class="lede">How Employed is discovered and listed across agent directories, plugin marketplaces, and GUI stores.</p>\n      <div class="card">\n        <h3>1. Claude Connectors &amp; Claude Code Marketplace</h3>\n        <p><b>Claude.ai Connectors Browse UI:</b> Anthropic curates certified connectors in Claude for Work/Enterprise. Our remote hosted SSE endpoint (<code>https://jobs.guaqai.me/mcp/sse</code>), Public OAuth 2.0 flow (<code>/oauth/authorize</code> &amp; <code>/oauth/token</code>), and published Privacy Policy/Terms satisfy Anthropic developer connector partnership requirements.</p>\n        <p><b>Claude Code Default Marketplace:</b> By default, Claude Code queries the official Anthropic plugin registry. Anyone can discover and install our connector immediately by adding the marketplace (<code>/plugin marketplace add buddywhitman/resume-cv</code>). To appear in the default un-namespaced browse list, submit a PR to the official Claude Code plugin index repo referencing <code>buddywhitman/resume-cv</code>.</p>\n        <p><b>Smithery &amp; Community Registries:</b> Employed is configured with <code>smithery.yaml</code> at repository root and npm package, indexable via Smithery (<code>smithery.ai</code>), Glama (<code>glama.ai/mcp</code>), PulseMCP (<code>pulsemcp.com</code>), and AgentSkills (<code>agentskills.io</code>).</p>\n      </div>\n      <div class="card">\n        <h3>2. Google Antigravity (AGY) Customizations</h3>\n        <p><b>Local &amp; Project UI:</b> Antigravity automatically detects bundled plugins in <code>.agents/plugins/employed/</code>.</p>\n        <p><b>Global Settings UI:</b> Copying or symlinking to <code>~/.gemini/config/plugins/employed</code> makes Employed show up globally across all Antigravity workspaces and plugin management UIs.</p>\n        <p><b>Ecosystem Registry:</b> Contributed via the Antigravity community plugin index.</p>\n      </div>\n      <div class="card">\n        <h3>3. ChatGPT / OpenAI Codex &amp; GPT Store</h3>\n        <p>OpenAI deprecated legacy plugins in favor of <b>Custom GPTs with Actions</b> in the <b>GPT Store</b>. Anyone can publish a verified Custom GPT using Employed in 4 steps:</p>\n        <ol>\n          <li><b>Create GPT:</b> Open ChatGPT → Explore GPTs → Create. Title: "Employed - Live ATS Job Search &amp; Radar".</li>\n          <li><b>Import Action:</b> Under Actions, choose "Import from URL" and input <code>https://jobs.guaqai.me/openapi.json</code>. Set Authentication to Bearer or OAuth 2.0.</li>\n          <li><b>Verify Domain:</b> Under Builder Profile, verify <code>jobs.guaqai.me</code> via DNS TXT record (<code>openai-domain-verification=...</code>).</li>\n          <li><b>Publish to GPT Store:</b> Add Privacy Policy URL (<code>https://jobs.guaqai.me/privacy</code>) and publish to "Public". The GPT will appear in search results across ChatGPT.</li>\n        </ol>\n      </div>\n    </section>\n\n    <section id="apply-pipeline">\n      <h2>Tailor a resume and apply, end to end</h2>\n      <p class="lede">The plugin bundles skills that chain discovery, tailoring and applying, with you approving every submit.</p>\n      <ol>\n        <li><b>Discover</b> (<code>job-search-from-resume</code>): saves your profile and ranks live roles through the Employed connector (<code>get_my_feed</code>, <code>search_jobs</code>).</li>\n        <li><b>Tailor</b> (<code>resume-tailor</code>): maps each posting requirement to a fact you gave, drafts a one-page resume and short cover note, never inventing skills or numbers.</li>\n        <li><b>Apply</b> (<code>auto-apply</code>): in your own signed-in browser (Claude browser or Chrome extension, Playwright MCP, Cursor or Codex browser tools) it fills the employer\'s own form from an answers sheet you approve once, pauses before every submit, stops at CAPTCHAs, logins and questions it cannot answer truthfully, and keeps to a daily cap.</li>\n        <li><b>Track</b> (<code>track_job</code>): each role is logged as applied, or not applied with the reason, so the Tracker matches what was sent.</li>\n      </ol>\n      <p>Install in Claude Code with <code>/plugin marketplace add Guaq-AI/employed-plugins</code>; other agents install from <a href="https://github.com/Guaq-AI/employed-plugins">github.com/Guaq-AI/employed-plugins</a>. Details: <a href="/connectors#apply-pipeline">/connectors</a>.</p>\n    </section>\n\n    <section id="prompts">\n      <h2>Example Prompts</h2>\n      <p class="lede">Because Employed indexes live positions directly from 17+ ATS platforms with deep deterministic metadata (days open, posting flow, tri-state visa verification, function mix, GCC intensity), prompts can uncover insights impossible on standard aggregators.</p>\n      <div class="card">\n        <h3>1. The "Acute Hiring Pain" Cold-Pitch Arbitrage</h3>\n        <p>Standard job seekers apply to the freshest postings alongside thousands of applicants. This prompt targets roles where the employer has acute hiring bottlenecks and is flexible on requirements.</p>\n        <pre tabindex="0">Inspect &lt;Employer&gt;\'s hiring profile using company &lt;Employer&gt;. Find all engineering roles where days_open exceeds 45 days. Identify the specific tech stack and requirements for those prolonged vacancies, and draft a high-leverage outreach pitch directly addressing that hiring bottleneck.</pre>\n      </div>\n      <div class="card">\n        <h3>2. The "Visa Truth-Teller" (Bypassing Sponsorship Ghosting)</h3>\n        <p>Most job aggregators show generic "equal opportunity" disclaimers, causing visa-requiring applicants to waste hours applying to employers that silently auto-reject at ATS intake.</p>\n        <pre tabindex="0">Find early-career backend engineering roles in the US where visa is strictly stated (contractually stated sponsorship, not inferred), with yoe_min &lt;= 2. Exclude any listing where work_mode is remote unless it explicitly supports borderless hiring. Give me the direct apply ATS URLs.</pre>\n      </div>\n      <div class="card">\n        <h3>3. Stealth Corporate Expansion &amp; Offshore GCC Radar</h3>\n        <p>ATS job creation is the earliest public leading indicator of corporate strategy, often appearing months before quarterly earnings calls.</p>\n        <pre tabindex="0">Run signals gcc and identify multinational enterprises with the highest hiring acceleration in Indian Global Capability Centers over the past 8 weeks. For the top 3, check company &lt;Name&gt; to analyze their local function_mix (core engineering vs operations). Which legacy enterprises are quietly migrating core R&amp;D offshore?</pre>\n      </div>\n      <div class="card">\n        <h3>4. The Non-Tech Enterprise Campus Arbitrage</h3>\n        <p>Thousands of students compete for the same Big Tech campus portals. Meanwhile, Fortune 500 industrial and retail giants have massive engineering budgets and far lower applicant density.</p>\n        <pre tabindex="0">Query live campus listings using jobs with --campus true --grad-year 2026 --domain industrial,retail,energy --role-type new_grad. Group them by employer and highlight which ones require zero prior years of experience (yoe_min=0) and state relocation assistance.</pre>\n      </div>\n      <div class="card">\n        <h3>5. Startup Runway &amp; Stealth Freeze Detector</h3>\n        <p>Evaluate startup offer stability and private market health by checking real hiring momentum.</p>\n        <pre tabindex="0">Check &lt;StartupName&gt; using company &lt;StartupName&gt;. Analyze their 8-week posting_flow and avg_days_open. Has their rate of new postings dropped to zero while existing roles sit unclosed? Tell me whether the hiring velocity indicates acceleration, steady replacement, or an impending stealth freeze.</pre>\n      </div>\n      <div class="card">\n        <h3>6. Tech Stack Migration &amp; Enterprise Rewrite Radar</h3>\n        <p>Discover established enterprises quietly modernizing their architecture to Rust, Go, or Kubernetes for B2B devtool sales, recruiting, or contract bidding.</p>\n        <pre tabindex="0">Query the live index for companies in finance or healthcare with active postings requiring tech=rust or tech=kubernetes. Check their seniority_mix and longest_open_roles. Which established enterprises are undergoing major architectural rewrites, and which specific teams are leading the initiative?</pre>\n      </div>\n    </section>\n\n    <hr style="border:none;border-top:var(--bd);margin:40px 0">\n\n    <section id="api-overview">\n      <h2>API overview</h2>\n      <p class="lede">One plain, filtered, cursor-paginated read of the live jobs index. No résumé\n      scoring, no 1,500-row scoring window - every row your filters match is reachable, in a stable\n      order, resumable with a cursor.</p>\n      <div class="callout ok"><b>Absent filters never exclude.</b> Every parameter below is optional,\n      and omitting one always widens the result, never narrows it by a default you did not ask for.\n      The one place this needs care is <code>visa</code> - most postings say nothing about\n      sponsorship at all, and that silence is not a "no".</div>\n      <p>Base URL: <code>https://jobs.guaqai.me/v1</code>. Machine-readable index (no key required)\n      at <a href="/v1">/v1</a>.</p>\n      <p>Official client libraries &amp; specifications: <a href="/v1/client">Python Client (<code>/v1/client</code>)</a> · <a href="/v1/cli">Python CLI (<code>/v1/cli</code>)</a> · <a href="/v1/mcp">Python MCP Server (<code>/v1/mcp</code>)</a> · <a href="/openapi.json">OpenAPI 3.1 (<code>/openapi.json</code>)</a> · <a href="/docs.md">Markdown Docs (<code>/docs.md</code>)</a>.</p>\n    </section>\n\n    <section id="auth">\n      <h2>Authentication</h2>\n      <p class="lede">Any one of these three, checked in this order:</p>\n      <table class="reftable"><thead><tr><th>Method</th><th>Example</th></tr></thead><tbody>\n        <tr><td class="f">Authorization header</td><td><code>Authorization: Bearer guaq_sk_...</code></td></tr>\n        <tr><td class="f">Custom header</td><td><code>X-API-Key: guaq_sk_...</code></td></tr>\n        <tr><td class="f">Query parameter</td><td><code>?api_key=guaq_sk_...</code></td></tr>\n      </tbody></table>\n      <p>The header form is recommended - a URL with a key in it ends up in shell history and server\n      logs. The query form exists because it is the only one that works pasted straight into a\n      browser tab.</p>\n      <div class="callout warn">Keys are shown once, at creation, and only the SHA-256 hash is ever\n      stored. If you lose one, revoke it from Profile and issue a new one - there is no way for\n      support to recover a lost plaintext key, by design.</div>\n    </section>\n\n    <section id="plans">\n      <h2>Plans &amp; quota</h2>\n      <p class="lede">The API is a paid surface - there is no free-tier API access. Every response\n      carries <code>X-RateLimit-Used</code> and <code>X-RateLimit-Limit</code> headers so a script\n      can back off before being refused rather than after.</p>\n      <div class="plancards">\n        <div class="plancard"><h3>Pro</h3><div class="n">500<span style="font-size:12px"> calls/day</span></div>\n          <ul><li>Max 100 rows per page</li><li>No bulk export</li><li>No market signals</li></ul></div>\n        <div class="plancard"><h3>Ultimate</h3><div class="n">2,000<span style="font-size:12px"> calls/day</span></div>\n          <ul><li>Max 1,000 rows per page</li><li>Bulk export (jsonl/csv/parquet)</li><li>No market signals</li></ul></div>\n        <div class="plancard"><h3>Organisation seat</h3><div class="n">per tier</div>\n          <ul><li>Max 5,000 rows per page</li><li>Bulk export included</li><li>Market signals included</li></ul></div>\n      </div>\n      <p>Quota is counted server-side, per key, per UTC day - not per account and not per IP, so one\n      leaked key can be revoked without touching every other key you hold, and one address behind a\n      shared NAT is never throttled by someone else\'s usage.</p>\n    </section>\n\n    <section id="filters">\n      <h2>Filter reference</h2>\n      <p class="lede">Every filter below applies to <code>/v1/jobs</code>, <code>/v1/jobs/count</code>,\n      <code>/v1/companies</code>, and <code>/v1/export</code> - the same <code>WHERE</code> the row\n      count, the row list, and the bulk export all agree on. List-valued filters accept either\n      repeated params (<code>?domain=tech&amp;domain=finance</code>) or one comma-separated value\n      (<code>?domain=tech,finance</code>) - both are equivalent.</p>\n      <div class="tblwrap" tabindex="0"><table class="reftable">\n      <thead><tr><th>Param</th><th>Type</th><th>Required</th><th>Behaviour</th></tr></thead>\n      <tbody>\n        <tr><td class="f">q</td><td>string</td><td class="opt">optional</td>\n          <td>Substring match against title OR company (case-insensitive).</td></tr>\n        <tr><td class="f">company</td><td>string list</td><td class="opt">optional</td>\n          <td>Exact match (case-insensitive), any of the given names.</td></tr>\n        <tr><td class="f">target_id</td><td>string list</td><td class="opt">optional</td>\n          <td>Exact match on the internal source-board id.</td></tr>\n        <tr><td class="f">domain</td><td>string list</td><td class="opt">optional</td>\n          <td>industry_domain - see <a href="#ep-meta">/v1/meta</a> for the full vocabulary.</td></tr>\n        <tr><td class="f">category</td><td>string list</td><td class="opt">optional</td>\n          <td>Taxonomy path (e.g. <code>engineering/software</code>). A parent path matches every\n          child path AND the parent\'s own uncategorised rows - dropping the parent\'s own rows is how\n          a category filter quietly loses real jobs.</td></tr>\n        <tr><td class="f">role_type</td><td>string list</td><td class="opt">optional</td>\n          <td>internship, new_grad, junior, mid, senior, lead_exec, founding_engineer.</td></tr>\n        <tr><td class="f">employment_type</td><td>string list</td><td class="opt">optional</td>\n          <td>full_time, part_time, internship, contract, and the others in\n          <a href="#ep-meta">/v1/meta</a>.</td></tr>\n        <tr><td class="f">seniority</td><td>string list</td><td class="opt">optional</td>\n          <td>The employer\'s own stated seniority word (e.g. "vp", "principal"), when present -\n          different from the normalised <code>role_type</code> ladder.</td></tr>\n        <tr><td class="f">leadership</td><td>string list</td><td class="opt">optional</td>\n          <td><code>ic</code> or <code>manager</code>. Orthogonal to seniority - a Staff Engineer and\n          an Engineering Manager sit at the same rung and are different jobs.</td></tr>\n        <tr><td class="f">org_type</td><td>string list</td><td class="opt">optional</td>\n          <td>startup, midsize, mnc, unspecified.</td></tr>\n        <tr><td class="f">education</td><td>string list</td><td class="opt">optional</td>\n          <td>education_req - bachelors, masters, phd, unspecified, etc.</td></tr>\n        <tr><td class="f">location_scope</td><td>string list</td><td class="opt">optional</td>\n          <td>Lowercase market bucket: <code>india</code>, <code>us</code>, <code>uk</code>, <code>sg</code>, or a lowercase ISO code for anywhere else (<code>de</code>, <code>ca</code>, <code>jp</code>…); also <code>remote</code> / <code>multiple</code> / <code>unspecified</code>. India is <code>india</code> (not <code>in</code>), the UK is <code>uk</code> (not <code>gb</code>).</td></tr>\n        <tr><td class="f">work_mode</td><td>string list</td><td class="opt">optional</td>\n          <td>on_site, hybrid, remote, unspecified - maps to the <code>work_arrangement</code> field\n          in the response.</td></tr>\n        <tr><td class="f">city</td><td>string list</td><td class="opt">optional</td>\n          <td>Substring match against the free-text location, including known spelling variants\n          (e.g. Bangalore/Bengaluru) - never exact-equality, since the source text is scraped and\n          unnormalised.</td></tr>\n        <tr><td class="f">tech</td><td>string list</td><td class="opt">optional</td>\n          <td>Overlap against <code>tech_stack</code> (case-insensitive).</td></tr>\n        <tr><td class="f">visa</td><td>enum</td><td class="opt">optional</td>\n          <td><code>stated</code> (posting explicitly says it sponsors) · <code>likely</code> (stated\n          OR judged probable - an inferred signal) · <code>refused</code> (explicitly rules it out).\n          Omitted, every row matches regardless of what it says about sponsorship.</td></tr>\n        <tr><td class="f">campus</td><td>boolean</td><td class="opt">optional</td>\n          <td>true/1/yes or false/0/no. Restricts to (or excludes) postings sourced from a\n          student/early-careers board.</td></tr>\n        <tr><td class="f">yoe_min</td><td>integer</td><td class="opt">optional</td>\n          <td>Keeps roles that ask for <b>at least</b> this many years (<code>job.yoe_min ≥ value</code>)\n          - i.e. this raises the floor and excludes junior roles below it.</td></tr>\n        <tr><td class="f">yoe_max</td><td>integer</td><td class="opt">optional</td>\n          <td>Keeps roles that ask for <b>at most</b> this many years (<code>job.yoe_min ≤ value</code>)\n          - i.e. this caps how senior a role\'s stated requirement may be.</td></tr>\n        <tr><td class="f">grad_year</td><td>integer</td><td class="opt">optional</td>\n          <td>Matches a role whose primary cohort year equals this, or whose full list of named\n          cohorts includes it (some postings name more than one, e.g. "2026/2027 batch").</td></tr>\n        <tr><td class="f">seen_after</td><td>ISO date</td><td class="opt">optional</td>\n          <td><code>last_seen_at ≥</code> this date - postings re-confirmed live on/after this date.</td></tr>\n        <tr><td class="f">scraped_after</td><td>ISO date</td><td class="opt">optional</td>\n          <td><code>scraped_at ≥</code> this date - postings first discovered on/after this date. Use\n          this, not <code>posted_at</code> (which reflects the employer\'s own possibly-older date),\n          when what you want is "new to the index since I last checked".</td></tr>\n        <tr><td class="f">active</td><td>boolean</td><td class="opt">optional, default true</td>\n          <td>false includes roles that have since been retired/closed as well as live ones.</td></tr>\n        <tr><td class="f">limit</td><td>integer</td><td class="opt">optional, default 50</td>\n          <td>Rows per page. Capped at your plan\'s <code>max_page_size</code> - see <a href="#plans">Plans</a>.\n          Above the cap, the endpoint returns <code>403</code> rather than silently truncating.</td></tr>\n        <tr><td class="f">cursor</td><td>integer</td><td class="opt">optional</td>\n          <td>The <code>next_cursor</code> from a previous page. Pages by descending <code>id</code>,\n          which stays correct under concurrent inserts - a new row gets a higher id and simply is not\n          in a page you already fetched.</td></tr>\n      </tbody></table></div>\n    </section>\n\n    <section id="ep-jobs">\n      <h2>Endpoints</h2>\n      <div class="endpoint">\n        <div class="endpoint-h"><span class="method">GET</span><span class="endpoint-path">/v1/jobs</span></div>\n        <div class="endpoint-body">\n          <p>The filtered, paginated list. Accepts every filter in the <a href="#filters">reference\n          above</a> plus <code>limit</code> and <code>cursor</code>.</p>\n          <pre tabindex="0">{\n  "data": [ { "id": 8123456, "company": "Acme Corp", "title": "Backend Engineer",\n              "url": "https://...", "location": "Bengaluru, India",\n              "posted_at": "2026-09-10", "scraped_at": "2026-09-11T03:12:00Z",\n              "last_seen_at": "2026-09-13T02:30:00Z", "is_active": true,\n              "industry_domain": "tech", "category_path": "engineering/software/backend",\n              "role_type": "mid", "seniority_label": null, "leadership": "ic",\n              "employment_type": "full_time", "yoe_min": 3, "grad_year": null,\n              "education_req": "bachelors", "clearance_req": "none",\n              "work_arrangement": "hybrid", "location_scope": "india",\n              "visa_supported": null, "visa_likelihood": 0.15, "visa_basis": "country_prior",\n              "relocation_supported": false, "tech_stack": ["python", "postgresql"],\n              "org_type": "startup", "is_campus": false, "target_id": "acme-corp",\n              "inferred_signals": ["visa"] } ],\n  "next_cursor": 8123455,\n  "has_more": true\n}</pre>\n        </div>\n      </div>\n    </section>\n\n    <section id="ep-jobs-count">\n      <div class="endpoint">\n        <div class="endpoint-h"><span class="method">GET</span><span class="endpoint-path">/v1/jobs/count</span></div>\n        <div class="endpoint-body">\n          <p>Same filters as <code>/v1/jobs</code>, no pagination params. Kept as a separate call\n          because it is the expensive half of a page, and most callers paging through a result do\n          not want to pay for a full count on every page.</p>\n          <pre tabindex="0">{ "count": 4821 }</pre>\n        </div>\n      </div>\n    </section>\n\n    <section id="ep-jobs-id">\n      <div class="endpoint">\n        <div class="endpoint-h"><span class="method">GET</span><span class="endpoint-path">/v1/jobs/{id}</span></div>\n        <div class="endpoint-body">\n          <p>One posting by its integer id. Same field shape as one item of <code>/v1/jobs</code>\'s\n          <code>data</code> array. <code>404</code> if the id does not exist.</p>\n        </div>\n      </div>\n    </section>\n\n    <section id="ep-companies">\n      <div class="endpoint">\n        <div class="endpoint-h"><span class="method">GET</span><span class="endpoint-path">/v1/companies</span></div>\n        <div class="endpoint-body">\n          <p>Employers matching the same filters, grouped, with their live role count - the list a\n          caller needs to know what a subsequent <code>company=</code> filter will actually match.\n          Accepts <code>limit</code> (default 200, max 5,000) plus the standard filters.</p>\n          <pre tabindex="0">{ "data": [ { "company": "Acme Corp", "open_roles": 42,\n    "last_seen": "2026-09-13T02:30:00Z", "geographies": 6 } ] }</pre>\n        </div>\n      </div>\n    </section>\n\n    <section id="ep-companies-name">\n      <div class="endpoint">\n        <div class="endpoint-h"><span class="method">GET</span><span class="endpoint-path">/v1/companies/{name}</span>\n          <span class="tier-pill">any paid plan</span></div>\n        <div class="endpoint-body">\n          <p>One employer\'s hiring profile, computed live from their current open postings.\n          URL-encode the company name.</p>\n          <pre tabindex="0">{\n  "company": "Acme Corp", "open_roles": 42, "distinct_locations": 6,\n  "avg_days_open": 18.4,\n  "seniority_mix": { "mid": 20, "senior": 12, "new_grad": 10 },\n  "function_mix": { "engineering": 25, "sales": 8, "operations": 9 },\n  "top_cities": { "bengaluru": 15, "remote": 9 },\n  "tech_stack": { "python": 14, "kubernetes": 9 },\n  "longest_open_roles": [ { "title": "Staff SRE", "location": "Remote", "days_open": 61 } ],\n  "posting_flow": {\n    "company": "Acme Corp",\n    "series": [ { "week": "2026-08-24", "posted": 6 } ],\n    "window_days": 56, "survivorship_safe": true,\n    "caveat": "Counts roles by the employer\'s own posted_at. Only postings still live now are counted, so older weeks undercount by however many of that week\'s roles have since closed."\n  }\n}</pre>\n          <p class="opt" style="font-size:12.5px">All counts are over currently-live postings only -\n          this is a snapshot, not a historical archive of every role ever posted.</p>\n        </div>\n      </div>\n    </section>\n\n    <section id="ep-export">\n      <div class="endpoint">\n        <div class="endpoint-h"><span class="method">GET</span><span class="endpoint-path">/v1/export</span>\n          <span class="tier-pill ultimate">Ultimate / org</span></div>\n        <div class="endpoint-body">\n          <p>Bulk pull of the same filters, streamed - not assembled in memory, so a 300k-row export\n          does not require buffering the whole result set. Add <code>format=jsonl|csv|parquet</code>\n          (default <code>jsonl</code>). Parquet needs <code>pyarrow</code> on the server side; if\n          unavailable the endpoint returns <code>503</code> with a message to use jsonl/csv instead,\n          both of which pandas and polars read directly.</p>\n          <pre tabindex="0">curl -H "Authorization: Bearer guaq_sk_..." \\\n  "https://jobs.guaqai.me/v1/export?domain=tech&format=parquet" -o jobs.parquet</pre>\n        </div>\n      </div>\n    </section>\n\n    <section id="ep-signals">\n      <div class="endpoint">\n        <div class="endpoint-h"><span class="method">GET</span><span class="endpoint-path">/v1/signals/{name}</span>\n          <span class="tier-pill org">Organisation seat only</span></div>\n        <div class="endpoint-body">\n          <p>Market-intelligence views over the live index, sold per organisation seat rather than as\n          a consumer add-on. <code>name</code> is one of:</p>\n          <div class="tblwrap" tabindex="0"><table class="reftable">\n          <thead><tr><th>Name</th><th>Params</th><th>What it returns</th></tr></thead>\n          <tbody>\n            <tr><td class="f">overview</td><td class="opt">none</td><td>Market-wide summary plus scrape-panel health.</td></tr>\n            <tr><td class="f">technologies</td><td class="f">limit</td><td>Technology adoption ranking across live postings.</td></tr>\n            <tr><td class="f">vendors</td><td class="f">category</td><td>ATS/vendor market share within a category; categories listed in the response.</td></tr>\n            <tr><td class="f">flow</td><td class="f">company, weeks</td><td>Posting velocity over time, optionally scoped to one company.</td></tr>\n            <tr><td class="f">india</td><td class="opt">none</td><td>India-specific hiring overview.</td></tr>\n            <tr><td class="f">gcc</td><td class="f">limit</td><td>Global-capability-centre hiring intensity by employer.</td></tr>\n            <tr><td class="f">quant</td><td class="f">city</td><td>Quant/finance talent market signals.</td></tr>\n            <tr><td class="f">it_services</td><td class="opt">none</td><td>Headcount-proxy signal for IT-services firms.</td></tr>\n            <tr><td class="f">semis</td><td class="opt">none</td><td>Semiconductor hiring-cycle signal.</td></tr>\n            <tr><td class="f">baskets</td><td class="opt">none</td><td>Pre-defined NSE-listed sector baskets.</td></tr>\n            <tr><td class="f">sector</td><td class="f">tickers (required), label</td><td>A custom index built from the given tickers.</td></tr>\n            <tr><td class="f">function_mix</td><td class="f">ticker (required)</td><td>How one company\'s hiring mix by function has shifted.</td></tr>\n          </tbody></table></div>\n          <p>An individual Pro/Ultimate key gets <code>403 upgrade_required</code> here - signals ship\n          with an organisation seat. Contact <a href="mailto:hello@guaqai.me">hello@guaqai.me</a>.</p>\n        </div>\n      </div>\n    </section>\n\n    <section id="ep-intel">\n      <div class="endpoint">\n        <div class="endpoint-h"><span class="method">GET</span><span class="endpoint-path">/v1/intel/{name}</span>\n          <span class="tier-pill org">Organisation seat only</span></div>\n        <div class="endpoint-body">\n          <p>The hiring-intelligence workspace over your key: the same numbers, from the same cache. Every trend is a chained same-store index over our daily panel, so a careers board we added or repaired never reads as hiring. Entity keys are <code>T:&lt;ticker&gt;</code>, <code>P:&lt;parent&gt;</code>, <code>S:&lt;sector&gt;</code>, <code>I:&lt;industry&gt;</code> (append <code>|sourced</code> to drop inferred classifications), <code>C:&lt;company&gt;</code> or an employer name. <code>GET /v1/intel</code> lists the endpoints.</p>\n          <p><strong>Audiences.</strong> An organisation has one audience (university, government, private_markets or public_markets) and a seat sees that workspace&#39;s endpoints plus the shared ones, on the web and over a key. An endpoint outside it returns <code>403 {"error": "audience_forbidden", "audience": ...}</code>; an organisation with no audience set yet returns <code>403 {"error": "workspace_pending"}</code>. <code>GET /v1/intel</code> lists only the endpoints your key may call. Web-only, session-authenticated (not on <code>/v1</code>): <code>POST /api/intel/syllabus/parse</code> (read a syllabus file into skill terms), <code>POST /api/intel/coverage-request</code> (ask for employers a portfolio could not resolve, by name, website or domain) and <code>POST /api/intel/coverage-status</code> (where each request stands: queued, searching, found_board, live or no_board), and the <code>POST</code> form of <code>lm_portfolio</code>, <code>lm_resolve</code>, <code>lm_portfolio_skills</code> and <code>lm_radar</code> for long lists.</p>\n          <div class="tblwrap" tabindex="0"><table class="reftable">\n          <thead><tr><th>Name</th><th>Params</th><th>What it returns</th></tr></thead>\n          <tbody>\n            <tr><td class="f">tickers</td><td class="f">days</td><td>Every ticker we map to employers, with open roles and same-store change.</td></tr>\n            <tr><td class="f">sectors</td><td class="f">days, level=sector|industry</td><td>Every GICS sector or industry with open roles, same-store change, and how many employers are sourced (constituent lists) vs inferred.</td></tr>\n            <tr><td class="f">entity</td><td class="f">key</td><td>Resolve T:NVDA, P:Alphabet or C:Stripe to the employers it covers.</td></tr>\n            <tr><td class="f">series</td><td class="f">entity, days, dim, key</td><td>Daily chained same-store index for an entity, a slice (country, city, function, seniority, skill) or the whole market.</td></tr>\n            <tr><td class="f">compare</td><td class="f">entity (comma-separated), days, dim, key</td><td>Up to eight entities on one axis, plus each one&#39;s function mix.</td></tr>\n            <tr><td class="f">movers</td><td class="f">kind, group, days, key, min_base, limit, entity, include_coverage</td><td>Largest surges and declines between snapshots, by employer, ticker or market slice. Coverage changes are left out unless asked for.</td></tr>\n            <tr><td class="f">geography</td><td class="f">entity, days, level</td><td>Where an entity or the market is hiring, by country or city.</td></tr>\n            <tr><td class="f">visa / visa_series</td><td class="f">group, country, min_roles, entity, days</td><td>Stated visa-sponsorship share now and over time. Inferred sponsorship is never mixed in.</td></tr>\n            <tr><td class="f">skills</td><td class="f">skills, entity, days</td><td>Share-of-mentions momentum per skill, measured from the last tagging change.</td></tr>\n            <tr><td class="f">visa_breaks</td><td class="f">country, entity, days, min_roles, at, limit</td><td>Dated shifts in the stated sponsorship share, same-store, with a bootstrap p-value. Each row&#39;s <code>coverage</code> says whether our own board or re-tag events fall within 2 days: such a break is not evidence of policy.</td></tr>\n            <tr><td class="f">skill_trends</td><td class="f">days, limit, min_mentions, entity, category</td><td>Emerging, declining and new skills by share of all mentions; with a vendor category, vendor share within it.</td></tr>\n            <tr><td class="f">lm_meta</td><td class="f">none</td><td>Persona analytics from the live index start here: vocabularies, concept and programme presets, limits. The other <code>lm_*</code> take the common filters country, city, function, category, seniority, education, yoe, level, arrangement, skill, entity, sector, funding_stage, listed, hq.</td></tr>\n            <tr><td class="f">lm_breakdown / lm_skills / lm_concepts / lm_curriculum</td><td class="f">by, focus, c, taught, programme, limit</td><td>Universities: demand pivots, ranked skills, concept demand and syllabus coverage.</td></tr>\n            <tr><td class="f">lm_employers</td><td class="f">sort, limit, min_roles</td><td>Employers ranked, with sourced headquarters and inferred home labelled apart. Growth that cannot be stated is null with <code>growth_flag</code>.</td></tr>\n            <tr><td class="f">lm_flow</td><td class="f">by, keys, weeks, forecast, country, city, function, seniority, education, level, skill</td><td>Weekly first-seen postings (new boards excluded) with an optional damped-trend forecast and 80% interval. A city&#39;s history starts when we read that city at scale.</td></tr>\n            <tr><td class="f">lm_region / lm_regions / lm_fdi / lm_clusters</td><td class="f">country, city, regions, peers, candidates, within, weights</td><td>Government: region scorecards, foreign employers and prospects, cluster ranking.</td></tr>\n            <tr><td class="f">lm_portfolio / lm_peers / lm_screener / lm_market_map / lm_radar</td><td class="f">companies, company, peers, listed, min_roles, min_base, kw, sort</td><td>Investors: portfolio hiring, peer benchmark, private-company screener, theme map and threat radar.</td></tr>\n            <tr><td class="f">lm_search / lm_resolve / lm_portfolio_skills</td><td class="f">kind, q, companies, companies_nl, kw, limit</td><td>Pickers and portfolio mode: typeahead over every employer and place (aliases included), a resolution status per pasted company name, and the skills, vendor and keyword mentions in a portfolio&#39;s postings.</td></tr>\n            <tr><td class="f">lm_concept_check / lm_skill_tree</td><td class="f">c, q, sort, filters</td><td>Concept builder and skill browser: a live count and how a custom concept is matched, sample postings, suggestions when it is thin, and skills grouped by taxonomy area.</td></tr>\n            <tr><td class="f">lm_programmes / lm_programme / lm_programme_compare</td><td class="f">q, plevel, programme, programmes, taught, scope, city, country</td><td>Universities: the tiered programme catalogue (level, discipline, programme, specialisation) and per-programme demand: live entry roles, employers, cities, skills taught vs demanded, education fit, internships, stated entry salary, batches, trend, abroad roles.</td></tr>\n            <tr><td class="f">lm_unit / lm_unit_compare / lm_match / lm_skill_groups</td><td class="f">unit, units, terms, q, sort, area, priority_cities</td><td>Universities: demand for a campus, school or department you define and side-by-side units; how a custom skill is matched before saving; every tracked skill grouped by area. Market-side data only.</td></tr>\n            <tr><td class="f">lm_employers</td><td class="f">sort, limit, min_roles</td><td>Employers ranked, with sourced headquarters and inferred home labelled apart. Growth that cannot be stated is null with <code>growth_flag</code>.</td></tr>\n            <tr><td class="f">lm_flow</td><td class="f">by, keys, weeks, forecast, country, city, function, seniority, education, level, skill</td><td>Weekly first-seen postings (new boards excluded) with an optional damped-trend forecast and 80% interval. A city&#39;s history starts when we read that city at scale.</td></tr>\n            <tr><td class="f">lm_region / lm_regions / lm_fdi / lm_clusters</td><td class="f">country, city, regions, peers, candidates, within, weights</td><td>Government: region scorecards, foreign employers and prospects, cluster ranking.</td></tr>\n            <tr><td class="f">lm_portfolio / lm_peers / lm_screener / lm_market_map / lm_radar</td><td class="f">companies, company, peers, listed, min_roles, min_base, kw, sort</td><td>Investors: portfolio hiring, peer benchmark, private-company screener, theme map and threat radar.</td></tr>\n            <tr><td class="f">lifecycle</td><td class="f">entity (required), days</td><td>Days open, share closed the same day, repost rate.</td></tr>\n            <tr><td class="f">earnings</td><td class="f">none</td><td>Hiring before each earnings report next to the share move. Descriptive only.</td></tr>\n            <tr><td class="f">roles / facets</td><td class="f">the /v1/jobs filters, entity</td><td>The live postings behind any view, and their facet counts.</td></tr>\n            <tr><td class="f">overview, company, vendors, technologies, flow, news</td><td class="f">as in the workspace</td><td>The remaining workspace views.</td></tr>\n          </tbody></table></div>\n          <p>Trial organisations see 30 days of history (<code>days</code> is clamped); paid organisations see the whole panel. CLI: <code>guaq intel series --entity T:NVDA --days 90</code>. Python: <code>Guaq(key).intel(&quot;compare&quot;, entity=[&quot;T:NVDA&quot;, &quot;T:AMD&quot;])</code>.</p>\n        </div>\n      </div>\n    </section>\n\n    <section id="ep-datasets">\n      <div class="endpoint">\n        <div class="endpoint-h"><span class="method">GET</span><span class="endpoint-path">/v1/datasets[/{name}[/{file}]]</span>\n          <span class="tier-pill org">Team and Enterprise organisations</span></div>\n        <div class="endpoint-body">\n          <p>Daily point-in-time Parquet panels in a Hive layout (<code>&lt;dataset&gt;/date=YYYY-MM-DD/part-0.parquet</code>), readable as one table by polars, DuckDB, pandas, Spark, Athena or a Snowflake external stage. The catalog lists every partition with rows, bytes and sha256.</p>\n          <div class="tblwrap" tabindex="0"><table class="reftable">\n          <thead><tr><th>Dataset</th><th>Grain</th><th>What</th></tr></thead>\n          <tbody>\n            <tr><td class="f">company_daily</td><td>employer x day</td><td>Open roles, opened, closed, median age, ticker mapping, coverage_step and first_seen flags.</td></tr>\n            <tr><td class="f">company_breakdown</td><td>employer x day x dimension x key</td><td>Roles by function, seniority, country, city, skill and stated visa.</td></tr>\n            <tr><td class="f">market_breakdown</td><td>day x dimension x key</td><td>Market totals, raw and with coverage changes removed.</td></tr>\n            <tr><td class="f">entity_map</td><td>employer x day</td><td>Security master as of each day: issuer, ticker, exchange, country, parent.</td></tr>\n            <tr><td class="f">ticker_features</td><td>ticker x day</td><td>Chained same-store hiring index, 7d and 28d change, coverage events, knowledge_ts.</td></tr>\n            <tr><td class="f">earnings_events</td><td>report</td><td>Hiring before each earnings report next to the share move.</td></tr>\n          </tbody></table></div>\n          <p>Counts are raw; drop rows flagged <code>coverage_step</code> or <code>first_seen</code> to rebuild same-store series. Files may redirect to a short-lived S3-compatible link. CLI: <code>guaq datasets company_daily --download ./employed --since 2026-10-01</code>, then <code>pl.scan_parquet(&quot;employed/company_daily/**/*.parquet&quot;, hive_partitioning=True)</code>.</p>\n        </div>\n      </div>\n    </section>\n\n    <section id="ep-meta">\n      <div class="endpoint">\n        <div class="endpoint-h"><span class="method">GET</span><span class="endpoint-path">/v1/meta</span></div>\n        <div class="endpoint-body">\n          <p>Your own plan, quota, and the exact vocabularies the filters above accept - the\n          authoritative list, since these are extended over time.</p>\n          <pre tabindex="0">{\n  "tier": "ultimate", "scope": "user",\n  "entitlements": { "api_calls_per_day": 2000, "max_page_size": 1000,\n                    "bulk_export": true, "signals": false },\n  "calls_today": 42, "quota": 2000,\n  "job_fields": [ "id", "company", "title", "..." ],\n  "domains": [ "tech", "finance", "..." ],\n  "role_types": [ "internship", "new_grad", "junior", "mid", "senior", "lead_exec", "founding_engineer" ],\n  "employment_types": [ "full_time", "..." ],\n  "cities": [ "bangalore", "..." ],\n  "freshness": { "as_of": "...", "last_read_at": "...", "share_read_24h": 0.0,\n                 "median_age_hours": 0.0, "postings_first_seen_24h": 0,\n                 "first_seen_per_day": [ ... ], "sources": [ { "source": "...", "median_age_hours": 0.0 } ] }\n}</pre>\n          <p><code>freshness</code> states how old the data is: when the newest board was read, the share of boards read in the last 24 hours, the median board age in hours, and the same per source type. Cached for two minutes.</p>\n        </div>\n      </div>\n    </section>\n\n    <section id="fields">\n      <h2>Job field reference</h2>\n      <p class="lede">Every field <code>/v1/jobs</code>, <code>/v1/jobs/{id}</code>, and\n      <code>/v1/export</code> return. Adding a field here is additive and safe to depend on; a field\n      is never silently renamed or removed once shipped.</p>\n      <div class="tblwrap" tabindex="0"><table class="reftable">\n      <thead><tr><th>Field</th><th>Type</th><th>Meaning</th></tr></thead>\n      <tbody>\n        <tr><td class="f">id</td><td>integer</td><td>Stable row id. Use as the pagination cursor.</td></tr>\n        <tr><td class="f">company</td><td>string</td><td>Employer name.</td></tr>\n        <tr><td class="f">title</td><td>string</td><td>Posting title, cleaned of location/date/salary text some sources mash in.</td></tr>\n        <tr><td class="f">url</td><td>string</td><td>The apply link.</td></tr>\n        <tr><td class="f">location</td><td>string or null</td><td>Free-text, as scraped - not normalised, which is why <code>city=</code> filters by substring rather than equality.</td></tr>\n        <tr><td class="f">posted_at</td><td>string (YYYY-MM-DD) or null</td><td>Employer-stated date. <code>null</code> means not stated - never defaulted to today.</td></tr>\n        <tr><td class="f">scraped_at</td><td>timestamp</td><td>When this platform first found the row.</td></tr>\n        <tr><td class="f">last_seen_at</td><td>timestamp</td><td>Most recent re-confirmation that the posting is still live.</td></tr>\n        <tr><td class="f">is_active</td><td>boolean</td><td>False once the posting is retired/closed.</td></tr>\n        <tr><td class="f">industry_domain</td><td>string</td><td>Coarse field, e.g. tech, finance, life_sciences - see /v1/meta.</td></tr>\n        <tr><td class="f">category_path</td><td>string or null</td><td>Finer taxonomy path, e.g. <code>engineering/software/backend</code>.</td></tr>\n        <tr><td class="f">role_type</td><td>string</td><td>Seniority rung - internship, new_grad, junior, mid, senior, lead_exec, founding_engineer.</td></tr>\n        <tr><td class="f">seniority_label</td><td>string or null</td><td>The employer\'s own word (e.g. "vp"), kept alongside the normalised ladder since the two don\'t always agree.</td></tr>\n        <tr><td class="f">leadership</td><td>string or null</td><td><code>ic</code> or <code>manager</code>; unknown for roles where it doesn\'t clearly apply (e.g. Product Manager).</td></tr>\n        <tr><td class="f">employment_type</td><td>string</td><td>full_time, part_time, internship, contract, and others - see /v1/meta.</td></tr>\n        <tr><td class="f">yoe_min</td><td>integer</td><td>Minimum years of experience the posting asks for. 0 for internship/new_grad.</td></tr>\n        <tr><td class="f">grad_year</td><td>integer or null</td><td>Named graduation cohort, when the posting states one.</td></tr>\n        <tr><td class="f">education_req</td><td>string</td><td>bachelors, masters, phd, unspecified, etc.</td></tr>\n        <tr><td class="f">clearance_req</td><td>string</td><td>A stated security-clearance requirement, or "none".</td></tr>\n        <tr><td class="f">work_arrangement</td><td>string or null</td><td>on_site, hybrid, remote, or unspecified.</td></tr>\n        <tr><td class="f">location_scope</td><td>string or null</td><td>Lowercase market bucket: <code>india</code>, <code>us</code>, <code>uk</code>, <code>sg</code>, or a lowercase ISO code for anywhere else (<code>de</code>, <code>ca</code>, <code>jp</code>…); also <code>remote</code> / <code>multiple</code> / <code>unspecified</code>. India is <code>india</code> (not <code>in</code>), the UK is <code>uk</code> (not <code>gb</code>).</td></tr>\n        <tr><td class="f">visa_supported</td><td>boolean or null</td><td>Tri-state: true = posting states it sponsors, false = posting states it does not, null = not mentioned. Never a fact fabricated from silence.</td></tr>\n        <tr><td class="f">visa_likelihood</td><td>float or null</td><td>0–1 estimate used only when <code>visa_supported</code> is null - an inference, not a statement.</td></tr>\n        <tr><td class="f">visa_basis</td><td>string or null</td><td>Which signal produced the likelihood estimate.</td></tr>\n        <tr><td class="f">relocation_supported</td><td>boolean</td><td>Whether the posting states relocation assistance.</td></tr>\n        <tr><td class="f">tech_stack</td><td>string array</td><td>Canonical technology/skill tokens detected in the posting.</td></tr>\n        <tr><td class="f">org_type</td><td>string or null</td><td>startup, midsize, mnc, or unspecified.</td></tr>\n        <tr><td class="f">is_campus</td><td>boolean</td><td>Sourced from a student/early-careers board rather than the employer\'s general listing.</td></tr>\n        <tr><td class="f">target_id</td><td>string</td><td>Internal id of the source board this posting came from - useful for grouping postings by source.</td></tr>\n        <tr><td class="f">inferred_signals</td><td>string array</td><td>Which of the above fields were DEDUCED rather than read directly from the posting text (e.g. <code>["visa","education"]</code>) - a stated fact is always ranked above a deduced one wherever this applies.</td></tr>\n      </tbody></table></div>\n    </section>\n\n    <section id="errors">\n      <h2>Errors</h2>\n      <p class="lede">Every error is JSON with an <code>error</code> string. Some carry extra context -\n      <code>upgrade_required</code> and <code>tier</code> when a plan is the blocker,\n      <code>quota</code>/<code>used</code> when it\'s the daily limit.</p>\n      <table class="reftable"><thead><tr><th>Status</th><th>Meaning</th></tr></thead><tbody>\n        <tr><td class="f">400</td><td>Malformed filter value (e.g. a non-integer <code>yoe_min</code>).</td></tr>\n        <tr><td class="f">401</td><td>Missing, malformed, unknown, or revoked API key.</td></tr>\n        <tr><td class="f">403</td><td>Key is valid but the plan doesn\'t include this endpoint, or <code>limit</code> exceeds your plan\'s page-size cap.</td></tr>\n        <tr><td class="f">404</td><td>The id/company/signal named doesn\'t exist.</td></tr>\n        <tr><td class="f">429</td><td>Daily quota exhausted. Resets at 00:00 UTC.</td></tr>\n        <tr><td class="f">503</td><td>A dependency needed for this request isn\'t available on this deployment (e.g. Parquet export without pyarrow installed).</td></tr>\n      </tbody></table>\n    </section>\n\n    <section id="support">\n      <h2>Get help</h2>\n      <p class="lede">Two ways to reach us, and one way to track what happens after.</p>\n      <ul>\n        <li><b>Sign in and raise a ticket</b> from <b>Profile → Support</b>. You\'ll see the full\n        reply thread and current status right there - nothing gets lost in an inbox.</li>\n        <li><b>Email <a href="mailto:support@guaqai.me">support@guaqai.me</a></b> directly for\n        anything that doesn\'t need an account, including sign-in problems.</li>\n        <li><b>Enterprise / market-intelligence enquiries:</b>\n        <a href="mailto:hello@guaqai.me">hello@guaqai.me</a>.</li>\n      </ul>\n    </section>\n\n   </div>\n   <footer class="docsfoot"><div class="wrap">\n     <p>Employed by Guaq AI · <a href="/">jobs.guaqai.me</a> ·\n     <a href="mailto:support@guaqai.me">support@guaqai.me</a></p>\n   </div></footer>\n  </main>\n</div>\n<script>\n/* Plain link first: /docs.md is a real URL, so without JS, without clipboard permission,\n   or over plain http this still hands the reader the file. The handler only upgrades it. */\ndocument.getElementById("copymd").addEventListener("click", function(e){\n  if (!navigator.clipboard) return;\n  e.preventDefault();\n  var b = this;\n  fetch("/docs.md").then(function(r){ return r.text(); })\n    .then(function(t){ return navigator.clipboard.writeText(t); })\n    .then(function(){\n      b.textContent = "Copied";\n      setTimeout(function(){ b.textContent = "Copy as Markdown"; }, 1600);\n    })\n    .catch(function(){ location.href = "/docs.md"; });\n});\ndocument.getElementById("themeBtn").addEventListener("click", function(){\n  var attr = document.documentElement.getAttribute("data-theme");\n  var curDark = attr ? attr === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;\n  var next = curDark ? "light" : "dark";\n  document.documentElement.setAttribute("data-theme", next);\n  try { localStorage.setItem("guaq.theme", next); } catch (e) {}\n  var meta = document.querySelector("meta[name=theme-color]");\n  if (meta) meta.setAttribute("content", next === "dark" ? "#14110F" : "#FFF9EC");\n});\n</script>\n</body>\n</html>\n'

# Design brief P1: Docs wore its own header and token set. It now carries the shared public
# header (b2b_pages.header_html), with the rules that header needs scoped to header.site-header
# so they cannot touch the docs layout, and the docs-only actions (Copy as Markdown, Download)
# moved into the page's title card. The element ids the page script looks up are unchanged.
_DOCS_HEADER_CSS = """
:root{--top-h:64px;--ctl-h:40px}
header.site-header{position:sticky;top:0;z-index:70;background:var(--bg);border-bottom:var(--bd);grid-column:1/-1}
header.site-header .nav{display:flex;align-items:center;gap:16px;min-height:var(--top-h);padding:0 24px}
header.site-header .logo{font-family:'Bricolage Grotesque',sans-serif;font-weight:800;font-size:24px;display:flex;align-items:baseline;letter-spacing:-.04em;white-space:nowrap;min-width:0;color:var(--text);text-decoration:none}
header.site-header .logo .emp-box{font-size:26px;padding:0 5px;margin-right:-1px}
header.site-header .logo .emp-text{text-transform:lowercase;font-size:25px;margin-left:1px}
header.site-header .logo-by{font-size:13px;opacity:.6;font-weight:500;letter-spacing:0;margin-left:8px}
header.site-header .nav .links{margin-left:auto;display:flex;align-items:center;gap:18px;flex:none}
header.site-header .nav .links a.n{font-weight:700;font-size:14.5px;white-space:nowrap;color:var(--text);text-decoration:none;padding:6px 4px}
header.site-header .nav .links a.n:hover{background:var(--lime);color:var(--ink)}
header.site-header .nav-actions{display:flex;align-items:center;gap:10px;margin-left:18px;flex:none}
header.site-header .nav:not(.collapsed) .nav-actions{margin-left:0}
header.site-header .btn{padding:10px 18px;font-size:14px;border-radius:0;box-shadow:var(--sh)}
header.site-header .btn.primary{box-shadow:3px 3px 0 var(--ink);color:var(--ink)}
header.site-header .nav:not(.collapsed) .hamburger-btn{display:none}
header.site-header .icon-btn{width:var(--ctl-h);height:var(--ctl-h);border:var(--bd);background:var(--surface);display:grid;place-items:center;flex:none;box-shadow:2px 2px 0 var(--line);cursor:pointer;color:var(--text)}
header.site-header .icon-btn svg{width:18px;height:18px;stroke:currentColor;fill:none;stroke-width:2.2}
header.site-header .menu-cta{display:none}
header.site-header .hamburger-btn .ico-close{display:none}
header.site-header .hamburger-btn[aria-expanded="true"] .ico-burger{display:none}
header.site-header .hamburger-btn[aria-expanded="true"] .ico-close{display:block}
header.site-header .nav.collapsed{position:relative;flex-wrap:nowrap;gap:8px;padding:0 14px}
header.site-header .nav.collapsed .nav-actions{gap:8px;margin-left:auto}
header.site-header .nav.collapsed .nav-actions .btn{padding:8px 12px}
header.site-header .b-hdr .hamburger-btn,header.site-header .nav.collapsed .hamburger-btn{margin-left:0;padding:10px}
header.site-header .nav.collapsed .logo{font-size:22px}
header.site-header .nav.collapsed .logo .emp-text{font-size:22px}
header.site-header .nav.collapsed .logo .emp-box{font-size:23px}
header.site-header .nav.collapsed .links{display:none}
header.site-header .nav.collapsed .links.open{display:flex;position:fixed;top:var(--top-h);left:0;right:0;bottom:0;background:var(--bg);z-index:65;flex-direction:column;padding:8px 28px 28px;margin-left:0;gap:0;overflow-y:auto}
header.site-header .nav.collapsed .links.open a.n{font-family:'Bricolage Grotesque',sans-serif;font-weight:800;font-size:clamp(26px,7vw,38px);padding:22px 6px;white-space:normal;border-bottom:2px solid var(--line-soft)}
header.site-header .nav.collapsed .links.open .menu-cta{display:flex;gap:12px;margin-top:auto;padding-top:22px;flex-wrap:wrap}
header.site-header .nav.collapsed .links.open .menu-cta .btn{flex:1 1 150px;justify-content:center;font-size:19px;font-weight:800;padding:16px 18px}
nav.side{top:var(--top-h);height:calc(100vh - var(--top-h))}
.doc-tools{display:flex;gap:10px;flex-wrap:wrap;margin-top:16px}
@media (max-width:860px){.doc-tools .btn{padding:8px 12px}}
"""
_DOCS_THEME_BTN = (
    '<button class="icon-btn" id="themeBtn" type="button" aria-label="Switch theme">'
    '<svg viewBox="0 0 24 24"><path d="M21 12.8A9 9 0 1111.2 3a7 7 0 009.8 9.8z"/></svg></button>')


def _docs_with_shared_header(html: str) -> str:
    start = html.index('<header class="top">')
    end = html.index("</header>", start) + len("</header>")
    header = b2b_pages.header_html(_SITE_LOGO, extra_actions=_DOCS_THEME_BTN)
    tools = ('<div class="doc-tools"><a class="btn" id="copymd" href="/docs.md">Copy as Markdown</a>'
             '<a class="btn" id="dlmd" href="/docs.md" download="employed-docs.md">Download .md</a></div>')
    html = html[:start] + header + html[end:]
    marker = "career pages.</p>\n    </div>"
    if marker not in html:
        raise AssertionError("docs title card changed; update _docs_with_shared_header")
    html = html.replace(marker, "career pages.</p>\n      " + tools + "\n    </div>", 1)
    # Header rules, after the page's own so the shared header wins where they meet.
    return html.replace("</style>", b2b_pages.HEADER_CSS + _DOCS_HEADER_CSS + "</style>", 1)



# ── The same page, as Markdown ───────────────────────────────────────────────────
#
# /docs.md serves what /docs shows, minus the chrome. Two readers wanted it and
# neither is a browser: someone pasting the API reference into an assistant so it
# can write the request for them, and an agent that would rather fetch one file
# than pick nav, sidebar and styling out of 43KB of HTML. The "Copy as Markdown"
# button on the page fetches this too, so both readers get identical text.
#
# Converted from DOCS_HTML rather than kept as a second source file: a copy that can
# drift is worse than no copy, and these docs describe an API people write code
# against. The page stays the thing that is edited.
class _DocsToMarkdown(HTMLParser):
    """Only the tags these docs actually use - h1-h4, p, ul/ol/li, pre, table, a, b, code.

    Deliberately not a general converter. Anything DOCS_HTML does not contain is handled
    by ignoring it, which is the right output for <div> and <span> and an obvious bug the
    day the page grows a tag that matters - test_docs_markdown asserts no raw tag survives.
    """

    SKIP = {"script", "style", "head", "nav", "header"}
    SITE = "https://jobs.guaqai.me"

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.blocks, self.buf = [], []
        self.skip = 0
        self.main = False
        self.pre = False
        self.lists = []          # "ul", or an int counter for an <ol>
        self.table = None        # rows, each a list of cell strings
        self.row = None
        self.href = ""
        self.endpoint_h = False

    def _text(self):
        s = "".join(self.buf)
        self.buf = []
        return s if self.pre else re.sub(r"\s+", " ", s).strip()

    def _flush(self, prefix=""):
        s = self._text()
        if s:
            self.blocks.append(prefix + s)

    def _marker(self):
        """The bullet for the current item. Peeks at an <ol>'s counter; </li> advances it.

        One item can flush twice - its own text, then again after a nested list - and only
        one of those emits, so the number cannot be bumped here.
        """
        indent = "  " * max(0, len(self.lists) - 1)
        if self.lists and self.lists[-1] != "ul":
            return indent + "%d. " % self.lists[-1]
        return indent + "- "

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip += 1
            return
        if self.skip:
            return
        if tag == "main":
            self.main = True
            return
        if not self.main:
            return
        if tag == "pre":
            self._flush()
            self.pre = True
        elif tag in ("ul", "ol"):
            # A nested list interrupts its parent <li> mid-item. Flushing that text with no
            # marker turned "What makes you allowed to take it" into a stray paragraph
            # between two bullet lists.
            self._flush(self._marker() if (self.lists and "".join(self.buf).strip()) else "")
            self.lists.append(1 if tag == "ol" else "ul")
        elif tag == "li":
            self._flush()
        elif tag == "table":
            self._flush()
            self.table = []
        elif tag == "tr":
            self.row = []
        elif tag in ("td", "th"):
            self.buf = []
        elif tag in ("h1", "h2", "h3", "h4", "p"):
            self._flush()
        elif tag == "div" and dict(attrs).get("class") == "endpoint-h":
            # `GET /v1/jobs` is a heading in every sense except the tag it is written with,
            # and it is what a reader scans this file for. As a paragraph it would be
            # invisible in a table of contents and unlinkable.
            self._flush()
            self.endpoint_h = True
        elif self.endpoint_h and tag == "span" and self.buf:
            # <span>GET</span><span>/v1/jobs</span><span class=tier-pill>Ultimate</span> - all
            # adjacent in the markup. "GET/v1/jobs" is not what anyone types, and the plan
            # badge is an aside, not part of the path.
            self.buf.append(" - " if "tier-pill" in dict(attrs).get("class", "") else " ")
        elif tag == "code" and not self.pre:
            self.buf.append("`")
        elif tag in ("b", "strong"):
            self.buf.append("**")
        elif tag == "a":
            self.buf.append("[")
            # A relative href is useless in a file whose whole point is being pasted
            # somewhere else.
            href = dict(attrs).get("href", "")
            self.href = (href if href.startswith(("http", "mailto"))
                     else self.SITE + "/docs" + href if href.startswith("#")
                     else self.SITE + href)

    def handle_endtag(self, tag):
        if tag in self.SKIP:
            self.skip = max(0, self.skip - 1)
            return
        if self.skip or not self.main:
            return
        if tag == "pre":
            body = self._text().strip("\n")
            self.pre = False
            if body:
                self.blocks.append("```\n" + body + "\n```")
        elif tag in ("ul", "ol"):
            self._flush()
            if self.lists:
                self.lists.pop()
        elif tag == "li":
            self._flush(self._marker())
            if self.lists and self.lists[-1] != "ul":
                self.lists[-1] += 1
        elif tag in ("td", "th"):
            if self.row is not None:
                self.row.append(self._text())
        elif tag == "tr":
            if self.table is not None and self.row:
                self.table.append(self.row)
            self.row = None
        elif tag == "table":
            if self.table:
                width = max(len(r) for r in self.table)
                rows = [r + [""] * (width - len(r)) for r in self.table]
                out = ["| " + " | ".join(rows[0]) + " |",
                       "|" + "|".join([" --- "] * width) + "|"]
                out += ["| " + " | ".join(r) + " |" for r in rows[1:]]
                self.blocks.append("\n".join(out))
            self.table = None
        elif tag in ("h1", "h2", "h3", "h4"):
            self._flush("#" * int(tag[1]) + " ")
        elif tag == "p":
            self._flush()
        elif tag == "code" and not self.pre:
            self.buf.append("`")
        elif tag in ("b", "strong"):
            self.buf.append("**")
        elif tag == "a":
            self.buf.append("](" + self.href + ")")
        elif tag == "div" and self.endpoint_h:
            self.endpoint_h = False
            self._flush("### ")
        elif tag == "main":
            self._flush()
            self.main = False

    def handle_data(self, data):
        if not self.skip and self.main:
            self.buf.append(data)


_DOCS_MD_CACHE = None


def docs_markdown() -> str:
    """DOCS_HTML as Markdown. Converted once - the source is a module constant."""
    global _DOCS_MD_CACHE
    if _DOCS_MD_CACHE is None:
        p = _DocsToMarkdown()
        p.feed(re.sub(r'<div class="doc-tools">.*?</div>', "", DOCS_HTML, count=1, flags=re.S))
        p.close()
        _DOCS_MD_CACHE = ("<!-- " + _DocsToMarkdown.SITE + "/docs -->\n\n" +
                          "\n\n".join(p.blocks) + "\n")
    return _DOCS_MD_CACHE




# /docs had no canonical link (Bing Site Scan); it goes in after the charset so the long
# literal above stays as generated. Its analytics tags load only after consent: the
# consent script (_GTM_HEAD, below) is added to the page once it is defined.
DOCS_HTML = DOCS_HTML.replace(
    '<meta charset="UTF-8">\n',
    '<meta charset="UTF-8">\n<link rel="canonical" href="'
    + os.getenv("PUBLIC_BASE_URL", "https://jobs.guaqai.me").rstrip("/") + '/docs">\n',
    1)


def legal_page_html(title, updated, body_html):
    """One template for the three footer legal pages rather than three near-duplicate
    5KB documents. Content below is placeholder boilerplate for a jobs-aggregation SaaS
    on Dodo Payments (see docs/billing.md) - real terms a lawyer has reviewed, not text
    a court would rely on. Ships now so the footer's links go somewhere instead of 404ing;
    swap the body text when real counsel-reviewed copy exists."""
    return ("""<!DOCTYPE html>
<html lang="en" data-theme="light">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} - Employed by Guaq AI</title>
<meta name="robots" content="noindex">
<link href="https://fonts.googleapis.com/css2?family=Bricolage+Grotesque:opsz,wdth,wght@12..96,75..100,200..800&family=Hanken+Grotesk:wght@400..800&display=swap" rel="stylesheet">
<style>
:root{{--ink:#14110F;--cream:#FFF9EC;--lime:#CCFF33;--muted:#544F47}}
*{{box-sizing:border-box}}
body{{margin:0;background:var(--cream);color:var(--ink);font-family:'Hanken Grotesk',sans-serif;
  font-weight:500;line-height:1.7;font-size:16px}}
header{{background:var(--ink);color:var(--cream);padding:20px 24px}}
header a{{color:var(--cream);text-decoration:none;font-family:'Bricolage Grotesque',sans-serif;
  font-weight:800;font-size:18px}}
main{{max-width:680px;margin:0 auto;padding:48px 24px 80px}}
h1{{font-family:'Bricolage Grotesque',sans-serif;font-weight:800;font-size:32px;margin:0 0 6px}}
.upd{{color:var(--muted);font-size:13.5px;margin-bottom:32px}}
h2{{font-size:18px;margin:32px 0 8px}}
p,li{{color:#2A2620}}
a{{color:#4A2FB8}}
</style>
</head>
<body>
<header><a href="/">← Employed by Guaq AI</a></header>
<main>
<h1>{title}</h1>
<p class="upd">Last updated {updated}</p>
{body}
</main>
</body>
</html>""").format(title=title, updated=updated, body=body_html)


# Legal pages. The text is generated from scraper/legal/*.html into legal_pages.py by
# scripts/maintenance/build_legal_pages.py; this template supplies the site's header,
# footer, theme and keyboard handling around it. The app never reads the source files at
# runtime, so the deploy only needs legal_pages.py. These pages are indexable on purpose:
# they are the terms a visitor has to be able to find before signing up.
LEGAL_SLUGS = tuple(LEGAL_PAGES)
# The old footer routes. Permanent redirects, so inbound links still land on the page.
LEGAL_REDIRECTS = {"/tos": "/terms-of-service", "/privacy": "/privacy-policy",
                   "/refund": "/refund-policy"}

# The legal pages wear the landing page's own header, footer and styles, so they look and
# behave like the rest of the site. They are read once from the same template the landing
# page is served from; the text comes from legal_pages.py (generated from scraper/legal/).
_SITE_TEMPLATE = (Path(__file__).parent / "dashboard_template.html").read_text(encoding="utf-8")


def _site_links(markup: str) -> str:
    """Anchors on the landing page point at sections (#what). On a legal page they must go
    back to the landing page, so '#...' becomes '/#...' and the logo's '#' becomes '/'."""
    return markup.replace('href="#"', 'href="/"').replace('href="#', 'href="/#')


_SITE_CSS = "\n".join(re.findall(r"<style[^>]*>(.*?)</style>", _SITE_TEMPLATE, re.S))
_SITE_FONTS = re.search(r'<link href="https://fonts\.googleapis\.com[^>]*>', _SITE_TEMPLATE)
# One header for every public page outside the app (design brief P1), built by
# b2b_pages.header_html around the landing page's own logo. The hiring-intelligence pages
# use the same header with their entry point marked current and a section sub-nav.
# Legal pages carry no language picker: the legal copy is English only.
_SITE_LOGO = _site_links(re.search(r'<a href="#" class="logo".*?</a>', _SITE_TEMPLATE, re.S).group(0))
# Dark-mode toggle to the left of Sign in, on every site page (legal, hubs, index, blog).
# _LEGAL_THEME_JS wires it up and keeps the choice in localStorage.
_THEME_BTN = ('<button type="button" class="icon-btn" id="legalThemeBtn" aria-label="Switch to dark mode" '
              'title="Dark mode"></button>')
_SITE_HEADER = b2b_pages.header_html(_SITE_LOGO, extra_actions=_THEME_BTN)
DOCS_HTML = _docs_with_shared_header(DOCS_HTML)  # needs _SITE_LOGO, defined just above
_SITE_CSS = _SITE_CSS + "\n" + b2b_pages.HEADER_CSS
_SITE_FOOTER = _site_links(re.search(r"<footer>.*?</footer>", _SITE_TEMPLATE, re.S).group(0))

# Only the legal body needs styling beyond the site's own CSS.
_LEGAL_CSS = """
.legal-doc{max-width:720px;margin:0 auto;padding:40px 16px 72px;overflow-wrap:anywhere}
.legal-doc h1{font-family:'Bricolage Grotesque',sans-serif;font-weight:800;font-size:clamp(26px,5vw,32px);
  line-height:1.2;margin:0 0 24px}
.legal-doc h2{font-family:'Bricolage Grotesque',sans-serif;font-weight:700;font-size:20px;margin:32px 0 8px;line-height:1.3}
.legal-doc h3{font-size:17px;margin:24px 0 6px}
.legal-doc p,.legal-doc li{color:var(--text)}
.legal-doc ul{padding-left:22px;margin:8px 0}
.legal-doc a{color:var(--link,#4A2FB8)}
.legal-skip{position:absolute;left:16px;top:-48px;background:var(--text);color:var(--bg);
  padding:8px 14px;z-index:10;text-decoration:none}
.legal-skip:focus{top:12px}
.legal-doc .tbl,.legal-doc pre{overflow-x:auto;max-width:100%}
/* Phone header (same rules as the blog's): the full nav does not fit under 900px, and
   without this every site page scrolled sideways at 390px. The footer keeps the links. */
@media(max-width:900px){
  .site-header .links{display:none !important}
  .site-header .wrap.nav{padding:0 12px}
  .site-header .logo-by{display:none}
  .site-header .btn.primary{padding:8px 12px;font-size:13px}
}
"""

_LEGAL_THEME_JS = """
(function(){
  var root=document.documentElement;
  var btn=document.getElementById("legalThemeBtn");
  if(!btn) return;
  function dark(){return root.getAttribute("data-theme")==="dark"||
    (!root.hasAttribute("data-theme")&&window.matchMedia&&matchMedia("(prefers-color-scheme: dark)").matches);}
  var MOON='<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2.2" aria-hidden="true"><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z"/></svg>';
  var SUN='<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2.2" aria-hidden="true"><circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/></svg>';
  function label(){var d=dark();btn.innerHTML=d?SUN:MOON;btn.setAttribute("aria-label",d?"Switch to light mode":"Switch to dark mode");btn.title=d?"Light mode":"Dark mode";btn.setAttribute("aria-pressed",d?"true":"false");}
  btn.addEventListener("click",function(){
    var next=dark()?"light":"dark";root.setAttribute("data-theme",next);
    try{localStorage.setItem("guaq.theme",next);}catch(e){}
    label();});
  label();
})();
"""

# The language picker in the legal header. The legal text itself is English only (a
# translation of a legal document needs a lawyer's review), so the picker does not
# translate the page in place: it saves the choice and opens the home page, which is
# translated. Names match the _name entries in dashboard_template.html; the test
# TestLegalLanguagePicker keeps the two in step.
_LEGAL_LANGS = [("en", "English"), ("fr", "Français"), ("de", "Deutsch"), ("es", "Español"),
                ("pt", "Português"), ("it", "Italiano"), ("nl", "Nederlands"), ("ja", "日本語"),
                ("zh", "中文"), ("ko", "한국어"), ("ru", "Русский"), ("ar", "العربية"),
                ("id", "Bahasa Indonesia"), ("vi", "Tiếng Việt"), ("tr", "Türkçe"), ("pl", "Polski")]
_LEGAL_LANG_JS = """
(function(){
  var sel=document.getElementById("langPick");
  if(!sel) return;
  var cur="en"; try{cur=localStorage.getItem("guaq_lang")||"en";}catch(e){}
  sel.innerHTML=%s.map(function(l){
    return '<option value="'+l[0]+'">'+l[0].toUpperCase()+" - "+l[1]+'</option>';}).join("");
  sel.value=cur;
  sel.onchange=function(){
    try{localStorage.setItem("guaq_lang",sel.value);localStorage.setItem("guaq_lang_asked","1");}catch(e){}
    location.href="/";};
})();
""" % json.dumps(_LEGAL_LANGS, ensure_ascii=False)

# Applied before first paint, so a dark-mode visitor does not see a flash of the light page.
# Google Tag Manager, as supplied. Module constants, not f-string text: the script has braces.
# Date of the privacy policy text a person accepts on finishing onboarding (legal/privacy-policy.html).
PRIVACY_NOTICE_VERSION = "privacy-2026-11-16"
_GTM_HEAD = "<!-- Analytics: GTM + Microsoft Clarity (project yx1ahvib3e) load only after consent -->\n" + '<script>(function(){var K=\'guaq.consent\',v=null;try{v=localStorage.getItem(K)}catch(e){}\nfunction load(){\n(function(w,d,s,l,i){w[l]=w[l]||[];w[l].push({\'gtm.start\':new Date().getTime(),event:\'gtm.js\'});var f=d.getElementsByTagName(s)[0],j=d.createElement(s),dl=l!=\'dataLayer\'?\'&l=\'+l:\'\';j.async=true;j.src=\'https://www.googletagmanager.com/gtm.js?id=\'+i+dl;f.parentNode.insertBefore(j,f);})(window,document,\'script\',\'dataLayer\',\'GTM-N7Z3FWL4\');\n(function(c,l,a,r,i,t,y){c[a]=c[a]||function(){(c[a].q=c[a].q||[]).push(arguments)};t=l.createElement(r);t.async=1;t.src=\'https://www.clarity.ms/tag/\'+i;y=l.getElementsByTagName(r)[0];y.parentNode.insertBefore(t,y);})(window,document,\'clarity\',\'script\',\'yx1ahvib3e\');}\nif(v===\'granted\'){load();return}\nif(v===\'denied\')return;\nfunction ask(){var b=document.createElement(\'div\');b.setAttribute(\'role\',\'dialog\');b.setAttribute(\'aria-label\',\'Analytics consent\');\nvar dk=window.matchMedia&&matchMedia(\'(prefers-color-scheme: dark)\').matches,bg=dk?\'#1b1916\':\'#FFF9EC\',fg=dk?\'#FFF9EC\':\'#14120f\';\nb.style.cssText=\'position:fixed;left:12px;right:12px;bottom:12px;z-index:2147483000;max-width:560px;max-height:45vh;overflow:auto;margin:0 auto;padding:10px 12px;background:\'+bg+\';color:\'+fg+\';border:2px solid \'+fg+\';border-radius:10px;box-shadow:4px 4px 0 \'+fg+\';font-size:14px;line-height:1.4;font-family:inherit;display:flex;gap:8px;flex-wrap:wrap;align-items:center;box-sizing:border-box\';\nvar sm=window.matchMedia&&matchMedia(\'(max-width:640px)\').matches;if(sm){var t=b.style;t.left=t.right=t.bottom=\'0\';t.maxWidth=\'none\';t.borderRadius=\'0\';t.borderWidth=\'2px 0 0\';t.boxShadow=\'none\';t.padding=\'8px 12px\';t.fontSize=\'13px\';t.flexWrap=\'nowrap\';t.gap=\'10px\'}\nvar bs=\'padding:\'+(sm?\'6px 12px\':\'7px 14px\')+\';font:inherit;font-weight:700;cursor:pointer;border-radius:8px;border:2px solid \'+fg+\';min-height:36px;\';\nb.innerHTML=\'<span style="flex:1 1 \'+(sm?\'auto\':\'260px\')+\'">\'+(sm?\'Allow analytics and anonymised session replays? \':\'Can we use analytics (Google Tag Manager, Microsoft Clarity) and record anonymised session replays (PostHog) to improve the site? \')+\'<a href="/cookie-policy" style="color:inherit;text-decoration:underline">Details</a></span><span style="display:flex;gap:8px;margin-left:auto;flex:none"><button type="button" data-c="denied" style="\'+bs+\'background:\'+bg+\';color:\'+fg+\'">Decline</button><button type="button" data-c="granted" style="\'+bs+\'background:#CCFF33;color:#14120f">Accept</button></span>\';\nvar pad=document.body.style.paddingBottom;\nb.onclick=function(e){var c=e.target.getAttribute&&e.target.getAttribute(\'data-c\');if(!c)return;try{localStorage.setItem(K,c)}catch(x){}b.remove();document.body.style.paddingBottom=pad;if(c===\'granted\'){load();try{window.dispatchEvent(new Event(\'guaq:consent\'))}catch(x){}}};\ndocument.body.appendChild(b);document.body.style.paddingBottom=(b.offsetHeight+24)+\'px\'}\nif(document.body)ask();else document.addEventListener(\'DOMContentLoaded\',ask);})();</script>'
# /docs is a pre-built literal, not one of the f-string pages that interpolate _GTM_HEAD:
# it used to load Microsoft Clarity unconditionally, before anyone answered the banner.
DOCS_HTML = DOCS_HTML.replace("</head>", _GTM_HEAD + "\n</head>", 1)
# No <noscript> GTM iframe: it would load Google without consent.
_GTM_BODY = ""

_LEGAL_THEME_HEAD = (
    '<script>(function(){var t=null;try{t=localStorage.getItem("guaq.theme");}catch(e){}'
    'if(!t)t=(window.matchMedia&&matchMedia("(prefers-color-scheme: dark)").matches)?"dark":"light";'
    'document.documentElement.setAttribute("data-theme",t);})();</script>'
)


def render_legal_page(slug):
    """One legal page in the landing page's shell. Text only: the source's inline styling and
    scripts were dropped at generation time, so nothing here comes from the source's markup."""
    page = LEGAL_PAGES[slug]
    title = page["title"]
    title_text = title.title() if title.isupper() else title
    parts = []
    in_list = False
    skipped_title = False
    for kind, text in page["blocks"]:
        # The source opens with the same title the page prints as its h1.
        if kind == "h1" and not skipped_title and text.strip().lower() == title.strip().lower():
            skipped_title = True
            continue
        if kind == "li":
            if not in_list:
                parts.append("<ul>")
                in_list = True
            parts.append(f"<li>{_esc(text)}</li>")
            continue
        if in_list:
            parts.append("</ul>")
            in_list = False
        tag = {"h1": "h2", "h2": "h2", "h3": "h3"}.get(kind, "p")
        parts.append(f"<{tag}>{_esc(text)}</{tag}>")
    if in_list:
        parts.append("</ul>")
    body = f"<h1>{_esc(title_text)}</h1>\n" + "\n".join(parts)
    return _render_site_page(slug, title_text, f"{title_text} for jobs.guaqai.me, operated by Guaq AI.", body)


def _render_site_page(slug, title_text, description, body, jsonld=None, wide=False, extra_css="",
                      header=None, default_light=False):
    """A static page in the site's own header, footer, fonts and theme. `body` is trusted
    HTML built by the caller (legal text is escaped line by line before it gets here).
    `jsonld`: optional list of schema.org blocks for answer engines. `wide` swaps the 720px
    reading column for a full-width <main> (data pages) and `extra_css` adds that page's styles."""
    fonts = _SITE_FONTS.group(0) if _SITE_FONTS else ""
    ld = job_hubs.jsonld_tags(jsonld) if jsonld else ""
    shell_open = ('<main class="b2b" id="legal-main">' if wide
                  else '<article class="legal-doc" id="legal-main">')
    shell_close = "</main>" if wide else "</article>"
    page_css = f"<style>{extra_css}</style>" if extra_css else ""
    light = ('<script>try{if(!localStorage.getItem("guaq.theme"))document.documentElement.setAttribute("data-theme","light")}'
             'catch(e){document.documentElement.setAttribute("data-theme","light")}</script>') if default_light else ""
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
{_GTM_HEAD}
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_esc(job_hubs.fit_title(title_text, suffix=" - Employed by Guaq AI"))}</title>
<meta name="description" content="{_esc(description)}">
<link rel="canonical" href="{PUBLIC_BASE_URL}/{slug}">
<meta property="og:type" content="website">
<meta property="og:site_name" content="Employed by Guaq AI">
<meta property="og:title" content="{_esc(title_text)}">
<meta property="og:description" content="{_esc(description)}">
<meta property="og:url" content="{PUBLIC_BASE_URL}/{slug}">
<meta property="og:image" content="{PUBLIC_BASE_URL}/assets/hero-product.jpg">
<meta name="twitter:card" content="summary_large_image">
{ld}
<meta name="theme-color" content="#FFF9EC">
{_LEGAL_THEME_HEAD}
{light}
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
{fonts}
<style>{_SITE_CSS}</style>
<style>{_LEGAL_CSS}</style>
{page_css}
</head>
<body>
{_GTM_BODY}
<a class="legal-skip" href="#legal-main">Skip to content</a>
{header or _SITE_HEADER}
{shell_open}
{body}
{shell_close}
{_SITE_FOOTER}
<script>{_LEGAL_THEME_JS}</script>
<script>{_LEGAL_LANG_JS}</script>
</body>
</html>"""


# Watch pages. Google indexes a video only on a page whose main content is that video
# (Search Console: "Video isn't on a watch page" for the landing hero), so each demo gets
# one, with VideoObject data and an entry in the video sitemap. The landing page keeps its
# muted autoplay loop and links here from the footer.
WATCH_PAGES = {
    "demo": {
        "title": "Employed demo: jobs you're eligible for",
        "name": "Employed by Guaq AI: finding jobs you are eligible for",
        "description": ("A 44-second recording of Employed: search live roles from employers' own "
                        "career sites, open one, and see why it matches your profile."),
        "video": "/assets/hero-demo.mp4", "poster": "/assets/hero-poster.jpg",
        "duration": "PT44S", "width": 1280, "height": 720, "uploaded": "2026-09-29",
        "points": ["Search live roles read from employers' own applicant-tracking systems.",
                   "Filter by country, field, seniority, work mode and visa sponsorship.",
                   "Open a role to see why it fits your degree, graduation year and work authorisation.",
                   "Apply on the employer's own page, then track it on the Saved tab."],
        "other": ("/demo/assistant", "Watch Employed inside ChatGPT and Claude"),
    },
    "demo/assistant": {
        "title": "Employed in ChatGPT and Claude: demo",
        "name": "Employed in ChatGPT and Claude",
        "description": ("A 34-second recording of the Employed connector in an AI assistant: "
                        "connect it, search live jobs, and read an employer's hiring profile."),
        "video": "/assets/connector-demo.mp4", "poster": "/assets/connector-demo-poster.jpg",
        "duration": "PT34S", "width": 1170, "height": 812, "uploaded": "2026-10-13",
        "points": ["Add the server URL https://jobs.guaqai.me/mcp and sign in with your Employed account.",
                   "Ask for roles in plain language and get job cards with Apply links.",
                   "Ask for an employer's hiring profile: seniority, functions and cities.",
                   "Save roles and track applications without leaving the chat."],
        "other": ("/demo", "Watch the Employed web app"),
    },
}


def render_watch_page(slug: str) -> str:
    w = WATCH_PAGES[slug]
    abs_ = lambda u: PUBLIC_BASE_URL + u  # noqa: E731
    points = "".join(f"<li>{_esc(p)}</li>" for p in w["points"])
    other_url, other_label = w["other"]
    body = (f'<h1>{_esc(w["name"])}</h1>\n'
            f'<p>{_esc(w["description"])}</p>\n'
            f'<video controls preload="none" playsinline poster="{w["poster"]}" '
            f'width="{w["width"]}" height="{w["height"]}" style="width:100%;height:auto;border-radius:12px;'
            f'border:1.5px solid var(--line,#14110F);background:#14110F" '
            f'aria-label="{_esc(w["name"])}"><source src="{w["video"]}" type="video/mp4"></video>\n'
            f'<h2>What the video shows</h2>\n<ul>{points}</ul>\n'
            f'<p><a href="/">Try Employed</a> &middot; <a href="{other_url}">{_esc(other_label)}</a>'
            f' &middot; <a href="/connectors">Connector documentation</a></p>')
    jsonld = [{"@context": "https://schema.org", "@type": "VideoObject", "name": w["name"],
               "description": w["description"], "thumbnailUrl": [abs_(w["poster"])],
               "uploadDate": w["uploaded"] + "T00:00:00+05:30", "duration": w["duration"],
               "contentUrl": abs_(w["video"]), "embedUrl": abs_("/" + slug),
               "publisher": {"@type": "Organization", "name": "Guaq AI Private Limited",
                             "logo": {"@type": "ImageObject",
                                      "url": abs_("/assets/brand/logo-square-512.png")}}}]
    return _render_site_page(slug, w["title"], w["description"], body, jsonld=jsonld)


def _b2b_header(current):
    return b2b_pages.header_html(_SITE_LOGO, active="orgs", subnav=b2b_pages.subnav_html(current),
                                 extra_actions=_THEME_BTN)


_B2B_HEADER = _b2b_header("")


_b2b_live_day = None
_b2b_retry_at = 0.0
_b2b_lock = threading.Lock()


def refresh_b2b_facts(today=None):
    """Read the B2B page's live-countable figures from the database once a day (b2b_pages.apply_live).
    One reader at a time (others keep serving the current FACTS); a failed read is not retried for
    60 s and is capped at 20 s by statement_timeout."""
    global _b2b_live_day, _b2b_retry_at
    today = today or datetime.date.today()
    if _b2b_live_day == today or not db_pool or time.time() < _b2b_retry_at:
        return
    if not _b2b_lock.acquire(blocking=False):
        return
    try:
        if _b2b_live_day == today:
            return
        conn = db_pool.getconn()
        try:
            with conn.cursor() as cur:
                cur.execute("SET LOCAL statement_timeout = '20s'")
                live = public_numbers.build_b2b(cur)
            conn.rollback()
        finally:
            db_pool.putconn(conn)
        if b2b_pages.apply_live(live):
            _b2b_live_day = today
            _render_b2b_page.cache_clear()
    except Exception as e:
        _b2b_retry_at = time.time() + 60
        log.warning(f"B2B live figures not read, keeping the dated ones: {e}")
    finally:
        _b2b_lock.release()


def render_b2b_page(audience=None):
    """The B2B page, rendered once per audience per day (its day counts move daily)."""
    refresh_b2b_facts()
    snap = hiring_index._SNAP["data"]
    return _render_b2b_page(audience, datetime.date.today(), snap["as_of"] if snap and not audience else None)


@functools.lru_cache(maxsize=16)
def _render_b2b_page(audience, today, ix_asof=None):
    """/hiring-intelligence (and /hiring-intelligence/<audience>): b2b_pages.py in the site shell, full width."""
    if audience:
        title, description, body, ld = b2b_pages.audience_page(audience, PUBLIC_BASE_URL)
    else:
        title, description, body, ld = b2b_pages.page(PUBLIC_BASE_URL)
        snap = hiring_index._SNAP["data"]
        if ix_asof and snap and snap["as_of"] == ix_asof:
            # At the top of the page, above the hero.
            body = body.replace('<div class="b2b-wrap">', '<div class="b2b-wrap">' + hiring_index.teaser(snap), 1)
    slug = b2b_pages.SLUG + ("/" + audience if audience else "")
    return _render_site_page(slug, title, description, body, jsonld=ld,
                             wide=True, extra_css=b2b_pages.PAGE_CSS, default_light=True,
                             header=_b2b_header("/" + slug))


def render_help_page(which=""):
    return _render_help_page(which, datetime.date.today())


@functools.lru_cache(maxsize=16)
def _render_help_page(which, today):
    """/help, /help/basics and /help/<audience>: help_pages.py in the site shell, full width."""
    if which == "":
        title, description, body, ld = help_pages.index_page(PUBLIC_BASE_URL)
    elif which == "basics":
        title, description, body, ld = help_pages.basics_page(PUBLIC_BASE_URL)
    else:
        title, description, body, ld = help_pages.guide_page(which, PUBLIC_BASE_URL)
    slug = help_pages.SLUG + ("/" + which if which else "")
    return _render_site_page(slug, title, description, body, jsonld=ld,
                             wide=True, extra_css=b2b_pages.PAGE_CSS + help_pages.PAGE_CSS,
                             default_light=True, header=_B2B_HEADER)


def render_connector_page(which):
    """/connectors (connector documentation) and /support, in the site shell."""
    build = connector_pages.connectors_page if which == "connectors" else connector_pages.support_page
    title, description, body = build(PUBLIC_BASE_URL)
    return _render_site_page(which, title, description, body,
                             jsonld=connector_pages.jsonld(which, PUBLIC_BASE_URL, body))


# Exact body Microsoft's publisher-domain verification expects (Entra app registration).
# Public domain-ownership proofs. Both are published to anyone who asks, so they live in
# the code (a deploy ships them; no container recreate). The env var still wins when set.
# OpenAI: the token shown under the plugin's MCP domain verification on platform.openai.com.
# Public by design: OpenAI reads it from /.well-known/openai-apps-challenge to verify the
# domain of the ChatGPT app (issued 2026-10-13). OPENAI_APPS_CHALLENGE overrides it.
OPENAI_APPS_CHALLENGE_TOKEN = "fWgZYY7DVwFY3L8YyNHp3hn19ibnx7KLArnAnY_kBf8"
# MCP Registry: public half of the ed25519 key mcp-publisher logs in with (private key kept
# off the repo, see plugins/docs/SUBMISSIONS.md).
MCP_REGISTRY_AUTH_PROOF = "v=MCPv1; k=ed25519; p=SkKYG6NIWReNFlHWskMKSEUKHksAOoktSq90cKV95l8="

MICROSOFT_IDENTITY_ASSOCIATION = json.dumps(
    {"associatedApplications": [{"applicationId": "71df5e54-b6ae-4c94-a857-69b3115c0abe"}]},
    separators=(",", ":"))


def security_txt():
    exp = (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=365)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return (f"Contact: mailto:support@guaqai.me\nExpires: {exp}\nPreferred-Languages: en\n"
            f"Canonical: {PUBLIC_BASE_URL}/.well-known/security.txt\nPolicy: {PUBLIC_BASE_URL}/terms-of-service\n")

# Absolute origin for anything that must name the site in full (sitemap URLs, the Open
# Graph tags in the template). A constant rather than the request's Host header, so a
# spoofed Host cannot put somebody else's domain into a cached crawler response.
PUBLIC_BASE_URL = os.getenv("PUBLIC_BASE_URL", "https://jobs.guaqai.me").rstrip("/")

# IndexNow Instant Indexing key (indexnow.org)
INDEXNOW_KEY = os.getenv("INDEXNOW_KEY", "employed-indexnow-4a8b792c68f1418e9508bf0304d44549")

# /api, /v1 and /admin are machine or operator surfaces with nothing to index; the app
# screens and onboarding steps are the same signed-in shell under many URLs, which a
# crawler would only see as duplicate copies of the landing page. /go/ is the tracked
# apply redirect, /mcp and /oauth/ the connector's machine endpoints.
#
# AI search and answer engines are named one by one with the same rules, so a reader (and
# the bot's own parser) sees an explicit welcome rather than inferring it from `*`. A
# named group REPLACES `*` for that bot, so every group must carry the full rule set;
# that is why it is generated, not written out by hand. (Cloudflare's managed AI-bot rule
# still 403s ClaudeBot and GPTBot at the edge unless the WAF skip rule in
# docs/mcp-connector.md is in place: robots.txt alone does not let them in.)
_ROBOTS_ALLOW = ("/", "/bot", "/blogs/", "/jobs/", "/connectors", "/support", "/docs", "/intel", "/hiring-intelligence", "/index", "/help",
                 "/llms.txt", "/llms-full.txt", "/.well-known/", "/assets/")
_ROBOTS_DISALLOW = ("/api/", "/v1/", "/admin", "/onboarding/", "/feed", "/saved",
                    "/referrals", "/feedback", "/profile", "/settings", "/api-mcp", "/webhook/", "/api/webhooks/",
                    "/go/", "/mcp", "/oauth/")
AI_CRAWLERS = ("GPTBot", "OAI-SearchBot", "ChatGPT-User", "ClaudeBot", "Claude-SearchBot",
               "Claude-User", "PerplexityBot", "Perplexity-User", "Google-Extended",
               "Applebot-Extended", "Bingbot", "DuckAssistBot", "Meta-ExternalAgent",
               "MistralAI-User", "CCBot", "Amazonbot")


def _robots_txt() -> str:
    rules = ("".join(f"Allow: {p}\n" for p in _ROBOTS_ALLOW)
             + "".join(f"Disallow: {p}\n" for p in _ROBOTS_DISALLOW))
    groups = ["User-agent: *\n" + rules]
    groups.append("# AI search and answer engines: welcome on every public page.\n"
                  + "".join(f"User-agent: {ua}\n" for ua in AI_CRAWLERS) + rules)
    return "\n".join(groups) + f"\nSitemap: {PUBLIC_BASE_URL}/sitemap.xml\n"


ROBOTS_TXT = _robots_txt()

# llms.txt: a short, accurate index for LLM tools. Describes what the site is and where its
# public docs and legal pages are; the full API reference is /llms-full.txt (= /docs.md).
# Kept to facts the product actually ships: plan limits are from PLAN_FEATURES in
# dodo_payments.py and the free-tier cap in the feed.
LLMS_TXT = f"""# Employed by Guaq AI

> Employed (jobs.guaqai.me) is a job search for people who can actually apply. It aggregates
> open roles straight from employers' own career pages and applicant-tracking systems, filters
> them to the roles a person is eligible for (work authorisation, location, seniority, field),
> and links every role to the employer's own application page. It does not charge job seekers
> to apply.

## Public docs
- [API and user guide]({PUBLIC_BASE_URL}/docs): endpoints, filters, fields, client libraries
- [Full API reference as Markdown]({PUBLIC_BASE_URL}/llms-full.txt): same content, one file
- [Public API (v1)]({PUBLIC_BASE_URL}/v1): requires an API key; read-only job search
- [Connector documentation]({PUBLIC_BASE_URL}/connectors): the remote MCP server at {PUBLIC_BASE_URL}/mcp for Claude, ChatGPT and other assistants
- [Support]({PUBLIC_BASE_URL}/support): contact and common questions

{{B2B_SECTION}}
## Live job market, by country and field
Server-rendered pages computed from the live index (refreshed hourly). Each lists the newest
roles with a direct link to the employer's own application page, plus counts: open roles,
employers, how many postings state visa sponsorship (stated, never estimated), remote,
entry-level, and how many show pay.
- [All countries and fields]({PUBLIC_BASE_URL}/jobs)
- Country: {PUBLIC_BASE_URL}/jobs/<country>, e.g. [India]({PUBLIC_BASE_URL}/jobs/india), [United Kingdom]({PUBLIC_BASE_URL}/jobs/united-kingdom), [Remote]({PUBLIC_BASE_URL}/jobs/remote)
- Country and field: {PUBLIC_BASE_URL}/jobs/<country>/<field>, e.g. [Software engineering in India]({PUBLIC_BASE_URL}/jobs/india/software-engineering)
- [Hiring map]({PUBLIC_BASE_URL}/map): live roles by city with tech-park and employer pins; filter by remote, hybrid or on-site and by internship, new-grad or junior (postings that do not say are left out, never guessed)
- Roles that state visa sponsorship: {PUBLIC_BASE_URL}/jobs/visa-sponsorship/<country>
- Internships and entry-level: {PUBLIC_BASE_URL}/jobs/entry-level/<country>

## Research & Blog Reports
- [Blog Index]({PUBLIC_BASE_URL}/blogs): Labor market analysis, ATS engineering audits, and hiring trends
- [Blog Manifest (JSON)]({PUBLIC_BASE_URL}/blogs/index.json): Machine-readable index of all articles
- [Blog RSS feed]({PUBLIC_BASE_URL}/blogs/feed.xml)
{{BLOG_LINES}}

## Use it from an AI assistant
- Remote MCP server: {PUBLIC_BASE_URL}/mcp (Streamable HTTP, OAuth sign-in). Add it as a custom connector in Claude or ChatGPT; setup, tools and limits at [{PUBLIC_BASE_URL}/connectors]({PUBLIC_BASE_URL}/connectors)
- Local stdio server: `npx -y employed-mcp`; plugin packages at https://github.com/Guaq-AI/employed-plugins

## Plans
- Free: the top 10 matches for the signed-in profile, eligibility filters, saved applications, a quarterly email digest
- Pro: every role the profile is eligible for, alerts for any company, monthly email digests, API / CLI / connector access
- Ultimate: everything in Pro, weekly email digests, referral contacts for individual roles, bulk export
{{TRIAL_LINE}}
## Legal
- [Terms of Service]({PUBLIC_BASE_URL}/terms-of-service)
- [Privacy Policy]({PUBLIC_BASE_URL}/privacy-policy)
- [Refund Policy]({PUBLIC_BASE_URL}/refund-policy)
- [End User Licence]({PUBLIC_BASE_URL}/eula)
- [Acceptable Use]({PUBLIC_BASE_URL}/acceptable-use-policy)
- [Cookie Policy]({PUBLIC_BASE_URL}/cookie-policy)
- [Disclaimer]({PUBLIC_BASE_URL}/disclaimer)
- [Accessibility Statement]({PUBLIC_BASE_URL}/accessibility-statement)
- [EmployedBot (our crawler)]({PUBLIC_BASE_URL}/bot)

## Optional
- [Sitemap]({PUBLIC_BASE_URL}/sitemap.xml)
- [Robots]({PUBLIC_BASE_URL}/robots.txt)
"""


def llms_txt() -> str:
    """LLMS_TXT with the parts that change without a deploy: one line per published blog
    post (title and description from blog_data), and the free API trial while it runs."""
    blog_lines = "\n".join(
        f"- [{BLOG_POSTS[s]['title']}]({PUBLIC_BASE_URL}/blogs/{s}.md): {BLOG_POSTS[s].get('description', '')}"
        for s in BLOG_SLUGS if s in BLOG_POSTS)
    trial = ""
    if api_keys.free_trial_active():
        last = datetime.date.fromisoformat(api_keys.FREE_TRIAL_ENDS) - datetime.timedelta(days=1)
        trial = (f"- Free API trial until {last.day} {last:%B %Y}: free accounts get "
                 f"{api_keys.FREE_TRIAL_CALLS} API / connector calls in total\n")
    refresh_b2b_facts()
    return (LLMS_TXT.replace("{BLOG_LINES}", blog_lines).replace("{TRIAL_LINE}\n", trial)
            .replace("{B2B_SECTION}", b2b_pages.llms_section(PUBLIC_BASE_URL).rstrip("\n") + "\n"
                     + help_pages.llms_lines(PUBLIC_BASE_URL) + hiring_index.llms_lines(PUBLIC_BASE_URL)))


def llms_full_markdown() -> str:
    """Concatenate API docs and all published blog posts for agent ingestion."""
    refresh_b2b_facts()
    parts = [docs_markdown()]
    parts.append("\n\n---\n\n" + b2b_pages.llms_section(PUBLIC_BASE_URL).rstrip("\n") + "\n"
                 + help_pages.llms_lines(PUBLIC_BASE_URL))
    if BLOG_SLUGS:
        parts.append("\n\n---\n\n# Research & Blog Reports\n")
        for slug in BLOG_SLUGS:
            raw_md = BLOG_RAW_MARKDOWN.get(slug, "")
            if raw_md:
                parts.append(f"\n\n---\n\n{raw_md}\n")
    return "".join(parts)


def _newest_post_day() -> str:
    days = [(BLOG_POSTS.get(s, {}).get("updated_at") or BLOG_POSTS.get(s, {}).get("published_at") or "")[:10]
            for s in BLOG_SLUGS]
    return max((d for d in days if d), default="")


def generate_sitemap_xml() -> str:
    """Dynamic XML sitemap including landing page, docs, legal pages, blog hub, and articles."""
    refresh_b2b_facts()
    urls = [
        f"  <url><loc>{PUBLIC_BASE_URL}/</loc><changefreq>daily</changefreq><priority>1.0</priority></url>",
        f"  <url><loc>{PUBLIC_BASE_URL}/docs</loc><changefreq>weekly</changefreq><priority>0.8</priority></url>",
        f"  <url><loc>{PUBLIC_BASE_URL}/blogs</loc>"
        + (f"<lastmod>{_newest_post_day()}</lastmod>" if _newest_post_day() else "")
        + "<changefreq>daily</changefreq><priority>0.9</priority></url>",
        f"  <url><loc>{PUBLIC_BASE_URL}/intel</loc><lastmod>{b2b_pages.FACTS['as_of']}</lastmod>"
        "<changefreq>weekly</changefreq><priority>0.8</priority></url>",
        *(f"  <url><loc>{PUBLIC_BASE_URL}/intel/{s}</loc><lastmod>{b2b_pages.FACTS['as_of']}</lastmod>"
          "<changefreq>weekly</changefreq><priority>0.7</priority></url>" for s in b2b_pages.AUDIENCE_SLUGS),
        *(f"  <url><loc>{PUBLIC_BASE_URL}{p}</loc><changefreq>monthly</changefreq><priority>0.6</priority></url>"
          for p in help_pages.sitemap_paths()),
        f"  <url><loc>{PUBLIC_BASE_URL}/connectors</loc><changefreq>weekly</changefreq><priority>0.7</priority></url>",
        f"  <url><loc>{PUBLIC_BASE_URL}/support</loc><changefreq>monthly</changefreq><priority>0.5</priority></url>",
    ]
    for slug, w in WATCH_PAGES.items():
        urls.append(
            f"  <url><loc>{PUBLIC_BASE_URL}/{slug}</loc><lastmod>{w['uploaded']}</lastmod>"
            f"<changefreq>monthly</changefreq><priority>0.6</priority><video:video>"
            f"<video:thumbnail_loc>{PUBLIC_BASE_URL}{w['poster']}</video:thumbnail_loc>"
            f"<video:title>{_esc(w['name'])}</video:title>"
            f"<video:description>{_esc(w['description'])}</video:description>"
            f"<video:content_loc>{PUBLIC_BASE_URL}{w['video']}</video:content_loc>"
            f"<video:duration>{int(w['duration'][2:-1])}</video:duration>"
            f"<video:publication_date>{w['uploaded']}T00:00:00+05:30</video:publication_date>"
            f"</video:video></url>")
    for slug in LEGAL_SLUGS:
        urls.append(f"  <url><loc>{PUBLIC_BASE_URL}/{slug}</loc><changefreq>monthly</changefreq><priority>0.5</priority></url>")
    for slug in BLOG_SLUGS:
        p = BLOG_POSTS.get(slug, {})
        lastmod = (p.get("updated_at") or p.get("published_at") or "")[:10]
        lastmod_tag = f"<lastmod>{lastmod}</lastmod>" if lastmod else ""
        urls.append(f"  <url><loc>{PUBLIC_BASE_URL}/blogs/{slug}</loc>{lastmod_tag}<changefreq>monthly</changefreq><priority>0.8</priority></url>")
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
            'xmlns:video="http://www.google.com/schemas/sitemap-video/1.1">\n'
            + "\n".join(urls) +
            "\n</urlset>\n")

SITEMAP_XML = generate_sitemap_xml()


# --- public job-market hubs (job_hubs.py) -------------------------------------------------
import job_hubs  # noqa: E402
import map_hubs  # noqa: E402
import hiring_index  # noqa: E402
import map_pins  # noqa: E402
job_hubs.INDEXNOW_TARGET.update(base=PUBLIC_BASE_URL, key=INDEXNOW_KEY)
map_hubs.INDEXNOW_TARGET.update(base=PUBLIC_BASE_URL, key=INDEXNOW_KEY)


def sitemap_xml() -> str:
    """The static sitemap plus every job hub that currently has enough live roles, with the
    hub's real last-checked date as lastmod. Falls back to the static one without a DB."""
    index = job_hubs.get_index(db_pool) if db_pool else None
    if not index:
        return SITEMAP_XML
    urls = list(job_hubs.all_urls(index))
    _snap = hiring_index._SNAP["data"]
    if _snap:
        _d = datetime.date.fromisoformat(_snap["as_of"])
        urls += [("/index", _d)] + [(u, _d) for u in hiring_index.issue_urls(_snap)]
    maps = map_hubs.get_index(db_pool)
    if maps:
        urls += map_hubs.all_urls(maps)
    extra = "".join(
        f"  <url><loc>{PUBLIC_BASE_URL}{u}</loc>"
        + (f"<lastmod>{m:%Y-%m-%d}</lastmod>" if m else "")
        + "<changefreq>daily</changefreq></url>\n"
        for u, m in urls)
    return SITEMAP_XML.replace("</urlset>", extra + "</urlset>")


_IX_HTML: dict = {}


def _ix_html(key: str, snap: dict, build) -> str:
    """The finished HTML of an index page, built once per snapshot: the page changes once a day,
    so every request after the first is a dict lookup."""
    k = (key, snap.get("built_at"))
    hit = _IX_HTML.get(k)
    if hit is None:
        if len(_IX_HTML) > 64:
            _IX_HTML.clear()
        hit = _IX_HTML[k] = _hub_shell(build())
    return hit


def _hub_shell(page: dict) -> str:
    fonts = _SITE_FONTS.group(0) if _SITE_FONTS else ""
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
{_GTM_HEAD}
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_esc(page["title"])}</title>
<meta name="description" content="{_esc(page["description"])}">
<link rel="canonical" href="{page["canonical"]}">
<meta property="og:title" content="{_esc(page["title"])}">
<meta property="og:description" content="{_esc(page["description"])}">
<meta property="og:url" content="{page["canonical"]}">
<meta property="og:type" content="website">
<meta property="og:image" content="{page.get("og_image") or PUBLIC_BASE_URL + "/assets/hero-product.jpg"}">
<meta name="twitter:card" content="summary_large_image">
<meta name="theme-color" content="#FFF9EC">
{_LEGAL_THEME_HEAD}
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
{fonts}
<style>{_SITE_CSS}</style>
<style>{job_hubs.HUB_CSS}</style>
{f"<style>{map_hubs.MAP_CSS}</style>" if page.get("map") else ""}
{job_hubs.jsonld_tags(page["jsonld"])}
</head>
<body>
{_GTM_BODY}
{_SITE_HEADER}
<main class="hub-doc">
{page["body"]}
</main>
{_SITE_FOOTER}
<script>{_LEGAL_THEME_JS}</script>
</body>
</html>"""


# Stale-while-revalidate for the hub pages. A hub that has not been opened inside
# PAGE_TTL_S was rendered from cold on the next visit: one database read per hub, 17.8s
# to first paint on /jobs/big-law in the design brief's measurement. Once a hub has been
# rendered once, a visit after its cache entry expires now gets that last page straight
# away while one background thread renders the fresh one. Bounded, so a crawler walking
# every hub cannot grow it past _HUB_STALE_MAX pages.
_HUB_STALE = _OrderedDict()
_HUB_STALE_MAX = 400
_HUB_STALE_LOCK = threading.Lock()
_HUB_REFRESHING = set()


def _hub_stale_get(key):
    with _HUB_STALE_LOCK:
        return _HUB_STALE.get(key)


def _hub_stale_put(key, page):
    with _HUB_STALE_LOCK:
        if page is None:
            _HUB_STALE.pop(key, None)
            return
        _HUB_STALE[key] = page
        _HUB_STALE.move_to_end(key)
        while len(_HUB_STALE) > _HUB_STALE_MAX:
            _HUB_STALE.popitem(last=False)


def _hub_refresh_async(key, render):
    """Run render() once in the background; a second request for the same hub while it
    runs does not start another."""
    with _HUB_STALE_LOCK:
        if key in _HUB_REFRESHING:
            return False
        _HUB_REFRESHING.add(key)

    def run():
        try:
            render()
        except Exception:
            log.exception("hub refresh failed for %s", key)
        finally:
            with _HUB_STALE_LOCK:
                _HUB_REFRESHING.discard(key)

    threading.Thread(target=run, name="hub-swr", daemon=True).start()
    return True


def _render_job_hub_fresh(spec, index, key):
    if spec["kind"] == "root":
        page = job_hubs.render_root(index, PUBLIC_BASE_URL)
    else:
        conn = db_pool.getconn()
        try:
            with conn.cursor() as cur:
                data = job_hubs.page_data(cur, spec)
            conn.rollback()
        finally:
            db_pool.putconn(conn)
        if not data["n"]:
            _hub_stale_put(key, None)
            return None
        page = job_hubs.render(spec, data, index, PUBLIC_BASE_URL)
    out = _hub_shell(page)
    set_cached_response(key, out, ttl_seconds=job_hubs.PAGE_TTL_S)
    _hub_stale_put(key, out)
    return out


def render_job_hub(path: str):
    """Full HTML for a /jobs hub, or None when it doesn't exist (or is too thin today).
    Cached per hub: the numbers move only when a scrape or refresh lands; after that a
    visit is served the last page while a fresh one renders (see _HUB_STALE)."""
    if not db_pool:
        return None
    index = job_hubs.get_index(db_pool)
    if not index:
        return None
    spec = job_hubs.resolve(path, index)
    if spec is None:
        return None
    key = "hub:" + job_hubs.url_for(spec)
    cached = get_cached_response(key, ttl_seconds=job_hubs.PAGE_TTL_S)
    if cached is not None:
        return cached
    stale = _hub_stale_get(key)
    if stale is not None:
        _hub_refresh_async(key, lambda: _render_job_hub_fresh(spec, index, key))
        return stale
    return _render_job_hub_fresh(spec, index, key)


def render_map_hub(path: str):
    """Full HTML for a /map page, {"redirect": url} for another spelling of a city, or None
    when it doesn't exist (or is too thin today)."""
    if not db_pool:
        return None
    index = map_hubs.get_index(db_pool)
    if not index:
        return None
    spec = map_hubs.resolve(path, index)
    if spec is None or spec["kind"] == "redirect":
        return spec and {"redirect": spec["to"]}
    key = "maphub:" + map_hubs.url_for(spec)
    cached = get_cached_response(key, ttl_seconds=job_hubs.PAGE_TTL_S)
    if cached is not None:
        return cached
    # The /jobs index only decides whether the "see as a list" link is drawn; never wait on
    # its build (a cold start used to serialise both aggregations behind the first /map hit).
    page = map_hubs.render(spec, index, PUBLIC_BASE_URL, jobs_index=job_hubs._INDEX["data"],
                           script_url=jobmap_script_url())
    page["map"] = True
    out = _hub_shell(page)
    set_cached_response(key, out, ttl_seconds=job_hubs.PAGE_TTL_S)
    return out


def render_hub_404() -> str:
    return _hub_shell({"title": "No live roles here right now", "canonical": f"{PUBLIC_BASE_URL}/jobs",
                       "description": "This page has no live roles today.", "jsonld": [],
                       "body": '<h1>No live roles here right now</h1><p class="hub-lede">'
                               'Browse <a href="/jobs">jobs by country and field</a> instead.</p>'})

# Blog styling and SSR rendering
_BLOG_CSS = """
:root{--blog-max-w:1120px;--prose-max-w:740px;--border:var(--line-soft,#E0DACB)}
.blog-hub,.blog-layout{max-width:var(--blog-max-w);margin:0 auto;padding:40px 16px 80px;min-width:0;width:100%}
.blog-hero{text-align:center;margin-bottom:36px}
.blog-hero h1{font-family:'Bricolage Grotesque',sans-serif;font-weight:800;font-size:clamp(28px,6vw,44px);line-height:1.15;margin:0 0 12px}
.blog-hero p{color:var(--muted,#544F47);font-size:18px;max-width:640px;margin:0 auto}
.blog-tags-nav{display:flex;flex-wrap:wrap;gap:8px;justify-content:center;margin:28px 0 36px}
.blog-tag-pill{padding:6px 14px;border-radius:999px;font-size:13px;font-weight:600;text-decoration:none;background:var(--surface-2,#F3EFE3);color:var(--text,#14110F);border:1px solid var(--border,#E0DACB);transition:all 0.15s ease}
.blog-tag-pill:hover,.blog-tag-pill.active{background:var(--lime,#CCFF33);color:#14110F;border-color:#14110F}
.blog-posts-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,300px),1fr));gap:24px;min-width:0;width:100%}
.blog-card{display:flex;flex-direction:column;background:var(--surface,#FFF);border:1px solid var(--border,#E0DACB);border-radius:12px;padding:24px;text-decoration:none;color:inherit;transition:transform 0.15s ease,box-shadow 0.15s ease;min-width:0;width:100%;max-width:100%;box-sizing:border-box}
.blog-card:hover{transform:translateY(-2px);box-shadow:0 8px 24px rgba(0,0,0,0.06)}
.blog-card-meta{display:flex;align-items:center;gap:12px;font-size:12px;color:var(--muted,#544F47);margin-bottom:12px}
.blog-card-category{font-weight:700;text-transform:uppercase;color:var(--violet,#6C3BF4);letter-spacing:0.5px}
.blog-card h2{font-family:'Bricolage Grotesque',sans-serif;font-size:20px;font-weight:700;line-height:1.3;margin:0 0 10px}
.blog-card p{color:var(--muted,#544F47);font-size:14px;line-height:1.5;margin:0 0 16px;flex-grow:1}
.blog-card-footer{display:flex;flex-direction:column;align-items:flex-start;gap:10px;font-size:13px;font-weight:500;border-top:1px solid var(--border,#E0DACB);padding-top:14px;color:var(--text,#14110F);min-width:0}
.blog-card-author{display:flex;align-items:center;gap:8px;font-weight:600;min-width:0}
.blog-card-mark{width:20px;height:20px;flex:0 0 20px;display:grid;place-items:center;background:var(--lime,#CCFF33);color:#14110F;border:1.5px solid #14110F;box-shadow:1.5px 1.5px 0 #14110F;transform:rotate(-4deg);font-family:Georgia,serif;font-size:13px;font-weight:800;line-height:1}
.blog-card-tags{display:flex;flex-wrap:wrap;gap:6px;min-width:0}
.blog-card-tag{display:inline-flex;align-items:center;white-space:nowrap;padding:4px 10px;border-radius:999px;font-size:12px;font-weight:600;line-height:1.2;color:var(--muted,#544F47);background:var(--surface-2,#F3EFE3);border:1px solid var(--border,#E0DACB);transition:background .15s ease,border-color .15s ease,color .15s ease}
.blog-card-tag::before{content:"#";opacity:.55;margin-right:1px}
.blog-card:hover .blog-card-tag{border-color:var(--text,#14110F);color:var(--text,#14110F)}
.blog-hub-syndication{text-align:center;margin-top:48px;font-size:14px;color:var(--muted,#544F47)}
.blog-hub-syndication a{color:var(--link,#4A2FB8);text-decoration:none;margin:0 8px}
.blog-hub-syndication a:hover{text-decoration:underline}

/* Single Post */
.blog-post-header{margin-bottom:32px;min-width:0}
.breadcrumbs{font-size:13px;color:var(--muted,#544F47);margin-bottom:16px}
.breadcrumbs a{color:inherit;text-decoration:none}
.breadcrumbs a:hover{text-decoration:underline}
.breadcrumbs span{margin:0 6px;opacity:0.6}
.blog-post-header h1{font-family:'Bricolage Grotesque',sans-serif;font-weight:800;font-size:clamp(26px,5vw,38px);line-height:1.2;margin:0 0 16px}
.blog-post-meta{display:flex;flex-wrap:wrap;align-items:center;gap:16px;font-size:14px;color:var(--muted,#544F47);padding-bottom:16px;border-bottom:1px solid var(--border,#E0DACB)}
.blog-actions-bar{display:flex;flex-wrap:wrap;gap:10px;margin-top:16px}
.btn-blog-action{display:inline-flex;align-items:center;gap:6px;padding:8px 14px;border-radius:6px;font-size:13px;font-weight:600;cursor:pointer;background:var(--surface-2,#F3EFE3);color:var(--text,#14110F);border:1px solid var(--border,#E0DACB);text-decoration:none;transition:all 0.15s ease}
.btn-blog-action:hover{background:var(--lime,#CCFF33);color:#14110F;border-color:#14110F}
.blog-content-grid{display:grid;grid-template-columns:280px minmax(0,1fr);gap:48px;align-items:start;min-width:0}
.blog-sidebar{position:sticky;top:80px;max-height:calc(100vh - 100px);overflow-y:auto;min-width:0}
.blog-toc{background:var(--surface,#FFF);border:1px solid var(--border,#E0DACB);border-radius:10px;padding:20px;min-width:0}
.blog-toc h3{font-size:13px;font-weight:700;text-transform:uppercase;letter-spacing:0.5px;margin:0 0 12px;color:var(--text,#14110F)}
.blog-toc ul{list-style:none;padding:0;margin:0}
.blog-toc li{margin-bottom:8px;line-height:1.4}
.blog-toc li.toc-level-3{padding-left:14px;font-size:13px}
.blog-toc a{color:var(--muted,#544F47);text-decoration:none;font-size:13px}
.blog-toc a:hover{color:var(--violet,#6C3BF4);text-decoration:underline}
.blog-prose{max-width:var(--prose-max-w);min-width:0;line-height:1.75;font-size:16px;overflow-wrap:anywhere}
.blog-prose h2{font-family:'Bricolage Grotesque',sans-serif;font-weight:800;font-size:24px;margin:40px 0 16px;line-height:1.25}
.blog-prose h3{font-family:'Bricolage Grotesque',sans-serif;font-weight:700;font-size:19px;margin:32px 0 12px;line-height:1.3}
.blog-heading{scroll-margin-top:96px}
.heading-anchor{color:var(--muted,#999);text-decoration:none;font-size:0.85em;opacity:0.35;margin-right:4px}
.blog-heading:hover .heading-anchor{opacity:1}
.blog-prose p{margin:0 0 20px;color:var(--text,#14110F)}
.blog-prose a{color:var(--link,#4A2FB8)}
.blog-prose hr{border:0;border-top:1px solid var(--border,#E0DACB);margin:36px 0}
.blog-prose ul,.blog-prose ol{padding-left:24px;margin:16px 0 24px}
.blog-prose li{margin-bottom:8px}
.table-wrap{overflow-x:auto;margin:24px 0;border-radius:8px;border:1px solid var(--border,#E0DACB);min-width:0}
.reftable{width:100%;border-collapse:collapse;font-size:14px;text-align:left}
.reftable th,.reftable td{padding:10px 14px;border-bottom:1px solid var(--border,#E0DACB)}
.reftable th{background:var(--surface-2,#F3EFE3);font-weight:700}
.callout{border-left:4px solid var(--violet,#6C3BF4);background:var(--surface-2,#F3EFE3);border-radius:0 8px 8px 0;padding:16px 20px;margin:24px 0}
.callout-header{display:flex;align-items:center;gap:8px;font-size:14px;font-weight:700;margin-bottom:8px}
.callout-tip{border-left-color:#10B981}
.callout-warning{border-left-color:#F59E0B}
.callout-important{border-left-color:#EF4444}
.callout-content p{margin:0;font-size:14px}
.code-block{background:#14110F;color:#F8F9FA;border-radius:8px;margin:24px 0;overflow:hidden;min-width:0}
.code-header{display:flex;justify-content:space-between;align-items:center;padding:8px 14px;background:#23201D;font-size:12px;font-family:'JetBrains Mono',monospace;color:#AAA}
.copy-code-btn{background:transparent;border:1px solid #555;color:#DDD;border-radius:4px;padding:3px 8px;font-size:11px;cursor:pointer}
.copy-code-btn:hover{background:#333}
.code-block pre{margin:0;padding:16px;overflow-x:auto;font-family:'JetBrains Mono',monospace;font-size:13px;line-height:1.5}
.author-card{display:flex;gap:16px;align-items:center;background:var(--surface,#FFF);border:1px solid var(--border,#E0DACB);border-radius:10px;padding:20px;margin:40px 0}
.author-avatar-mark{width:56px;height:56px;flex:0 0 56px;display:grid;place-items:center;background:var(--lime,#CCFF33);color:#14110F;border:2px solid #14110F;box-shadow:3px 3px 0 #14110F;transform:rotate(-4deg);font-family:Georgia,serif;font-size:37px;font-weight:800;line-height:1}
.author-info h4{margin:0 0 4px;font-size:16px;font-weight:700}
.author-role{margin:0 0 4px;font-size:13px;color:var(--violet,#6C3BF4);font-weight:600}
.author-desc{margin:0;font-size:13px;color:var(--muted,#544F47)}
.blog-live-callout{background:var(--surface,#FFF);border:2px solid var(--lime,#CCFF33);border-radius:10px;padding:24px;margin:40px 0;text-align:center}
.blog-live-callout h3{font-family:'Bricolage Grotesque',sans-serif;font-size:20px;font-weight:800;margin:0 0 8px}
.blog-live-callout p{color:var(--muted,#544F47);font-size:14px;margin:0 0 16px}
.blog-live-callout-btns{display:flex;gap:12px;justify-content:center;flex-wrap:wrap}
.blog-toast{position:fixed;bottom:24px;right:24px;background:#14110F;color:#FFF;padding:10px 18px;border-radius:6px;font-size:14px;font-weight:600;box-shadow:0 4px 14px rgba(0,0,0,0.2);opacity:0;transform:translateY(10px);transition:all 0.2s ease;pointer-events:none;z-index:9999}
.blog-toast.show{opacity:1;transform:translateY(0)}
.blog-mobile-toc{display:none;margin-bottom:24px}
.blog-mobile-toc details{background:var(--surface,#FFF);border:1px solid var(--border,#E0DACB);border-radius:8px;padding:14px}
.blog-mobile-toc summary{font-weight:700;cursor:pointer;font-size:14px}
.blog-mobile-toc ul{list-style:none;padding:12px 0 0;margin:0}
.blog-mobile-toc li{margin-bottom:8px}
.blog-mobile-toc a{color:var(--muted,#544F47);text-decoration:none;font-size:13px}
@media(max-width:900px){
  body,html{overflow-x:hidden}
  .site-header .links{display:none !important}
  .site-header .wrap.nav{padding:0 12px;overflow:hidden}
  .site-header .logo-by{display:none}
  .site-header .btn.primary{padding:8px 12px;font-size:13px}
  .blog-posts-grid{grid-template-columns:1fr}
  .blog-content-grid{grid-template-columns:minmax(0,1fr);gap:24px}
  .blog-sidebar{display:none}
  .blog-mobile-toc{display:block}
}
"""

_BLOG_JS = """
(function(){
  var toast=document.getElementById("blogToast");
  function showToast(msg){
    if(!toast)return;
    toast.textContent=msg;
    toast.classList.add("show");
    setTimeout(function(){toast.classList.remove("show");},2500);
  }
  document.querySelectorAll(".copy-code-btn").forEach(function(btn){
    btn.addEventListener("click",function(){
      var code=btn.closest(".code-block").querySelector("code");
      if(code&&navigator.clipboard){
        navigator.clipboard.writeText(code.innerText).then(function(){
          var old=btn.textContent;
          btn.textContent="Copied!";
          setTimeout(function(){btn.textContent=old;},2000);
        });
      }
    });
  });
})();
"""


def render_blog_hub(active_tag=None) -> str:
    fonts = _SITE_FONTS.group(0) if _SITE_FONTS else ""
    title = (job_hubs.fit_title(f"Posts tagged #{active_tag}", suffix=" | Employed Blog") if active_tag
             else "Job Market Research and Hiring Data Blog | Employed")
    desc = f"Technical reports and labor market intelligence tagged #{active_tag} from Employed by Guaq AI." if active_tag else "Empirical analysis, ATS engineering audits, and tech hiring reports from Employed by Guaq AI."
    canonical_url = f"{PUBLIC_BASE_URL}/blogs/tag/{active_tag}" if active_tag else f"{PUBLIC_BASE_URL}/blogs"

    # Filter posts if active_tag
    matching_slugs = []
    for slug in BLOG_SLUGS:
        p = BLOG_POSTS.get(slug, {})
        if not active_tag or active_tag in p.get("tags", []):
            matching_slugs.append(slug)

    # Tags nav
    tag_pills = []
    all_class = "blog-tag-pill active" if not active_tag else "blog-tag-pill"
    tag_pills.append(f'<a href="/blogs" class="{all_class}">All ({len(BLOG_SLUGS)})</a>')
    for tag, slugs in sorted(BLOG_TAGS.items()):
        cls = "blog-tag-pill active" if active_tag == tag else "blog-tag-pill"
        tag_pills.append(f'<a href="/blogs/tag/{_esc(tag)}" class="{cls}">#{_esc(tag)} ({len(slugs)})</a>')
    tags_html = "\n".join(tag_pills)

    # Cards
    cards = []
    for slug in matching_slugs:
        p = BLOG_POSTS.get(slug, {})
        cat = _esc(p.get("category", "General"))
        p_title = _esc(p.get("title", ""))
        p_desc = _esc(p.get("description", ""))
        p_date = _esc(p.get("published_at", "")[:10])
        p_read = p.get("reading_time_minutes", 5)
        p_author = _esc(p.get("author", {}).get("name", "Guaq AI"))
        card_tags = "".join(f'<span class="blog-card-tag">{_esc(t)}</span>' for t in p.get("tags", [])[:3])

        cards.append(f"""<a href="/blogs/{slug}" class="blog-card">
  <div class="blog-card-meta">
    <span class="blog-card-category">{cat}</span>
    <span>•</span>
    <span>{p_date}</span>
    <span>•</span>
    <span>{p_read} min read</span>
  </div>
  <h2>{p_title}</h2>
  <p>{p_desc}</p>
  <div class="blog-card-footer">
    <span class="blog-card-author"><span class="blog-card-mark" aria-hidden="true">E</span>{p_author}</span>
    <div class="blog-card-tags" aria-label="Tags">{card_tags}</div>
  </div>
</a>""")
    cards_html = "\n".join(cards) if cards else "<p style='text-align:center;grid-column:1/-1;'>No posts found for this tag.</p>"

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
{_GTM_HEAD}
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_esc(title)}</title>
<meta name="description" content="{_esc(desc)}">
<link rel="canonical" href="{canonical_url}">
<link rel="alternate" type="application/rss+xml" title="Employed Blog RSS Feed" href="{PUBLIC_BASE_URL}/blogs/feed.xml">
<link rel="describedby" href="{PUBLIC_BASE_URL}/llms.txt">
<meta property="og:type" content="website">
<meta property="og:title" content="{_esc(title)}">
<meta property="og:description" content="{_esc(desc)}">
<meta property="og:url" content="{canonical_url}">
<meta property="og:image" content="{PUBLIC_BASE_URL}/assets/hero-product.jpg">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{_esc(title)}">
<meta name="twitter:description" content="{_esc(desc)}">
<meta name="twitter:image" content="{PUBLIC_BASE_URL}/assets/hero-product.jpg">
<meta name="theme-color" content="#FFF9EC">
{_LEGAL_THEME_HEAD}
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
{fonts}
<style>{_SITE_CSS}</style>
<style>{_BLOG_CSS}</style>
</head>
<body>
{_GTM_BODY}
{_SITE_HEADER}
<main class="blog-hub">
  <section class="blog-hero">
    <h1>Engineering &amp; Labor Market Intelligence</h1>
    <p>Empirical analyses of live hiring, read from {public_numbers.boards_phrase()}. Each post states the date of the data it uses.</p>
  </section>
  <nav class="blog-tags-nav" aria-label="Topic filter">
    {tags_html}
  </nav>
  <section class="blog-posts-grid">
    {cards_html}
  </section>
  <div class="blog-hub-syndication">
    <a href="/blogs/feed.xml" target="_blank" rel="noopener">RSS Feed</a> •
    <a href="/blogs/index.json" target="_blank" rel="noopener">JSON Manifest</a> •
    <a href="/llms.txt" target="_blank" rel="noopener">LLMs.txt Roadmap</a>
  </div>
</main>
{_SITE_FOOTER}
<script>{_LEGAL_THEME_JS}</script>
</body>
</html>"""


def render_blog_post(slug: str) -> str:
    post = BLOG_POSTS.get(slug)
    if not post:
        return NOT_FOUND_HTML

    fonts = _SITE_FONTS.group(0) if _SITE_FONTS else ""
    title = post["title"]
    desc = post["description"]
    # <title> and meta description use the short SEO forms (build_blogs.py enforces their
    # lengths); the page heading and social cards keep the full title.
    meta_title = job_hubs.fit_title(post.get("seo_title") or title)
    meta_desc = post.get("seo_description") or desc
    author = post["author"]
    category = post["category"]
    tags = post.get("tags", [])
    word_count = post.get("word_count", 0)
    reading_time = post.get("reading_time_minutes", 5)
    published_at = post["published_at"]
    updated_at = post.get("updated_at") or published_at
    date_display = published_at[:10]
    canonical_url = f"{PUBLIC_BASE_URL}/blogs/{slug}"
    markdown_url = f"{PUBLIC_BASE_URL}/blogs/{slug}.md"

    # Prompts for AI buttons
    ai_prompt = f"Please read and analyze this technical research report from Employed by Guaq AI: {markdown_url}\\n\\nProvide key takeaways, statistical highlights, and strategic implications for software engineering candidates and hiring teams."
    chatgpt_url = f"https://chatgpt.com/?q={urllib.parse.quote_plus(ai_prompt)}"
    claude_url = f"https://claude.ai/new?q={urllib.parse.quote_plus(ai_prompt)}"

    # Schema.org JSON-LD
    schema_graph = [
        {
            "@type": "BlogPosting",
            "@id": f"{canonical_url}#article",
            "headline": title,
            "description": desc,
            "datePublished": published_at,
            "dateModified": updated_at,
            "url": canonical_url,
            "mainEntityOfPage": canonical_url,
            "author": {
                "@type": "Person",
                "name": author.get("name", "Guaq AI"),
                "jobTitle": author.get("role", "Systems Architect"),
                "worksFor": {
                    "@type": "Organization",
                    "name": "Guaq AI Private Limited"
                }
            },
            "publisher": {
                "@type": "Organization",
                "name": "Employed by Guaq AI",
                "url": PUBLIC_BASE_URL,
                "logo": {
                    "@type": "ImageObject",
                    "url": f"{PUBLIC_BASE_URL}/assets/brand/wordmark-light.png"
                }
            },
            "image": post.get("og_image") or f"{PUBLIC_BASE_URL}/assets/hero-product.jpg",
            "keywords": tags,
            "articleSection": category,
            "wordCount": word_count,
            "inLanguage": "en"
        },
        {
            "@type": "BreadcrumbList",
            "itemListElement": [
                {"@type": "ListItem", "position": 1, "name": "Home", "item": PUBLIC_BASE_URL},
                {"@type": "ListItem", "position": 2, "name": "Blogs", "item": f"{PUBLIC_BASE_URL}/blogs"},
                {"@type": "ListItem", "position": 3, "name": category, "item": f"{PUBLIC_BASE_URL}/blogs"},
                {"@type": "ListItem", "position": 4, "name": title, "item": canonical_url}
            ]
        }
    ]

    # FAQ Schema if present
    if post.get("faqs"):
        faq_items = []
        for f in post["faqs"]:
            faq_items.append({
                "@type": "Question",
                "name": f.get("question", ""),
                "acceptedAnswer": {
                    "@type": "Answer",
                    "text": f.get("answer", "")
                }
            })
        schema_graph.append({
            "@type": "FAQPage",
            "mainEntity": faq_items
        })

    json_ld = json.dumps({"@context": "https://schema.org", "@graph": schema_graph}, ensure_ascii=False)

    # ToC HTML
    toc_items = []
    for h in post.get("toc", []):
        toc_items.append(f'<li class="toc-level-{h["level"]}"><a href="#{h["id"]}">{_esc(h["text"])}</a></li>')
    toc_html = "\n".join(toc_items) if toc_items else "<li><a href=\"#\">Overview</a></li>"

    # Cross links
    cross_links_html = ""
    if post.get("cross_links"):
        links_list = []
        for cl in post["cross_links"]:
            links_list.append(f'<a href="{_esc(cl["url"])}" class="btn-blog-action">{_esc(cl["label"])} &rarr;</a>')
        cross_links_html = f"""<div style="margin:32px 0 24px;">
  <h3 style="font-size:16px;font-weight:700;margin-bottom:12px;">Related Employed Resources</h3>
  <div style="display:flex;gap:12px;flex-wrap:wrap;">{"".join(links_list)}</div>
</div>"""

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
{_GTM_HEAD}
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{_esc(meta_title)}</title>
<meta name="description" content="{_esc(meta_desc)}">
<link rel="canonical" href="{canonical_url}">
<link rel="alternate" type="text/markdown" href="{markdown_url}">
<link rel="describedby" href="{PUBLIC_BASE_URL}/llms.txt">
<meta property="og:type" content="article">
<meta property="og:title" content="{_esc(title)}">
<meta property="og:description" content="{_esc(desc)}">
<meta property="og:url" content="{canonical_url}">
<meta property="og:image" content="{post.get('og_image') or f'{PUBLIC_BASE_URL}/assets/hero-product.jpg'}">
<meta property="article:published_time" content="{published_at}">
<meta property="article:section" content="{_esc(category)}">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{_esc(title)}">
<meta name="twitter:description" content="{_esc(desc)}">
<meta name="twitter:image" content="{post.get('og_image') or f'{PUBLIC_BASE_URL}/assets/hero-product.jpg'}">
<meta name="theme-color" content="#FFF9EC">
{_LEGAL_THEME_HEAD}
<script type="application/ld+json">
{json_ld}
</script>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
{fonts}
<style>{_SITE_CSS}</style>
<style>{_BLOG_CSS}</style>
</head>
<body>
{_GTM_BODY}
{_SITE_HEADER}
<main class="blog-layout">
  <article class="blog-post-wrap">
    <header class="blog-post-header">
      <nav class="breadcrumbs" aria-label="Breadcrumb">
        <a href="/">Home</a> <span>/</span> <a href="/blogs">Blogs</a> <span>/</span> <span>{_esc(category)}</span>
      </nav>
      <h1>{_esc(title)}</h1>
      <div class="blog-post-meta">
        <span>Published {date_display}</span>
        <span>•</span>
        <span>{reading_time} min read</span>
        <span>•</span>
        <span>By {_esc(author.get('name', 'Guaq AI'))} ({_esc(author.get('role', 'Systems Architect'))})</span>
      </div>
      <div class="blog-actions-bar">
        <a href="{chatgpt_url}" target="_blank" rel="noopener noreferrer" class="btn-blog-action">🤖 Open in ChatGPT &rarr;</a>
        <a href="{claude_url}" target="_blank" rel="noopener noreferrer" class="btn-blog-action">🧠 Open in Claude &rarr;</a>
      </div>
    </header>

    <div class="blog-mobile-toc">
      <details>
        <summary>Table of Contents</summary>
        <ul>{toc_html}</ul>
      </details>
    </div>

    <div class="blog-content-grid">
      <aside class="blog-sidebar">
        <nav class="blog-toc" aria-label="Table of Contents">
          <h3>Table of Contents</h3>
          <ul>{toc_html}</ul>
        </nav>
      </aside>

      <section class="blog-prose">
        {post["html"]}

        {cross_links_html}

        <div class="author-card">
          <span class="author-avatar-mark" role="img" aria-label="Employed by Guaq AI">E</span>
          <div class="author-info">
            <h4>{_esc(author.get('name', 'Author'))}</h4>
            <p class="author-role">{_esc(author.get('role', 'Author'))}</p>
            <p class="author-desc">Published by Guaq AI Research &amp; Engineering. Monitoring 14,800+ global employer ATS endpoints in real time.</p>
          </div>
        </div>

        <div class="blog-live-callout">
          <h3>Explore Live Roles Matching This Analysis</h3>
          <p>Employed indexes 460,000+ live verified tech postings with zero candidate application fees.</p>
          <div class="blog-live-callout-btns">
            <a href="/feed?utm_source=seo&utm_medium=blog&utm_campaign={_esc(slug)}" class="btn-blog-action" style="background:var(--lime,#CCFF33);color:#14110F;">Browse Live Feed &rarr;</a>
          </div>
        </div>
      </section>
    </div>
  </article>
</main>
<div id="blogToast" class="blog-toast" role="status" aria-live="polite"></div>
{_SITE_FOOTER}
<script>{_LEGAL_THEME_JS}</script>
<script>{_BLOG_JS}</script>
</body>
</html>"""


# The wordmark's tilted E - the same mark the template inlines as a data: URI.
FAVICON_SVG = ("<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'>"
               "<g transform='rotate(-4 16 16)'>"
               "<rect x='4' y='5' width='24' height='23' fill='#14110F'/>"
               "<rect x='2.5' y='3' width='24' height='23' fill='#CCFF33' stroke='#14110F' stroke-width='2.5'/>"
               "<text x='14.5' y='21.5' font-family='Georgia,serif' font-size='19' font-weight='bold' "
               "fill='#14110F' text-anchor='middle'>E</text></g></svg>")

NOT_FOUND_HTML = legal_page_html("404: this role has been filled", "-", """
<p style="font-size:19px"><b>Good news: you are not unemployed, just lost.</b></p>
<p>We read thousands of employer career pages every day and this address is not one of them. It may be an old link, a typo, or a posting the employer took down (we take those down too, which is rather the point of us).</p>
<p>Things that do exist:</p>
<p><a href="/feed"><b>Browse live roles</b></a> · <a href="/">Home page</a> · <a href="/docs">Docs</a> · <a href="/blogs">Blog</a></p>
<p style="color:#544F47;font-size:14px">Still stuck? Tell us what you were looking for at the support page and we will fix the link.</p>
""").replace('<p class="upd">Last updated -</p>', "")


SERVER_ERROR_HTML = legal_page_html("500: our server just quit without notice", "-", """
<p style="font-size:19px"><b>That one is on us, not you.</b></p>
<p>Something broke while we were putting this page together. The error has already been logged, so nobody needs to file a ticket for us to know. Your saved roles and profile are untouched.</p>
<p>Try again in a minute, or go somewhere that works:</p>
<p><a href="/feed"><b>Browse live roles</b></a> · <a href="/">Home page</a> · <a href="/support">Support</a></p>
<p style="color:#544F47;font-size:14px">If it keeps happening, tell us what you were doing at the support page.</p>
""").replace('<p class="upd">Last updated -</p>', "")


ADMIN_LOGIN_HTML = """<!DOCTYPE html>
<html lang="en" data-theme="dark">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Ops Console Sign-in</title>
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap" rel="stylesheet">
  <style>
    :root{--bg:#0b0f14;--panel:#121922;--panel-2:#18212c;--line:#22303f;
          --ink:#e8f0f7;--muted:#7d93a8;--accent:#35d6c4;--bad:#ff6b6b}
    *{box-sizing:border-box;margin:0;padding:0}
    body{font-family:'Inter',system-ui,sans-serif;background:var(--bg);color:var(--ink);
         min-height:100vh;display:grid;place-items:center;padding:24px;line-height:1.5}
    form{background:var(--panel);border:1px solid var(--line);border-radius:12px;
         padding:28px;width:min(100%,360px);display:flex;flex-direction:column;gap:14px}
    h1{font-size:16px;font-weight:700;letter-spacing:-.01em}
    p.sub{color:var(--muted);font-size:12.5px;margin-top:-8px}
    label{font-size:12px;color:var(--muted);display:block;margin-bottom:5px}
    input{width:100%;padding:9px 11px;border-radius:8px;border:1px solid var(--line);
          background:var(--panel-2);color:var(--ink);font:inherit;font-size:13.5px}
    input:focus-visible{outline:2px solid var(--accent);outline-offset:1px}
    button{padding:10px;border-radius:8px;border:1px solid var(--accent);
           background:var(--accent);color:#06231f;font:inherit;font-weight:600;cursor:pointer}
    .err{color:var(--bad);font-size:12.5px}
    a{color:var(--accent);font-size:12.5px}
  </style>
</head>
<body>
  <form method="POST" action="/admin/login">
    <h1>Ops console</h1>
    <p class="sub">Staff access. Signed-in owners reach this without a second password.</p>
    <!--ERR-->
    <div>
      <label for="email">Admin email</label>
      <input id="email" name="email" type="email" autocomplete="username" required autofocus>
    </div>
    <div>
      <label for="password">Password</label>
      <input id="password" name="password" type="password" autocomplete="current-password" required>
    </div>
    <button type="submit">Sign in</button>
    <a href="/">← Back to the app</a>
  </form>
</body>
</html>
"""

ADMIN_PORTAL_HTML = """<!DOCTYPE html>
<html lang="en" data-theme="dark">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Guaq Ops Console</title>
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500;700&display=swap" rel="stylesheet">
  <style>
    /* Instrument-panel palette: a cool near-black ground with a single cyan accent, and
       semantic colour reserved strictly for health so "something is wrong" reads before
       any label does. */
    :root{
      --bg:#0b0f14; --panel:#121922; --panel-2:#18212c; --line:#22303f;
      --ink:#e8f0f7; --muted:#7d93a8; --accent:#35d6c4; --accent-dim:#1d6f68;
      --ok:#3ddc97; --warn:#f5b944; --bad:#ff6b6b; --info:#6aa9ff;
      --radius:10px;
    }
    *{box-sizing:border-box;margin:0;padding:0}
    body{font-family:'Inter',system-ui,sans-serif;background:var(--bg);color:var(--ink);
         padding:22px;line-height:1.5}
    a{color:var(--accent)}
    .mono{font-family:'JetBrains Mono',ui-monospace,monospace}
    .tnum{font-variant-numeric:tabular-nums}

    header.top{display:flex;align-items:center;gap:16px;flex-wrap:wrap;
      border-bottom:1px solid var(--line);padding-bottom:14px;margin-bottom:20px}
    header.top h1{font-size:17px;font-weight:700;letter-spacing:-.01em}
    header.top .sub{color:var(--muted);font-size:12.5px}
    .spacer{margin-left:auto}
    .btn{padding:7px 12px;border-radius:8px;border:1px solid var(--line);
         background:var(--panel-2);color:var(--ink);cursor:pointer;font-size:12.5px;
         font-family:inherit}
    .btn:hover{border-color:var(--accent-dim)}
    .btn.primary{background:var(--accent-dim);border-color:var(--accent)}

    /* Headline numbers. Deliberately few - everything else is one disclosure away. */
    .kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(158px,1fr));gap:12px;
          margin-bottom:20px}
    .kpi{background:var(--panel);border:1px solid var(--line);border-radius:var(--radius);
         padding:13px 15px}
    .kpi .lbl{font-size:11px;text-transform:uppercase;letter-spacing:.07em;color:var(--muted)}
    .kpi .val{font-size:25px;font-weight:700;margin-top:5px;letter-spacing:-.02em}
    .kpi .note{font-size:11.5px;color:var(--muted);margin-top:2px}

    /* Progressive disclosure: every panel is a <details>, closed by default except the
       two that answer "is anything broken right now". */
    details.panel{background:var(--panel);border:1px solid var(--line);
      border-radius:var(--radius);margin-bottom:12px;overflow:hidden}
    details.panel > summary{cursor:pointer;padding:13px 16px;font-weight:600;font-size:13.5px;
      display:flex;align-items:center;gap:10px;list-style:none}
    details.panel > summary::-webkit-details-marker{display:none}
    details.panel > summary::before{content:"›";color:var(--muted);font-size:17px;
      transition:transform .15s;display:inline-block}
    details.panel[open] > summary::before{transform:rotate(90deg)}
    details.panel > summary .hint{color:var(--muted);font-weight:400;font-size:12px}
    details.panel > summary .pill{margin-left:auto}
    .body{padding:2px 16px 16px}
    .grid2{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:22px}

    .pill{font-size:11px;padding:2px 8px;border-radius:999px;border:1px solid var(--line);
      color:var(--muted);white-space:nowrap}
    .pill.ok{color:var(--ok);border-color:var(--ok)}
    .pill.warn{color:var(--warn);border-color:var(--warn)}
    .pill.bad{color:var(--bad);border-color:var(--bad)}

    /* Bars carry the comparison; the number is there for the exact value. */
    .bars{display:flex;flex-direction:column;gap:7px;margin-top:10px}
    .bar{display:grid;grid-template-columns:minmax(96px,30%) 1fr auto;gap:10px;
         align-items:center;font-size:12.5px}
    .bar .k{color:var(--muted);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
    .bar .track{background:var(--panel-2);border-radius:4px;height:9px;overflow:hidden}
    .bar .fill{height:100%;background:var(--accent);border-radius:4px}
    .bar .fill.ok{background:var(--ok)} .bar .fill.warn{background:var(--warn)}
    .bar .fill.bad{background:var(--bad)} .bar .fill.info{background:var(--info)}
    .bar .n{min-width:64px;text-align:right;color:var(--ink)}
    .track.big{background:var(--panel-2);border-radius:6px;height:18px;overflow:hidden;margin:8px 0 4px}
    .track.big .fill{height:100%;border-radius:6px;background:var(--accent);transition:width .8s ease}
    .track.big .fill.ok{background:var(--ok)} .track.big .fill.warn{background:var(--warn)}
    .track.big .fill.bad{background:var(--bad)} .track.big .fill.info{background:var(--info)}
    .livecard{border:1px solid var(--line);border-radius:10px;padding:14px 16px;margin:0 0 14px;
      background:var(--panel);min-width:0}
    .livecard h3{margin:0 0 4px;font-size:14px}
    .livecard .meta{color:var(--muted);font-size:12.5px;overflow-wrap:anywhere}
    .livegrid{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:14px}

    .tblwrap{overflow-x:auto;margin-top:10px}
    table{width:100%;border-collapse:collapse;font-size:12.5px}
    th,td{text-align:left;padding:7px 10px;border-bottom:1px solid var(--line);
      white-space:nowrap}
    th{color:var(--muted);font-weight:500;font-size:11px;text-transform:uppercase;
       letter-spacing:.05em}
    td.num{text-align:right}
    .sect{font-size:11px;text-transform:uppercase;letter-spacing:.07em;color:var(--muted);
      margin:16px 0 2px}
    .empty{color:var(--muted);font-size:12.5px;padding:10px 0}
    @media (max-width:640px){ body{padding:14px} .bar{grid-template-columns:minmax(78px,40%) 1fr auto} }
    /* One control style for every input in the console. These used to be light-theme
       leftovers (white buttons, #ccc borders) sitting on the dark panel. */
    :root{color-scheme:dark}
    [hidden]{display:none !important}
    .note{color:var(--muted);font-size:12.5px}
    a.btn{text-decoration:none}
    input,select,textarea{font:inherit;font-size:12.5px;color:var(--ink);background:var(--bg);
      border:1px solid var(--line);border-radius:8px;padding:7px 10px;min-height:34px}
    select{cursor:pointer;padding-right:8px}
    textarea{width:100%;min-height:110px;resize:vertical;line-height:1.5;display:block}
    input::placeholder,textarea::placeholder{color:var(--muted)}
    input:hover,select:hover,textarea:hover{border-color:var(--accent-dim)}
    input:focus-visible,select:focus-visible,textarea:focus-visible{outline:none;
      border-color:var(--accent);box-shadow:0 0 0 3px rgba(53,214,196,.25)}
    a:focus-visible,button:focus-visible,summary:focus-visible{outline:2px solid var(--accent);
      outline-offset:2px}
    .field{display:flex;flex-direction:column;gap:5px;min-width:0}
    .field > label{font-size:11px;text-transform:uppercase;letter-spacing:.06em;color:var(--muted)}
    .orgform{display:flex;gap:8px;flex-wrap:wrap;align-items:flex-end;margin:10px 0}
    .orgrow{border:1px solid var(--line);border-radius:8px;padding:10px 12px;margin-bottom:8px;
      background:var(--panel-2)}
    .orgrow summary{cursor:pointer}
    .orgbody{padding:8px 0 4px}
    .abtn{padding:6px 11px;border-radius:8px;border:1px solid var(--line);background:var(--panel-2);
      color:var(--ink);cursor:pointer;font:inherit;font-size:12.5px;min-height:30px}
    .abtn:hover,.btn:hover{border-color:var(--accent)}
    .btn.primary:hover{background:var(--accent);color:var(--bg)}

    /* View nav: one group of panels at a time, deep-linkable by #hash. */
    nav.views{display:flex;gap:2px;flex-wrap:wrap;border-bottom:1px solid var(--line);
      margin:-6px 0 18px}
    nav.views a{padding:8px 13px;color:var(--muted);text-decoration:none;font-size:13px;
      font-weight:500;border-bottom:2px solid transparent;margin-bottom:-1px;border-radius:6px 6px 0 0}
    nav.views a:hover{color:var(--ink);background:var(--panel)}
    nav.views a[aria-current="page"]{color:var(--ink);border-bottom-color:var(--accent)}

    /* Support tickets */
    tr.is-open td{background:rgba(53,214,196,.08)}
    tr.is-open td:first-child{box-shadow:inset 3px 0 0 var(--accent)}
    .ticket{border:1px solid var(--accent-dim);border-radius:var(--radius);background:var(--panel-2);
      padding:14px 16px;margin-top:14px}
    .ticket-head{display:flex;align-items:flex-start;gap:12px}
    .ticket-head h3{font-size:14px;font-weight:600}
    .ticket-head .hint{color:var(--muted);font-size:12px}
    .msg{border-left:3px solid var(--line);padding:6px 0 6px 12px;margin:8px 0}
    .msg.admin{border-left-color:var(--accent)}
    .msg .who{font-size:12px;font-weight:600}
    .msg .when{color:var(--muted);font-size:11.5px;font-weight:400;margin-left:6px}
    .msg p{white-space:pre-wrap;font-size:13px;margin-top:3px}
    .ticket-actions{display:flex;gap:10px;flex-wrap:wrap;align-items:flex-end;margin-top:10px}
    .ticket-actions .field{flex:1;min-width:220px}
  </style>
</head>
<body>
  <header class="top">
    <h1>Guaq Ops Console</h1>
    <span class="sub" id="lastScrape">loading…</span>
    <span class="spacer"></span>
    <button class="btn" id="refresh">Refresh</button>
    <a class="btn" href="/">Live feed ↗</a>
    <button class="btn" id="adminLogout" title="Sign out of this admin session so a different admin login can be used in the same browser">Log out</button>
  </header>

  <nav class="views" id="views" aria-label="Console views">
    <a href="#overview">Overview</a>
    <a href="#live">Live ops</a>
    <a href="#ingestion">Ingestion &amp; coverage</a>
    <a href="#users">Users &amp; accounts</a>
    <a href="#support">Support &amp; moderation</a>
    <a href="#growth">Growth &amp; billing</a>
    <a href="#integrations">Integrations</a>
  </nav>

  <div class="kpis" id="kpis"></div>
  <div id="panels"></div>
  <div id="livePane" hidden></div>

  <script>
  var D = null;

  // Which view each panel (by panel() id) lives in. A panel missing here falls back to
  // the overview, so a new panel is never silently unreachable.
  var VIEW_OF = {
    ingest: "overview", signals: "overview",
    degraded: "ingestion", failing: "ingestion", methods: "ingestion", composition: "ingestion",
    accounts: "users", orgs: "users", risk: "users",
    tickets: "support", role_reports: "support", feedback_reports: "support", feedback: "support",
    product: "growth", usefulness: "growth", referrals: "growth",
    live_signals: "integrations"
  };
  var maybeLoadPanel = null;   // set by render(); lazy-loads a panel's on-demand content

  function currentView(){
    var v = (location.hash || "").slice(1);
    return document.querySelector('nav.views a[href="#' + v + '"]') ? v : "overview";
  }

  function showView(){
    var v = currentView();
    document.querySelectorAll("nav.views a").forEach(function(a){
      if (a.getAttribute("href") === "#" + v) a.setAttribute("aria-current", "page");
      else a.removeAttribute("aria-current");
    });
    document.getElementById("kpis").hidden = v !== "overview";
    document.getElementById("livePane").hidden = v !== "live";
    setLivePolling(v === "live");
    document.querySelectorAll("details.panel").forEach(function(d){
      d.hidden = d.dataset.view !== v;
      // An already-open panel never fires `toggle` when its view appears, so its
      // on-demand content is loaded here instead.
      if (!d.hidden && d.open && maybeLoadPanel) maybeLoadPanel(d);
    });
  }
  window.addEventListener("hashchange", showView);

  // ---- Live ops: polled while its view is open, stopped otherwise ----
  var liveTimer = null;
  function setLivePolling(on){
    if (on && !liveTimer){ loadLive(); liveTimer = setInterval(loadLive, 4000); }
    else if (!on && liveTimer){ clearInterval(liveTimer); liveTimer = null; }
  }
  function fmtDur(s){
    if (s == null) return "-";
    s = Math.round(s);
    var h = Math.floor(s/3600), m = Math.floor(s%3600/60);
    return h ? h+"h "+m+"m" : m ? m+"m "+(s%60)+"s" : s+"s";
  }
  function bigBar(done, total, tone){
    var p = total ? Math.min(100, done/total*100) : 0;
    return '<div class="track big" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="' +
      p.toFixed(0) + '"><div class="fill ' + (tone||"") + '" style="width:' + p.toFixed(1) + '%"></div></div>';
  }
  function pctBar(label, pct, text){
    var tone = pct >= 90 ? "bad" : pct >= 70 ? "warn" : "ok";
    return '<div class="bar"><div class="k" title="'+esc(label)+'">'+esc(label)+'</div>' +
      '<div class="track"><div class="fill '+tone+'" style="width:'+Math.max(1,Math.min(100,pct))+'%"></div></div>' +
      '<div class="n tnum mono">'+esc(text)+'</div></div>';
  }
  function renderScrape(r){
    var d = r.detail || {}, pct = r.total ? r.done/r.total*100 : 0;
    var running = r.status === "running";
    var tone = r.status === "stalled" ? "bad" : running ? "info" : "ok";
    var rate = r.elapsed_secs ? (r.done / r.elapsed_secs * 60) : 0;
    var eta = running && r.eta_secs != null
      ? "ETA " + fmtDur(r.eta_secs) + " (about " + new Date(Date.now() + r.eta_secs*1000)
          .toLocaleTimeString([], {hour:"2-digit", minute:"2-digit"}) + ")" : "";
    var st = Object.keys(d.statuses||{}).map(function(k){ return {key:k, n:d.statuses[k]}; })
                   .sort(function(a,b){ return b.n-a.n; });
    var meth = Object.keys(d.methods||{}).map(function(k){ var m=d.methods[k];
      return {method:k, n:m.n, avg:m.avg_secs, jobs:m.jobs, bad:m.bad}; })
      .sort(function(a,b){ return b.n-a.n; }).slice(0, 14);
    return '<div class="livecard"><h3>' + esc(r.label||r.kind) + ' <span class="pill ' +
      (r.status==="stalled"?"bad":running?"warn":"ok") + '">' + esc(r.status) + '</span></h3>' +
      '<div class="meta">started ' + esc(r.started_at.replace("T"," ").slice(0,16)) + ' UTC &middot; elapsed ' +
      fmtDur(r.elapsed_secs) + ' &middot; ' + num(r.done) + ' / ' + num(r.total) + ' targets (' + pct.toFixed(1) +
      '%) &middot; ' + rate.toFixed(0) + ' targets/min' + (eta ? ' &middot; <b>' + esc(eta) + '</b>' : '') +
      (r.status==="stalled" ? ' &middot; no update for ' + fmtDur(r.age_secs) + ' (process likely killed)' : '') + '</div>' +
      bigBar(r.done, r.total, tone) +
      '<div class="meta">' + num(d.jobs_found) + ' postings read &middot; ' + num(d.inserted) + ' new &middot; concurrency ' +
      num(d.concurrency) + (d.mem ? ' &middot; memory ' + num(d.mem.anon_mb) + ' / ' + num(d.mem.limit_mb) + ' MB (peak ' +
        num(d.mem.peak_mb) + (d.mem.waits ? ', held targets ' + num(d.mem.waits) + 'x' : '') + ')' : '') + '</div>' +
      '<div class="livegrid" style="margin-top:12px"><div><div class="meta">Outcomes</div>' + bars(st) + '</div>' +
      (running ? '<div><div class="meta">In flight now</div>' + table(["Target","Method","Running"], d.in_flight||[], function(x){
        return ['<td class="mono">'+esc(x.id)+'</td>','<td>'+esc(x.method)+'</td>','<td class="num tnum">'+fmtDur(x.secs)+'</td>'];
      }) + '</div>' : '') +
      '<div><div class="meta">Slowest so far</div>' + table(["Target","Method","Took","Status"], d.slowest||[], function(x){
        return ['<td class="mono">'+esc(x.id)+'</td>','<td>'+esc(x.method)+'</td>',
                '<td class="num tnum">'+fmtDur(x.secs)+'</td>','<td><span class="pill '+toneFor(x.status)+'">'+esc(x.status)+'</span></td>'];
      }) + '</div></div>' +
      '<div class="meta" style="margin-top:12px">By scrape method</div>' + table(["Method","Targets","Avg secs","Postings","Failed"], meth, function(m){
        return ['<td>'+esc(m.method)+'</td>','<td class="num tnum">'+num(m.n)+'</td>','<td class="num tnum">'+m.avg+'</td>',
                '<td class="num tnum">'+num(m.jobs)+'</td>','<td class="num tnum">'+num(m.bad)+'</td>'];
      }) + '</div>';
  }
  function renderLive(L){
    var pane = document.getElementById("livePane"), html = "";
    var runs = L.runs || [], active = runs.filter(function(r){ return r.status === "running" || r.status === "stalled"; });
    var done = runs.filter(function(r){ return r.status === "finished" || r.status === "failed"; });
    html += active.length ? active.map(renderScrape).join("") :
      '<div class="livecard"><h3>No scrape running</h3><div class="meta">' +
      (done[0] ? 'Last run finished ' + esc(String(done[0].finished_at).replace("T"," ").slice(0,16)) + ' UTC after ' +
        fmtDur(done[0].elapsed_secs) + ' (' + num(done[0].done) + ' targets).' : 'No run recorded yet.') +
      ' The 8-hourly cron starts the next one.</div></div>';

    var B = L.backfill || {}, procs = ((L.resources||{}).processes||{}).data || [];
    var bf = '<div class="livecard"><h3>Backfills &amp; retags</h3>';
    bf += bigBar(B.reread||0, B.active||0, "ok") + '<div class="meta">Re-read postings: ' + num(B.reread) + ' / ' +
      num(B.active) + ' live (' + (B.active ? (B.reread/B.active*100).toFixed(1) : 0) + '%)</div>';
    bf += bigBar(B.with_description||0, B.active||0, "info") + '<div class="meta">With full description: ' +
      num(B.with_description) + ' / ' + num(B.active) + ' live (' +
      (B.active ? (B.with_description/B.active*100).toFixed(1) : 0) + '%)</div>';
    bf += '<div class="meta" style="margin-top:10px">Running jobs in the worker' +
      ((L.resources||{}).processes ? ' (sampled ' + fmtDur(L.resources.processes.age_secs) + ' ago)' : '') + '</div>' +
      table(["Job","Running for","Command"], procs, function(p){
        return ['<td><span class="pill info">'+esc(p.kind)+'</span></td>','<td class="num tnum">'+fmtDur(p.secs)+'</td>',
                '<td class="mono" style="overflow-wrap:anywhere">'+esc(p.cmd)+'</td>'];
      }) + '</div>';

    var cs = ((L.resources||{}).containers||{}).data || [];
    var rs = '<div class="livecard"><h3>Containers</h3><div class="meta">' + (L.resources && L.resources.containers
      ? 'sampled ' + fmtDur(L.resources.containers.age_secs) + ' ago' +
        (L.resources.containers.age_secs > 120 ? ' (host tick not running?)' : '') : 'no samples yet - install ops/edge-node/bin/ops_stats_tick.sh on the host') +
      '</div><div class="bars">' + cs.map(function(c){
        return pctBar(c.name + " CPU", c.cpu_pct, c.cpu_pct.toFixed(0) + "%") +
               pctBar(c.name + " mem", c.mem_pct, c.mem_used + " / " + c.mem_limit);
      }).join("") + '</div></div>';
    html += '<div class="livegrid">' + bf + rs + '</div>';

    html += '<div class="livecard"><h3>Recent runs</h3>' + table(["Started (UTC)","Kind","Status","Targets","Took","New postings"], runs, function(r){
      return ['<td>'+esc(r.started_at.replace("T"," ").slice(0,16))+'</td>','<td>'+esc(r.kind)+'</td>',
              '<td><span class="pill '+(r.status==="finished"?"ok":r.status==="running"?"warn":"bad")+'">'+esc(r.status)+'</span></td>',
              '<td class="num tnum">'+num(r.done)+' / '+num(r.total)+'</td>','<td class="num tnum">'+fmtDur(r.elapsed_secs)+'</td>',
              '<td class="num tnum">'+num((r.detail||{}).inserted)+'</td>'];
    }) + '</div>';
    pane.innerHTML = html;
  }
  async function loadLive(){
    try{
      var L = await (await fetch("/api/admin/ops/live")).json();
      if (L.error){ document.getElementById("livePane").innerHTML = '<div class="empty">Error: ' + esc(L.error) + '</div>'; return; }
      renderLive(L);
    }catch(e){
      document.getElementById("livePane").innerHTML = '<div class="empty">Could not load live data.</div>';
    }
  }

  function esc(t){ return String(t==null?"":t).replace(/[&<>"]/g,function(c){
    return {"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]; }); }
  function num(n){ return (n==null?0:n).toLocaleString(); }

  // Health colouring is shared so a status means the same thing in every panel.
  function toneFor(key){
    var k = String(key||"").toLowerCase();
    if (k==="ok"||k==="improved"||k==="allow"||k==="under 24h") return "ok";
    if (k==="degraded"||k==="empty"||k==="monitor"||k==="verify"||k==="pending"
        ||k==="1-3 days"||k==="3-7 days"||k==="no_change") return "warn";
    if (k==="error"||k==="timeout"||k==="block"||k==="restrict"||k==="reverted"
        ||k==="never run"||k==="over 30 days") return "bad";
    return "";
  }

  function bars(list, opts){
    opts = opts || {};
    if (!list || !list.length) return '<div class="empty">No data.</div>';
    var max = 0;
    list.forEach(function(r){ max = Math.max(max, opts.pct ? r.pct : r.n); });
    max = max || 1;
    return '<div class="bars">' + list.map(function(r){
      var v = opts.pct ? r.pct : r.n;
      var label = r.signal || r.key || r.method || "";
      var tone = opts.tone === false ? "" : toneFor(label);
      if (opts.pct) tone = v >= 60 ? "ok" : v >= 20 ? "warn" : "bad";
      return '<div class="bar"><div class="k" title="'+esc(label)+'">'+esc(label)+'</div>' +
        '<div class="track"><div class="fill '+tone+'" style="width:'+Math.max(1,(v/max*100))+'%"></div></div>' +
        '<div class="n tnum mono">' + (opts.pct ? v.toFixed(1)+"%" : num(v)) + '</div></div>';
    }).join("") + '</div>';
  }

  function table(cols, rows, cell){
    if (!rows || !rows.length) return '<div class="empty">Nothing to show.</div>';
    return '<div class="tblwrap" tabindex="0"><table><thead><tr>' +
      cols.map(function(c){ return '<th>'+esc(c)+'</th>'; }).join("") +
      '</tr></thead><tbody>' + rows.map(function(r){
        return '<tr>' + cell(r).map(function(c){ return c; }).join("") + '</tr>';
      }).join("") + '</tbody></table></div>';
  }

  function panel(id, title, hint, pill, inner, open){
    return '<details class="panel" id="' + esc(id) + '" data-view="' + (VIEW_OF[id] || "overview") + '"' +
      (open ? " open" : "") + '><summary>' +
      esc(title) + ' <span class="hint">' + esc(hint||"") + '</span>' +
      (pill ? '<span class="pill '+pill.tone+'">'+esc(pill.text)+'</span>' : '') +
      '</summary><div class="body">' + inner + '</div></details>';
  }

  function kpi(lbl, val, note){
    return '<div class="kpi"><div class="lbl">'+esc(lbl)+'</div>' +
      '<div class="val tnum">'+esc(val)+'</div>' +
      (note ? '<div class="note">'+esc(note)+'</div>' : '') + '</div>';
  }

  // How recently boards were READ (not when postings were first seen): the number that says
  // whether "nothing new today" means the market was quiet or the crawler was.
  function readFreshness(){
    var f = D.read_freshness || {};
    if (!f.targets) return "";
    var share = f.share_read_24h == null ? "n/a" : Math.round(f.share_read_24h*100) + "%";
    var rows = [
      {key: "targets read OK in 24h (" + share + ")", n: f.targets_read_24h},
      {key: "targets not read in 24h", n: Math.max(0, f.targets - f.targets_read_24h)}
    ];
    var days = (f.first_seen_per_day || []).map(function(d){ return {key: "first seen " + d.day, n: d.first_seen}; });
    return '<div class="sect">Board reads (median last-read age ' + (f.median_age_hours==null?"n/a":f.median_age_hours+"h") +
      ', p90 ' + (f.p90_age_hours==null?"n/a":f.p90_age_hours+"h") + ')</div>' + bars(rows) +
      '<div class="sect">Postings first seen per day</div>' + bars(days);
  }

  function render(){
    var t = D.totals || {};
    document.getElementById("lastScrape").textContent =
      (D.last_scrape ? ("last scrape " + D.last_scrape.replace("T"," ").slice(0,16))
                     : "no scrape recorded") +
      (D.generated_at ? " · numbers as of " + D.generated_at.replace("T"," ").slice(11,19) + " UTC" : "");

    document.getElementById("kpis").innerHTML =
      kpi("Live roles", num(t.active_jobs), num(t.companies)+" companies") +
      kpi("First seen 24h", num(t.added_24h), num(t.added_7d)+" in 7 days · "+((D.read_freshness||{}).share_read_24h==null?"":Math.round(D.read_freshness.share_read_24h*100)+"% of boards read in 24h")) +
      kpi("Targets", num(t.targets_configured), "configured sources") +
      kpi("Users", num(t.users), num(t.onboarded)+" onboarded · "+num(t.pro_users)+" pro") +
      kpi("Denylisted", num((D.risk_totals||{}).denylisted), num((D.risk_totals||{}).shared_devices)+" shared devices");

    // Ingestion health first: it is the only panel that can say "the product is broken".
    var st = D.target_status || [];
    var broken = st.filter(function(r){ return ["error","timeout"].indexOf(r.key)>-1; })
                   .reduce(function(a,r){ return a+r.n; }, 0);
    var degraded = st.filter(function(r){ return r.key==="degraded"; })
                     .reduce(function(a,r){ return a+r.n; }, 0);

    var html = "";

    var pendingRepairs = (D.repairs||[]).filter(function(r){return r.key==="pending";})
                          .reduce(function(a,r){return a+r.n;}, 0);
    html += panel("ingest", "Ingestion health",
      "per-target scrape outcome" + (D.unresolvable_count
        ? " · " + D.unresolvable_count + " unresolvable target(s) excluded from these counts"
        : ""),
      { tone: broken ? "bad" : "ok", text: broken ? (broken+" failing") : "all reachable" },
      '<div class="grid2"><div>' +
        '<div class="sect">Target status</div>' + bars(st) +
        '<div class="sect">Index freshness (last confirmed on the employer board)</div>' + bars(D.freshness) +
        ((D.unconfirmed||[]).length ? '<div class="sect">Unconfirmed 7d+ by cause</div>' + bars(D.unconfirmed) : '') +
        readFreshness() +
      '</div><div>' +
        '<div class="sect">Repairs applied</div>' + bars(D.repairs) +
        (pendingRepairs
          ? '<button class="btn" id="runRepairOutcomes" style="margin-top:6px">' +
            'Score ' + pendingRepairs + ' pending repair(s) now</button>' +
            '<div class="note" id="repairOutcomeStatus" style="margin-top:6px"></div>'
          : '') +
        '<div class="sect">Risk tiers (7d)</div>' + bars(D.risk_tiers) +
      '</div></div>', true);

    // Signal coverage: how much the index knows about itself. This is the panel that
    // makes "the filters can't work" visible before a user reports it.
    html += panel("signals", "Signal coverage",
      "share of live roles where we know the answer", null,
      bars(D.signal_coverage, { pct: true }) +
      '<div class="empty">Anything low here is a filter that cannot mean much yet. ' +
      'Sponsorship and education are only stated in the job description, so coverage ' +
      'tracks how many rows we have fetched a description for.</div>', true);

    html += panel("degraded", "Degraded targets",
      "still returning rows, but not what they used to",
      { tone: degraded ? "warn" : "ok", text: degraded ? (degraded+" degraded") : "none" },
      table(["Target","Peak","Now","Why"], D.degraded, function(r){
        return ['<td class="mono">'+esc(r.target)+'</td>',
                '<td class="num tnum">'+num(r.peak)+'</td>',
                '<td class="num tnum">'+num(r.found)+'</td>',
                '<td style="white-space:normal;color:var(--muted)">'+esc(r.reason)+'</td>'];
      }));

    html += panel("failing", "Failing targets",
      "errors and timeouts, worst first", null,
      table(["Target","Method","Status","Fails","Last error"], D.worst_targets, function(r){
        return ['<td class="mono">'+esc(r.target)+'</td>',
                '<td>'+esc(r.method)+'</td>',
                '<td><span class="pill '+toneFor(r.status)+'">'+esc(r.status)+'</span></td>',
                '<td class="num tnum">'+num(r.fails)+'</td>',
                '<td style="white-space:normal;color:var(--muted)">'+esc(r.error)+'</td>'];
      }));

    html += panel("methods", "Sources", "roles contributed per integration", null,
      table(["Method","Targets","OK","Roles"], D.by_method, function(r){
        var pct = r.targets ? Math.round(r.ok/r.targets*100) : 0;
        return ['<td class="mono">'+esc(r.method)+'</td>',
                '<td class="num tnum">'+num(r.targets)+'</td>',
                '<td class="num tnum"><span class="pill '+(pct>=70?"ok":pct>=40?"warn":"bad")+'">'+pct+'%</span></td>',
                '<td class="num tnum">'+num(r.roles)+'</td>'];
      }));

    html += panel("composition", "Index composition",
      "what the catalogue is actually made of", null,
      '<div class="grid2"><div>' +
        '<div class="sect">Domain</div>' + bars((D.by_domain||[]).slice(0,12), {tone:false}) +
        '<div class="sect">Seniority</div>' + bars(D.by_role_type, {tone:false}) +
        '<div class="sect">Education required</div>' + bars(D.by_education, {tone:false}) +
      '</div><div>' +
        '<div class="sect">Location</div>' + bars((D.by_location||[]).slice(0,12), {tone:false}) +
        '<div class="sect">Work mode</div>' + bars(D.by_work_mode, {tone:false}) +
        '<div class="sect">Top employers</div>' + bars((D.top_companies||[]).slice(0,12), {tone:false}) +
      '</div></div>');

    // Open when there is something wrong, closed when there isn't - the panel is only
    // worth a click if an answer is waiting behind it.
    var dupes = D.duplicate_accounts || [];
    html += panel("accounts", "Accounts", "registered users, plan tier, split identities",
      dupes.length ? {tone: "warn", text: D.totals.duplicate_identities + " split"} : null,
      (dupes.length
        ? '<div class="sect">One person, more than one account</div>' +
          '<p class="note">Clerk creates a second user when a social sign-in is not linked ' +
          'to an existing verified email. Each one carries its own preferences, its own ' +
          'onboarding and its own plan - someone who paid on one is on the free tier on ' +
          'the other. Fix in Clerk Dashboard &rarr; User &amp; Authentication &rarr; ' +
          'Account linking; this panel is how you would ever know.</p>' +
          bars(dupes, {tone: false})
        : '<p class="note">No email is attached to more than one account.</p>') +
      '<div class="sect">Pending appeals</div>' +
      '<div id="appealsBox" class="empty">Loading…</div>' +
      '<div class="sect">Diagnose a feed</div>' +
      '<p class="note">Runs the exact same filter pipeline /api/jobs uses for this ' +
      'account and shows which stage removed the last row - "why is my feed empty", ' +
      'answered from data instead of by eye.</p>' +
      '<div class="orgform">' +
        '<input id="diagIdent" placeholder="email or clerk_id" style="flex:1;min-width:220px">' +
        '<button class="abtn" id="diagRun">Diagnose</button>' +
      '</div>' +
      '<div id="diagOut"></div>' +
      '<div class="sect">All accounts</div>' +
      '<div class="orgform"><input id="userSearch" placeholder="search email / name / clerk_id" style="flex:1"></div>' +
      '<div id="usersBox" class="empty">Loading…</div>', dupes.length > 0);

    html += panel("orgs", "Enterprise organisations",
      "seats, roles and tier - entitlement lives on the org, not the person", null,
      '<p class="note">A seat grants access because the organisation pays, so removing ' +
      'someone removes their access immediately. Seats are deactivated rather than ' +
      'deleted (an accidental removal is one click back, and who-had-access-when is what ' +
      'a security review asks), and the last admin of an org cannot remove themselves.</p>' +
      '<div class="sect">Create an organisation</div>' +
      '<div class="orgform">' +
        '<input id="orgName" placeholder="Firm name">' +
        '<input id="orgEmail" placeholder="Billing email">' +
        '<input id="orgDeal" placeholder="Deal ref (receipt / agreement no.)">' +
        '<input id="orgSlug" placeholder="URL slug (optional, e.g. acme-corp)" maxlength="48">' +
        '<select id="orgTier"></select>' +
        '<fieldset id="orgWorkspaces"><legend>B2B workspaces</legend></fieldset>' +
        '<select id="orgAudience" title="Default Intel audience"></select>' +
        '<button class="abtn" id="orgCreate">Create</button>' +
      '</div>' +
      '<div id="orgErr" class="note" role="alert" style="color:var(--bad)"></div>' +
      '<div class="sect">Organisations</div>' +
      '<div id="orgBox" class="empty">Loading…</div>', false);

    html += panel("risk", "Abuse review",
      "flagged requests and the deny registry", null,
      '<div id="riskBox" class="empty">Loading…</div>');

    html += panel("feedback", "Feedback moderation",
      "the public feature-idea board - edit or remove a submission", null,
      '<div id="feedbackBox" class="empty">Loading…</div>');

    html += panel("role_reports", "Reported roles",
      "user reports on job postings - diagnose telemetry & action", null,
      '<div id="reportedRolesBox" class="empty">Loading…</div><div id="roleDiagDetail" style="margin-top:14px"></div>');

    html += panel("feedback_reports", "Reported feedback",
      "user reports on UGC feedback - delete or ignore with reason", null,
      '<div id="reportedFeedbackBox" class="empty">Loading…</div>');


    html += panel("tickets", "Support tickets",
      "raised by signed-in users - respond, or just change the status", null,
      '<div class="orgform"><div class="field">' +
        '<label for="ticketStatusFilter">Show tickets</label>' +
        '<select id="ticketStatusFilter">' +
          '<option value="">Open + in progress (default)</option>' +
          '<option value="open">Open only</option>' +
          '<option value="in_progress">In progress only</option>' +
          '<option value="resolved">Resolved</option>' +
          '<option value="closed">Closed</option>' +
        '</select>' +
      '</div></div>' +
      '<div id="ticketsBox" class="empty">Loading…</div>' +
      '<div id="ticketDetail" aria-live="polite"></div>');

    html += panel("referrals", "Referral payouts",
      "cash owed to referrers: who to pay, how, and how much. Only paying subscribers count.", null,
      '<div class="sect">By referrer</div>' +
      '<div id="referralsByBox" class="empty">Loading…</div>' +
      '<div class="sect">Payouts due</div>' +
      '<div id="referralsDueBox" class="empty">Loading…</div>' +
      '<div class="sect">Paid</div>' +
      '<div id="referralsGrantedBox" class="empty">Loading…</div>' +
      '<div class="sect">Signed up, not yet paying (nothing owed)</div>' +
      '<div id="referralsPendingBox" class="empty">Loading…</div>');

    html += panel("live_signals", "Live signals",
      "Axiom errors and traffic, Sentry issues, PostHog events - read here so nobody opens them", null,
      '<div id="signalsBox" class="empty">Loading…</div>');

    // Usefulness: do people actually apply from what the feed shows them, from which
    // section, at what time of day, and do they tell the tracker what happened next.
    html += panel("usefulness", "Applications & usefulness",
      "apply clicks by surface, exact vs similar, time of day, tracker funnel, per person", null,
      '<div class="orgform"><div class="field"><label for="usefulDays">Window</label>' +
        '<select id="usefulDays"><option value="7">7 days</option><option value="30" selected>30 days</option>' +
        '<option value="90">90 days</option><option value="365">1 year</option></select></div>' +
        '<label class="note" style="display:flex;gap:6px;align-items:center">' +
        '<input type="checkbox" id="usefulAdmins"> include admin accounts</label></div>' +
      '<div id="usefulBox" class="empty">Loading…</div>');

    // Product metrics. Deliberately first-party - PostHog and Sentry both need their own
    // API credentials to query and neither is available to this process, so nothing here
    // claims to be them.
    var starved = (D.totals || {}).starved_profiles;
    html += panel("product", "Product metrics",
      "signup funnel, plans, API consumption",
      starved ? {tone: "bad", text: starved + " starved feeds"} : null,
      '<div class="grid2"><div>' +
        '<div class="sect">Funnel</div>' + bars(D.funnel, {tone:false}) +
        '<div class="note">Activation ' + ((D.totals||{}).activation_pct || 0) + '% · ' +
        'paid ' + ((D.totals||{}).paid_pct || 0) + '%</div>' +
        '<div class="sect">Signups (30d)</div>' + bars(D.signups, {tone:false}) +
      '</div><div>' +
        '<div class="sect">Accounts by plan</div>' + bars(D.by_plan, {tone:false}) +
        '<div class="sect">API calls (14d)</div>' +
        ((D.api_usage||[]).length ? bars(D.api_usage, {tone:false})
          : '<div class="empty">No API calls yet - ' +
            num((D.totals||{}).api_keys) + ' key(s) issued.</div>') +
        '<div class="sect">Starved feeds</div>' +
        (starved
          ? '<p class="note" style="color:var(--bad)"><b>' + starved + '</b> onboarded ' +
            'account(s) would see an empty feed right now: their saved categories match ' +
            'no live role. That is a total, silent product failure for those people - ' +
            'they see "Nothing matches that yet" and no reason why. Use the feed ' +
            'diagnostic in Accounts to see which filter is doing it.</p>'
          : '<p class="note">Every onboarded account matches at least one live role.</p>') +
      '</div></div>', !!starved);

    document.getElementById("panels").innerHTML = html;
    maybeLoadPanel = maybeLoad;
    showView();

    // Loaded on demand: both are separate endpoints and neither is needed to answer
    // "is the system healthy".
    document.querySelector('details[id], #panels').addEventListener("toggle", function(){}, true);
    var uPanel = document.querySelectorAll("details.panel");
    uPanel.forEach(function(d){
      d.addEventListener("toggle", function(){
        if (!d.open) return;
        maybeLoad(d);
      });
      // A panel rendered already-open never fires `toggle`, so its on-demand content
      // would sit on "Loading…" for ever. The Accounts panel opens itself when there are
      // split identities to look at, which is exactly when it must not be empty.
      // Panels in a view that is not showing wait until showView() reveals them.
      if (d.open && !d.hidden) maybeLoad(d);
    });
    function fmtSeats(o){
      return o.seats_used + "/" + (o.seats_limit == null ? "\u221e" : o.seats_limit);
    }

    function workspaceChecks(options, selected){
      return Object.keys(options).map(function(key){
        return '<label style="display:inline-block;margin-right:12px"><input type="checkbox" value="' +
          esc(key) + '"' + (selected.indexOf(key) >= 0 ? ' checked' : '') + '> ' + esc(options[key]) + '</label>';
      }).join("");
    }

    function workspaceValues(fieldset){
      return Array.from(fieldset.querySelectorAll("input:checked"), function(input){ return input.value; });
    }

    function renderOrgs(data){
      var options = data.workspaces || {};
      var create = document.getElementById("orgWorkspaces");
      if (!create.querySelector("input")) create.insertAdjacentHTML("beforeend", workspaceChecks(options, []));
      var tiers = data.tiers || {};
      var sel = document.getElementById("orgTier");
      if (sel && !sel.options.length) {
        sel.innerHTML = Object.keys(tiers).map(function(t){
          return '<option value="'+esc(t)+'">'+esc(t)+' ('+tiers[t].seats+' seats)</option>';
        }).join("");
      }
      var auds = data.audiences || [];
      var asel = document.getElementById("orgAudience");
      if (asel && !asel.options.length) {
        asel.innerHTML = '<option value="">Audience: not set yet</option>' + auds.map(function(a){
          return '<option value="'+esc(a.key)+'">'+esc(a.label)+'</option>';
        }).join("");
      }
      var audLabel = {}; auds.forEach(function(a){ audLabel[a.key] = a.label; });
      var orgs = data.organizations || [];
      var box = document.getElementById("orgBox");
      if (!orgs.length) { box.className = "empty"; box.textContent = "No organisations yet."; return; }
      box.className = "";
      box.innerHTML = orgs.map(function(o){
        return '<details class="orgrow"><summary><b>' + esc(o.name) + '</b> ' +
          '<span class="hint">' + (o.audience ? '<b>' + esc(audLabel[o.audience] || o.audience) + '</b>'
            : '<b class="warn">NO AUDIENCE (seats see a set-up screen)</b>') + ' · ' +
          esc(o.tier) + ' · seats ' + fmtSeats(o) + ' · ' +
          esc(o.billing_email || "no billing email") +
          (o.deal_ref ? ' · deal ' + esc(o.deal_ref) : '') +
          (o.tier === 'trial' && o.trial_ends_at ? (o.trial_expired ? ' · TRIAL ENDED ' : ' · trial ends ') +
            esc(String(o.trial_ends_at).slice(0, 10)) : '') +
          (o.is_active === false ? ' · REMOVED' : (o.suspended ? ' · SUSPENDED' : '')) +
          '</span></summary>' +
          '<div class="orgbody" data-org="' + esc(o.org_key) + '">' +
            '<div class="orgform">' +
              '<input class="seatEmail" placeholder="analyst@firm.com">' +
              '<select class="seatRole">' +
                (data.roles||[]).map(function(r){ return '<option>'+esc(r)+'</option>'; }).join("") +
              '</select>' +
              '<button class="abtn seatAdd">Save email seat</button>' +
              '<fieldset class="seatWorkspaceEdit"><legend>Email seat workspaces</legend>' +
                workspaceChecks(Object.fromEntries(Object.entries(options).filter(function(entry){
                  return (o.workspaces || []).includes(entry[0]);
                })), []) + '</fieldset>' +
              '<fieldset class="orgWorkspaceEdit"><legend>Organisation workspaces</legend>' +
                workspaceChecks(options, o.workspaces || []) +
                '<button class="abtn orgSaveWorkspaces">Save workspaces</button></fieldset>' +
              ((o.workspaces || []).includes("employers") ? employerOpsControls() : '') +
              '<select class="tierSel">' +
                Object.keys(tiers).map(function(t){
                  return '<option value="'+esc(t)+'"'+(t===o.tier?" selected":"")+'>'+esc(t)+'</option>';
                }).join("") +
              '</select>' +
              '<button class="abtn tierSet">Change tier</button>' +
              '<select class="audSel">' + '<option value="">not set</option>' + auds.map(function(a){
                return '<option value="'+esc(a.key)+'"'+(a.key===o.audience?" selected":"")+'>'+esc(a.label)+'</option>';
              }).join("") + '</select>' +
              '<button class="abtn audSet">Set audience</button>' +
              (o.tier === 'trial' ? '<button class="abtn trialExtend">Extend trial 14 days</button>' : '') +
              '<button class="abtn orgSuspend" data-suspend="' + (o.suspended ? '0' : '1') + '">' +
                (o.suspended ? 'Reinstate org' : 'Suspend org') + '</button>' +
              '<button class="abtn orgRemove">Remove org</button>' +
            '</div>' +
            '<div class="seats">Loading seats…</div>' +
          '</div></details>';
      }).join("");

      box.querySelectorAll("details.orgrow").forEach(function(d){
        d.addEventListener("toggle", function(){ if (d.open) loadSeats(d.querySelector(".orgbody")); });
      });
    }

    function employerOpsControls(){
      return '<fieldset><legend>Careers links and confirmed starts</legend>' +
        '<label>Indexed target ID <input class="employerTarget"></label> ' +
        '<label>Target tracking query <input class="employerParameters" placeholder="utm_source=employed"></label> ' +
        '<button class="abtn employerSaveTarget">Save target tracking</button> ' +
        '<button class="abtn employerRemoveTarget">Remove target tracking</button><br>' +
        '<label>Indexed job ID <input class="employerJob" type="number" min="1"></label> ' +
        '<label>HTTPS apply URL <input class="employerLink" type="url"></label> ' +
        '<label>ATS job ID (prefix Frappe IDs with frappe:) <input class="employerAshby"></label> ' +
        '<label>ATS source UUID <input class="employerSource"></label> ' +
        '<label>Tracked application UUID <input class="employerPositive"></label> ' +
        '<label>Control application UUID <input class="employerNegative"></label> ' +
        '<label>Fee (minor units) <input class="employerFee" type="number" min="1"></label> ' +
        '<label>Currency <input class="employerCurrency" maxlength="3"></label> ' +
        '<label>Signed terms reference <input class="employerTerms"></label> ' +
        '<button class="abtn employerSaveLink">Save apply link</button> ' +
        '<button class="abtn employerRemoveLink">Remove apply link</button> ' +
        '<button class="abtn employerCommissions">Load commission ledger</button> ' +
        '<div class="employerLedger"></div>' +
        '<label>Application UUID <input class="employerApplication"></label> ' +
        '<label>Payment status <select class="employerState"><option>settled</option><option>disputed</option><option>payable</option></select></label> ' +
        '<label>Invoice reference <input class="employerInvoice"></label> ' +
        '<button class="abtn employerSettle">Record settlement status</button></fieldset>';
    }

    function employerLedger(body, res){
      var rows = res.commissions || [];
      body.querySelector(".employerLedger").innerHTML = rows.length ? table(
        ["Application", "Actual start", "Fee (minor units)", "Currency", "Status", "Invoice"], rows,
        function(row){
          return [row.application_id,row.actual_start,row.fee_minor,row.currency,row.state,row.invoice_ref]
            .map(function(value){return "<td>" + esc(value || "") + "</td>";});
        }) : "No confirmed starts.";
    }

    function loadSeats(body){
      if (!body) return;
      var key = body.dataset.org;
      fetch("/api/admin/orgs?org_key=" + encodeURIComponent(key))
        .then(function(r){ return r.json(); })
        .then(function(d){
          var seats = d.seats || [];
          body.querySelector(".seats").innerHTML = seats.length
            ? table(["Email","Role","Status","Accepted","Workspaces",""], seats, function(r){
                return ['<td>'+esc(r.email)+'</td>',
                        '<td>'+esc(r.role)+'</td>',
                        '<td>'+(!r.is_active ? "removed" : (r.suspended ? "suspended" : "active"))+'</td>',
                        '<td>'+esc(r.accepted_at ? String(r.accepted_at).slice(0,10) : "invited")+'</td>',
                        '<td>'+esc(r.workspaces == null ? "Inherits Intel workspaces" : r.workspaces.join(", "))+'</td>',
                        '<td>' + (r.is_active
                          ? '<button class="abtn seatEdit" data-email="'+esc(r.email)+'" data-role="'+esc(r.role)+'" data-workspaces="'+esc((r.workspaces || []).join(","))+'">Edit</button> ' +
                            '<button class="abtn seatSuspend" data-email="'+esc(r.email)+'" data-suspend="'+(r.suspended ? '0' : '1')+'">' +
                              (r.suspended ? 'Reinstate' : 'Suspend') + '</button> ' +
                            '<button class="abtn seatDel" data-email="'+esc(r.email)+'">Remove</button>'
                          : '') + '</td>'];
              })
            : '<div class="empty">No seats yet.</div>';
        });
    }

    function orgErr(msg){
      var e = document.getElementById("orgErr");
      if (e) e.textContent = msg || "";
    }

    function postOrg(path, payload, done){
      orgErr("");
      fetch(path, {method:"POST", headers:{"Content-Type":"application/json"},
                   body: JSON.stringify(payload)})
        .then(function(r){ return r.json().then(function(j){ return {ok:r.ok, j:j}; }); })
        .then(function(res){
          // A seat limit or the last-admin rule comes back as a 400 with a message the
          // operator can act on - surfaced, not swallowed into a generic failure.
          if (!res.ok || res.j.error) { orgErr(res.j.error || "request failed"); return; }
          done && done(res.j);
        })
        .catch(function(){ orgErr("request failed"); });
    }

    document.addEventListener("click", function(e){
      var t = e.target;
      if (t.id === "orgCreate") {
        postOrg("/api/admin/orgs", {
          name: document.getElementById("orgName").value.trim(),
          billing_email: document.getElementById("orgEmail").value.trim(),
          tier: document.getElementById("orgTier").value,
          workspaces: workspaceValues(document.getElementById("orgWorkspaces")),
          audience: (document.getElementById("orgAudience") || {value: ""}).value,
          deal_ref: (document.getElementById("orgDeal") || {value: ""}).value.trim(),
          audience: (document.getElementById("orgAudience") || {value: ""}).value,
          slug: (document.getElementById("orgSlug") || {value: ""}).value.trim()
        }, function(){ loadOrgs(); });
      }
      if (t.classList && t.classList.contains("seatAdd")) {
        var body = t.closest(".orgbody");
        postOrg("/api/admin/orgs/seats", {
          org_key: body.dataset.org,
          email: body.querySelector(".seatEmail").value.trim(),
          role: body.querySelector(".seatRole").value,
          workspaces: body.querySelector(".seatWorkspaceEdit input") ? workspaceValues(body.querySelector(".seatWorkspaceEdit")) : null
        }, function(){ loadSeats(body); loadOrgs(); });
      }
      if (t.classList && t.classList.contains("seatEdit")) {
        var edit = t.closest(".orgbody");
        edit.querySelector(".seatEmail").value = t.dataset.email;
        edit.querySelector(".seatRole").value = t.dataset.role;
        edit.querySelectorAll(".seatWorkspaceEdit input").forEach(function(input){
          input.checked = t.dataset.workspaces.split(",").includes(input.value);
        });
        edit.querySelector(".seatEmail").focus();
      }
      if (t.classList && t.classList.contains("orgSaveWorkspaces")) {
        var grant = t.closest(".orgbody");
        postOrg("/api/admin/orgs/workspaces", {org_key: grant.dataset.org,
          workspaces: workspaceValues(grant.querySelector(".orgWorkspaceEdit"))}, loadOrgs);
      }
      var employerActions = ["employerSaveLink", "employerRemoveLink", "employerSaveTarget", "employerRemoveTarget",
        "employerCommissions", "employerSettle"];
      var employerAction = t.classList && employerActions.find(function(value){ return t.classList.contains(value); });
      if (employerAction) {
        var employerBody = t.closest(".orgbody");
        var valueOf = function(name){ return employerBody.querySelector(".employer" + name).value.trim(); };
        var payload = {org_key: employerBody.dataset.org};
        if (employerAction === "employerSaveTarget" || employerAction === "employerRemoveTarget") {
          if (!valueOf("Target")) { orgErr("Enter an indexed target ID."); return; }
          Object.assign(payload, {target_id:valueOf("Target"), parameters:valueOf("Parameters"),
            remove:employerAction === "employerRemoveTarget"});
          postOrg("/api/admin/orgs/apply-link", payload, function(){ orgErr("Target tracking updated."); });
        } else if (employerAction === "employerSaveLink" || employerAction === "employerRemoveLink") {
          Object.assign(payload, {job_id:valueOf("Job"), url:valueOf("Link"), ashby_job_id:valueOf("Ashby"),
            source_id:valueOf("Source"), positive_app:valueOf("Positive"), negative_app:valueOf("Negative"),
            fee_minor:valueOf("Fee"), currency:valueOf("Currency"), terms_ref:valueOf("Terms"),
            remove:employerAction === "employerRemoveLink"});
          postOrg("/api/admin/orgs/apply-link", payload, function(){ orgErr("Apply link updated."); });
        } else {
          Object.assign(payload, {application_id:valueOf("Application"), state:valueOf("State"), invoice_ref:valueOf("Invoice")});
          postOrg("/api/admin/orgs/" + (employerAction === "employerSettle" ? "settle" : "commissions"),
            payload, function(res){ employerLedger(employerBody, res); });
        }
      }
      if (t.classList && t.classList.contains("seatDel")) {
        var body2 = t.closest(".orgbody");
        postOrg("/api/admin/orgs/seats", {
          org_key: body2.dataset.org, email: t.dataset.email, remove: true
        }, function(){ loadSeats(body2); loadOrgs(); });
      }
      if (t.classList && t.classList.contains("seatSuspend")) {
        var body4 = t.closest(".orgbody");
        postOrg("/api/admin/orgs/seats", {
          org_key: body4.dataset.org, email: t.dataset.email, suspend: t.dataset.suspend === "1"
        }, function(){ loadSeats(body4); loadOrgs(); });
      }
      if (t.classList && t.classList.contains("orgSuspend")) {
        var body5 = t.closest(".orgbody");
        var suspending = t.dataset.suspend === "1";
        if (suspending && !confirm("Suspend this organisation? Every seat stops working until it is reinstated.")) return;
        postOrg("/api/admin/orgs/" + (suspending ? "suspend" : "reinstate"), {
          org_key: body5.dataset.org, reason: suspending ? "suspended by operator" : ""
        }, function(){ loadOrgs(); });
      }
      if (t.classList && t.classList.contains("orgRemove")) {
        var body6 = t.closest(".orgbody");
        if (!confirm("Remove this organisation? Every seat is deactivated and its members are taken out of Clerk. The Clerk organisation is kept.")) return;
        postOrg("/api/admin/orgs/remove", {org_key: body6.dataset.org}, function(){ loadOrgs(); });
      }
      if (t.classList && t.classList.contains("audSet")) {
        var body7 = t.closest(".orgbody");
        var newAud = body7.querySelector(".audSel").value;
        if (!newAud && !confirm("Clear the audience? Every seat in this organisation will see a set-up screen.")) return;
        postOrg("/api/admin/orgs/audience", {
          org_key: body7.dataset.org, audience: newAud
        }, function(){ loadOrgs(); });
      }
      if (t.classList && t.classList.contains("tierSet")) {
        var body3 = t.closest(".orgbody");
        postOrg("/api/admin/orgs/tier", {
          org_key: body3.dataset.org, tier: body3.querySelector(".tierSel").value
        }, function(){ loadOrgs(); });
      }
      if (t.classList && t.classList.contains("trialExtend")) {
        postOrg("/api/admin/orgs/extend-trial", {
          org_key: t.closest(".orgbody").dataset.org, days: 14
        }, function(){ loadOrgs(); });
      }
      if (t.classList && t.classList.contains("openTicket")) {
        // The same button collapses the ticket it opened.
        if (String(OPEN_TICKET) === t.dataset.ticketid) closeTicket(); else openTicket(t.dataset.ticketid);
      }
      if (t.id === "ticketHide") closeTicket();
      if (t.id === "ticketReplySend") {
        var tmsg = document.getElementById("ticketReplyMsg").value.trim();
        var tstatus = document.getElementById("ticketReplyStatus").value;
        if (!tmsg && !tstatus) { alert("Write a reply or pick a status."); return; }
        fetch("/api/admin/tickets/" + t.dataset.ticketid + "/reply", {
          method: "POST", headers: {"Content-Type":"application/json"},
          body: JSON.stringify({message: tmsg, status: tstatus})
        }).then(function(r){ return r.json(); }).then(function(d){
          if (d.error) { alert(d.error); return; }
          // Reload the list first: it clears the detail pane, which would otherwise
          // race with (and wipe) the re-opened ticket.
          loadTickets(document.getElementById("ticketStatusFilter").value)
            .then(function(){ openTicket(t.dataset.ticketid); });
        }).catch(function(){ alert("Request failed."); });
      }
      if (t.id === "runRepairOutcomes") {
        var st = document.getElementById("repairOutcomeStatus");
        st.textContent = "Scoring…";
        fetch("/api/admin/run-maintenance", {
          method: "POST", headers: {"Content-Type":"application/json"},
          body: JSON.stringify({task: "update_repair_outcomes"})
        }).then(function(r){ return r.json(); }).then(function(d){
          if (d.error) { st.textContent = d.error; return; }
          st.textContent = d.updated + " repair(s) scored.";
          load();
        }).catch(function(){ st.textContent = "Request failed."; });
      }
      // Suspend / ban. `data-days` empty means no end date, i.e. a ban rather than a
      // temporary suspension - the same distinction the backend makes.
      if (t.classList && t.classList.contains("suspendBtn")) {
        var row = t.closest("[data-userid]");
        var reason = prompt("Reason (shown to the user):", "");
        if (reason === null || !reason.trim()) return;
        var daysStr = prompt("Days to suspend for. Leave blank for a permanent ban:", "7");
        if (daysStr === null) return;
        manageUser(row.dataset.userid, "suspend",
          {reason: reason.trim(), duration_days: daysStr.trim() ? Number(daysStr) : 0});
      }
      if (t.classList && t.classList.contains("unsuspendBtn")) {
        manageUser(t.closest("[data-userid]").dataset.userid, "unsuspend", {});
      }
      if (t.classList && t.classList.contains("approveAppeal")) {
        manageUser(t.dataset.userid, "resolve_appeal", {approved: true}, loadAppeals);
      }
      if (t.classList && t.classList.contains("rejectAppeal")) {
        manageUser(t.dataset.userid, "resolve_appeal", {approved: false}, loadAppeals);
      }
      if (t.id === "diagRun") {
        var ident = document.getElementById("diagIdent").value.trim();
        var out = document.getElementById("diagOut");
        if (!ident) { out.textContent = "Enter an email or clerk_id."; return; }
        out.textContent = "Running…";
        fetch("/api/admin/diagnose-feed?email=" + encodeURIComponent(ident))
          .then(function(r){ return r.json(); })
          .then(function(d){
            if (d.error) { out.textContent = d.error; return; }
            var lines = (d.funnel||[]).map(function(s){
              return s.stage.padEnd ? s.stage : s.stage;
            });
            var html = '<div class="sect">Filter funnel</div>' +
              table(["Stage","Rows remaining"], d.funnel||[], function(r){
                return ['<td>'+esc(r.stage)+'</td>',
                        '<td class="num tnum">'+num(r.remaining)+'</td>'];
              }) +
              '<div class="sect">Diagnosis</div><p class="note">'+esc(d.diagnosis||"")+'</p>' +
              '<div class="sect">Stored preferences</div>' +
              '<pre class="mono" style="white-space:pre-wrap;font-size:11.5px;color:var(--muted)">'+
              esc(JSON.stringify(d.preferences||{}, null, 1))+'</pre>';
            out.innerHTML = html;
          })
          .catch(function(){ out.textContent = "Request failed."; });
      }
      if (t.classList && t.classList.contains("fbDelete")) {
        if (!confirm("Delete this feedback post permanently?")) return;
        fetch("/api/admin/manage-feedback", {
          method:"POST", headers:{"Content-Type":"application/json"},
          body: JSON.stringify({action:"delete", id: Number(t.dataset.id)})
        }).then(function(){ loadFeedback(); });
      }
      if (t.classList && t.classList.contains("fbEdit")) {
        var card = t.closest("[data-fbid]");
        var newTitle = prompt("Title:", card.dataset.title);
        if (newTitle === null) return;
        var newDesc = prompt("Description:", card.dataset.desc);
        if (newDesc === null) return;
        fetch("/api/admin/manage-feedback", {
          method:"POST", headers:{"Content-Type":"application/json"},
          body: JSON.stringify({action:"update", id: Number(card.dataset.fbid),
                                title: newTitle, description: newDesc})
        }).then(function(){ loadFeedback(); });
      }
      if (t.classList && t.classList.contains("refPaid")) {
        // Marks one reward paid; the referrer is told in the app, by email and by Telegram.
        if (!confirm("Mark this payout as sent? The referrer is notified in the app, by email and on Telegram.")) return;
        fetch("/api/admin/referral-paid", {
          method:"POST", headers:{"Content-Type":"application/json"},
          body: JSON.stringify({id: Number(t.dataset.id)})
        }).then(function(){ loadReferrals(); });
        return;
      }
      if (t.classList && t.classList.contains("refDelete")) {
        if (!confirm("Void this referral? It is removed from the referrer's count and from payouts.")) return;
        fetch("/api/admin/manage-referral", {
          method:"POST", headers:{"Content-Type":"application/json"},
          body: JSON.stringify({action:"delete", id: Number(t.dataset.id)})
        }).then(function(){ loadReferrals(); });
      }
      if (t.classList && t.classList.contains("diagRoleBtn")) diagnoseRole(t.dataset.repid, t.dataset.jobid);
      if (t.id === "copyTraceBtn") {
        var pre = document.getElementById("debugTracePre");
        if (pre) {
          navigator.clipboard.writeText(pre.textContent).then(function(){
            t.textContent = "Copied! ✓";
            setTimeout(function(){ t.textContent = "Copy debug trace"; }, 2000);
          });
        }
      }
      if (t.classList && t.classList.contains("resolveRoleBtn")) {
        var c = prompt("Optional action note/comment (sent to reporter):", "Verified and corrected.");
        if (c !== null) postRoleAction(t.dataset.repid, "resolve", c);
      }
      if (t.classList && t.classList.contains("deactRoleBtn")) {
        var c2 = prompt("Reason for deactivating this role (sent to reporter):", "Role closed or invalid.");
        if (c2 !== null) postRoleAction(t.dataset.repid, "deactivate", c2);
      }
      if (t.classList && t.classList.contains("dismissRoleBtn")) {
        var c3 = prompt("Optional note for dismissing (sent to reporter):", "Reviewed, posting verified active.");
        if (c3 !== null) postRoleAction(t.dataset.repid, "dismiss", c3);
      }
      if (t.classList && t.classList.contains("fbRepDelBtn")) {
        if (confirm("Permanently delete this reported feedback post?")) postFeedbackAction(t.dataset.id, "delete", "");
      }
      if (t.classList && t.classList.contains("fbRepIgnBtn")) {
        var rIn = document.getElementById("ignReason_" + t.dataset.id);
        postFeedbackAction(t.dataset.id, "ignore", (rIn ? rIn.value : "").trim());
      }
    });

    function postRoleAction(id, action, comments){
      fetch("/api/admin/reports/role-action", {
        method: "POST", headers: {"Content-Type":"application/json"},
        body: JSON.stringify({report_id: Number(id), action: action, comments: comments})
      }).then(function(r){ return r.json(); }).then(function(d){
        if (d.error) { alert(d.error); return; }
        loadReportedRoles();
      });
    }

    function postFeedbackAction(id, action, comments){
      fetch("/api/admin/reports/feedback-action", {
        method: "POST", headers: {"Content-Type":"application/json"},
        body: JSON.stringify({report_id: Number(id), action: action, comments: comments})
      }).then(function(r){ return r.json(); }).then(function(d){
        if (d.error) { alert(d.error); return; }
        loadReportedFeedback();
      });
    }


    function manageUser(userId, action, extra, done){
      fetch("/api/admin/manage-user", {
        method: "POST", headers: {"Content-Type":"application/json"},
        body: JSON.stringify(Object.assign({action: action, user_id: Number(userId)}, extra))
      }).then(function(r){ return r.json(); }).then(function(d){
        if (d.error) { alert(d.error); return; }
        (done || loadUsers)();
      }).catch(function(){ alert("Request failed."); });
    }

    function loadOrgs(){
      fetch("/api/admin/orgs").then(function(r){ return r.json(); }).then(renderOrgs);
    }

    function maybeLoad(d){
      if (d.dataset.loaded) return;
      if (d.id === "orgs") { d.dataset.loaded = "1"; loadOrgs(); return; }
      if (d.querySelector("#usersBox")) {
        d.dataset.loaded="1"; loadUsers(); loadAppeals();
        var search = document.getElementById("userSearch");
        var t = null;
        search.addEventListener("input", function(){
          clearTimeout(t);
          t = setTimeout(function(){ loadUsers(search.value.trim()); }, 250);
        });
      }
      else if (d.querySelector("#riskBox")) { d.dataset.loaded="1"; loadRisk(); }
      else if (d.querySelector("#feedbackBox")) { d.dataset.loaded="1"; loadFeedback(); }
      else if (d.querySelector("#reportedRolesBox")) { d.dataset.loaded="1"; loadReportedRoles(); }
      else if (d.querySelector("#reportedFeedbackBox")) { d.dataset.loaded="1"; loadReportedFeedback(); }
      else if (d.querySelector("#signalsBox")) { d.dataset.loaded="1"; loadSignals(); }
      else if (d.querySelector("#usefulBox")) {
        d.dataset.loaded="1"; loadUsefulness();
        document.getElementById("usefulDays").addEventListener("change", loadUsefulness);
        document.getElementById("usefulAdmins").addEventListener("change", loadUsefulness);
      }

      else if (d.querySelector("#referralsGrantedBox")) { d.dataset.loaded="1"; loadReferrals(); }
      else if (d.querySelector("#ticketsBox")) {
        d.dataset.loaded="1"; loadTickets();
        document.getElementById("ticketStatusFilter").addEventListener("change", function(e){
          loadTickets(e.target.value);
        });
      }
    }
  }

  var STATUS_TONE = {open: "warn", in_progress: "warn", resolved: "ok", closed: ""};

  var OPEN_TICKET = null;

  // Highlights the row whose ticket is expanded and keeps each Open button's
  // aria-expanded in step, so the state is visible and announced.
  function markOpenTicket(){
    document.querySelectorAll("#ticketsBox .openTicket").forEach(function(b){
      var on = String(OPEN_TICKET) === b.dataset.ticketid;
      b.setAttribute("aria-expanded", on ? "true" : "false");
      b.textContent = on ? "Hide" : "Open";
      var tr = b.closest("tr");
      if (tr) tr.classList.toggle("is-open", on);
    });
  }

  function closeTicket(){
    var was = OPEN_TICKET;
    OPEN_TICKET = null;
    document.getElementById("ticketDetail").innerHTML = "";
    markOpenTicket();
    var b = document.querySelector('#ticketsBox .openTicket[data-ticketid="' + was + '"]');
    if (b) b.focus();
  }

  async function loadTickets(status){
    var box = document.getElementById("ticketsBox");
    box.innerHTML = "Loading…";
    OPEN_TICKET = null;
    document.getElementById("ticketDetail").innerHTML = "";
    try{
      var url = "/api/admin/tickets" + (status ? "?status=" + encodeURIComponent(status) : "");
      var d = await (await fetch(url)).json();
      var t = d.tickets || [];
      if (!t.length){ box.innerHTML = '<div class="empty">Nothing here.</div>'; return; }
      box.innerHTML = table(["#","Subject","From","Status","Replies","Updated",""], t, function(r){
        return ['<td class="num tnum">'+num(r.id)+'</td>',
                '<td>'+esc(r.subject)+'</td>',
                '<td>'+esc(r.email)+(r.phone ? ' <span class="hint">'+esc(r.phone)+'</span>' : '')+'</td>',
                '<td><span class="pill '+(STATUS_TONE[r.status]||"")+'">'+esc(r.status)+'</span></td>',
                '<td class="num tnum">'+num(r.reply_count)+'</td>',
                '<td class="hint">'+esc(String(r.updated_at||"").slice(0,16).replace("T"," "))+'</td>',
                '<td><button class="abtn openTicket" data-ticketid="'+r.id+'" aria-controls="ticketDetail" aria-expanded="false">Open</button></td>'];
      });
    }catch(e){ box.innerHTML = '<div class="empty">Error loading tickets.</div>'; }
  }

  async function openTicket(id){
    var box = document.getElementById("ticketDetail");
    OPEN_TICKET = id;
    markOpenTicket();
    box.innerHTML = '<div class="ticket empty">Loading ticket #' + esc(id) + '…</div>';
    function when(s){ return esc(String(s||"").slice(0,16).replace("T"," ")); }
    try{
      var t = await (await fetch("/api/admin/tickets/" + id)).json();
      if (String(OPEN_TICKET) !== String(id)) return;   // hidden or switched while loading
      if (t.error) { box.innerHTML = '<div class="ticket empty">'+esc(t.error)+'</div>'; return; }
      var thread = (t.replies||[]).map(function(r){
        var admin = r.author === "admin";
        return '<div class="msg'+(admin ? ' admin' : '')+'"><div class="who">' +
          (admin ? esc(r.author_label||"Support") : "User") +
          '<span class="when">'+when(r.created_at)+'</span></div>' +
          '<p>'+esc(r.message)+'</p></div>';
      }).join("");
      box.innerHTML =
        '<section class="ticket" data-ticketid="'+t.id+'" aria-labelledby="ticketTitle">' +
        '<div class="ticket-head"><div>' +
          '<h3 id="ticketTitle">#'+t.id+' - '+esc(t.subject)+'</h3>' +
          '<div class="hint">'+esc(t.email)+(t.phone ? " · "+esc(t.phone) : "") +
            (t.status ? ' · <span class="pill '+(STATUS_TONE[t.status]||"")+'">'+esc(t.status)+'</span>' : '') +
          '</div></div>' +
          '<span class="spacer"></span>' +
          '<button class="abtn" id="ticketHide" aria-controls="ticketDetail" title="Collapse this ticket">Hide ticket</button>' +
        '</div>' +
        '<div class="msg"><div class="who">User<span class="when">'+when(t.created_at)+'</span></div>' +
          '<p>'+esc(t.message)+'</p></div>' +
        (thread ? '<div class="sect">Thread</div>' + thread : '') +
        '<div class="sect">Reply</div>' +
        '<div class="field"><label for="ticketReplyMsg">Message to '+esc(t.email)+'</label>' +
          '<textarea id="ticketReplyMsg" rows="5" placeholder="Write a reply…"></textarea></div>' +
        '<div class="ticket-actions">' +
          '<div class="field"><label for="ticketReplyStatus">Status</label>' +
          '<select id="ticketReplyStatus">' +
            '<option value="">Leave as-is (a reply sets in progress)</option>' +
            '<option value="open">Open</option><option value="in_progress">In progress</option>' +
            '<option value="resolved">Resolved</option><option value="closed">Closed</option>' +
          '</select></div>' +
          '<button class="btn primary" id="ticketReplySend" data-ticketid="'+t.id+'">Send reply</button>' +
        '</div></section>';
    }catch(e){ box.innerHTML = '<div class="ticket empty">Error loading ticket.</div>'; }
  }


  async function loadUsers(q){
    var box = document.getElementById("usersBox");
    box.innerHTML = "Loading…";
    try{
      var url = "/api/admin/users" + (q ? "?q=" + encodeURIComponent(q) : "");
      var d = await (await fetch(url)).json();
      var u = d.users || [];
      if (!u.length){ box.innerHTML = '<div class="empty">No matching accounts.</div>'; return; }
      box.innerHTML = table(["ID","Email","Clerk ID","Plan","Status","Action"], u, function(r){
        var statusCell = r.is_suspended
          ? '<span class="pill bad" title="'+esc(r.suspension_reason||"")+'">' +
            (r.suspended_until ? "suspended until "+esc(String(r.suspended_until).slice(0,10))
                               : "banned") + '</span>' +
            (r.has_pending_appeal ? ' <span class="pill warn">appeal pending</span>' : '')
          : '<span class="pill ok">active</span>';
        var actionCell = r.is_suspended
          ? '<button class="abtn unsuspendBtn">Reinstate</button>'
          : '<button class="abtn suspendBtn">Suspend/Ban</button>';
        return ['<td class="num tnum" data-userid="'+r.id+'">'+num(r.id)+'</td>',
                '<td>'+esc(r.email)+'</td>',
                '<td class="mono" style="color:var(--muted)">'+esc(r.clerk_id)+'</td>',
                '<td><span class="pill">'+esc(r.plan_tier)+'</span></td>',
                '<td>'+statusCell+'</td>',
                '<td data-userid="'+r.id+'">'+actionCell+'</td>'];
      });
    }catch(e){ box.innerHTML = '<div class="empty">Error loading users.</div>'; }
  }

  async function loadAppeals(){
    var box = document.getElementById("appealsBox");
    if (!box) return;
    box.innerHTML = "Loading…";
    try{
      var d = await (await fetch("/api/admin/appeals")).json();
      var a = d.appeals || [];
      if (!a.length){ box.innerHTML = '<div class="empty">No pending appeals.</div>'; return; }
      box.innerHTML = a.map(function(r){
        return '<div class="orgrow" data-userid="'+r.id+'">' +
          '<div><b>'+esc(r.email)+'</b> <span class="hint">'+
          (r.permanent ? "banned" : "suspended")+' - '+esc(r.suspension_reason||"")+'</span></div>' +
          '<p class="note" style="margin:6px 0">'+esc(r.appeal_text||"")+'</p>' +
          '<div style="display:flex;gap:8px">' +
          '<button class="abtn approveAppeal" data-userid="'+r.id+'">Reinstate account</button>' +
          '<button class="abtn rejectAppeal" data-userid="'+r.id+'">Reject appeal</button>' +
          '</div></div>';
      }).join("");
    }catch(e){ box.innerHTML = '<div class="empty">Error loading appeals.</div>'; }
  }

  async function loadFeedback(){
    var box = document.getElementById("feedbackBox");
    if (!box) return;
    box.innerHTML = "Loading…";
    try{
      var d = await (await fetch("/api/feedback")).json();
      var items = d.ideas || [];
      if (!items.length){ box.innerHTML = '<div class="empty">No feedback submitted yet.</div>'; return; }
      box.innerHTML = items.map(function(r){
        return '<div class="orgrow" data-fbid="'+r.id+'" data-title="'+esc(r.t)+'" data-desc="'+esc(r.d)+'">' +
          '<div><b>'+esc(r.t)+'</b> <span class="hint">'+esc(r.tag||"")+' · +'+num(r.up)+' / -'+num(r.down)+'</span></div>' +
          '<p class="note" style="margin:6px 0;white-space:pre-wrap">'+esc(r.d)+'</p>' +
          '<div style="display:flex;gap:8px">' +
          '<button class="abtn fbEdit">Edit</button>' +
          '<button class="abtn fbDelete" data-id="'+r.id+'">Delete</button>' +
          '</div></div>';
      }).join("");
    }catch(e){ box.innerHTML = '<div class="empty">Error loading feedback.</div>'; }
  }

  async function loadReportedRoles(){
    var box = document.getElementById("reportedRolesBox");
    if (!box) return;
    box.innerHTML = "Loading…";
    try{
      var d = await (await fetch("/api/admin/reports/roles")).json();
      var rList = d.reports || [];
      if (!rList.length){ box.innerHTML = '<div class="empty">No reported roles.</div>'; return; }
      box.innerHTML = table(["#","Role","Company","Reason","Notes / Tags","Reporter","Status","Actions"], rList, function(r){
        var badge = r.status === "actioned" ? '<span class="pill ok">actioned ('+esc(r.action_taken||"")+')</span>' :
                    (r.status === "dismissed" ? '<span class="pill">dismissed</span>' : '<span class="pill warn">pending</span>');
        var notes = esc(r.notes || r.suggested_tags || "-");
        var rep = esc(r.reporter_email || r.reporter_clerk_id || "anonymous");
        var acts = '<button class="abtn diagRoleBtn" data-repid="'+r.id+'" data-jobid="'+r.job_id+'">Debug/Diagnose</button> ' +
                   '<button class="abtn resolveRoleBtn" data-repid="'+r.id+'">Resolve</button> ' +
                   '<button class="abtn deactRoleBtn" data-repid="'+r.id+'">Deactivate</button> ' +
                   '<button class="abtn dismissRoleBtn" data-repid="'+r.id+'">Dismiss</button>';
        return ['<td class="num tnum">'+num(r.id)+'</td>',
                '<td><b>'+esc(r.role_title)+'</b></td>',
                '<td>'+esc(r.company)+'</td>',
                '<td><span class="pill warn">'+esc(r.reason_label || r.reason)+'</span></td>',
                '<td style="white-space:normal;max-width:240px;color:var(--muted)">'+notes+'</td>',
                '<td class="mono" style="font-size:11px">'+rep+'</td>',
                '<td>'+badge+'</td>',
                '<td>'+acts+'</td>'];
      });
    }catch(e){ box.innerHTML = '<div class="empty">Error loading reported roles.</div>'; }
  }

  async function diagnoseRole(repId, jobId){
    var det = document.getElementById("roleDiagDetail");
    if (!det) return;
    det.innerHTML = '<div class="orgrow"><b>Diagnosing role #' + esc(jobId) + '…</b> fetching Axiom, Sentry, PostHog & DB telemetry</div>';
    try{
      var res = await fetch("/api/admin/diagnose-role?report_id=" + encodeURIComponent(repId||"") + "&job_id=" + encodeURIComponent(jobId||""));
      var d = await res.json();
      var tel = d.telemetry || {}, srcs = tel.sources || {};
      var ax = srcs.axiom || {}, sen = srcs.sentry || {}, ph = srcs.posthog || {};
      var html = '<div class="orgrow" style="border-color:var(--accent);background:var(--panel-2)">' +
        '<div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:8px">' +
          '<b>Diagnostic Trace: ' + esc((d.role||{}).title || (d.report||{}).role_title || "Role") + ' @ ' + esc((d.role||{}).company || (d.report||{}).company || "") + '</b>' +
          '<button class="abtn" id="copyTraceBtn">Copy debug trace</button>' +
        '</div>' +
        '<div class="grid2" style="font-size:12px;margin-bottom:8px">' +
          '<div><b>Axiom Logs:</b> ' + (ax.status === "ok" ? (ax.rows||[]).length + ' log entries' : esc(ax.error || ax.note || "none")) + '</div>' +
          '<div><b>Sentry Issues:</b> ' + (sen.status === "ok" ? (sen.rows||[]).length + ' issues' : esc(sen.error || sen.note || "none")) + '</div>' +
          '<div><b>PostHog Events:</b> ' + (ph.status === "ok" ? (ph.rows||[]).length + ' events' : esc(ph.error || ph.note || "none")) + '</div>' +
          '<div><b>Target Scraper:</b> ' + esc((d.role||{}).target_id || "n/a") + ' · active: ' + ((d.role||{}).is_active ? "yes" : "no") + '</div>' +
        '</div>' +
        '<div class="sect">Unified Trace (JSON)</div>' +
        '<pre class="mono" id="debugTracePre" tabindex="0" style="white-space:pre-wrap;font-size:11px;max-height:220px;overflow-y:auto;background:var(--bg);padding:10px;border-radius:6px">' +
          esc(d.debug_trace || "") +
        '</pre>' +
      '</div>';
      det.innerHTML = html;
    }catch(e){ det.innerHTML = '<div class="orgrow" style="color:var(--bad)">Failed to fetch diagnosis telemetry.</div>'; }
  }

  async function loadReportedFeedback(){
    var box = document.getElementById("reportedFeedbackBox");
    if (!box) return;
    box.innerHTML = "Loading…";
    try{
      var d = await (await fetch("/api/admin/reports/feedback")).json();
      var fList = d.reports || [];
      if (!fList.length){ box.innerHTML = '<div class="empty">No reported feedback items.</div>'; return; }
      box.innerHTML = table(["#","Content / Idea","Reason","Notes","Reporter","Status","Actions"], fList, function(r){
        var badge = r.status === "deleted" ? '<span class="pill bad">deleted</span>' :
                    (r.status === "ignored" ? '<span class="pill">ignored: '+esc(r.ignore_reason||"")+'</span>' : '<span class="pill warn">pending</span>');
        var desc = esc((r.current_desc || r.feedback_description || "").slice(0, 80));
        var acts = '<button class="abtn fbRepDelBtn" data-id="'+r.id+'">Delete</button> ' +
                   '<input class="fbRepIgnoreReason" id="ignReason_'+r.id+'" placeholder="Reason for ignoring…" style="padding:4px 8px;font-size:12px;border:1px solid var(--line);background:var(--panel);color:var(--ink);border-radius:6px;width:170px"> ' +
                   '<button class="abtn fbRepIgnBtn" data-id="'+r.id+'">Ignore</button>';
        return ['<td class="num tnum">'+num(r.id)+'</td>',
                '<td><b>'+esc(r.current_title || r.feedback_title)+'</b><div class="hint">'+desc+'</div></td>',
                '<td><span class="pill warn">'+esc(r.reason_label || r.reason)+'</span></td>',
                '<td style="white-space:normal;max-width:200px;color:var(--muted)">'+esc(r.notes || "-")+'</td>',
                '<td class="mono" style="font-size:11px">'+esc(r.reporter_email || r.reporter_clerk_id || "anonymous")+'</td>',
                '<td>'+badge+'</td>',
                '<td>'+acts+'</td>'];
      });
    }catch(e){ box.innerHTML = '<div class="empty">Error loading reported feedback.</div>'; }
  }




  async function loadReferrals(){
    var gBox = document.getElementById("referralsGrantedBox");
    var pBox = document.getElementById("referralsPendingBox");
    var dBox = document.getElementById("referralsDueBox");
    var bBox = document.getElementById("referralsByBox");
    if (!gBox) return;
    gBox.innerHTML = pBox.innerHTML = dBox.innerHTML = bBox.innerHTML = "Loading…";
    function amt(r){
      var m = Number(r.reward_amount_minor || 0) / 100;
      return esc(r.reward_currency || "USD") + " " + (m === Math.floor(m) ? m.toFixed(0) : m.toFixed(2));
    }
    function payeeCell(pp){
      if (!pp) return '<span class="pill bad">no payout details</span>';
      var how = pp.method === "upi" ? '<div><b>UPI</b> <span class="mono">' + esc(pp.upi_id || "") + '</span></div>' :
        pp.method === "paypal" ? '<div><b>PayPal</b> <span class="mono">' + esc(pp.paypal_email || "") + '</span></div>' :
        '<div><b>Bank</b> ' + esc(pp.bank_name || "") + ' · SWIFT ' + esc(pp.swift_bic || "-") +
          ' · IBAN ' + esc(pp.iban || "-") + ' · Acct ' + esc(pp.account_number || "-") +
          (pp.routing ? ' · Routing ' + esc(pp.routing) : '') + '</div>';
      return '<div>' + esc(pp.account_holder || "") + '</div>' + how +
             '<div class="hint">' + esc(pp.country || "") + ' · ' + esc(pp.currency || "") + '</div>';
    }
    try{
      var d = await (await fetch("/api/admin/referrals")).json();
      var g = d.granted || [], p = d.pending || [];
      var due = g.filter(function(r){ return !r.paid_at; });
      var paidRows = g.filter(function(r){ return r.paid_at; });
      var byRef = {};
      g.forEach(function(r){
        var k = r.referrer_email || r.referrer_clerk_id;
        var e = byRef[k] || (byRef[k] = {email: k, payout: r.referrer_payout, referred: [], owed: 0, cur: r.reward_currency});
        e.referred.push(r.referred_email + (r.paid_at ? "" : " (unpaid)"));
        if (!r.paid_at) e.owed += Number(r.reward_amount_minor || 0);
      });
      var refs = Object.keys(byRef).map(function(k){ return byRef[k]; })
        .sort(function(a, b){ return b.referred.length - a.referred.length; });
      bBox.innerHTML = !refs.length ? '<div class="empty">No paying referrals yet.</div>' :
        table(["Referrer","Paying referrals","Who","Owed now","Pay to"], refs, function(e){
          return ['<td>'+esc(e.email)+'</td>',
                  '<td class="num tnum">'+e.referred.length+'</td>',
                  '<td class="hint">'+e.referred.map(esc).join("<br>")+'</td>',
                  '<td class="num tnum">'+esc(e.cur)+' '+(e.owed/100).toFixed(e.owed % 100 ? 2 : 0)+'</td>',
                  '<td>'+payeeCell(e.payout)+'</td>'];
        });
      dBox.innerHTML = !due.length ? '<div class="empty">Nothing to pay.</div>' :
        table(["Referrer","Pay to","Referred","Plan","Converted","Amount",""], due, function(r){
          return ['<td>'+esc(r.referrer_email)+'</td>',
                  '<td>'+payeeCell(r.referrer_payout)+'</td>',
                  '<td>'+esc(r.referred_email)+'</td>',
                  '<td><span class="pill">'+esc(r.referred_plan_tier)+'</span></td>',
                  '<td class="hint">'+esc(String(r.converted_at||"").slice(0,10))+'</td>',
                  '<td class="num tnum">'+amt(r)+'</td>',
                  '<td><button class="abtn refPaid" data-id="'+r.id+'"' + (r.referrer_payout ? '' : ' title="No payout details yet"') + '>Mark paid</button> ' +
                  '<button class="abtn refDelete" data-id="'+r.id+'">Void</button></td>'];
        });
      gBox.innerHTML = !paidRows.length ? '<div class="empty">No payouts sent yet.</div>' :
        table(["Referrer","Referred","Amount","Paid","By"], paidRows, function(r){
          return ['<td>'+esc(r.referrer_email)+'</td>',
                  '<td>'+esc(r.referred_email)+'</td>',
                  '<td class="num tnum">'+amt(r)+'</td>',
                  '<td class="hint">'+esc(String(r.paid_at).slice(0,10))+'</td>',
                  '<td class="hint">'+esc(r.paid_by||"")+'</td>'];
        });
      pBox.innerHTML = !p.length ? '<div class="empty">None pending.</div>' :
        table(["Referrer","Referred","Joined","Plan"], p, function(r){
          return ['<td>'+esc(r.referrer_email)+'</td>',
                  '<td>'+esc(r.referred_email)+'</td>',
                  '<td class="hint">'+esc(String(r.referred_joined_at||"").slice(0,10))+'</td>',
                  '<td><span class="pill">'+esc(r.referred_plan_tier)+'</span></td>'];
        });
    }catch(e){
      gBox.innerHTML = '<div class="empty">Error loading referrals.</div>'; pBox.innerHTML = dBox.innerHTML = bBox.innerHTML = "";
    }
  }

  async function loadUsefulness(){
    var box = document.getElementById("usefulBox");
    if (!box) return;
    box.className = "empty"; box.textContent = "Loading…";
    var days = document.getElementById("usefulDays").value;
    var adm = document.getElementById("usefulAdmins").checked ? "&include_admins=1" : "";
    try{
      var d = await (await fetch("/api/admin/usefulness?days=" + encodeURIComponent(days) + adm)).json();
      if (d.error) { box.textContent = "Error: " + d.error; return; }
      var t = d.totals || {}, tr = d.tracker || {}, rk = d.rank || {};
      var share = function(a, b){ return b ? Math.round(a / b * 100) + "%" : "-"; };
      box.className = "";
      box.innerHTML =
        '<div class="kpis" style="margin:4px 0 12px">' +
          kpi("Apply clicks", num(t.apply_clicks), num(t.clickers) + " people") +
          kpi("From exact matches", num(t.exact_clicks), share(t.exact_clicks, t.apply_clicks) + " of clicks") +
          kpi("From similar jobs", num(t.similar_clicks), share(t.similar_clicks, t.apply_clicks) + " of clicks") +
          kpi("From emails / Telegram", num(t.message_clicks), "digest and alert links") +
          kpi("Tracker updates", num(tr.manual_updates), num(tr.people_updating) + " people updated a status") +
        '</div>' +
        '<p class="note">Rank of the clicked card in its feed: median ' + (rk.p50 == null ? "-" : Math.round(rk.p50)) +
        ', 90th percentile ' + (rk.p90 == null ? "-" : Math.round(rk.p90)) + '. Hours are in each person&rsquo;s own local time ' +
        '(browser offset; email clicks use their last known offset, else IST).</p>' +
        '<div class="grid2"><div>' +
          '<div class="sect">By surface</div>' + bars(d.by_surface, {tone:false}) +
          '<div class="sect">Similar-job clicks by distance band</div>' +
            ((d.by_band||[]).length ? bars(d.by_band, {tone:false}) : '<div class="empty">None yet.</div>') +
          '<div class="sect">Tracker funnel</div>' + bars(d.funnel, {tone:false}) +
        '</div><div>' +
          '<div class="sect">By local hour</div>' + bars(d.by_hour, {tone:false}) +
          '<div class="sect">By weekday</div>' + bars(d.by_weekday, {tone:false}) +
        '</div></div>' +
        '<div class="sect">Per person</div>' +
        ((d.people||[]).length
          ? table(["Account","Plan","Clicks","Exact","Similar","Email/TG","Max exact shown","Max feed","Feeds","Tracker updates","Furthest","Last click"],
              d.people, function(p){
                return ['<td class="mono" style="white-space:normal">' + esc(p.email || p.clerk_id) + '</td>',
                        '<td>' + esc(p.plan) + '</td>',
                        '<td class="num tnum">' + num(p.clicks) + '</td>',
                        '<td class="num tnum">' + num(p.exact) + '</td>',
                        '<td class="num tnum">' + num(p.similar) + '</td>',
                        '<td class="num tnum">' + num(p.messages) + '</td>',
                        '<td class="num tnum">' + (p.max_exact == null ? "-" : num(p.max_exact)) + '</td>',
                        '<td class="num tnum">' + (p.max_total == null ? "-" : num(p.max_total)) + '</td>',
                        '<td class="num tnum">' + num(p.feeds) + '</td>',
                        '<td class="num tnum">' + num(p.updates) + '</td>',
                        '<td>' + esc(p.furthest) + '</td>',
                        '<td class="mono">' + esc((p.last_click || "-").replace("T", " ").slice(0, 16)) + '</td>'];
              })
          : '<div class="empty">No apply clicks or tracker updates in this window yet.</div>');
    }catch(e){
      box.className = "empty"; box.textContent = "Could not load the usefulness report.";
    }
  }

  async function loadSignals(){
    var box = document.getElementById("signalsBox");
    if (!box) return;
    try{
      var d = await (await fetch("/api/admin/integrations")).json();
      var names = {axiom: "Axiom", sentry: "Sentry", posthog: "PostHog"}, last = "", out = "";
      (d.sections || []).forEach(function(s){
        if (s.source !== last) { out += '<div class="sect">' + names[s.source] + '</div>'; last = s.source; }
        if (s.state) {
          out += '<p class="note"><b>' + esc(s.title) + '</b>: ' +
            (s.state === "not_configured" ? 'not connected. ' : 'failed. ') + esc(s.detail) + '</p>';
          return;
        }
        out += '<p class="note"><b>' + esc(s.title) + '</b></p>' + table(s.columns, s.rows, function(r){
          return r.map(function(c, i){
            var v = c === null || c === undefined ? "" : String(c);
            if (v.indexOf("https://") === 0 && v.indexOf("sentry.io/") > 0) return '<td><a href="'+esc(v)+'" target="_blank" rel="noopener">open</a></td>';
            return '<td' + (typeof c === "number" ? ' class="num tnum"' : '') + '>' + esc(v) + '</td>';
          });
        });
      });
      box.innerHTML = out || '<div class="empty">Nothing configured.</div>';
    }catch(e){ box.innerHTML = '<div class="empty">Could not load live signals.</div>'; }
  }

  async function loadRisk(){
    var box = document.getElementById("riskBox");
    try{
      var d = await (await fetch("/api/admin/risk")).json();
      var out = "";
      out += '<div class="sect">Flagged requests (7d)</div>' +
        table(["Score","Tier","Account","IP","Signals"], (d.events||[]).slice(0,40), function(r){
          return ['<td class="num tnum">'+num(r.score)+'</td>',
                  '<td><span class="pill '+toneFor(r.tier)+'">'+esc(r.tier)+'</span></td>',
                  '<td class="mono">'+esc(r.clerk_id||"-")+'</td>',
                  '<td class="mono" style="color:var(--muted)">'+esc(r.ip||"-")+'</td>',
                  '<td style="white-space:normal;color:var(--muted)">'+
                    esc((r.reasons||[]).map(function(x){return x.signal;}).join(", "))+'</td>'];
        });
      out += '<div class="sect">Accounts sharing one device</div>' +
        table(["Device","Accounts","Clerk IDs"], d.shared_devices||[], function(r){
          return ['<td class="mono">'+esc(String(r.device_id).slice(0,12))+'…</td>',
                  '<td class="num tnum">'+num(r.accounts)+'</td>',
                  '<td class="mono" style="color:var(--muted);white-space:normal">'+
                    esc((r.clerk_ids||[]).join(", "))+'</td>'];
        });
      out += '<div class="sect">Deny registry</div>' +
        table(["Kind","Identifier","Reason","Expires",""], d.denylist||[], function(r){
          return ['<td>'+esc(r.kind)+'</td>',
                  '<td class="mono">'+esc(String(r.identifier).slice(0,16))+'…</td>',
                  '<td style="color:var(--muted);white-space:normal">'+esc(r.reason||"")+'</td>',
                  '<td>'+esc(r.expires_at ? r.expires_at.slice(0,10) : "permanent")+'</td>',
                  '<td><button class="btn" onclick="riskAction(\\'clear\\',\\''+esc(r.kind)+'\\',\\''+esc(r.identifier)+'\\')">Clear</button></td>'];
        });
      box.outerHTML = '<div id="riskBox">' + out + '</div>';
    }catch(e){ box.textContent = "Error loading risk signals."; }
  }

  async function riskAction(action, kind, identifier){
    var reason = action === "deny"
      ? prompt("Reason for denying this " + kind + "?")
      : "cleared by admin";
    if (action === "deny" && reason === null) return;
    var days = action === "deny" ? Number(prompt("Days to deny (0 = permanent)", "90")) : 0;
    await fetch("/api/admin/risk-action", {
      method:"POST", headers:{"Content-Type":"application/json"},
      body: JSON.stringify({action:action, kind:kind, identifier:identifier,
                            reason:reason, days:days})
    });
    loadRisk();
  }

  async function load(){
    try{
      D = await (await fetch("/api/admin/observability")).json();
      if (D.error){ document.getElementById("panels").innerHTML =
        '<div class="empty">Error: ' + esc(D.error) + '</div>'; return; }
      render();
    }catch(e){
      document.getElementById("panels").innerHTML =
        '<div class="empty">Could not load observability data.</div>';
    }
  }
  document.getElementById("refresh").addEventListener("click", load);

  // /admin/logout clears the `adm_session` cookie server-side and redirects to the app
  // with ?signed_out=1, which the app shell reads to also end the Clerk session. Both
  // halves are needed: an admin who clicks Log out means "sign me out", not "sign me out
  // of one of the two sessions I did not know I had". The previous implementation used
  // the `user:pass@host` URL trick against Basic Auth, which browsers stopped honouring
  // years ago - it navigated straight back to the console, still signed in.
  document.getElementById("adminLogout").addEventListener("click", function(){
    window.location.href = "/admin/logout";
  });

  load();
  </script>
</body>
</html>
"""

class _Server(ThreadingHTTPServer):
    # The default backlog is 5. A burst of connections beyond that is refused at the TCP
    # layer instead of waiting a moment in the kernel queue.
    request_queue_size = 128


def _flush_feed_daily_forever():
    """Writes apply_tracking.FEED_DAILY (feeds served per person per day) once a minute, off
    the request path: the feed answers from memory and never waits on this write."""
    while True:
        time.sleep(apply_tracking.FEED_DAILY.interval)
        if not db_pool or not apply_tracking.FEED_DAILY.due():
            continue
        rows = apply_tracking.FEED_DAILY.take()
        conn = None
        try:
            conn = db_pool.getconn()
            with conn.cursor() as cur:
                pending = apply_tracking.FeedDaily()
                pending._pending = rows
                pending.flush(cur)
            conn.commit()
        except Exception as e:
            if conn:
                conn.rollback()
            apply_tracking.FEED_DAILY.restore(rows)
            log.warning("feed_daily flush failed (%s); kept for the next try", e)
        finally:
            if conn:
                db_pool.putconn(conn)


DB_POOL_RECOVERY_INTERVAL_S = int(os.getenv("DB_POOL_RECOVERY_INTERVAL_S", "15"))


def recover_db_pool(retries: int = 1) -> bool:
    """One recovery attempt: build the pool, then everything boot skipped without it.

    Returns True once a pool exists. Safe to call when one already does."""
    if db_pool is not None:
        return True
    if init_pool(retries=retries, quiet=True) is None:
        return False
    log.warning("DB pool recovered after a failed boot; applying schema and starting the feed index")
    init_db_schema()
    try:
        start_feed_index()
    except Exception as e:
        log.warning(f"feed index start after pool recovery: {e}")
    try:
        _safe_warm()
    except Exception as e:
        log.warning(f"cache warm after pool recovery: {e}")
    return True


def _recover_db_pool_forever(interval: Optional[int] = None):
    """Keep trying until the pool exists.

    init_pool gives up after DB_POOL_RETRIES x 5s, and nothing used to try again, so a
    Postgres that came up later than that left the site up but database-less until a
    manual restart. On 2026-11-05 Postgres could not start at all after a reboot (a
    bind-mount source had been deleted) and the dashboard stayed in that state for
    hours, sending every signed-in user back to onboarding."""
    interval = interval or DB_POOL_RECOVERY_INTERVAL_S
    started, last_warn = time.time(), 0.0
    while not recover_db_pool():
        # One line every five minutes, not one per attempt.
        if time.time() - last_warn >= 300:
            last_warn = time.time()
            log.error(f"Still no database after {int(time.time() - started)}s; "
                      f"retrying every {interval}s")
        time.sleep(interval)


def _drain_and_exit(httpd, grace_s: float = 8.0):
    """SIGTERM from the supervisor once a newer worker has taken over: stop accepting (the
    shared socket stays open for the new worker), let in-flight requests finish, exit."""
    try:
        httpd.shutdown()
    finally:
        time.sleep(grace_s)
        os._exit(0)


def run_server(port=8050):
    server_address = ("", port)
    hw = handoff.worker_env()
    if hw["fd"] is not None:
        # Under the supervisor (handoff.py): serve on the socket it owns and passes down, so a
        # new worker can take over from this one without the port ever closing.
        httpd = _Server(server_address, DashboardHandler, bind_and_activate=False)
        httpd.socket.close()
        httpd.socket = handoff.adopt_socket(hw["fd"])
        httpd.server_port = port
        signal.signal(signal.SIGTERM, lambda *_: threading.Thread(
            target=_drain_and_exit, args=(httpd,), daemon=True).start())
    else:
        httpd = _Server(server_address, DashboardHandler)
    if db_pool is None and not SKIP_DB_POOL:
        threading.Thread(target=_recover_db_pool_forever, daemon=True,
                         name="db-pool-recovery").start()
    threading.Thread(target=_flush_feed_daily_forever, daemon=True).start()
    # Warm the slow caches off the request path, so the first visitor after a deploy
    # does not pay for them.
    threading.Thread(target=_live_city_options, daemon=True).start()
    # Warm before the first request instead of 20 s after it: every restart (each deploy)
    # otherwise handed the first visitors the full rebuild (measured p95 2.5 s on
    # /api/stats/live over a day with several restarts). Bounded, so a slow database cannot
    # keep the server from accepting traffic.
    _first = threading.Thread(target=lambda: _safe_warm(), daemon=True)
    _first.start()
    # A worker that waits to be promoted (a deploy handoff) is not serving yet, so it can take
    # the time to be fully warm; one that serves at once keeps the short bound.
    _first.join(timeout=90 if hw["ready_file"] else 12)
    threading.Thread(target=_warm_public_caches_forever, kwargs={"first_delay": 240}, daemon=True).start()
    # Beta has no real traffic and no personal data, and every deploy restarts it: the warm pass
    # (about a dozen heavy panel queries, a minute for the coverage scan alone) then ran on
    # each restart in both containers and sat at the top of the edge node CPU. Prod waits
    # 5 minutes so a burst of deploys does not run it once per restart.
    if not IS_BETA:
        threading.Thread(target=_warm_intel_forever, kwargs={"first_delay": 300}, daemon=True).start()
    threading.Thread(target=dodo_payments.startup_check, daemon=True).start()
    start_feed_index()
    if hw["ready_file"]:
        # Hold off accept() until the feed index is loaded (the snapshot makes that seconds),
        # then tell the supervisor, which retires the old worker. Bounded: a missing index
        # falls back to the SQL feed, which is slower but correct.
        deadline = time.time() + 150
        while FEED_INDEX is not None and not FEED_INDEX.ready() and time.time() < deadline:
            time.sleep(0.5)
        try:
            with open(hw["ready_file"], "w") as f:
                f.write(str(os.getpid()))
        except OSError as e:
            log.error("could not write the handoff ready file: %s", e)
    log.info(f"Starting Dashboard on port {port}...")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        log.info("Server stopped.")

if __name__ == "__main__":
    import sys
    port = 8050
    if len(sys.argv) > 1 and sys.argv[1].isdigit():
        port = int(sys.argv[1])
    elif "--port" in sys.argv:
        p_idx = sys.argv.index("--port") + 1
        if p_idx < len(sys.argv) and sys.argv[p_idx].isdigit():
            port = int(sys.argv[p_idx])
    if handoff.enabled() and handoff.worker_env()["fd"] is None:
        sys.exit(handoff.supervise(port, os.path.abspath(__file__)))
    run_server(port=port)
