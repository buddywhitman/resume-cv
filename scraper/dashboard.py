import gzip
import os
import re
import json
import time
import logging
import hashlib
import secrets
import base64
import socket
import threading
import urllib.parse
import datetime
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path
import psycopg2
from psycopg2 import pool
from dotenv import load_dotenv

# Import pluggable sector adapters & suitability scorer
from sector_adapters import (
    classify_primary_domain,
    classify_role_level,
    classify_market_location_scope,
    SECTOR_DOMAINS,
    get_all_supported_domains,
)
from suitability_scorer import score_job_match, extract_resume_skills, KIND_ROLE_MAP
from security_engine import verify_ppp_eligibility, admin_manage_user, verify_clerk_session_token, verify_clerk_webhook
import risk_engine
from db_schema import JOBS_FULL_SCHEMA_SQL

# Configure logging
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
log = logging.getLogger("job_scraper.dashboard")

load_dotenv()

SCRAPER_DIR = Path(__file__).parent
TARGETS_FILE = SCRAPER_DIR / "targets.json"
DASHBOARD_HTML_FILE = SCRAPER_DIR / "dashboard_template.html"

DB_DSN = os.getenv("DATABASE_URL", "postgresql://localhost/job_alerts")
# Secure by default: dev/paywall-bypass must be explicitly opted into, never assumed.
# This used to default to "true", which meant every user got is_pro=True in any
# deployment that never set this var — a real, silent monetization bug, not a hardening
# nitpick. Local dev / CI must now set ENABLE_DEV_BYPASS=true explicitly.
ENABLE_DEV_BYPASS = os.getenv("ENABLE_DEV_BYPASS", "false").lower() in ("true", "1", "yes")

POSTHOG_API_KEY = os.getenv("POSTHOG_API_KEY", "phc_mock_dev_key")
POSTHOG_HOST = os.getenv("POSTHOG_HOST", "https://us.i.posthog.com")

ADMIN_EMAIL = os.getenv("ADMIN_EMAIL", "admin@marketintel.local")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD")
if not ADMIN_PASSWORD:
    # No hardcoded fallback password — a known default checked into source is a
    # standing vulnerability. Generate one per-process-start and log it once instead;
    # set ADMIN_PASSWORD explicitly for a stable password across restarts.
    ADMIN_PASSWORD = secrets.token_urlsafe(18)
    log.warning(
        "ADMIN_PASSWORD not set — generated a one-time admin password for this run: %s "
        "(set ADMIN_PASSWORD in the environment for a stable password across restarts)",
        ADMIN_PASSWORD,
    )
ADMIN_PASSWORD_HASH = hashlib.sha256(ADMIN_PASSWORD.encode("utf-8")).hexdigest()

target_tracks = {}
target_ats = {}
if TARGETS_FILE.exists():
    try:
        targets = json.loads(TARGETS_FILE.read_text(encoding="utf-8"))
        for t in targets:
            target_tracks[t["id"].lower()] = t.get("track", [])
            target_ats[t["id"].lower()] = t.get("ats", "custom")
    except Exception as e:
        log.error(f"Failed to read targets.json: {e}")

def get_job_tracks(target_id: str) -> list[str]:
    return target_tracks.get(target_id.lower(), [])

def get_target_ats(target_id: str) -> str:
    return target_ats.get((target_id or "").lower(), "custom")

# High-Performance In-Memory Query Cache with TTL
RESPONSE_CACHE = {}
def get_cached_response(key: str, ttl_seconds: int = 30):
    now = time.time()
    if key in RESPONSE_CACHE:
        val, exp = RESPONSE_CACHE[key]
        if now < exp:
            return val
    return None

def set_cached_response(key: str, val, ttl_seconds: int = 30):
    RESPONSE_CACHE[key] = (val, time.time() + ttl_seconds)

def get_dashboard_html() -> str:
    cached = get_cached_response("dashboard_html", ttl_seconds=60)
    if cached:
        return cached
    if DASHBOARD_HTML_FILE.exists():
        html = DASHBOARD_HTML_FILE.read_text(encoding="utf-8")
        set_cached_response("dashboard_html", html, ttl_seconds=60)
        return html
    return "<h1>PotentiallyEmployed Dashboard Loading...</h1>"

# Initialize Connection Pool
try:
    db_pool = psycopg2.pool.ThreadedConnectionPool(2, 30, DB_DSN)
except Exception as e:
    log.error(f"Failed to initialize DB connection pool: {e}")
    db_pool = None

# Initialize DB Schema & High-Scale Indexes
def init_db_schema():
    if not db_pool:
        return
    conn = None
    try:
        conn = db_pool.getconn()
        with conn.cursor() as cur:
            # jobs table shape is shared with scraper.py via db_schema.py — see that
            # file's docstring for why (this and scraper.py's copy had already drifted:
            # different types/defaults for the same columns, whichever ran first won).
            cur.execute(JOBS_FULL_SCHEMA_SQL)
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
                ALTER TABLE users ADD COLUMN IF NOT EXISTS is_suspended BOOLEAN DEFAULT FALSE;
                ALTER TABLE users ADD COLUMN IF NOT EXISTS suspension_reason TEXT;
                ALTER TABLE users ADD COLUMN IF NOT EXISTS warning_message TEXT;
                ALTER TABLE users ADD COLUMN IF NOT EXISTS password_hash TEXT;
                ALTER TABLE users ADD COLUMN IF NOT EXISTS plan_tier TEXT DEFAULT 'free';
                ALTER TABLE users ADD COLUMN IF NOT EXISTS coins INT DEFAULT 0;
                ALTER TABLE users ADD COLUMN IF NOT EXISTS friends_joined INT DEFAULT 0;
                ALTER TABLE users ADD COLUMN IF NOT EXISTS referred_by_code TEXT;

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
                -- to the telegram_* columns — declared, never created, so the alerts feature
                -- failed with "column telegram_chat_id does not exist" on every existing
                -- deployment. Mirror every column here; ADD COLUMN IF NOT EXISTS is
                -- idempotent and cheap.
                ALTER TABLE user_preferences ADD COLUMN IF NOT EXISTS telegram_chat_id TEXT;
                ALTER TABLE user_preferences ADD COLUMN IF NOT EXISTS telegram_bot_token TEXT;
                ALTER TABLE user_preferences ADD COLUMN IF NOT EXISTS telegram_enabled BOOLEAN DEFAULT FALSE;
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

                CREATE TABLE IF NOT EXISTS referrals (
                    id SERIAL PRIMARY KEY,
                    referrer_user_id INT REFERENCES users(id),
                    referred_user_id INT REFERENCES users(id),
                    referral_code TEXT NOT NULL,
                    converted_pro BOOLEAN DEFAULT FALSE,
                    created_at TIMESTAMPTZ DEFAULT NOW()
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

                CREATE TABLE IF NOT EXISTS admin_users (
                    id SERIAL PRIMARY KEY,
                    email TEXT UNIQUE NOT NULL,
                    password_hash TEXT NOT NULL,
                    created_at TIMESTAMPTZ DEFAULT NOW()
                );

                INSERT INTO admin_users (email, password_hash)
                VALUES (%s, %s)
                ON CONFLICT (email) DO NOTHING;

                INSERT INTO feedback_ideas (title, description, tag, upvotes, downvotes)
                SELECT 'WhatsApp alerts, not email', 'Nobody checks email. Ping me on WhatsApp the second something matches.', 'Feature request', 184, 6
                WHERE NOT EXISTS (SELECT 1 FROM feedback_ideas WHERE title = 'WhatsApp alerts, not email');

                INSERT INTO feedback_ideas (title, description, tag, upvotes, downvotes)
                SELECT 'Show the actual number of applicants', 'If a role already has 2,000 applicants I want to know before I spend an hour on it.', 'Feature request', 141, 11
                WHERE NOT EXISTS (SELECT 1 FROM feedback_ideas WHERE title = 'Show the actual number of applicants');

                INSERT INTO feedback_ideas (title, description, tag, upvotes, downvotes)
                SELECT 'Filter out roles that secretly want experience', 'Half the fresher roles want 2 years. Let me hide those.', 'Feature request', 129, 4
                WHERE NOT EXISTS (SELECT 1 FROM feedback_ideas WHERE title = 'Filter out roles that secretly want experience');
            """, (ADMIN_EMAIL, ADMIN_PASSWORD_HASH))
            cur.execute(risk_engine.RISK_TABLES_SQL)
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
    surprisingly good free substitute for a paid ASN feed — no dependency, no external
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

# Every industry_domain the classifiers can emit must appear here. Six of them
# (operations, design_media, law_policy, hardware_engineering, hr_people,
# life_sciences) used to be missing and silently fell through to the "Software"
# default — so a compliance role, a nurse posting and an HR generalist all showed up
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
    # Tech sub-domains — "tech" alone held half the index, so "Software" was the only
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
    # card while the Software filter (industry_domain = 'tech') could never return them —
    # visible but unreachable, which is worse than either honest option.
    "unspecified": "Other",
    # Legacy alias values that predate the current taxonomy.
    "design": "Design", "media": "Design",
}

# The exact set of labels the UI may show as "Field" chips. Derived from the map above
# so the two can't drift — a domain added to DOMAIN_FIELD_MAP shows up as a filter
# automatically instead of quietly becoming an unreachable "Software" row.

# Only labels the classifier can actually emit. DOMAIN_FIELD_MAP also carries legacy
# alias keys ("data", "design", "product") that no matcher produces any more, and
# deriving the chips from all of its values put permanently-empty "Data" and "Product"
# filters in the UI — a filter that can never match anything is worse than no filter,
# because the user reads the empty result as "there are no data jobs".
try:
    from hierarchical_tagger import PRIMARY_DOMAINS as _LIVE_DOMAINS
    # "unspecified" is not a matcher key — it is what the classifier returns when nothing
    # matched — but it is a real value in the column, so it needs a chip or ~20% of the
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
    "junior": "Full time",
    "mid": "Full time",
    "senior": "Full time",
    "lead_exec": "Full time",
    "founding_engineer": "Full time",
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
UI_KIND_LABELS = ["Internship", "New grad", "Full time"]

# location_scope is a stored, SQL-filterable column but had no filter in the UI at all —
# so the only geography control users had was the City chip list, which matched the raw
# scraped location string by *equality* and therefore matched almost nothing. Labels are
# served from here via /api/domains for the same reason the field chips are: so the UI
# can't offer a bucket the classifier never emits.
LOCATION_SCOPE_LABEL = {
    "india": "India", "us": "United States", "uk": "United Kingdom", "ca": "Canada",
    "de": "Germany", "fr": "France", "nl": "Netherlands", "ie": "Ireland",
    "ch": "Switzerland", "se": "Sweden", "es": "Spain", "it": "Italy",
    "pl": "Poland", "pt": "Portugal", "dk": "Denmark", "no": "Norway",
    "fi": "Finland", "at": "Austria", "be": "Belgium",
    "sg": "Singapore", "jp": "Japan", "kr": "South Korea", "cn": "China",
    "tw": "Taiwan", "au": "Australia", "nz": "New Zealand",
    "ae": "UAE", "sa": "Saudi Arabia", "il": "Israel", "za": "South Africa",
    "br": "Brazil", "mx": "Mexico",
    "id": "Indonesia", "my": "Malaysia", "vn": "Vietnam", "th": "Thailand",
    "ph": "Philippines",
    "remote": "Remote", "multiple": "Multiple locations", "unspecified": "Not specified",
}
# The EU chip is a genuine grouping users ask for, and no single location_scope value
# expresses it — it expands to its member scopes at query time.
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
# 4,510 rows and 'Bengaluru' in a further 3,050 — one chip has to reach both, or picking
# it silently hides more listings than it shows. (Exact equality reached 613.)
# A stated *preference* is a broad interest; a clicked *filter chip* is a precise
# narrowing. One label sometimes needs to mean both.
#
# The tech sub-domains (ai_ml, data, security, embedded, devops_cloud, product, research)
# were carved OUT of `tech`. Anyone who onboarded picking "Software" before that split
# meant the whole bucket, so leaving their saved preference mapped to `tech` alone
# silently narrowed their feed — every AI, data, security and DevOps role they would
# previously have been shown quietly disappeared. Their preference expands to the
# umbrella; the "Software" chip in the filter panel stays strict, because it now sits
# beside explicit AI & ML / Data / Cybersecurity chips and would be meaningless otherwise.
PREF_FIELD_DOMAIN_MAP = {
    "software": ["tech", "ai_ml", "data", "security", "embedded", "devops_cloud",
                 "product", "research"],
}

CITY_SYNONYMS = {
    "bangalore": ["bangalore", "bengaluru"],
    "bengaluru": ["bangalore", "bengaluru"],
    "mumbai": ["mumbai", "bombay"],
    "delhi": ["delhi", "ncr"],
    "gurgaon": ["gurgaon", "gurugram"],
    "noida": ["noida"],
    "hyderabad": ["hyderabad", "secunderabad"],
    "chennai": ["chennai", "madras"],
    "kolkata": ["kolkata", "calcutta"],
    "pune": ["pune"],
    "ahmedabad": ["ahmedabad"],
    "san francisco": ["san francisco", "sf bay", "bay area"],
    "new york": ["new york", "nyc", "manhattan"],
    "london": ["london"],
    "singapore": ["singapore"],
    "dubai": ["dubai"],
    "remote": ["remote", "anywhere", "work from home"],
}


def _live_location_options() -> list[dict]:
    """Location chips to offer, restricted to scopes that actually have live jobs.

    Offering the full 37-country vocabulary would put chips in the UI that return zero
    rows — the same "a filter exists but can never match" problem the City chips already
    had. Cached briefly because this runs on every page load.
    """
    cached = get_cached_response("location_options", ttl_seconds=300)
    if cached is not None:
        return cached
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
            opts.insert(0, {"value": group, "label": "European Union",
                            "count": sum(o["count"] for o in opts if o["value"] in members)})
    set_cached_response("location_options", opts, ttl_seconds=300)
    return opts


def city_like_patterns(cities) -> list[str]:
    """ILIKE patterns covering every spelling of the requested cities."""
    pats = []
    for c in cities:
        key = str(c).strip().lower()
        if not key:
            continue
        for variant in CITY_SYNONYMS.get(key, [key]):
            pats.append(f"%{variant}%")
    return sorted(set(pats))


def _csv(values) -> list[str]:
    """Split a comma-separated query param into a clean lowercase list."""
    out = []
    for chunk in values:
        for part in str(chunk).split(","):
            part = part.strip().lower()
            if part and part != "all":
                out.append(part)
    return out


def build_scored_jobs(cur, search_query: str, resume_text: str, user_prefs_str: str,
                      domain_filter: str = "all", role_type_filter: str = "all",
                      location_scope: str = "all", work_mode: str = "all",
                      visa_required: bool = False,
                      domains: list = None, role_types: list = None,
                      location_scopes: list = None, cities: list = None) -> list[dict]:
    """Fetch active jobs and score each against the résumé/prefs. This is the expensive
    part of /api/jobs (TF-IDF over up to 1500 rows) — callers should cache the result per
    (user, résumé, prefs, filters) rather than call this on every request. Returns dicts
    with leading-underscore keys (_domain/_role_level/_loc_scope) for the caller to filter
    on; strip those before sending a response (they're derived-but-internal, not job
    fields).

    Domain/role filters are applied in SQL, *before* the LIMIT, not in Python after it.
    That ordering is the whole point: with ~110k active rows, "newest 1500 then filter"
    meant every non-tech domain filter returned literally zero jobs (measured against
    production: business 8,986 rows in the DB -> 0 in the feed, and the same for finance,
    operations, design_media, consulting, law_policy, hardware_engineering, hr_people and
    life_sciences — ~19.5k real listings no user could reach). Filtering first spends the
    row budget on rows that can actually match."""
    conditions = ["is_active = TRUE"]
    params = []
    if search_query:
        conditions.append("(LOWER(company) LIKE %s OR LOWER(title) LIKE %s OR LOWER(COALESCE(location, '')) LIKE %s)")
        params.extend([f"%{search_query}%", f"%{search_query}%", f"%{search_query}%"])
    if domain_filter and domain_filter != "all":
        conditions.append("LOWER(COALESCE(industry_domain, 'tech')) = %s")
        params.append(domain_filter)
    if role_type_filter and role_type_filter != "all":
        conditions.append("LOWER(COALESCE(role_type, 'internship')) = %s")
        params.append(role_type_filter)

    # Multi-select equivalents of the three filters above, for the UI's chip panel (the
    # scalar params stay for existing single-value callers). These exist because the chips
    # used to filter *client-side* over the already-fetched 1500 rows — ADR 010's
    # starvation bug, reintroduced one layer up. Measured on the live index before this:
    # design_media had 3,276 rows but only 20 inside the newest-1500 window, law_policy
    # 3,330 -> 5, hardware_engineering 4,964 -> 8, india 16,950 -> 27, cn 3,893 -> 0. A
    # user selecting "Design" was choosing among 0.6% of the design jobs that exist.
    if domains:
        conditions.append("LOWER(COALESCE(industry_domain, 'tech')) = ANY(%s)")
        params.append(sorted(set(domains)))
    if role_types:
        conditions.append("LOWER(COALESCE(role_type, 'internship')) = ANY(%s)")
        params.append(sorted(set(role_types)))
    if location_scopes:
        conditions.append("LOWER(COALESCE(location_scope, 'unspecified')) = ANY(%s)")
        params.append(sorted(set(location_scopes)))
    if cities:
        pats = city_like_patterns(cities)
        if pats:
            # Substring, not equality: `location` is free scraped text ("Bengaluru,
            # Karnataka, India"), so an equality test on a bare city name matches almost
            # nothing. See CITY_SYNONYMS for why one chip needs several patterns.
            conditions.append("location ILIKE ANY(%s)")
            params.append(pats)
    # Location is a stored column now (ADR 016), so it filters in SQL like domain and
    # role type. It used to be derived from free-text at read time and filtered in Python
    # *after* the LIMIT, which is the same starvation bug that hid 19.5k non-tech jobs:
    # asking for India returned only the India rows that happened to be in the newest 1500.
    if location_scope and location_scope != "all":
        conditions.append("LOWER(COALESCE(location_scope, 'unspecified')) = %s")
        params.append(location_scope)
    # Hard eligibility gates, filtered in SQL for the same reason domain/location are:
    # applying them after the row LIMIT would starve them.
    if work_mode and work_mode != "all":
        conditions.append("LOWER(COALESCE(work_arrangement, 'unspecified')) = %s")
        params.append(work_mode)
    if visa_required:
        conditions.append("visa_supported IS TRUE")

    # No explicit domain filter, but the user told us during onboarding which fields they
    # want — spend their budget there instead of on whatever happened to be scraped last
    # (which, in practice, is overwhelmingly tech and starves every other profile).
    # Explicit chips win over the onboarding preference: if the user is actively
    # filtering by field, don't also AND in the fields they picked at signup.
    if (not domain_filter or domain_filter == "all") and not domains and not search_query:
        try:
            _prefs = json.loads(user_prefs_str)
        except Exception:
            _prefs = {}
        wanted = set()
        for f in (_prefs.get("fields") or []):
            wanted.update(PREF_FIELD_DOMAIN_MAP.get(str(f).strip().lower(),
                                                    FIELD_DOMAIN_MAP.get(str(f).strip().lower(), [])))
        if wanted:
            conditions.append("LOWER(COALESCE(industry_domain, 'tech')) = ANY(%s)")
            params.append(sorted(wanted))

    # Same treatment for the onboarding "kind" chips. `fields` got a scorer bonus *and* a
    # SQL pushdown; `kinds` got neither, so a user whose only stated preference was
    # "Internship" had that preference read by nothing at all and spent their whole
    # 1500-row budget on senior and mid-level postings.
    if (not role_type_filter or role_type_filter == "all") and not role_types and not search_query:
        try:
            _prefs = json.loads(user_prefs_str)
        except Exception:
            _prefs = {}
        wanted_roles = set()
        for k in (_prefs.get("kinds") or []):
            wanted_roles.update(KIND_ROLE_MAP.get(str(k).strip().lower(), []))
        if wanted_roles:
            conditions.append("LOWER(COALESCE(role_type, 'internship')) = ANY(%s)")
            params.append(sorted(wanted_roles))

    # Cities the user named at onboarding. Without this their whole 1500-row budget went
    # to wherever happened to be scraped last — audited, a student who asked for Bangalore
    # got internships in Singapore and London, while `fields` and `kinds` from the same
    # onboarding form filtered correctly. An inconsistent profile is worse than an
    # ignored one, because the user can't tell which half is working.
    #
    # Remote roles are ORed in rather than excluded: a remote job IS one this user can
    # take, and hard-ANDing the city would hide exactly the roles a location-constrained
    # user benefits from most. That is the trap that made finishOnboard()'s old
    # copy-prefs-into-filters behaviour wrong, and it applies here too.
    #
    # Onboarding *work mode* is deliberately not pushed down: 90.4% of rows carry
    # work_arrangement = 'unspecified', so filtering on it would remove nine eligible
    # roles in ten to enforce a preference the data usually can't speak to.
    if not cities and not search_query:
        try:
            _prefs = json.loads(user_prefs_str)
        except Exception:
            _prefs = {}
        pref_pats = city_like_patterns(_prefs.get("cities") or [])
        if pref_pats:
            conditions.append(
                # location_scope='remote' only, NOT work_arrangement='remote'. Since
                # region-restricted remote now scopes to its region ('Remote - EMEA' ->
                # multiple) while keeping work_arrangement='remote', ORing on the
                # arrangement let exactly the roles that restriction identifies back in —
                # measured, 17 EMEA-only rows reached a San Francisco profile.
                "(location ILIKE ANY(%s)"
                " OR LOWER(COALESCE(location_scope, '')) = 'remote')")
            params.append(pref_pats)

    where_clause = " WHERE " + " AND ".join(conditions)

    cur.execute(
        f"""
        SELECT id, target_id, company, title, url, location, job_id, posted_at, scraped_at, reviewed, applied, role_type, industry_domain, yoe_min, grad_year, tech_stack, education_req, clearance_req, employment_type, certifications, location_scope, work_arrangement, visa_supported, relocation_supported
        FROM jobs
        {where_clause}
        ORDER BY scraped_at DESC
        LIMIT 1500
        """,
        params
    )
    rows = cur.fetchall()

    try:
        user_prefs = json.loads(user_prefs_str)
    except Exception:
        user_prefs = {}

    now_ts = datetime.datetime.now(datetime.timezone.utc)
    jobs = []

    for row in rows:
        (job_id, target_id, company, title, url, location, ats_job_id, posted_at, scraped_at,
         reviewed, applied, rtype_raw, industry_domain, yoe_min, grad_year, tech_stack,
         education_req, clearance_req, employment_type, certifications, loc_scope_col,
         work_arrangement, visa_supported, relocation_supported) = row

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
        }
        suitability = score_job_match(resume_text, title, "", tracks, job_meta, user_prefs)

        scraped_dt = scraped_at if scraped_at.tzinfo else scraped_at.replace(tzinfo=datetime.timezone.utc)
        mins_ago = max(1, int((now_ts - scraped_dt).total_seconds() / 60))

        # Work mode from the stored tagger signal, which reads the description, not from
        # a substring check on the location string. That check produced 99.3% "Onsite" and
        # zero Hybrid across the live feed — it was a default wearing a classification's
        # clothes, and it made the Work-mode filter useless. "Unspecified" is a real answer
        # here for the same reason it is for location: most postings simply don't say.
        mode = {"remote": "Remote", "hybrid": "Hybrid", "on_site": "Onsite"}.get(
            work_arrangement or "", "")
        if not mode:
            loc_lower = (location or "").lower()
            if "remote" in loc_lower:
                mode = "Remote"
            elif "hybrid" in loc_lower:
                mode = "Hybrid"
            else:
                mode = "Unspecified"

        # "New grad" is its own kind, not a flavour of full-time. It is the single most
        # requested filter for this platform's core audience, and collapsing it into
        # "Full time" meant a graduating student had no way to ask for the roles aimed at
        # them — they were mixed in with senior openings.
        # Derived from role_type alone. There used to be an override here —
        # `if "intern" in title.lower(): kind = "Internship"` — a bare substring test that
        # relabelled 969 live rows, among them 233 senior and 151 lead/exec roles:
        # "Internal Audit Manager", "Staff Product Manager, Tax International", "Search
        # International Jobs". It overrode a correctly-classified role_type with a
        # false positive, so the card said Internship while the level said Senior, and the
        # client-side kind filter believed the card.
        #
        # role_type is the single source of truth; EXP_LEVELS already matches intern forms
        # on word boundaries, which is exactly what this override failed to do.
        kind = ROLE_TYPE_KIND.get(r_level, "Full time")
        level = ROLE_TYPE_LABEL.get(r_level, "Mid")
        field = DOMAIN_FIELD_MAP.get(p_domain.lower(), "Software")

        # Only ship fields we actually scraped or reliably derived from the scraped
        # title/location. No fabricated pay, CGPA cutoff, requirement checklist, or
        # "closing soon" urgency — we don't have real data for any of those and guessing
        # them read as bullshit metadata to users.
        jobs.append({
            "id": job_id,
            "role": title,
            "co": company,
            "brand": get_company_brand_color(company),
            "city": location or "Location not specified",
            "mode": mode,
            "match": suitability,
            "mins": mins_ago,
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
            "field": field,
            "_domain": p_domain,
            "_role_level": r_level,
            "_loc_scope": m_loc,
        })

    return jobs


class DashboardHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"

    def get_client_ip(self):
        cf_ip = self.headers.get("CF-Connecting-IP")
        if cf_ip:
            return cf_ip.strip()
        forwarded = self.headers.get("X-Forwarded-For")
        if forwarded:
            return forwarded.split(",")[0].strip()
        return self.client_address[0]

    def risk_gate(self, path: str) -> bool:
        """Score this request and enforce the tier's limits. False = already refused.

        This replaces the flat per-IP rate limit as the gate on /api/*: the budget a
        caller gets is now a function of how the caller looks, so a scraper running
        through a datacentre on a device shared by six accounts is throttled to 20/min
        while an ordinary user keeps the full 120 — where a single global number had to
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

    def resolve_clerk_id(self, claimed_id: str) -> str:
        """Returns the clerk_id this request is actually allowed to act as.

        A valid `Authorization: Bearer <clerk session token>` always wins — its
        cryptographically verified `sub` claim is used, regardless of what `claimed_id`
        says. Without one, `claimed_id` is only trusted when it's the anonymous/guest
        identity ("dev_admin") or when ENABLE_DEV_BYPASS is on (local dev / CI, which
        exercise the API as arbitrary test users without a real Clerk session). In a
        real deployment (ENABLE_DEV_BYPASS off) an unverified claim of a specific user's
        identity is refused — that used to be exactly how one user could read another
        user's profile, résumé-matched jobs, or is_pro status by just knowing/guessing
        their clerk_id."""
        auth_header = self.headers.get("Authorization", "")
        token = auth_header[7:] if auth_header.startswith("Bearer ") else None
        verified = verify_clerk_session_token(token) if token else None
        if verified and verified.get("sub"):
            return verified["sub"]
        if not claimed_id or claimed_id == "dev_admin" or ENABLE_DEV_BYPASS:
            return claimed_id or "dev_admin"
        return "dev_admin"

    def require_admin_auth(self) -> bool:
        """HTTP Basic Auth against ADMIN_EMAIL/ADMIN_PASSWORD_HASH, for /admin and
        /api/admin/*. Sends a 401 + WWW-Authenticate challenge and returns False if the
        request isn't authenticated — callers must return immediately when this is False."""
        auth_header = self.headers.get("Authorization", "")
        if auth_header.startswith("Basic "):
            try:
                decoded = base64.b64decode(auth_header[6:]).decode("utf-8")
                email, _, password = decoded.partition(":")
                if email == ADMIN_EMAIL and hashlib.sha256(password.encode("utf-8")).hexdigest() == ADMIN_PASSWORD_HASH:
                    return True
            except Exception:
                pass
        self.send_response(401)
        self.send_header("WWW-Authenticate", 'Basic realm="Admin"')
        self.send_header("Content-Length", "0")
        self.end_headers()
        return False

    def supports_gzip(self) -> bool:
        accept_encoding = self.headers.get("Accept-Encoding", "")
        return "gzip" in accept_encoding.lower()

    def send_json(self, data, status=200):
        body_bytes = json.dumps(data, ensure_ascii=False).encode("utf-8")
        use_gzip = self.supports_gzip() and len(body_bytes) > 512

        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-cache, no-store, must-revalidate, max-age=0")
        self.send_header("Pragma", "no-cache")
        self.send_header("Expires", "0")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("X-XSS-Protection", "1; mode=block")

        self.send_header("Connection", "close")
        self.close_connection = True

        if use_gzip:
            compressed = gzip.compress(body_bytes)
            self.send_header("Content-Encoding", "gzip")
            self.send_header("Content-Length", str(len(compressed)))
            self.end_headers()
            self.wfile.write(compressed)
        else:
            self.send_header("Content-Length", str(len(body_bytes)))
            self.end_headers()
            self.wfile.write(body_bytes)

    def send_html(self, html: str, status=200):
        body_bytes = html.encode("utf-8")
        use_gzip = self.supports_gzip() and len(body_bytes) > 512

        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-cache, no-store, must-revalidate, max-age=0")
        self.send_header("Pragma", "no-cache")
        self.send_header("Expires", "0")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("X-XSS-Protection", "1; mode=block")
        self.send_header("Connection", "close")
        self.close_connection = True

        if use_gzip:
            compressed = gzip.compress(body_bytes)
            self.send_header("Content-Encoding", "gzip")
            self.send_header("Content-Length", str(len(compressed)))
            self.end_headers()
            self.wfile.write(compressed)
        else:
            self.send_header("Content-Length", str(len(body_bytes)))
            self.end_headers()
            self.wfile.write(body_bytes)

    def send_cors_headers(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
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
                return json.loads(raw.decode("utf-8"))
        except Exception as e:
            log.error(f"Error parsing JSON body: {e}")
        return {}

    def do_HEAD(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-cache, no-store, must-revalidate, max-age=0")
        self.end_headers()

    def do_GET(self):
        client_ip = self.get_client_ip()
        if is_rate_limited(client_ip):
            self.send_json({"error": "Too Many Requests", "message": "Rate limit exceeded. Please wait 60 seconds."}, status=429)
            return

        parsed_path = urllib.parse.urlparse(self.path)
        path = parsed_path.path
        query = urllib.parse.parse_qs(parsed_path.query)

        # The flat limit above still backstops static/template requests; the risk gate
        # only governs the API, which is where the data worth scraping actually is.
        if path.startswith("/api/") and not self.risk_gate(path):
            return

        # 1. Main Unified UI (Landing Page + Onboarding + App)
        if path == "/":
            self.send_html(get_dashboard_html())
            return

        # 2. Admin Market Intelligence Portal UI
        elif path == "/admin":
            if not self.require_admin_auth():
                return
            self.send_html(ADMIN_PORTAL_HTML)
            return

        # 3. Live Stats API (for Landing Page ticker & marquee)
        elif path == "/api/stats/live":
            total_jobs = 92408
            total_targets = 4962
            scraped_24h = 40217
            try:
                if db_pool:
                    conn = db_pool.getconn()
                    with conn.cursor() as cur:
                        cur.execute("SELECT COUNT(*) FROM jobs WHERE is_active = TRUE;")
                        tj = cur.fetchone()[0]
                        if tj > 0: total_jobs = tj
                        cur.execute("SELECT COUNT(DISTINCT company) FROM jobs WHERE is_active = TRUE;")
                        tt = cur.fetchone()[0]
                        if tt > 0: total_targets = tt
                        cur.execute("SELECT COUNT(*) FROM jobs WHERE scraped_at >= NOW() - INTERVAL '24 hours';")
                        s24 = cur.fetchone()[0]
                        if s24 > 0: scraped_24h = s24
                    db_pool.putconn(conn)
            except Exception as e:
                log.warning(f"Error fetching live stats: {e}")

            self.send_json({
                "total_jobs": total_jobs,
                "total_targets": total_targets,
                "scraped_24h": scraped_24h,
                "fresh_jobs": scraped_24h
            })
            return

        # 4. Feedback Ideas API
        elif path == "/api/feedback":
            try:
                ideas = []
                if db_pool:
                    conn = db_pool.getconn()
                    with conn.cursor() as cur:
                        cur.execute("SELECT id, title, description, tag, upvotes, downvotes FROM feedback_ideas ORDER BY (upvotes - downvotes) DESC;")
                        rows = cur.fetchall()
                        ideas = [{
                            "id": r[0], "t": r[1], "d": r[2] or "", "tag": r[3],
                            "up": r[4], "down": r[5], "v": 0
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
                    "preferences": {
                        "status": "Student", "college": "", "branch": "", "cgpa": 7.5,
                        "exp": [0, 3], "skills": [], "fields": [], "cities": [],
                        "modes": [], "kinds": [], "pay": [0, 1000]
                    }
                }
                if db_pool:
                    conn = db_pool.getconn()
                    with conn.cursor() as cur:
                        cur.execute("SELECT id, is_pro, COALESCE(plan_tier, 'free'), referral_code, COALESCE(coins, 0), COALESCE(friends_joined, 0) FROM users WHERE clerk_id = %s;", (clerk_id,))
                        u_row = cur.fetchone()
                        if u_row:
                            user_id, is_pro, plan_tier, ref_code, coins, friends = u_row
                            user_info["is_pro"] = is_pro or ENABLE_DEV_BYPASS
                            user_info["plan_tier"] = plan_tier if not ENABLE_DEV_BYPASS else "pro"
                            user_info["referral_code"] = ref_code or f"ref_{clerk_id[:8]}"
                            user_info["coins"] = coins
                            user_info["friends_joined"] = friends

                            cur.execute("SELECT status, college, branch, cgpa, exp_min, exp_max, skills, fields, cities, modes, kinds, pay_min, pay_max, onboarding_completed, telegram_chat_id, COALESCE(telegram_enabled, FALSE) FROM user_preferences WHERE user_id = %s;", (user_id,))
                            p_row = cur.fetchone()
                            if p_row:
                                status, college, branch, cgpa, exp_min, exp_max, skills, fields, cities, modes, kinds, pay_min, pay_max, ob_done, tg_chat, tg_on = p_row
                                user_info["onboarding_completed"] = bool(ob_done)
                                user_info["preferences"] = {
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
                                    "pay": [pay_min or 0, pay_max or 1000]
                                }
                                user_info["telegram"] = {"chat_id": tg_chat or "", "enabled": bool(tg_on)}
                    db_pool.putconn(conn)
                self.send_json(user_info)
            except Exception as e:
                self.send_json({"error": str(e)}, 500)
            return

        # 6. Supported Domains API
        elif path == "/api/domains":
            # "fields" is the UI's chip vocabulary — served from the same map the feed
            # labels jobs with, so a new domain can't produce a label the filter panel
            # has no chip for (which would make those jobs unreachable by filtering).
            self.send_json({"domains": get_all_supported_domains(), "fields": UI_FIELD_LABELS,
                            "kinds": UI_KIND_LABELS, "levels": UI_LEVEL_LABELS,
                            "locations": _live_location_options()})
            return

        # 7. Jobs Feed API
        elif path == "/api/jobs":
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
            sort_by = query.get("sort_by", ["fresh"])[0].lower()
            user_clerk_id = self.resolve_clerk_id(query.get("clerk_id", ["dev_admin"])[0])
            user_prefs_str = query.get("user_prefs", ["{}"])[0]

            is_pro_access = ENABLE_DEV_BYPASS
            resume_text = ""
            try:
                conn = db_pool.getconn() if db_pool else None
                if conn:
                    with conn.cursor() as cur:
                        cur.execute("SELECT is_pro, resume_text FROM users WHERE clerk_id = %s;", (user_clerk_id,))
                        u_row = cur.fetchone()
                        if u_row:
                            if u_row[0]: is_pro_access = True
                            resume_text = u_row[1] or ""

                        # The expensive part of this endpoint is scoring every active job
                        # against the user's résumé/prefs (TF-IDF over up to 1500 rows).
                        # That score only changes when the résumé or prefs change, so cache
                        # the scored-but-not-yet-filtered list per (user, résumé, prefs) for
                        # a short TTL — cheap domain/role/location filtering and sorting still
                        # run fresh on every request. Skipped for text search, which narrows
                        # the underlying row set itself.
                        scored_jobs = None
                        cache_key = None
                        if not search_query:
                            # Filters are part of the SQL now, so they're part of the identity
                            # of the cached result — leaving them out of the key would serve a
                            # domain-filtered list to an unfiltered request and vice versa.
                            cache_key = "jobs_scored:" + hashlib.sha1(
                                f"{user_clerk_id}:{resume_text}:{user_prefs_str}:{domain_filter}:{role_type_filter}:{location_scope}:{work_mode}:{visa_required}:{sorted(set(sel_domains))}:{sorted(set(sel_role_types))}:{sorted(set(sel_scopes))}:{sorted(set(sel_cities))}".encode("utf-8")
                            ).hexdigest()
                            scored_jobs = get_cached_response(cache_key, ttl_seconds=20)

                        if scored_jobs is None:
                            scored_jobs = build_scored_jobs(
                                cur, search_query, resume_text, user_prefs_str,
                                domain_filter, role_type_filter, location_scope,
                                work_mode, visa_required,
                                domains=sel_domains, role_types=sel_role_types,
                                location_scopes=sel_scopes, cities=sel_cities,
                            )
                            if cache_key:
                                set_cached_response(cache_key, scored_jobs, ttl_seconds=20)

                        jobs = []
                        for j in scored_jobs:
                            # domain / role_type / location_scope are all applied in SQL above.
                            # New dict, never mutate the cached one — it's shared across requests.
                            jobs.append({k: v for k, v in j.items() if not k.startswith("_")})

                        # Sort (no "pay" option — pay is fabricated data we don't have, see above)
                        if sort_by == "match":
                            # Score first, then interleave companies *within* a tie band.
                            # Scores tie in bulk for un-onboarded users (every job scores
                            # the same neutral baseline against an empty profile), and a
                            # single company that happened to be scraped in one batch then
                            # took every visible slot — 20/20 of the first page from one
                            # employer. Ranking by (score, Nth-posting-from-this-company)
                            # never reorders across scores, it only decides who goes first
                            # among equals.
                            jobs.sort(key=lambda x: (-x["match"], x["mins"]))
                            company_seen = {}
                            ranked = []
                            for j in jobs:
                                n = company_seen.get(j["co"], 0)
                                company_seen[j["co"]] = n + 1
                                ranked.append((-j["match"], n, j["mins"], j))
                            ranked.sort(key=lambda t: t[:3])
                            jobs = [t[3] for t in ranked]
                        else:
                            jobs.sort(key=lambda x: x["mins"])

                        total_eligible = len(jobs)
                        paywall_triggered = False
                        if not is_pro_access and total_eligible > 8:
                            paywall_triggered = True

                        self.send_json({
                            "jobs": jobs,
                            "total_count": total_eligible,
                            "is_pro": is_pro_access,
                            "paywall_triggered": paywall_triggered
                        })
                    db_pool.putconn(conn)
                else:
                    self.send_json({"jobs": [], "total_count": 0, "is_pro": is_pro_access, "paywall_triggered": False})
            except Exception as e:
                log.error(f"Database error in GET /api/jobs: {e}")
                self.send_json({"error": str(e)}, 500)
            return

        # 8. Referral Contacts & Cold DM Finder API
        elif path.startswith("/api/job/") and path.endswith("/referral-contacts"):
            parts = path.split("/")
            if len(parts) >= 5:
                job_db_id = parts[3]
                try:
                    conn = db_pool.getconn() if db_pool else None
                    if conn:
                        with conn.cursor() as cur:
                            cur.execute("SELECT company, title, location, industry_domain FROM jobs WHERE id = %s;", (job_db_id,))
                            row = cur.fetchone()
                            if row:
                                company, title, location, domain = row
                                from referral_finder import get_referral_contacts_for_job
                                data = get_referral_contacts_for_job(company, title, location or "", domain or "tech")
                                self.send_json({"success": True, "referral_data": data})
                            else:
                                self.send_json({"error": "Job not found"}, 404)
                        db_pool.putconn(conn)
                except Exception as e:
                    self.send_json({"error": str(e)}, 500)
            return

        # 9. B2B Organization Hiring Intelligence API (Clerk Organizations)
        elif path == "/api/org/hiring-intel":
            org_id = query.get("org_id", ["org_default"])[0]
            try:
                # Every field here is either a direct count/aggregate over real scraped
                # rows, or explicitly omitted (null) when there isn't enough data to
                # compute it honestly — no hardcoded placeholder numbers or permanently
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

                        # Avg time-to-fill: real proxy from actual scrape timestamps — how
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
                        # (Greenhouse/Lever/Ashby/...) lives — join it in Python since it's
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
                self.send_json(intel_data)
            except Exception as e:
                self.send_json({"error": str(e)}, 500)
            return

        # 10. Launch Week PPP Pricing API
        elif path == "/api/pricing/ppp":
            # No GeoIP lookup wired up yet — accepts client-detected signals as query
            # params (Intl timezone / navigator.language) and defaults to India, since
            # that's this platform's primary market. See verify_ppp_eligibility().
            country = query.get("country", ["IN"])[0]
            tz = query.get("timezone", ["Asia/Kolkata"])[0]
            lang = query.get("language", ["en-IN"])[0]
            card_bin_country = query.get("card_bin_country", [None])[0]
            self.send_json(verify_ppp_eligibility(country, tz, lang, card_bin_country))
            return

        # 11. Admin: Registered Users List (backs the /admin portal's user table)
        elif path == "/api/admin/users":
            if not self.require_admin_auth():
                return
            try:
                conn = db_pool.getconn() if db_pool else None
                if conn:
                    with conn.cursor() as cur:
                        cur.execute("""
                            SELECT id, email, name, clerk_id, COALESCE(plan_tier, 'free'), COALESCE(is_suspended, FALSE)
                            FROM users ORDER BY id DESC LIMIT 500;
                        """)
                        users = [
                            {"id": r[0], "email": r[1], "name": r[2], "clerk_id": r[3], "plan_tier": r[4], "is_suspended": r[5]}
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

        # 12. Admin: Risk review queue — what the scoring actually flagged, and the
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
            self.send_json({"error": "Endpoint not found"}, 404)

    def do_POST(self):
        client_ip = self.get_client_ip()
        if is_rate_limited(client_ip, MAX_SENSITIVE_PER_MINUTE):
            self.send_json({"error": "Too Many Requests", "message": "Rate limit exceeded. Please wait 60 seconds."}, status=429)
            return

        parsed_path = urllib.parse.urlparse(self.path)
        path = parsed_path.path
        body = self.parse_body_json()

        # Clerk's webhook is signed and comes from Clerk's own IPs, not the user's — it
        # must not be scored against the caller's risk profile or it would be throttled
        # on someone else's behaviour.
        if path != "/api/webhooks/clerk" and not self.risk_gate(path):
            return

        # 1. Onboarding Completion API
        if path == "/api/user/onboarding":
            clerk_id = self.resolve_clerk_id(body.get("clerk_id", "dev_admin"))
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

            try:
                if db_pool:
                    conn = db_pool.getconn()
                    with conn.cursor() as cur:
                        import uuid
                        # Try to get existing user first to not overwrite their existing code
                        cur.execute("SELECT id, referral_code FROM users WHERE clerk_id = %s", (clerk_id,))
                        existing = cur.fetchone()
                        ref_code = existing[1] if existing and existing[1] else f"ref_{uuid.uuid4().hex[:8]}"

                        referred_by = body.get("referred_by_code", "").strip()
                        if referred_by and not existing:
                            # Verify if referral code is valid
                            cur.execute("SELECT id FROM users WHERE referral_code = %s", (referred_by,))
                            referrer = cur.fetchone()
                            if referrer:
                                # Reward the referrer
                                cur.execute("UPDATE users SET coins = coins + 500, friends_joined = friends_joined + 1 WHERE id = %s", (referrer[0],))
                            else:
                                referred_by = None
                        else:
                            referred_by = None

                        cur.execute(
                            """
                            INSERT INTO users (clerk_id, email, name, is_pro, referral_code, referred_by_code)
                            VALUES (%s, %s, %s, %s, %s, %s)
                            ON CONFLICT (clerk_id) DO UPDATE SET 
                                email = COALESCE(EXCLUDED.email, users.email),
                                name = COALESCE(EXCLUDED.name, users.name),
                                referred_by_code = COALESCE(users.referred_by_code, EXCLUDED.referred_by_code)
                            RETURNING id, is_pro, referral_code;
                            """,
                            (clerk_id, body.get("email", "dev@local"), body.get("name", "User"), ENABLE_DEV_BYPASS, ref_code, referred_by)
                        )
                        user_id, is_pro, u_ref_code = cur.fetchone()

                        cur.execute(
                            """
                            INSERT INTO user_preferences (
                                user_id, status, college, branch, cgpa, exp_min, exp_max,
                                skills, fields, cities, modes, kinds, pay_min, pay_max, onboarding_completed
                            )
                            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, TRUE)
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
                                pay_min = EXCLUDED.pay_min,
                                pay_max = EXCLUDED.pay_max,
                                onboarding_completed = TRUE;
                            """,
                            (user_id, status_val, college, branch, cgpa, exp[0] if len(exp)>0 else 0, exp[1] if len(exp)>1 else 3,
                             skills, fields, cities, modes, kinds, pay[0] if len(pay)>0 else 0, pay[1] if len(pay)>1 else 1000)
                        )
                        conn.commit()
                    db_pool.putconn(conn)
                self.send_json({"success": True, "message": "Onboarding completed successfully"})
            except Exception as e:
                log.error(f"Error in /api/user/onboarding: {e}")
                self.send_json({"error": str(e)}, 500)
            return

        # 2. User Profile Sync API
        elif path == "/api/user/profile":
            clerk_id = self.resolve_clerk_id(body.get("clerk_id", "dev_admin"))
            email = body.get("email", "dev@local")
            name = body.get("name", "Developer Admin")
            resume_text = body.get("resume_text", "")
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
        # "instant Telegram alerts" as a paid benefit — but there was no route and no UI,
        # so the columns were never populated and the promise was unkeepable.
        elif path == "/api/user/telegram":
            clerk_id = self.resolve_clerk_id(body.get("clerk_id", "dev_admin"))
            chat_id = str(body.get("chat_id", "")).strip()
            enabled = bool(body.get("enabled", bool(chat_id)))
            send_test = bool(body.get("send_test", False))
            if enabled and not chat_id:
                self.send_json({"error": "A Telegram chat ID is required to enable alerts."}, 400)
                return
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
                if send_test and chat_id:
                    # Confirming delivery here is the whole point — a chat ID that silently
                    # doesn't work is worse than none, because the user stops checking.
                    import asyncio as _asyncio
                    from telegram_bot import send_user_test_notification
                    try:
                        test_sent = _asyncio.run(send_user_test_notification(chat_id))
                    except Exception as te:
                        log.warning(f"Telegram test send failed for {clerk_id}: {te}")
                        test_sent = False
                self.send_json({"success": True, "enabled": enabled, "test_sent": test_sent})
            except Exception as e:
                log.error(f"Error in /api/user/telegram: {e}")
                self.send_json({"error": str(e)}, 500)
            return

        # 3. Feedback Creation API
        elif path == "/api/feedback":
            title = body.get("title", "").strip()
            description = body.get("description", "").strip()
            tag = body.get("tag", "Feature request")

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
            idea_id = body.get("id")
            direction = body.get("direction", "up") # 'up' or 'down'

            try:
                if db_pool:
                    conn = db_pool.getconn()
                    with conn.cursor() as cur:
                        if direction == "up":
                            cur.execute("UPDATE feedback_ideas SET upvotes = upvotes + 1 WHERE id = %s;", (idea_id,))
                        else:
                            cur.execute("UPDATE feedback_ideas SET downvotes = downvotes + 1 WHERE id = %s;", (idea_id,))
                        conn.commit()
                    db_pool.putconn(conn)
                self.send_json({"success": True})
            except Exception as e:
                self.send_json({"error": str(e)}, 500)
            return

        # 5. Dev Bypass Pro
        elif path == "/api/dev/bypass-pro":
            # This grants is_pro to any clerk_id with no verification at all — that's the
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

        # 6. Admin: Manage User (suspend/unsuspend/warn/tier/appeal/delete — see security_engine.admin_manage_user)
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
                    self.send_json(result, 200 if result.get("success") else 500)
                else:
                    self.send_json({"error": "Database unavailable"}, 500)
            except Exception as e:
                self.send_json({"error": str(e)}, 500)
            return

        # 7. Clerk Billing Webhook — the only thing that keeps users.is_pro/plan_tier in
        # sync with what a user actually paid for in Clerk. Without this, upgrading in
        # Clerk's checkout has zero effect on the platform (real bug, real money).
        elif path == "/api/security/device":
            # The browser posts its fingerprint components once per page load; the server
            # derives the id so the hashing algorithm can change without shipping new JS,
            # and so a client can't invent an id that collides with someone else's.
            #
            # A caller can of course lie about the components — but a rotating liar never
            # accumulates a device history, and "hardware first seen today" is itself one
            # of the signals, so evasion costs score rather than saving it.
            clerk_id = self.resolve_clerk_id(body.get("clerk_id", "dev_admin"))
            comps = body.get("components") or {}
            device_id = risk_engine.stable_device_id(comps)
            if not device_id:
                self.send_json({"error": "no usable fingerprint components"}, 400)
                return
            try:
                if db_pool and clerk_id != "dev_admin":
                    conn = db_pool.getconn()
                    try:
                        risk_engine.touch_device(
                            conn, clerk_id, device_id,
                            risk_engine.volatile_signature(comps),
                            self.get_client_ip(), _ASN_CACHE.get(self.get_client_ip(), ""))
                    finally:
                        db_pool.putconn(conn)
                self.send_json({"device_id": device_id,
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

        elif path == "/api/webhooks/clerk":
            evt = verify_clerk_webhook(getattr(self, "_raw_body", b""), self.headers)
            if evt is None:
                self.send_json({"error": "Verification failed"}, 400)
                return
            try:
                evt_type = evt.get("type", "")
                data = evt.get("data", {})
                if evt_type in ("subscription.created", "subscription.updated", "subscription.active"):
                    payer = data.get("payer") or {}
                    clerk_id = payer.get("user_id")
                    items = data.get("items") or []
                    plan_slug = items[0].get("plan", {}).get("slug") if items else None
                    # Org (B2B) subscriptions aren't modeled in `users` yet — no orgs table
                    # exists to hold them. Skip rather than guess; add when B2B billing ships.
                    if clerk_id and plan_slug:
                        is_pro = plan_slug not in ("free_user", "free")
                        if db_pool:
                            conn = db_pool.getconn()
                            with conn.cursor() as cur:
                                cur.execute(
                                    """
                                    INSERT INTO users (clerk_id, email, name, is_pro, plan_tier)
                                    VALUES (%s, %s, 'User', %s, %s)
                                    ON CONFLICT (clerk_id) DO UPDATE SET is_pro = EXCLUDED.is_pro, plan_tier = EXCLUDED.plan_tier;
                                    """,
                                    (clerk_id, payer.get("email", "dev@local"), is_pro, plan_slug)
                                )
                                conn.commit()
                            db_pool.putconn(conn)
                            log.info(f"Clerk webhook: {clerk_id} -> plan_tier={plan_slug} is_pro={is_pro}")
                elif evt_type == "user.created":
                    # The authoritative half of the signup gate. /api/security/signup-check
                    # gives the browser an answer before it shows Clerk's form, but that
                    # check runs on the client's side of the wire and is bypassable; this
                    # one runs on a signed event Clerk sends us directly.
                    #
                    # Clerk owns account creation, so we can't refuse it — we suspend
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
                elif evt_type == "subscriptionItem.canceled":
                    # Item events carry the item itself, not the parent subscription — no
                    # items[] array here, payer/plan are top-level fields on `data`.
                    payer = data.get("payer") or {}
                    clerk_id = payer.get("user_id")
                    if clerk_id and db_pool:
                        conn = db_pool.getconn()
                        with conn.cursor() as cur:
                            cur.execute(
                                "UPDATE users SET is_pro = FALSE, plan_tier = 'free' WHERE clerk_id = %s;",
                                (clerk_id,)
                            )
                            conn.commit()
                        db_pool.putconn(conn)
                        log.info(f"Clerk webhook: {clerk_id} -> canceled, downgraded to free")
                # Other events (pastDue, payment attempts, trial-ending, etc.) aren't acted
                # on yet — add a branch here when a concrete behavior is needed for one.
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
ADMIN_PORTAL_HTML = """<!DOCTYPE html>
<html lang="en" data-theme="dark">
<head>
  <meta charset="UTF-8">
  <title>MarketIntel PRO - Administrator Portal</title>
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500&display=swap" rel="stylesheet">
  <style>
    :root {
      --bg-page: #09090b; --bg-card: #18181b; --bg-nav: rgba(9, 9, 11, 0.75); --bg-input: #27272a;
      --text-main: #fafafa; --text-muted: #a1a1aa; --accent: #ffffff; --border-subtle: rgba(255, 255, 255, 0.1);
    }
    * { box-sizing: border-box; margin: 0; padding: 0; }
    body { font-family: 'Inter', sans-serif; background: var(--bg-page); color: var(--text-main); padding: 2rem; }
    .nav { display: flex; justify-content: space-between; align-items: center; border-bottom: 1px solid var(--border-subtle); padding-bottom: 1rem; margin-bottom: 2rem; }
    .card { background: var(--bg-card); border: 1px solid var(--border-subtle); border-radius: 12px; padding: 1.5rem; margin-bottom: 1.5rem; }
    table { width: 100%; border-collapse: collapse; margin-top: 1rem; }
    th, td { text-align: left; padding: 0.75rem 1rem; border-bottom: 1px solid var(--border-subtle); font-size: 0.85rem; }
    th { color: var(--text-muted); font-weight: 500; }
    .btn { padding: 0.4rem 0.8rem; border-radius: 6px; border: 1px solid var(--border-subtle); background: var(--bg-input); color: var(--text-main); cursor: pointer; font-size: 0.8rem; }
  </style>
</head>
<body>
  <div class="nav">
    <h2 style="font-weight: 600;">MarketIntel Administrator Console</h2>
    <a href="/" class="btn" style="text-decoration:none;">Back to Live Feed ↗</a>
  </div>
  <div class="card">
    <h3 style="margin-bottom: 0.5rem;">Registered Users &amp; Subscriptions</h3>
    <div id="users-table-container">Loading admin user metrics...</div>
  </div>
  <div class="card">
    <h3 style="margin-bottom: 0.25rem;">Abuse Risk Review</h3>
    <p style="color:var(--text-muted); font-size:0.8rem;">
      Scored requests from the last 7 days. Nothing here bans anyone on its own &mdash;
      denying an identifier is a decision you take below.
    </p>
    <div id="risk-container">Loading risk signals...</div>
  </div>
  <script>
    const TIER_COLOR = {allow:'#71717a', monitor:'#a1a1aa', verify:'#f59e0b',
                        restrict:'#fb923c', block:'#ef4444'};

    async function riskAction(action, kind, identifier) {
      const reason = action === 'deny'
        ? prompt('Reason for denying this ' + kind + '? (90 days; enter 0 days below for permanent)')
        : 'cleared by admin';
      if (action === 'deny' && reason === null) return;
      const days = action === 'deny' ? Number(prompt('Days to deny (0 = permanent)', '90')) : 0;
      await fetch('/api/admin/risk-action', {
        method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({action, kind, identifier, reason, days})
      });
      loadRisk();
    }

    async function loadRisk() {
      const el = document.getElementById('risk-container');
      try {
        const d = await (await fetch('/api/admin/risk')).json();
        let html = '';

        html += '<h4 style="margin-top:1rem;">Flagged requests</h4>';
        if (!(d.events || []).length) {
          html += '<p style="color:var(--text-muted); font-size:0.85rem;">Nothing scored above the log threshold.</p>';
        } else {
          html += '<table><thead><tr><th>Score</th><th>Tier</th><th>Account</th><th>IP</th><th>Signals</th><th>When</th><th></th></tr></thead><tbody>';
          d.events.forEach(e => {
            const sig = (e.reasons || []).map(r => r.signal + ' +' + r.points).join(', ');
            html += `<tr>
              <td style="font-variant-numeric:tabular-nums;"><b>${e.score}</b></td>
              <td><span style="color:${TIER_COLOR[e.tier] || 'inherit'};">${e.tier}</span></td>
              <td><code>${e.clerk_id || '-'}</code></td>
              <td><code>${e.ip || '-'}</code></td>
              <td style="color:var(--text-muted); font-size:0.75rem;">${sig}</td>
              <td style="color:var(--text-muted); font-size:0.75rem;">${(e.at || '').replace('T', ' ').slice(0, 16)}</td>
              <td>${e.device_id ? `<button class="btn" onclick="riskAction('deny','device','${e.device_id}')">Deny device</button>` : ''}</td>
            </tr>`;
          });
          html += '</tbody></table>';
        }

        html += '<h4 style="margin-top:1.5rem;">Accounts sharing one device</h4>';
        if (!(d.shared_devices || []).length) {
          html += '<p style="color:var(--text-muted); font-size:0.85rem;">No shared hardware seen.</p>';
        } else {
          html += '<table><thead><tr><th>Device</th><th>Accounts</th><th>Clerk IDs</th><th>Last seen</th><th></th></tr></thead><tbody>';
          d.shared_devices.forEach(s => {
            html += `<tr><td><code>${s.device_id.slice(0,12)}…</code></td>
              <td style="font-variant-numeric:tabular-nums;"><b>${s.accounts}</b></td>
              <td style="color:var(--text-muted); font-size:0.75rem;">${(s.clerk_ids || []).join(', ')}</td>
              <td style="color:var(--text-muted); font-size:0.75rem;">${(s.last_seen || '').replace('T', ' ').slice(0, 16)}</td>
              <td><button class="btn" onclick="riskAction('deny','device','${s.device_id}')">Deny device</button></td></tr>`;
          });
          html += '</tbody></table>';
        }

        html += '<h4 style="margin-top:1.5rem;">Deny registry</h4>';
        if (!(d.denylist || []).length) {
          html += '<p style="color:var(--text-muted); font-size:0.85rem;">Empty.</p>';
        } else {
          html += '<table><thead><tr><th>Kind</th><th>Identifier</th><th>Reason</th><th>Expires</th><th></th></tr></thead><tbody>';
          d.denylist.forEach(r => {
            html += `<tr><td>${r.kind}</td>
              <td><code>${(r.identifier || '').slice(0, 16)}…</code></td>
              <td style="color:var(--text-muted); font-size:0.75rem;">${r.reason || ''}</td>
              <td style="font-size:0.75rem;">${r.expires_at ? r.expires_at.slice(0, 10) : 'permanent'}</td>
              <td><button class="btn" onclick="riskAction('clear','${r.kind}','${r.identifier}')">Clear</button></td></tr>`;
          });
          html += '</tbody></table>';
        }
        el.innerHTML = html;
      } catch (e) {
        el.innerHTML = '<p style="color:#ef4444;">Error loading risk signals.</p>';
      }
    }

    async function loadAdminUsers() {
      try {
        const res = await fetch('/api/admin/users');
        const data = await res.json();
        const users = data.users || [];
        if (!users.length) {
          document.getElementById('users-table-container').innerHTML = '<p style="color:var(--text-muted); font-size:0.9rem;">No registered users yet.</p>';
          return;
        }
        let html = '<table><thead><tr><th>ID</th><th>Email / Name</th><th>Clerk ID</th><th>Plan Tier</th><th>Status</th></tr></thead><tbody>';
        users.forEach(u => {
          html += `<tr>
            <td>${u.id}</td>
            <td><b>${u.email}</b><br><span style="color:var(--text-muted); font-size:0.75rem;">${u.name || ''}</span></td>
            <td><code>${u.clerk_id}</code></td>
            <td><span style="padding:2px 8px; border-radius:12px; background:rgba(255,255,255,0.1); font-size:0.75rem;">${u.plan_tier}</span></td>
            <td>${u.is_suspended ? '<span style="color:#ef4444;">Suspended</span>' : '<span style="color:#10b981;">Active</span>'}</td>
          </tr>`;
        });
        html += '</tbody></table>';
        document.getElementById('users-table-container').innerHTML = html;
      } catch(e) {
        document.getElementById('users-table-container').innerHTML = '<p style="color:#ef4444;">Error loading users.</p>';
      }
    }
    loadAdminUsers();
    loadRisk();
  </script>
</body>
</html>
"""

def run_server(port=8050):
    server_address = ("", port)
    httpd = ThreadingHTTPServer(server_address, DashboardHandler)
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
    run_server(port=port)
