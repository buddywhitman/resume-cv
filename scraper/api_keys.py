"""API keys, and the entitlement they resolve to.

WHY A SEPARATE CREDENTIAL AT ALL
--------------------------------
A Clerk session token is a browser credential: short-lived, refreshed by a page, and
useless to a cron job, a notebook, or an MCP server running on someone's laptop. Every
non-browser consumer of this platform - the CLI, the MCP server, a quant's parquet pull -
needs a credential that can sit in an environment variable for a year.

THE RULES
---------
1. THE PLAINTEXT KEY IS SHOWN ONCE AND NEVER STORED. Only sha256(key) is written, so a
   database dump does not hand over anyone's API access. `key_prefix` is stored purely so
   a person can tell their four keys apart in a list.

2. ENTITLEMENT IS RESOLVED AT EVERY CALL, NEVER BAKED INTO THE KEY. A key carries an
   identity, not a plan. If the tier were copied onto the row at issue time, a downgrade,
   a cancelled subscription or a removed org seat would leave a key that keeps working at
   the old level until somebody remembers to revoke it - which is the whole failure mode
   `organizations.py` exists to avoid, reintroduced through a side door.

3. A KEY DIES WITH ITS SEAT. An org key belongs to a seat; deactivate the seat and the
   key stops answering, without an extra revocation step an admin would have to know to
   perform.

4. THE QUOTA IS COUNTED SERVER-SIDE, PER DAY, PER KEY. Not per IP (a fund is behind one
   NAT and would throttle itself) and not per account (a key is the unit someone can
   rotate when it leaks).
"""
from __future__ import annotations

import datetime
import hashlib
import logging
import os
import secrets
from typing import Optional

import organizations as orgs

log = logging.getLogger("job_scraper.api_keys")

KEY_PREFIX = "guaq_sk_"

# What each CONSUMER plan may do through the API. Org plans come from organizations.TIERS
# instead - a seat's entitlement is the organisation's, per rule 2 above.
#
# `free` is absent on purpose rather than present with zeroes: the API is a paid surface,
# and a plan that is missing here reads as "no API access" with a message that says so,
# rather than as a quota of nothing that looks like a bug to the caller.
CONSUMER_TIERS = {
    "pro": {
        "api_calls_per_day": 500,
        "max_page_size": 100,
        "bulk_export": False,
        "signals": False,
    },
    "ultimate": {
        "api_calls_per_day": 2_000,
        "max_page_size": 1_000,
        "bulk_export": True,
        "signals": False,   # market signals are the B2B product, sold per seat
    },
}

# Org tiers get the market-signal endpoints; that is what the seat is for.
ORG_EXTRAS = {"signals": True, "max_page_size": 5_000}

# A temporary trial for the free plan, so someone can try the connector in Claude or
# ChatGPT before paying (and a marketplace reviewer on a free account sees real results).
# A fixed number of calls IN TOTAL per person, not per day and not per key: counted on
# the account (`api_trial_usage`), so a new key or a refreshed OAuth token does not
# reset it. The whole trial switches off at FREE_API_TRIAL_ENDS (UTC date, exclusive),
# after which free is back to "no API access". FREE_API_TRIAL_CALLS=0 turns it off now.
FREE_TRIAL_CALLS = int(os.environ.get("FREE_API_TRIAL_CALLS", "0") or 0)
FREE_TRIAL_ENDS = os.environ.get("FREE_API_TRIAL_ENDS", "2026-11-12")
FREE_TRIAL_PAGE_SIZE = 50

# The account tools (your own profile, feed, tracker and alerts) work on a free account too, a few
# requests a day (owner, 25 Dec 2026). Counted on the person, so a new key or a refreshed sign-in
# does not reset it. 0 makes them paid-only again. Search and market tools stay paid.
FREE_ACCOUNT_CALLS = int(os.environ.get("FREE_ACCOUNT_CALLS_PER_DAY", "5") or 0)
PLANS_URL = "https://jobs.guaqai.me/pricing"


def free_trial_active(now: Optional[datetime.datetime] = None) -> bool:
    if FREE_TRIAL_CALLS <= 0:
        return False
    try:
        ends = datetime.date.fromisoformat(FREE_TRIAL_ENDS)
    except ValueError:
        return False
    now = now or datetime.datetime.now(datetime.timezone.utc)
    return now.date() < ends


def _free_entitlement(tier: str) -> dict:
    if free_trial_active():
        return {"tier": tier, "scope": "user", "api_calls_per_day": FREE_TRIAL_CALLS,
                "max_page_size": FREE_TRIAL_PAGE_SIZE, "bulk_export": False,
                "signals": False, "trial": True, "trial_calls": FREE_TRIAL_CALLS,
                "trial_ends": FREE_TRIAL_ENDS}
    return {"tier": tier, "scope": "user", "api_calls_per_day": 0,
            "max_page_size": 0, "bulk_export": False, "signals": False}

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS api_keys (
    id          SERIAL PRIMARY KEY,
    key_hash    TEXT UNIQUE NOT NULL,      -- sha256 of the plaintext; the key itself is never stored
    key_prefix  TEXT NOT NULL,             -- first few chars, so a human can identify the row
    name        TEXT,
    clerk_id    TEXT,
    org_key     TEXT,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_used_at TIMESTAMPTZ,
    revoked_at  TIMESTAMPTZ
);
CREATE INDEX IF NOT EXISTS idx_api_keys_owner ON api_keys (clerk_id) WHERE revoked_at IS NULL;

-- One row per key per day. Counting per day rather than per minute is deliberate: the
-- thing being sold is volume, and a burst inside a paid quota is not abuse.
CREATE TABLE IF NOT EXISTS api_usage (
    key_hash  TEXT NOT NULL,
    day       DATE NOT NULL,
    calls     INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (key_hash, day)
);

-- Free-plan trial calls, per person for the life of the trial (see FREE_TRIAL_CALLS).
CREATE TABLE IF NOT EXISTS api_trial_usage (
    clerk_id      TEXT PRIMARY KEY,
    calls         INTEGER NOT NULL DEFAULT 0,
    first_call_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_call_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
"""


def hash_key(raw: str) -> str:
    return hashlib.sha256((raw or "").strip().encode()).hexdigest()


def issue(conn, clerk_id: str = "", org_key: str = "", name: str = "") -> dict:
    """Mint a key. The plaintext in the return value is the only copy that will exist."""
    if not clerk_id and not org_key:
        raise ValueError("a key must belong to a user or an organisation")
    raw = KEY_PREFIX + secrets.token_urlsafe(32)
    with conn.cursor() as cur:
        cur.execute("""
            INSERT INTO api_keys (key_hash, key_prefix, name, clerk_id, org_key)
            VALUES (%s, %s, %s, %s, %s) RETURNING id, created_at;
        """, (hash_key(raw), raw[:len(KEY_PREFIX) + 6], name or "default",
              clerk_id or None, org_key or None))
        row = cur.fetchone()
    conn.commit()
    return {"id": row[0], "created_at": row[1], "key_prefix": raw[:len(KEY_PREFIX) + 6],
            "name": name or "default", "key": raw}


def list_keys(conn, clerk_id: str = "", org_key: str = "") -> list[dict]:
    with conn.cursor() as cur:
        cur.execute("""
            SELECT id, key_prefix, name, org_key, created_at, last_used_at, revoked_at
            FROM api_keys
            WHERE (%s <> '' AND clerk_id = %s) OR (%s <> '' AND org_key = %s)
            ORDER BY created_at DESC;
        """, (clerk_id, clerk_id, org_key, org_key))
        cols = [c[0] for c in cur.description]
        return [dict(zip(cols, r)) for r in cur.fetchall()]


def active_key_count(conn, clerk_id: str = "", org_key: str = "") -> int:
    """Keys that still answer. The 10-key cap counts these, not revoked ones: counting
    revoked keys locked out anyone who had ever rotated ten times."""
    return sum(1 for k in list_keys(conn, clerk_id, org_key) if not k.get("revoked_at"))


def is_personal(conn, key_id: int, clerk_id: str) -> bool:
    """Whether the key is this person's own and not an organisation's."""
    with conn.cursor() as cur:
        cur.execute("SELECT 1 FROM api_keys WHERE id = %s AND clerk_id = %s AND COALESCE(org_key, '') = '';",
                    (key_id, clerk_id))
        return cur.fetchone() is not None


def revoke(conn, key_id: int, clerk_id: str = "", org_key: str = "") -> bool:
    """Revocation is scoped to the owner: knowing a key's row id is not authorisation."""
    with conn.cursor() as cur:
        cur.execute("""
            UPDATE api_keys SET revoked_at = NOW()
            WHERE id = %s AND revoked_at IS NULL
              AND ((%s <> '' AND clerk_id = %s) OR (%s <> '' AND org_key = %s));
        """, (key_id, clerk_id, clerk_id, org_key, org_key))
        changed = cur.rowcount
    conn.commit()
    return changed > 0


def entitlements_for(conn, clerk_id: str = "", org_key: str = "") -> Optional[dict]:
    """What this identity may do through the API, resolved fresh.

    An org seat wins over a personal plan: someone who pays for Pro personally and also
    holds an enterprise seat should get the enterprise entitlement, not the smaller one.
    """
    if org_key:
        with conn.cursor() as cur:
            cur.execute("SELECT tier, created_at, trial_ends_at, audience FROM organizations "
                        "WHERE org_key = %s AND is_active AND NOT COALESCE(suspended, FALSE);",
                        (org_key,))
            row = cur.fetchone()
        if not row:
            return None                       # org deactivated or suspended - the key stops answering
        tier = row[0]
        ent = dict(orgs.TIERS.get(tier, orgs.TIERS["trial"]))
        ent.update(ORG_EXTRAS)
        ent["tier"] = tier
        st = orgs.trial_state(tier, row[1], row[2])
        ent["trial_ends_at"] = st["trial_ends_at"]
        ent["trial_expired"] = st["trial_expired"]
        ent["scope"] = "organization"
        ent["audience"] = row[3]          # None until staff tag the org (see organizations.AUDIENCES)
        return ent

    tier = "free"
    with conn.cursor() as cur:
        cur.execute("SELECT plan_tier, is_pro FROM users WHERE clerk_id = %s;", (clerk_id,))
        row = cur.fetchone()
    if row:
        tier = row[0] or "free"
        if tier == "free" and row[1]:
            tier = "pro"                      # is_pro predates plan_tier on older rows
    ent = CONSUMER_TIERS.get(tier)
    if not ent:
        return _free_entitlement(tier)
    ent = dict(ent)
    ent["tier"] = tier
    ent["scope"] = "user"
    return ent


def calls_today_for(conn, clerk_id: str = "", org_key: str = "") -> int:
    """Aggregate calls made today across active keys belonging to this user/org."""
    with conn.cursor() as cur:
        cur.execute("""
            SELECT COALESCE(SUM(u.calls), 0)
            FROM api_usage u
            JOIN api_keys k ON k.key_hash = u.key_hash
            WHERE ((%s <> '' AND k.clerk_id = %s) OR (%s <> '' AND k.org_key = %s))
              AND u.day = CURRENT_DATE;
        """, (clerk_id, clerk_id, org_key, org_key))
        row = cur.fetchone()
        return int(row[0]) if row and row[0] is not None else 0


class AuthError(Exception):
    """Raised with the HTTP status the caller should see."""

    def __init__(self, message: str, status: int = 401, **extra):
        super().__init__(message)
        self.status = status
        self.extra = extra


def verify(conn, raw_key: str) -> dict:
    """Resolve a key to its caller and entitlement, or raise AuthError.

    Every refusal says which of the three things is wrong - unknown key, revoked key, or
    a live key on a plan that does not include the API - because "401" alone sends a
    paying customer to support to find out they need to upgrade.
    """
    if raw_key and raw_key.startswith("guaq_oauth_"):
        import oauth_flow
        tok = oauth_flow.validate_oauth_token(raw_key)
        if not tok:
            raise AuthError("Invalid or expired OAuth access token.", 401)
        clerk_id = tok["clerk_id"]
        # An org seat wins over a personal plan (entitlements_for says so), and an OAuth
        # connection is the person, so it must see their seat too. It resolved with no org
        # at all, which left every seat holder on the connector with `signals: False` and a
        # 403 on market_signal (MCPJam analyst persona, 2026-10-14).
        org_key = _seat_org_key(conn, clerk_id)
        ent = entitlements_for(conn, clerk_id, org_key)
        _refuse_expired_trial(ent)
        if not ent or ent.get("api_calls_per_day") == 0:
            raise AuthError(
                "The API is available on the Pro and Ultimate plans, and on every "
                "organisation seat. Your current plan does not include it.",
                403, upgrade_required=True, tier=(ent or {}).get("tier", "free"),
                account_calls_per_day=FREE_ACCOUNT_CALLS)
        used, limit = _charge(conn, hash_key(raw_key), clerk_id, ent)
        return {
            "key_id": 0,
            "clerk_id": clerk_id,
            "org_key": org_key or None,
            "name": "oauth_token",
            "entitlements": ent,
            "calls_today": used,
            "quota": limit,
        }

    if not raw_key or not raw_key.startswith(KEY_PREFIX):
        raise AuthError("Missing or malformed API key. Send 'Authorization: Bearer "
                        f"{KEY_PREFIX}...' or ?api_key=", 401)
    kh = hash_key(raw_key)
    with conn.cursor() as cur:
        cur.execute("""
            SELECT id, clerk_id, org_key, revoked_at, name
            FROM api_keys WHERE key_hash = %s;
        """, (kh,))
        row = cur.fetchone()
    if not row:
        raise AuthError("Unknown API key.", 401)
    key_id, clerk_id, org_key, revoked_at, name = row
    if revoked_at:
        raise AuthError("This API key was revoked.", 401)

    if org_key:
        # Rule 3: the key lives and dies with the seat that owns it.
        with conn.cursor() as cur:
            cur.execute("""
                SELECT 1 FROM organization_members m JOIN organizations o ON o.id = m.org_id
                WHERE o.org_key = %s AND m.is_active AND o.is_active
                  AND NOT COALESCE(o.suspended, FALSE) AND NOT COALESCE(m.suspended, FALSE)
                  AND (m.clerk_id = %s OR %s IS NULL) LIMIT 1;
            """, (org_key, clerk_id, clerk_id))
            if not cur.fetchone():
                raise AuthError("The organisation seat this key belongs to is no longer "
                                "active.", 403)

    ent = entitlements_for(conn, clerk_id or "", org_key or "")
    # `None` here means UNLIMITED, and `0` means no access - so this cannot be a
    # truthiness check. Written as one, it refused every enterprise key: the tier with
    # the most access was the only one locked out.
    _refuse_expired_trial(ent)
    if not ent or ent.get("api_calls_per_day") == 0:
        raise AuthError(
            "The API is available on the Pro and Ultimate plans, and on every "
            "organisation seat. Your current plan does not include it.",
            403, upgrade_required=True, tier=(ent or {}).get("tier", "free"),
            account_calls_per_day=FREE_ACCOUNT_CALLS)

    used, limit = _charge(conn, kh, clerk_id or "", ent)
    return {"key_id": key_id, "key_name": name, "clerk_id": clerk_id or "",
            "org_key": org_key or "", "entitlements": ent,
            "calls_today": used, "quota": limit}


def _refuse_expired_trial(ent) -> None:
    """A trial organisation past its end date gets a clear 403, not the generic plan message."""
    if ent and ent.get("trial_expired"):
        raise AuthError(orgs.TRIAL_ENDED_MESSAGE, 403, upgrade_required=True,
                        trial_ended=True, tier=ent.get("tier"))


def _seat_org_key(conn, clerk_id: str) -> str:
    """The org this person holds an active seat in, or "". Matched exactly as the profile
    endpoint does: on the bound clerk_id, or the Clerk-verified email for a seat nobody has
    claimed yet."""
    if not clerk_id:
        return ""
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT verified_email FROM users WHERE clerk_id = %s;", (clerk_id,))
            row = cur.fetchone()
        m = orgs.membership_for(conn, clerk_id, (row[0] if row else "") or "")
        return (m or {}).get("org_key") or ""
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
        return ""


def identify(conn, raw_key: str) -> str:
    """The person a key or OAuth token belongs to, for the /v1/me routes, or AuthError.

    Not verify(): reading and editing your own profile and tracker is not an API call
    against the index, so a paid plan is not charged for it. A free account gets
    FREE_ACCOUNT_CALLS a day (_account_gate); its feed is the same first FREE_TIER_ROWS the web
    shows. An organisation key has no person behind it, so it is refused rather than guessed.
    """
    if raw_key and raw_key.startswith("guaq_oauth_"):
        import oauth_flow
        tok = oauth_flow.validate_oauth_token(raw_key)
        if not tok:
            raise AuthError("Invalid or expired OAuth access token.", 401)
        if oauth_flow.ACCOUNT_SCOPE not in (tok.get("scope") or "").split():
            raise AuthError("This connection was approved before Employed could edit your "
                            "profile. Disconnect Employed in your assistant's settings and "
                            "connect it again to allow it.", 403, reconnect=True)
        _account_gate(conn, tok["clerk_id"])
        return tok["clerk_id"]
    if not raw_key or not raw_key.startswith(KEY_PREFIX):
        raise AuthError("Missing or malformed API key. Send 'Authorization: Bearer "
                        f"{KEY_PREFIX}...' or ?api_key=", 401)
    with conn.cursor() as cur:
        cur.execute("SELECT clerk_id, revoked_at FROM api_keys WHERE key_hash = %s;",
                    (hash_key(raw_key),))
        row = cur.fetchone()
    if not row:
        raise AuthError("Unknown API key.", 401)
    if row[1]:
        raise AuthError("This API key was revoked.", 401)
    if not row[0]:
        raise AuthError("This is an organisation key. Your profile and tracker need a "
                        "personal key or the Claude / ChatGPT sign-in.", 403)
    _account_gate(conn, row[0])
    return row[0]


def _account_gate(conn, clerk_id: str) -> None:
    """Let an account tool through: paid plans always, a free account FREE_ACCOUNT_CALLS times a day."""
    ent = entitlements_for(conn, clerk_id=clerk_id)
    _refuse_expired_trial(ent)
    if ent and ent.get("api_calls_per_day") != 0:
        return
    tier = (ent or {}).get("tier", "free")
    if FREE_ACCOUNT_CALLS <= 0:
        raise AuthError("The API, the CLI and the Claude / ChatGPT connector are available on "
                        f"Pro and Ultimate: {PLANS_URL}", 403, upgrade_required=True, tier=tier)
    used = _record_call(conn, "free-account:" + hashlib.sha256(clerk_id.encode("utf-8")).hexdigest()[:40])
    if used > FREE_ACCOUNT_CALLS:
        raise AuthError(f"Daily free limit reached ({FREE_ACCOUNT_CALLS} of {FREE_ACCOUNT_CALLS} requests "
                        "used). It resets at 00:00 UTC. Paid plans have no daily limit on your profile, "
                        f"feed, tracker and alerts: {PLANS_URL}", 429, upgrade_required=True,
                        limit_reached=True, tier=tier, quota=FREE_ACCOUNT_CALLS, used=FREE_ACCOUNT_CALLS)


def _charge(conn, key_hash: str, clerk_id: str, ent: dict) -> tuple[int, Optional[int]]:
    """Count the call and refuse it when over the limit. Returns (used, limit).

    A trial is charged against the person's lifetime trial count; everyone else against
    the key's count for today. The key's daily row is written either way, so usage
    history and `last_used_at` stay complete.
    """
    used = _record_call(conn, key_hash)
    limit = ent.get("api_calls_per_day")
    if ent.get("trial"):
        used = _record_trial_call(conn, clerk_id)
        if used > limit:
            raise AuthError(
                f"Your free trial of {limit} API calls is used up. The API, the CLI and "
                "the Claude / ChatGPT connector continue on the Pro and Ultimate plans.",
                403, upgrade_required=True, trial_exhausted=True, tier=ent.get("tier"),
                quota=limit, used=limit)
        return used, limit
    if limit is not None and used > limit:
        raise AuthError(f"Daily API quota exhausted ({used - 1}/{limit} calls used). "
                        "The quota resets at 00:00 UTC.", 429,
                        quota=limit, used=used - 1)
    return used, limit


def _record_trial_call(conn, clerk_id: str) -> int:
    if not clerk_id:
        # A trial is a person's; a key with no person behind it has nothing to count on.
        raise AuthError("The free trial needs a signed-in account.", 403,
                        upgrade_required=True)
    with conn.cursor() as cur:
        cur.execute("""
            INSERT INTO api_trial_usage (clerk_id, calls) VALUES (%s, 1)
            ON CONFLICT (clerk_id) DO UPDATE
              SET calls = api_trial_usage.calls + 1, last_call_at = NOW()
            RETURNING calls;
        """, (clerk_id,))
        n = cur.fetchone()[0]
    conn.commit()
    return n


def trial_calls_used(conn, clerk_id: str) -> int:
    if not clerk_id:
        return 0
    with conn.cursor() as cur:
        cur.execute("SELECT calls FROM api_trial_usage WHERE clerk_id = %s;", (clerk_id,))
        row = cur.fetchone()
    return int(row[0]) if row else 0


def usage_for(conn, clerk_id: str, org_key: str, ent: Optional[dict]) -> int:
    """What the usage meter shows: trial calls so far on a trial, else calls today."""
    if ent and ent.get("trial"):
        return min(trial_calls_used(conn, clerk_id), ent.get("api_calls_per_day") or 0)
    return calls_today_for(conn, clerk_id, org_key)


def _record_call(conn, key_hash: str) -> int:
    """Increment today's counter and return the new total.

    Counted BEFORE the work is done, so a request that is about to be refused for quota
    still costs a call - otherwise a caller past their limit can hammer the endpoint for
    free forever, which is the opposite of what a quota is for.
    """
    day = datetime.datetime.now(datetime.timezone.utc).date()
    with conn.cursor() as cur:
        cur.execute("""
            INSERT INTO api_usage (key_hash, day, calls) VALUES (%s, %s, 1)
            ON CONFLICT (key_hash, day) DO UPDATE SET calls = api_usage.calls + 1
            RETURNING calls;
        """, (key_hash, day))
        n = cur.fetchone()[0]
        cur.execute("UPDATE api_keys SET last_used_at = NOW() WHERE key_hash = %s;",
                    (key_hash,))
    conn.commit()
    return n


def usage(conn, key_hash: str, days: int = 30) -> list[dict]:
    with conn.cursor() as cur:
        cur.execute("""
            SELECT day, calls FROM api_usage
            WHERE key_hash = %s AND day >= CURRENT_DATE - %s::int
            ORDER BY day DESC;
        """, (key_hash, days))
        return [{"day": d, "calls": c} for d, c in cur.fetchall()]
