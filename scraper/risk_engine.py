"""Composite abuse-risk scoring for an IP-sensitive subscription data platform.

## Why this exists

The value here is an aggregated job index that costs real money to build. The abuse that
actually hurts is not "someone guessed a password" — it is:

  * **account sharing** — one subscription serving a team or a Telegram group;
  * **scraping the aggregator** — a competitor pulling the whole index through a paid
    account, which is the single most expensive failure mode for a data business;
  * **serial free-tier / trial farming** — churning signups to stay inside free limits;
  * **payment fraud** — stolen cards, and chargebacks after extracting the data;
  * **PPP arbitrage** — a VPN to buy the India price from a high-income country.

`security_engine.enforce_device_session_limit` addressed the first of those with a blunt
rule: a third device permanently suspends the account. That is both too harsh (a new
laptop suspends a paying customer with no recourse) and too weak (changing a User-Agent
produces a brand-new fingerprint, so the limit is trivially evaded). Everything here
replaces that binary with a graded judgement.

## Design

Each signal returns points and a human-readable reason. Points sum to a 0-100 score which
maps to an **action tier**, so the response is proportionate:

    ALLOW      < 25   nothing
    MONITOR    < 50   log, no user-visible change
    VERIFY     < 70   step-up: email code, then phone/captcha
    RESTRICT   < 85   keep read access, cut rate limits, block bulk/export
    BLOCK     >= 85   refuse the request; signup goes to the deny registry

Two properties are deliberate:

**No single signal can block on its own.** Every individual weight is below the BLOCK
threshold. A blocked account has to look wrong in several independent ways at once, which
is what keeps a travelling user or a shared office NAT from being locked out.

**Nothing is permanent without a human.** Scores decay, and the deny registry stores an
expiry. The old code wrote `is_suspended = TRUE` with no path back.

## Fingerprinting

`stable_device_id` hashes only components that survive a browser update or a font
install — platform, GPU renderer, CPU cores, device memory, screen geometry, colour depth.
The volatile parts (full UA string, timezone, language, canvas noise) are kept separately
and compared with a similarity ratio, so an evader has to change hardware, not a header.
"""
from __future__ import annotations

import hashlib
import ipaddress
import json
import logging
import os
import re
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

log = logging.getLogger("job_scraper.risk")

# --------------------------------------------------------------------------------------
# Tiers
# --------------------------------------------------------------------------------------
ALLOW, MONITOR, VERIFY, RESTRICT, BLOCK = "allow", "monitor", "verify", "restrict", "block"

TIER_THRESHOLDS = ((85, BLOCK), (70, RESTRICT), (50, VERIFY), (25, MONITOR), (0, ALLOW))

# Every weight sits below the BLOCK threshold on purpose: blocking requires corroboration
# from independent signals, never one bad reading.
W = {
    "device_shared_accounts": 22,   # same hardware seen under several accounts
    "device_new_on_paid": 8,
    # 25 exactly, so a hosting IP on its own lands in MONITOR rather than ALLOW. Nothing
    # changes for the user — MONITOR and ALLOW have identical limits — but the request
    # gets written to the risk log, and "API traffic from AWS" is precisely the thing
    # worth having a record of when a scrape is later discovered.
    "ip_datacenter": 25,

    "ip_tor": 30,
    "ip_shared_accounts": 18,
    "ip_country_mismatch": 12,      # IP country vs browser timezone/locale
    "ip_velocity": 15,              # many distinct IPs in a short window
    "payment_bin_mismatch": 18,     # card country vs claimed PPP country
    "payment_many_cards": 14,
    "payment_card_on_banned": 35,
    "payment_chargeback": 30,
    "behaviour_scrape_rate": 25,    # request pattern reads as automation, not browsing
    "behaviour_no_ui": 12,
    "behaviour_sequential": 15,
    # Weighted close to device-sharing rather than treated as a mild oddity, because a
    # throwaway inbox specifically defeats the cheap remedy: VERIFY's step-up mails a
    # code, and the code lands in the disposable inbox. A signal that neutralises the
    # tier below BLOCK has to push harder toward BLOCK.
    "account_disposable_email": 22,

    "account_fresh_high_volume": 18,
    "history_prior_violation": 25,
    "history_denylisted": 40,
}

# --------------------------------------------------------------------------------------
# Fingerprinting
# --------------------------------------------------------------------------------------
# Components that do not change when the browser updates, a font is installed, or the user
# travels. Anything volatile is compared fuzzily instead of hashed.
STABLE_COMPONENTS = ("platform", "gpu_renderer", "cpu_cores", "device_memory",
                     "screen_width", "screen_height", "color_depth")
VOLATILE_COMPONENTS = ("user_agent", "timezone", "language", "canvas_hash",
                       "audio_hash", "fonts_hash")


def stable_device_id(components: Dict[str, Any]) -> str:
    """Hardware-ish identity that survives a browser update.

    The previous fingerprint hashed the full User-Agent, so a Chrome auto-update produced a
    "new device" and burned one of the account's two device slots. Worse, it made evasion a
    one-line header change.
    """
    parts = [str(components.get(k, "")).strip().lower() for k in STABLE_COMPONENTS]
    if not any(parts):
        return ""
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()


def volatile_signature(components: Dict[str, Any]) -> Dict[str, str]:
    return {k: str(components.get(k, "")).strip().lower() for k in VOLATILE_COMPONENTS}


def device_similarity(a: Dict[str, str], b: Dict[str, str]) -> float:
    """Fraction of volatile components that agree. Used to tell 'same person, updated
    browser' from 'different person on identical hardware'."""
    keys = [k for k in VOLATILE_COMPONENTS if a.get(k) or b.get(k)]
    if not keys:
        return 0.0
    same = sum(1 for k in keys if a.get(k) and a.get(k) == b.get(k))
    return same / len(keys)


# --------------------------------------------------------------------------------------
# IP classification
# --------------------------------------------------------------------------------------
# Substrings that identify a hosting provider / VPN exit rather than a consumer ISP.
# A real job seeker browses from a residential or mobile network.
_DATACENTER_ORG = re.compile(
    r"amazon|aws|google cloud|gcp|microsoft azure|azure|digitalocean|linode|vultr|hetzner|"
    r"ovh|scaleway|contabo|oracle cloud|alibaba|tencent cloud|leaseweb|choopa|"
    r"m247|datacamp|nordvpn|expressvpn|surfshark|private internet|mullvad|proton|"
    r"cyberghost|ipvanish|purevpn|hostinger|godaddy|namecheap|colocation|datacenter|"
    r"data center|hosting|server", re.I)

_DISPOSABLE_EMAIL = re.compile(
    r"@(?:mailinator|guerrillamail|10minutemail|tempmail|throwaway|yopmail|trashmail|"
    r"getnada|dispostable|maildrop|fakeinbox|sharklasers|temp-mail|mohmal|emailondeck|"
    r"burnermail|mintemail|spamgourmet|mytemp|discard)\.", re.I)

# Rough timezone -> expected country, for spotting a VPN whose exit country disagrees with
# the browser's own clock. Deliberately coarse: only obvious contradictions should fire.
_TZ_COUNTRY = {
    "america/": {"US", "CA", "MX", "BR", "AR", "CL", "CO", "PE"},
    "europe/london": {"GB", "IE"},
    "europe/dublin": {"IE"},
    "europe/berlin": {"DE"},
    "europe/paris": {"FR"},
    "europe/madrid": {"ES"},
    "europe/rome": {"IT"},
    "europe/amsterdam": {"NL"},
    "europe/stockholm": {"SE"},
    "asia/kolkata": {"IN"},
    "asia/calcutta": {"IN"},
    "asia/singapore": {"SG"},
    "asia/tokyo": {"JP"},
    "asia/seoul": {"KR"},
    "asia/shanghai": {"CN"},
    "australia/": {"AU"},
}


def classify_ip(ip: str, asn_org: str = "") -> Dict[str, Any]:
    """What kind of network is this, from the address itself plus an optional ASN name."""
    out = {"ip": ip, "private": False, "datacenter": False, "tor": False, "valid": False}
    try:
        addr = ipaddress.ip_address(ip)
        out["valid"] = True
        out["private"] = addr.is_private or addr.is_loopback or addr.is_link_local
    except Exception:
        return out
    if asn_org:
        out["datacenter"] = bool(_DATACENTER_ORG.search(asn_org))
        out["tor"] = "tor exit" in asn_org.lower() or "torservers" in asn_org.lower()
    return out


def ip_subnet_key(ip: str) -> str:
    """/24 for IPv4, /48 for IPv6 — the granularity abuse actually moves within.

    Keying the deny registry on a single address is useless against a rotating pool and
    unfair on CGNAT; the enclosing block is the useful unit.
    """
    try:
        addr = ipaddress.ip_address(ip)
        if addr.version == 4:
            return str(ipaddress.ip_network(f"{ip}/24", strict=False))
        return str(ipaddress.ip_network(f"{ip}/48", strict=False))
    except Exception:
        return ""


def timezone_country_conflict(ip_country: str, timezone: str) -> bool:
    """True when the browser clock cannot plausibly belong to the IP's country."""
    if not ip_country or not timezone:
        return False
    tz = timezone.strip().lower()
    for prefix, countries in _TZ_COUNTRY.items():
        if tz.startswith(prefix) or tz == prefix.rstrip("/"):
            return ip_country.upper() not in countries
    return False


# --------------------------------------------------------------------------------------
# Signals
# --------------------------------------------------------------------------------------
@dataclass
class RiskContext:
    """Everything the scorer is allowed to look at. Populated by the caller so this module
    stays free of DB and HTTP concerns and is trivially testable."""
    ip: str = ""
    ip_country: str = ""
    asn_org: str = ""
    device_components: Dict[str, Any] = field(default_factory=dict)
    timezone: str = ""
    language: str = ""
    email: str = ""
    account_age_days: float = 999.0
    is_paid: bool = False

    # counts the caller looks up
    accounts_on_device: int = 1
    accounts_on_ip_subnet: int = 1
    distinct_ips_24h: int = 1
    distinct_cards: int = 0
    card_country: str = ""
    card_seen_on_banned_account: bool = False
    chargeback_count: int = 0
    prior_violations: int = 0
    denylisted: bool = False

    # request-behaviour window
    requests_last_minute: int = 0
    requests_last_hour: int = 0
    ui_events_last_hour: int = 0
    sequential_id_access: bool = False


@dataclass
class RiskAssessment:
    score: int
    tier: str
    reasons: List[Tuple[str, int, str]]      # (signal, points, explanation)
    limits: Dict[str, Any]

    def to_dict(self) -> Dict[str, Any]:
        return {"score": self.score, "tier": self.tier,
                "reasons": [{"signal": s, "points": p, "detail": d} for s, p, d in self.reasons],
                "limits": self.limits}


def _tier_for(score: int) -> str:
    for threshold, tier in TIER_THRESHOLDS:
        if score >= threshold:
            return tier
    return ALLOW


# Per-tier request budgets. RESTRICT deliberately keeps the product usable — a suspected
# account that is actually a real user must still be able to read their feed.
TIER_LIMITS = {
    ALLOW:    {"requests_per_min": 120, "export": True,  "bulk_api": True},
    MONITOR:  {"requests_per_min": 120, "export": True,  "bulk_api": True},
    VERIFY:   {"requests_per_min": 60,  "export": False, "bulk_api": False,
               "step_up": ["email_code"]},
    RESTRICT: {"requests_per_min": 20,  "export": False, "bulk_api": False,
               "step_up": ["email_code", "phone_or_captcha"]},
    BLOCK:    {"requests_per_min": 0,   "export": False, "bulk_api": False},
}


def assess(ctx: RiskContext) -> RiskAssessment:
    """Score one request/session against every signal."""
    reasons: List[Tuple[str, int, str]] = []

    def add(key: str, detail: str):
        reasons.append((key, W[key], detail))

    # -- history -----------------------------------------------------------------------
    if ctx.denylisted:
        add("history_denylisted", "identifier matches an active deny-registry entry")
    if ctx.prior_violations:
        add("history_prior_violation",
            f"{ctx.prior_violations} prior confirmed violation(s) on this account")

    # -- device ------------------------------------------------------------------------
    if ctx.accounts_on_device > 2:
        add("device_shared_accounts",
            f"{ctx.accounts_on_device} accounts share this hardware fingerprint")
    if ctx.is_paid and ctx.accounts_on_device == 1 and ctx.account_age_days < 1:
        add("device_new_on_paid", "paid access from a device first seen today")

    # -- network -----------------------------------------------------------------------
    ipinfo = classify_ip(ctx.ip, ctx.asn_org)
    if ipinfo["tor"]:
        add("ip_tor", "request originates from a Tor exit node")
    elif ipinfo["datacenter"]:
        add("ip_datacenter", f"hosting/VPN network ({ctx.asn_org[:40]})")
    if ctx.accounts_on_ip_subnet > 5:
        add("ip_shared_accounts",
            f"{ctx.accounts_on_ip_subnet} accounts active from this /24")
    if timezone_country_conflict(ctx.ip_country, ctx.timezone):
        add("ip_country_mismatch",
            f"IP country {ctx.ip_country} disagrees with browser timezone {ctx.timezone}")
    if ctx.distinct_ips_24h > 8:
        add("ip_velocity", f"{ctx.distinct_ips_24h} distinct IPs in 24h")

    # -- payment -----------------------------------------------------------------------
    if ctx.card_seen_on_banned_account:
        add("payment_card_on_banned", "payment instrument previously used by a banned account")
    if ctx.chargeback_count:
        add("payment_chargeback", f"{ctx.chargeback_count} prior chargeback(s)")
    if ctx.distinct_cards > 3:
        add("payment_many_cards", f"{ctx.distinct_cards} distinct cards on this account")
    if (ctx.card_country and ctx.ip_country
            and ctx.card_country.upper() != ctx.ip_country.upper()):
        add("payment_bin_mismatch",
            f"card issued in {ctx.card_country} but request from {ctx.ip_country}")

    # -- behaviour ---------------------------------------------------------------------
    # A person reading a job feed generates UI events and reads tens of rows an hour. A
    # scraper generates neither, at a rate no human sustains.
    if ctx.requests_last_minute > 90 or ctx.requests_last_hour > 1500:
        add("behaviour_scrape_rate",
            f"{ctx.requests_last_minute}/min, {ctx.requests_last_hour}/hr")
    if ctx.requests_last_hour > 200 and ctx.ui_events_last_hour == 0:
        add("behaviour_no_ui", "high API volume with no interaction events")
    if ctx.sequential_id_access:
        add("behaviour_sequential", "sequential record enumeration detected")

    # -- account -----------------------------------------------------------------------
    if ctx.email and _DISPOSABLE_EMAIL.search(ctx.email):
        add("account_disposable_email", "disposable email domain")
    if ctx.account_age_days < 1 and ctx.requests_last_hour > 500:
        add("account_fresh_high_volume",
            f"account under a day old with {ctx.requests_last_hour} requests in an hour")

    score = min(100, sum(p for _, p, _ in reasons))
    tier = _tier_for(score)
    return RiskAssessment(score=score, tier=tier, reasons=reasons,
                          limits=dict(TIER_LIMITS[tier]))


# --------------------------------------------------------------------------------------
# Signup gate
# --------------------------------------------------------------------------------------
# Signup is scored differently from an ordinary request: there is no account history yet,
# so the identifiers carried over from previous bans do most of the work.
SIGNUP_BLOCK_SCORE = 60


def assess_signup(ctx: RiskContext, denied_identifiers: Dict[str, bool]) -> RiskAssessment:
    """Decide whether a *new* account may be created.

    `denied_identifiers` is the caller's lookup of this device / subnet / payment hash /
    email hash against the deny registry — the point at which a serial abuser is stopped
    before they get another free tier rather than after.
    """
    a = assess(ctx)
    reasons = list(a.reasons)
    # A registry hit blocks outright rather than adding points. Unlike every other signal
    # this one isn't an inference — it records a decision already taken about these exact
    # identifiers, and letting it be diluted by a low base score would defeat the registry.
    hit_kinds = [k for k, hit in denied_identifiers.items() if hit]
    for kind in hit_kinds:
        reasons.append(("history_denylisted", W["history_denylisted"],
                        f"{kind} is on the deny registry"))
    score = min(100, a.score + W["history_denylisted"] * len(hit_kinds))
    tier = BLOCK if (hit_kinds or score >= SIGNUP_BLOCK_SCORE) else _tier_for(score)
    return RiskAssessment(score=score, tier=tier, reasons=reasons,
                          limits=dict(TIER_LIMITS[tier]))


def identifier_hashes(ctx: RiskContext, card_fingerprint: str = "") -> Dict[str, str]:
    """The identifiers a ban should follow, hashed.

    Raw card numbers, emails and addresses are never stored here — only salted digests, so
    the registry can recognise a returning abuser without holding the underlying data.
    """
    salt = os.getenv("RISK_HASH_SALT", "")

    def h(kind: str, value: str) -> str:
        if not value:
            return ""
        return hashlib.sha256(f"{salt}|{kind}|{value.strip().lower()}".encode()).hexdigest()

    return {
        "device": stable_device_id(ctx.device_components),
        "ip_subnet": h("subnet", ip_subnet_key(ctx.ip)),
        "email": h("email", ctx.email),
        "payment": h("card", card_fingerprint),
    }


# ======================================================================================
# Persistence
# ======================================================================================
# Everything above is pure. Everything below takes a psycopg2 connection from the caller,
# the same shape security_engine.py uses.

RISK_TABLES_SQL = """
CREATE TABLE IF NOT EXISTS device_profiles (
    id SERIAL PRIMARY KEY,
    clerk_id TEXT NOT NULL,
    device_id TEXT NOT NULL,
    volatile JSONB DEFAULT '{}'::jsonb,
    last_ip TEXT,
    last_asn_org TEXT,
    first_seen_at TIMESTAMP DEFAULT NOW(),
    last_seen_at TIMESTAMP DEFAULT NOW(),
    UNIQUE(clerk_id, device_id)
);
CREATE INDEX IF NOT EXISTS idx_device_profiles_device ON device_profiles(device_id);

CREATE TABLE IF NOT EXISTS risk_ip_log (
    id SERIAL PRIMARY KEY,
    clerk_id TEXT NOT NULL,
    ip TEXT NOT NULL,
    subnet TEXT NOT NULL,
    seen_at TIMESTAMP DEFAULT NOW(),
    UNIQUE(clerk_id, ip)
);
CREATE INDEX IF NOT EXISTS idx_risk_ip_log_subnet ON risk_ip_log(subnet);
CREATE INDEX IF NOT EXISTS idx_risk_ip_log_seen ON risk_ip_log(clerk_id, seen_at DESC);

-- Hashed identifiers only (see identifier_hashes). expires_at is never NULL by default:
-- an entry ages out unless a human deliberately makes it permanent, because the failure
-- mode of the system this replaces was an unreviewable permanent suspension.
CREATE TABLE IF NOT EXISTS risk_denylist (
    id SERIAL PRIMARY KEY,
    kind TEXT NOT NULL,
    identifier TEXT NOT NULL,
    reason TEXT,
    score INT,
    created_at TIMESTAMP DEFAULT NOW(),
    expires_at TIMESTAMP,
    UNIQUE(kind, identifier)
);

CREATE TABLE IF NOT EXISTS risk_events (
    id SERIAL PRIMARY KEY,
    clerk_id TEXT,
    ip TEXT,
    device_id TEXT,
    score INT,
    tier TEXT,
    reasons JSONB,
    path TEXT,
    created_at TIMESTAMP DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_risk_events_clerk ON risk_events(clerk_id, created_at DESC);
"""


def ensure_tables(conn) -> None:
    with conn.cursor() as cur:
        cur.execute(RISK_TABLES_SQL)
    conn.commit()


def touch_device(conn, clerk_id: str, device_id: str, volatile: Dict[str, str],
                 ip: str, asn_org: str = "") -> None:
    """Record that this account was seen on this hardware, from this address."""
    if not clerk_id or not device_id:
        return
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO device_profiles (clerk_id, device_id, volatile, last_ip, last_asn_org)
            VALUES (%s, %s, %s::jsonb, %s, %s)
            ON CONFLICT (clerk_id, device_id) DO UPDATE
              SET last_seen_at = NOW(), last_ip = EXCLUDED.last_ip,
                  last_asn_org = EXCLUDED.last_asn_org, volatile = EXCLUDED.volatile;
            """,
            (clerk_id, device_id, json.dumps(volatile or {}), ip, asn_org[:120]))
        subnet = ip_subnet_key(ip)
        if subnet:
            cur.execute(
                """
                INSERT INTO risk_ip_log (clerk_id, ip, subnet) VALUES (%s, %s, %s)
                ON CONFLICT (clerk_id, ip) DO UPDATE SET seen_at = NOW();
                """, (clerk_id, ip, subnet))
    conn.commit()


def load_counts(conn, clerk_id: str, device_id: str, ip: str) -> Dict[str, int]:
    """The corroborating counts `assess` needs, in one round trip each."""
    out = {"accounts_on_device": 1, "accounts_on_ip_subnet": 1,
           "distinct_ips_24h": 1, "prior_violations": 0}
    subnet = ip_subnet_key(ip)
    with conn.cursor() as cur:
        if device_id:
            cur.execute(
                "SELECT COUNT(DISTINCT clerk_id) FROM device_profiles WHERE device_id = %s;",
                (device_id,))
            out["accounts_on_device"] = cur.fetchone()[0] or 1
        if subnet:
            cur.execute(
                "SELECT COUNT(DISTINCT clerk_id) FROM risk_ip_log "
                "WHERE subnet = %s AND seen_at > NOW() - INTERVAL '7 days';", (subnet,))
            out["accounts_on_ip_subnet"] = cur.fetchone()[0] or 1
        if clerk_id:
            cur.execute(
                "SELECT COUNT(DISTINCT ip) FROM risk_ip_log "
                "WHERE clerk_id = %s AND seen_at > NOW() - INTERVAL '24 hours';", (clerk_id,))
            out["distinct_ips_24h"] = cur.fetchone()[0] or 1
            # A "violation" is a past request that actually scored into RESTRICT/BLOCK, not
            # merely a flagged one — MONITOR and VERIFY exist precisely so ordinary
            # anomalies don't accumulate into a ban.
            cur.execute(
                "SELECT COUNT(*) FROM risk_events WHERE clerk_id = %s "
                "AND tier IN ('restrict','block') AND created_at > NOW() - INTERVAL '30 days';",
                (clerk_id,))
            out["prior_violations"] = cur.fetchone()[0] or 0
    return out


def check_denylist(conn, hashes: Dict[str, str]) -> Dict[str, bool]:
    """Which of these identifiers currently carry an unexpired deny entry."""
    result = {k: False for k in hashes}
    pairs = [(k, v) for k, v in hashes.items() if v]
    if not pairs:
        return result
    with conn.cursor() as cur:
        cur.execute(
            "SELECT kind FROM risk_denylist WHERE (kind, identifier) IN %s "
            "AND (expires_at IS NULL OR expires_at > NOW());",
            (tuple(pairs),))
        for (kind,) in cur.fetchall():
            result[kind] = True
    return result


def add_denylist(conn, hashes: Dict[str, str], reason: str, score: int = 100,
                 days: Optional[int] = 90) -> int:
    """Register identifiers so the next signup from them is refused.

    `days=None` makes it permanent — reserve that for an admin acting deliberately, and
    never let automated scoring pass it.
    """
    added = 0
    with conn.cursor() as cur:
        for kind, value in hashes.items():
            if not value:
                continue
            cur.execute(
                """
                INSERT INTO risk_denylist (kind, identifier, reason, score, expires_at)
                VALUES (%s, %s, %s, %s,
                        CASE WHEN %s::int IS NULL THEN NULL
                             ELSE NOW() + (%s::int * INTERVAL '1 day') END)
                ON CONFLICT (kind, identifier) DO UPDATE
                  SET reason = EXCLUDED.reason, score = EXCLUDED.score,
                      expires_at = EXCLUDED.expires_at;
                """, (kind, value, reason[:500], score, days, days))
            added += 1
    conn.commit()
    return added


def clear_denylist(conn, kind: str, identifier: str) -> int:
    with conn.cursor() as cur:
        cur.execute("DELETE FROM risk_denylist WHERE kind = %s AND identifier = %s;",
                    (kind, identifier))
        n = cur.rowcount
    conn.commit()
    return n


def log_event(conn, clerk_id: str, ip: str, device_id: str,
              a: RiskAssessment, path: str = "") -> None:
    """Persist an assessment. Only called for VERIFY and above — writing a row per request
    would put the risk log on the hot path of every feed load for no benefit."""
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO risk_events (clerk_id, ip, device_id, score, tier, reasons, path) "
            "VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s);",
            (clerk_id, ip, device_id, a.score, a.tier,
             json.dumps([{"signal": s, "points": p, "detail": d} for s, p, d in a.reasons]),
             path[:200]))
    conn.commit()


# --------------------------------------------------------------------------------------
# Behavioural counters
# --------------------------------------------------------------------------------------
# ponytail: in-process, like the existing rate limiter — correct for the single-container
# deployment this runs in. Move to Redis if the dashboard is ever horizontally scaled,
# otherwise each replica sees only its own share of a scraper's traffic.
_BEHAVIOUR: Dict[str, Dict[str, Any]] = {}
_BEHAVIOUR_MAX_KEYS = 20000


def record_request(key: str, ui_event: bool = False, record_id: Optional[int] = None) -> Dict[str, Any]:
    """Track request cadence for one identity and return its current window counts."""
    now = time.time()
    b = _BEHAVIOUR.get(key)
    if b is None:
        if len(_BEHAVIOUR) >= _BEHAVIOUR_MAX_KEYS:
            # Cheapest eviction that can't be gamed into unbounded growth: drop the
            # coldest half. Losing a window costs at most a delayed detection.
            for k in sorted(_BEHAVIOUR, key=lambda k: _BEHAVIOUR[k]["last"])[:_BEHAVIOUR_MAX_KEYS // 2]:
                _BEHAVIOUR.pop(k, None)
        b = _BEHAVIOUR[key] = {"minute": [], "hour": [], "ui": [], "ids": [], "last": now}
    b["last"] = now
    b["minute"] = [t for t in b["minute"] if now - t < 60] + [now]
    b["hour"] = [t for t in b["hour"] if now - t < 3600] + [now]
    if ui_event:
        b["ui"] = [t for t in b["ui"] if now - t < 3600] + [now]
    else:
        b["ui"] = [t for t in b["ui"] if now - t < 3600]
    if record_id is not None:
        b["ids"] = (b["ids"] + [record_id])[-20:]
    return {
        "requests_last_minute": len(b["minute"]),
        "requests_last_hour": len(b["hour"]),
        "ui_events_last_hour": len(b["ui"]),
        "sequential_id_access": _is_sequential(b["ids"]),
    }


def _is_sequential(ids: List[int]) -> bool:
    """Enumeration looks like consecutive record ids; a person clicking around does not."""
    if len(ids) < 10:
        return False
    steps = [b - a for a, b in zip(ids, ids[1:])]
    return sum(1 for s in steps if s in (1, -1)) >= len(steps) * 0.8

