"""Organisations, seats and roles — the B2B account model.

WHY IT DID NOT EXIST
--------------------
Roles were per-user (`users.platform_role`) and nothing else. A fund with five analysts
had no way to exist: no shared entitlement, no seat count, no way to add or remove an
analyst, and no B2B tier to bill. The Clerk organisation switcher in the UI implied all
of this and none of it was backed by anything — `/api/org/hiring-intel` even accepted an
`org_id` and ignored it.

THE RULES
---------
1. ENTITLEMENT LIVES ON THE ORG, NOT THE PERSON. A seat grants access because the
   organisation pays; removing someone must remove their access immediately, and their
   personal `platform_role` must not silently keep it alive.
2. SEATS ARE COUNTED, AND THE LIMIT IS ENFORCED WHERE THE SEAT IS GRANTED — not at read
   time. A limit checked on every request is a limit you will eventually forget to check.
3. REMOVING A SEAT IS REVERSIBLE, DELETING AN ORG IS NOT. Seats are deactivated, never
   hard-deleted, so an accidental removal is one click back and an audit trail survives.
4. THE LAST ADMIN CANNOT REMOVE THEMSELVES. An organisation with no admin is one nobody
   can administer, which turns a mistake into a support ticket.
"""
from __future__ import annotations

import logging
import secrets
from typing import Optional

log = logging.getLogger("job_scraper.orgs")

# What a seat can do. Deliberately small: every extra role is a new question at every
# permission check, and three cover the real cases (who pays and administers, who does
# the research, who may only look).
ROLES = ("org_admin", "analyst", "viewer")

# Entitlements by org tier. `None` means unlimited.
TIERS = {
    "trial":      {"seats": 2,  "api_calls_per_day": 500,    "bulk_export": False},
    "team":       {"seats": 5,  "api_calls_per_day": 20000,  "bulk_export": True},
    "enterprise": {"seats": 25, "api_calls_per_day": None,   "bulk_export": True},
}

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS organizations (
    id            SERIAL PRIMARY KEY,
    org_key       TEXT UNIQUE NOT NULL,       -- stable external id, safe to put in a URL
    name          TEXT NOT NULL,
    tier          TEXT NOT NULL DEFAULT 'trial',
    seats_limit   INTEGER NOT NULL DEFAULT 2,
    billing_email TEXT,
    notes         TEXT,
    is_active     BOOLEAN NOT NULL DEFAULT TRUE,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    created_by    TEXT
);

-- One row per person per org. Deactivated rather than deleted: an accidental removal
-- should be one click back, and who-had-access-when is exactly the question an
-- enterprise customer's security review asks.
CREATE TABLE IF NOT EXISTS organization_members (
    id            SERIAL PRIMARY KEY,
    org_id        INTEGER NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    email         TEXT NOT NULL,
    clerk_id      TEXT,                        -- filled in when they first sign in
    role          TEXT NOT NULL DEFAULT 'analyst',
    invited_by    TEXT,
    invite_token  TEXT,
    accepted_at   TIMESTAMPTZ,
    is_active     BOOLEAN NOT NULL DEFAULT TRUE,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (org_id, email)
);
CREATE INDEX IF NOT EXISTS idx_org_members_clerk ON organization_members (clerk_id)
    WHERE is_active;
CREATE INDEX IF NOT EXISTS idx_org_members_email ON organization_members (lower(email));
"""


def _row(cur) -> Optional[dict]:
    r = cur.fetchone()
    if not r:
        return None
    return dict(zip([d[0] for d in cur.description], r))


def _rows(cur) -> list[dict]:
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def create_org(conn, name: str, tier: str = "trial", billing_email: str = "",
               created_by: str = "", seats: Optional[int] = None) -> dict:
    tier = tier if tier in TIERS else "trial"
    seats = seats if seats is not None else TIERS[tier]["seats"]
    org_key = "org_" + secrets.token_urlsafe(9)
    with conn.cursor() as cur:
        cur.execute("""
            INSERT INTO organizations (org_key, name, tier, seats_limit, billing_email, created_by)
            VALUES (%s,%s,%s,%s,%s,%s)
            RETURNING id, org_key, name, tier, seats_limit, billing_email, is_active, created_at;
        """, (org_key, name.strip()[:120], tier, seats, billing_email.strip()[:200], created_by))
        org = _row(cur)
    conn.commit()
    log.info("org created: %s (%s, tier=%s, seats=%s)", name, org_key, tier, seats)
    return org


def list_orgs(conn) -> list[dict]:
    with conn.cursor() as cur:
        cur.execute("""
            SELECT o.id, o.org_key, o.name, o.tier, o.seats_limit, o.billing_email,
                   o.is_active, o.created_at,
                   COUNT(m.id) FILTER (WHERE m.is_active) AS seats_used
            FROM organizations o
            LEFT JOIN organization_members m ON m.org_id = o.id
            GROUP BY o.id ORDER BY o.created_at DESC;
        """)
        return _rows(cur)


def set_tier(conn, org_key: str, tier: str, seats: Optional[int] = None) -> bool:
    """Changing tier adjusts the seat limit unless one is given explicitly.

    Never lowers the limit below seats already in use: that would silently strip access
    from people who are working, and the operator would find out from them rather than
    from us. The caller is told to remove seats first.
    """
    if tier not in TIERS:
        return False
    with conn.cursor() as cur:
        cur.execute("""
            SELECT o.id, COUNT(m.id) FILTER (WHERE m.is_active) AS used
            FROM organizations o LEFT JOIN organization_members m ON m.org_id = o.id
            WHERE o.org_key = %s GROUP BY o.id;
        """, (org_key,))
        row = cur.fetchone()
        if not row:
            return False
        org_id, used = row
        new_seats = seats if seats is not None else TIERS[tier]["seats"]
        if new_seats is not None and used > new_seats:
            raise ValueError(
                f"{used} seats are in use; remove {used - new_seats} before moving to "
                f"'{tier}' ({new_seats} seats)")
        cur.execute("UPDATE organizations SET tier=%s, seats_limit=%s WHERE id=%s;",
                    (tier, new_seats, org_id))
    conn.commit()
    return True


def add_seat(conn, org_key: str, email: str, role: str = "analyst",
             invited_by: str = "") -> dict:
    """Grant a seat. The limit is enforced HERE, where the seat is created."""
    role = role if role in ROLES else "analyst"
    email = (email or "").strip().lower()
    if not email or "@" not in email:
        raise ValueError("a valid email is required")

    with conn.cursor() as cur:
        cur.execute("""
            SELECT o.id, o.seats_limit,
                   COUNT(m.id) FILTER (WHERE m.is_active) AS used
            FROM organizations o LEFT JOIN organization_members m ON m.org_id = o.id
            WHERE o.org_key = %s AND o.is_active GROUP BY o.id;
        """, (org_key,))
        row = cur.fetchone()
        if not row:
            raise ValueError("organisation not found")
        org_id, limit, used = row

        # Re-activating someone who was removed does not consume a new seat check if
        # there is room; it is the same person coming back.
        cur.execute("SELECT id, is_active FROM organization_members WHERE org_id=%s AND email=%s;",
                    (org_id, email))
        existing = cur.fetchone()

        if (existing is None or not existing[1]) and limit is not None and used >= limit:
            raise ValueError(f"seat limit reached ({used}/{limit}) — upgrade the tier or "
                             f"remove a seat first")

        token = secrets.token_urlsafe(16)
        cur.execute("""
            INSERT INTO organization_members (org_id, email, role, invited_by, invite_token)
            VALUES (%s,%s,%s,%s,%s)
            ON CONFLICT (org_id, email) DO UPDATE
              SET role = EXCLUDED.role, is_active = TRUE,
                  invite_token = COALESCE(organization_members.invite_token, EXCLUDED.invite_token)
            RETURNING id, email, role, is_active, invite_token, accepted_at;
        """, (org_id, email, role, invited_by, token))
        member = _row(cur)
    conn.commit()
    log.info("seat granted: %s -> %s as %s", email, org_key, role)
    return member


def remove_seat(conn, org_key: str, email: str) -> bool:
    """Deactivate a seat. Refuses to remove the last active admin."""
    email = (email or "").strip().lower()
    with conn.cursor() as cur:
        cur.execute("SELECT id FROM organizations WHERE org_key=%s;", (org_key,))
        row = cur.fetchone()
        if not row:
            return False
        org_id = row[0]

        cur.execute("""
            SELECT role FROM organization_members
            WHERE org_id=%s AND email=%s AND is_active;
        """, (org_id, email))
        target = cur.fetchone()
        if not target:
            return False

        if target[0] == "org_admin":
            cur.execute("""
                SELECT COUNT(*) FROM organization_members
                WHERE org_id=%s AND is_active AND role='org_admin';
            """, (org_id,))
            if (cur.fetchone()[0] or 0) <= 1:
                raise ValueError("cannot remove the last admin — promote someone else first")

        cur.execute("""
            UPDATE organization_members SET is_active = FALSE
            WHERE org_id=%s AND email=%s;
        """, (org_id, email))
    conn.commit()
    return True


def list_seats(conn, org_key: str) -> list[dict]:
    with conn.cursor() as cur:
        cur.execute("""
            SELECT m.email, m.role, m.is_active, m.clerk_id, m.accepted_at, m.created_at
            FROM organization_members m
            JOIN organizations o ON o.id = m.org_id
            WHERE o.org_key = %s ORDER BY m.is_active DESC, m.created_at;
        """, (org_key,))
        return _rows(cur)


def membership_for(conn, clerk_id: str, verified_email: str = "") -> Optional[dict]:
    """The org entitlement this person has, if any.

    Matched on clerk_id first, then email — a seat is usually granted before the person
    has ever signed in, so email is the only handle that exists at invite time. The
    clerk_id is bound on first match so later lookups are exact.

    `verified_email` MUST be the Clerk-verified address (dashboard.verified_email_for),
    never a value from the request. And an email match only claims a seat nobody has
    claimed yet: this used to accept a client-supplied `email` and rebind a seat already
    bound to someone else, so naming an analyst's address took over their seat and
    minted an org API key on it.
    """
    if not clerk_id:
        return None
    email = (verified_email or "").strip()
    with conn.cursor() as cur:
        cur.execute("""
            SELECT o.org_key, o.name, o.tier, o.seats_limit, m.role, m.email, m.id AS member_id,
                   m.clerk_id AS bound_to
            FROM organization_members m
            JOIN organizations o ON o.id = m.org_id
            WHERE m.is_active AND o.is_active
              AND (m.clerk_id = %s
                   OR (%s <> '' AND m.clerk_id IS NULL AND lower(m.email) = lower(%s)))
            ORDER BY (m.clerk_id = %s) DESC NULLS LAST
            LIMIT 1;
        """, (clerk_id, email, email, clerk_id))
        m = _row(cur)
        if m and m.pop("bound_to", None) is None:
            cur.execute("""
                UPDATE organization_members SET clerk_id = %s, accepted_at = COALESCE(accepted_at, NOW())
                WHERE id = %s AND clerk_id IS NULL;
            """, (clerk_id, m["member_id"]))
            conn.commit()
    if m:
        m["entitlements"] = TIERS.get(m["tier"], TIERS["trial"])
    return m
