"""Organisations, seats and roles - the B2B account model.

WHY IT DID NOT EXIST
--------------------
Roles were per-user (`users.platform_role`) and nothing else. A fund with five analysts
had no way to exist: no shared entitlement, no seat count, no way to add or remove an
analyst, and no B2B tier to bill. The Clerk organisation switcher in the UI implied all
of this and none of it was backed by anything - `/api/org/hiring-intel` even accepted an
`org_id` and ignored it.

THE RULES
---------
1. ENTITLEMENT LIVES ON THE ORG, NOT THE PERSON. A seat grants access because the
   organisation pays; removing someone must remove their access immediately, and their
   personal `platform_role` must not silently keep it alive.
2. SEATS ARE COUNTED, AND THE LIMIT IS ENFORCED WHERE THE SEAT IS GRANTED - not at read
   time. A limit checked on every request is a limit you will eventually forget to check.
3. REMOVING A SEAT IS REVERSIBLE, DELETING AN ORG IS NOT. Seats are deactivated, never
   hard-deleted, so an accidental removal is one click back and an audit trail survives.
4. THE LAST ADMIN CANNOT REMOVE THEMSELVES. An organisation with no admin is one nobody
   can administer, which turns a mistake into a support ticket.
"""
from __future__ import annotations

import datetime
import logging
import re
import secrets
from typing import Optional

import clerk_orgs
import secret_box

log = logging.getLogger("job_scraper.orgs")

# What a seat can do. Deliberately small: every extra role is a new question at every
# permission check, and three cover the real cases (who pays and administers, who does
# the research, who may only look).
ROLES = ("org_admin", "analyst", "viewer")
# What each role may do beyond reading. `export` is taking rows out of the workspace;
# `manage_keys` is creating and revoking the organisation's API keys, which act with the
# organisation's whole entitlement and so belong to whoever answers for the account.
ROLE_ACTIONS = {"org_admin": frozenset({"export", "manage_keys"}), "analyst": frozenset({"export"}),
                "viewer": frozenset()}


def role_can(role: Optional[str], action: str) -> bool:
    """Whether a seat with this role may do `action`. An unknown role may only read."""
    return action in ROLE_ACTIONS.get(role or "", ())


WORKSPACES = {"employers": "Employers", "edu": "Universities", "gov": "Government",
              "quant": "Markets", "vc": "Investors"}

# Which of the four workspaces an organisation sees. Staff tag it in the ops console; a seat sees
# only its own audience's tabs and endpoints, whichever way it signed in (invited email, a Clerk
# domain join or SSO all end in an organization_members row). NULL means "not tagged yet": the
# seat gets a "your workspace is being set up" screen, never everything.
AUDIENCES = ("university", "government", "private_markets", "public_markets")
AUDIENCE_LABELS = {"university": "Universities and training", "government": "Government and policy",
                   "private_markets": "Private markets (VC, PE)", "public_markets": "Public markets"}
# The workspace key the web app uses for each audience (IA_PERSONAS in dashboard_template.html).
AUDIENCE_PERSONA = {"university": "edu", "government": "gov", "private_markets": "vc",
                    "public_markets": "quant"}


def clean_audience(raw) -> Optional[str]:
    """A valid audience, or None for "not set". Anything else is an error the console can show."""
    v = (raw or "").strip().lower() if isinstance(raw, str) else raw
    if not v:
        return None
    if v not in AUDIENCES:
        raise ValueError("audience must be one of: " + ", ".join(AUDIENCES))
    return v


# Entitlements by org tier. `None` means unlimited.
# intel_history_days: how far back /v1/intel/* may look (None = the whole panel). A pilot sees
# all of it (owner, 25 Dec 2026): what is limited is how long the pilot runs. datasets: the bulk
# daily Parquet panels under /v1/datasets (and the R2 mirror).
TIERS = {
    "trial":      {"seats": 2,  "api_calls_per_day": 500,    "bulk_export": False,
                   "intel_history_days": None, "datasets": False},
    # research: the same entitlements as team, sold at a lower price to universities,
    # statistical agencies, government workforce bodies and non-profit research (see
    # docs/gtm/pricing-strategy.md). A separate tier so the price is on the record.
    "research":   {"seats": 5,  "api_calls_per_day": 20000,  "bulk_export": True,
                   "intel_history_days": None, "datasets": True},
    "team":       {"seats": 5,  "api_calls_per_day": 20000,  "bulk_export": True,
                   "intel_history_days": None, "datasets": True},
    "enterprise": {"seats": 25, "api_calls_per_day": None,   "bulk_export": True,
                   "intel_history_days": None, "datasets": True},
}

# A trial organisation works until `trial_ends_at`, then every seat and key stops with a message
# that says the trial ended. Paid tiers have no clock: a contract, not this code, ends them.
# New trials are PILOT_DAYS long (owner, 25 Dec 2026) and store their end date when created. An
# organisation created before that has no stored end and keeps the TRIAL_DAYS it was promised.
PILOT_DAYS = 15
TRIAL_DAYS = 30


def trial_state(tier: str, created_at, trial_ends_at=None, now=None) -> dict:
    """{"trial": bool, "trial_ends_at": datetime|None, "trial_expired": bool} for one org."""
    if tier != "trial":
        return {"trial": False, "trial_ends_at": None, "trial_expired": False}
    now = now or datetime.datetime.now(datetime.timezone.utc)
    end = trial_ends_at
    if end is None and created_at is not None:
        end = created_at + datetime.timedelta(days=TRIAL_DAYS)
    if end is not None and end.tzinfo is None:
        end = end.replace(tzinfo=datetime.timezone.utc)
    return {"trial": True, "trial_ends_at": end,
            "trial_expired": bool(end is not None and now >= end)}


TRIAL_ENDED_MESSAGE = ("Your organisation's pilot has ended. Contact hello@guaqai.me "
                       "to move to a Research or Team plan; your data and seats are kept.")


def clamp_days(raw, ent: dict, default: int = 30) -> str:
    """The `days` value a tier may ask for, held to `intel_history_days` where a tier has one."""
    try:
        asked = int(raw if raw not in (None, "") else default)
    except (TypeError, ValueError):
        asked = default
    cap = (ent or {}).get("intel_history_days")
    return str(min(asked, int(cap)) if cap else asked)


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
-- Invite tokens are stored as sha256 hex (64 chars); hash any legacy plaintext (22 chars).
UPDATE organization_members SET invite_token = encode(sha256(convert_to(invite_token, 'UTF8')), 'hex')
    WHERE invite_token IS NOT NULL AND length(invite_token) <> 64;

-- Clerk Organizations mirror (see clerk_orgs.py). clerk_org_id is the organisation in Clerk;
-- deal_ref is the receipt or agreement the org was sold on, recorded by hand.
ALTER TABLE organizations ADD COLUMN IF NOT EXISTS clerk_org_id TEXT UNIQUE;
ALTER TABLE organizations ADD COLUMN IF NOT EXISTS suspended BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE organizations ADD COLUMN IF NOT EXISTS suspended_reason TEXT;
ALTER TABLE organizations ADD COLUMN IF NOT EXISTS deal_ref TEXT;
-- Trial clock: set at creation (PILOT_DAYS) and by extend_trial(). NULL, on organisations older
-- than that, means created_at + TRIAL_DAYS.
ALTER TABLE organizations ADD COLUMN IF NOT EXISTS trial_ends_at TIMESTAMPTZ;
-- Which workspace the org sees: university | government | private_markets | public_markets.
-- Set by staff in the ops console; NULL until then (see AUDIENCES).
ALTER TABLE organizations ADD COLUMN IF NOT EXISTS audience TEXT;
-- Seat-level: clerk_membership_id once accepted, clerk_invitation_id while pending.
ALTER TABLE organization_members ADD COLUMN IF NOT EXISTS clerk_membership_id TEXT;
ALTER TABLE organization_members ADD COLUMN IF NOT EXISTS clerk_invitation_id TEXT;
ALTER TABLE organization_members ADD COLUMN IF NOT EXISTS suspended BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE organizations ADD COLUMN IF NOT EXISTS workspaces TEXT[] NOT NULL DEFAULT '{}';
ALTER TABLE organization_members ADD COLUMN IF NOT EXISTS workspaces TEXT[];
"""


def _row(cur) -> Optional[dict]:
    r = cur.fetchone()
    if not r:
        return None
    return dict(zip([d[0] for d in cur.description], r))


def _rows(cur) -> list[dict]:
    cols = [d[0] for d in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


_SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


def clean_slug(raw: str) -> str:
    """The operator's chosen Clerk organisation slug, or "" for none. Clerk takes lowercase
    letters, digits and single hyphens; anything else is refused here with a message the
    console can show, rather than as an opaque 422 from Clerk."""
    s = (raw or "").strip().lower()
    if not s:
        return ""
    if not (3 <= len(s) <= 48) or not _SLUG_RE.match(s):
        raise ValueError("Slug must be 3-48 characters: lowercase letters, digits and single hyphens.")
    return s


def effective_workspaces(workspaces, audience):
    legacy = AUDIENCE_PERSONA.get(audience)
    return workspaces or ([legacy] if legacy else [])


def validate_workspaces(values):
    if not isinstance(values, list) or any(
        not isinstance(value, str) or value not in WORKSPACES for value in values
    ):
        raise ValueError("Choose valid B2B workspaces.")
    return list(dict.fromkeys(values))


def default_audience(workspaces, current=None):
    if AUDIENCE_PERSONA.get(current) in workspaces:
        return current
    return next((audience for workspace in workspaces
                 for audience, key in AUDIENCE_PERSONA.items() if workspace == key), None)


def create_org(conn, name: str, tier: str = "trial", billing_email: str = "",
               created_by: str = "", seats: Optional[int] = None, deal_ref: str = "",
               slug: str = "", audience: str = "", workspaces=None) -> dict:
    audience = clean_audience(audience)
    workspaces = validate_workspaces([] if workspaces is None else workspaces)
    if workspaces:
        audience = default_audience(workspaces, audience)
    tier = tier if tier in TIERS else "trial"
    seats = seats if seats is not None else TIERS[tier]["seats"]
    org_key = "org_" + secrets.token_urlsafe(9)
    name = name.strip()[:120]
    clerk_org_id = None
    if clerk_orgs.configured():
        # Clerk accepts lowercase letters, digits and "-" only. token_urlsafe emits upper case
        # and "_", so the key must be lowered and cleaned or every create answers 422 (141
        # failures in Sentry before this).
        chosen = clean_slug(slug)
        if chosen:
            # The operator named it: a clash is theirs to resolve, so it is reported as is.
            clerk_org_id = clerk_orgs.create_organization(name, chosen)
        else:
            base = "".join(c if c.isascii() and c.isalnum() else "-" for c in name.lower())
            base = re.sub(r"-+", "-", base).strip("-")[:40]
            suffix = re.sub(r"[^a-z0-9]+", "", org_key.lower())[3:9]
            first = base if len(base) >= 3 else (base + "-org" if base else "org-" + suffix)
            try:
                clerk_org_id = clerk_orgs.create_organization(name, first)
            except clerk_orgs.ClerkError as e:
                if e.status != 422:
                    raise
                # Most likely a name already taken: retry once with a random tail.
                clerk_org_id = clerk_orgs.create_organization(name, f"{first}-{suffix}")
    try:
        with conn.cursor() as cur:
            cur.execute("""
                INSERT INTO organizations (org_key, name, tier, seats_limit, billing_email, created_by,
                                           clerk_org_id, deal_ref, audience, workspaces, trial_ends_at)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,
                        CASE WHEN %s = 'trial' THEN NOW() + make_interval(days => %s) END)
                RETURNING id, org_key, name, tier, seats_limit, billing_email, is_active, created_at,
                          clerk_org_id, suspended, deal_ref, workspaces;
            """, (org_key, name, tier, seats, billing_email.strip()[:200], created_by,
                  clerk_org_id, (deal_ref or "").strip()[:200] or None, audience, workspaces,
                  tier, PILOT_DAYS))
            org = _row(cur)
        conn.commit()
    except Exception:
        # Keep Clerk and our table in step: an organisation only Clerk knows about is an
        # orphan nobody can see or delete from the console.
        try:
            conn.rollback()
        except Exception:
            pass
        if clerk_org_id:
            try:
                clerk_orgs.delete_organization(clerk_org_id)
            except Exception:
                log.warning("could not remove orphan Clerk org %s", clerk_org_id)
        raise
    log.info("org created: %s (%s, tier=%s, seats=%s)", name, org_key, tier, seats)
    return org


def list_orgs(conn) -> list[dict]:
    with conn.cursor() as cur:
        cur.execute("""
            SELECT o.id, o.org_key, o.name, o.tier, o.seats_limit, o.billing_email,
                   o.is_active, o.created_at, o.clerk_org_id, o.suspended, o.suspended_reason,
                   o.deal_ref, o.trial_ends_at, o.audience, o.workspaces,
                   COUNT(m.id) FILTER (WHERE m.is_active) AS seats_used
            FROM organizations o
            LEFT JOIN organization_members m ON m.org_id = o.id
            GROUP BY o.id ORDER BY o.created_at DESC;
        """)
        rows = _rows(cur)
    for r in rows:
        st = trial_state(r["tier"], r["created_at"], r.get("trial_ends_at"))
        r["trial_ends_at"] = st["trial_ends_at"]
        r["trial_expired"] = st["trial_expired"]
        r["workspaces"] = effective_workspaces(r["workspaces"], r["audience"])
    return rows


def set_audience(conn, org_key: str, audience) -> bool:
    """Tag an organisation with its audience (or clear it with ""). Takes effect on the next
    request: every gate reads the column fresh. Returns False for an unknown org."""
    audience = clean_audience(audience)
    with conn.cursor() as cur:
        cur.execute("SELECT workspaces FROM organizations WHERE org_key = %s FOR UPDATE", (org_key,))
        row = cur.fetchone()
        if row and row[0] and audience and AUDIENCE_PERSONA[audience] not in row[0]:
            raise ValueError("The default Intel audience must be an enabled workspace.")
        if row:
            cur.execute("UPDATE organizations SET audience = %s WHERE org_key = %s", (audience, org_key))
        ok = row is not None
    conn.commit()
    if ok:
        log.info("org %s audience -> %s", org_key, audience)
    return ok


def extend_trial(conn, org_key: str, days: int) -> bool:
    """Give a trial organisation `days` more from now (or from its current end, if later).
    Only trial organisations have a clock; returns False for any other tier or key."""
    days = max(1, min(int(days), 120))
    with conn.cursor() as cur:
        cur.execute("SELECT tier, created_at, trial_ends_at FROM organizations "
                    "WHERE org_key = %s AND is_active;", (org_key,))
        row = cur.fetchone()
        if not row or row[0] != "trial":
            return False
        now = datetime.datetime.now(datetime.timezone.utc)
        cur_end = trial_state("trial", row[1], row[2], now)["trial_ends_at"] or now
        cur.execute("UPDATE organizations SET trial_ends_at = %s WHERE org_key = %s;",
                    (max(cur_end, now) + datetime.timedelta(days=days), org_key))
    conn.commit()
    return True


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


def set_workspaces(conn, org_key, values):
    workspaces = validate_workspaces(values)
    with conn.cursor() as cur:
        cur.execute("SELECT audience FROM organizations WHERE org_key = %s AND is_active FOR UPDATE",
                    (org_key,))
        row = cur.fetchone()
        if row is None:
            raise ValueError("Organisation not found.")
        audience = default_audience(workspaces, row[0])
        cur.execute("UPDATE organizations SET workspaces = %s, audience = %s WHERE org_key = %s",
                    (workspaces, audience, org_key))
    conn.commit()


def add_seat(conn, org_key: str, email: str, role: str = "analyst",
             invited_by: str = "", workspaces=None) -> dict:
    """Grant a seat. The limit is enforced HERE, where the seat is created."""
    role = role if role in ROLES else "analyst"
    email = (email or "").strip().lower()
    if not email or "@" not in email:
        raise ValueError("a valid email is required")
    if workspaces is not None:
        workspaces = validate_workspaces(workspaces)

    with conn.cursor() as cur:
        cur.execute("""
            SELECT o.id, o.seats_limit,
                   COUNT(m.id) FILTER (WHERE m.is_active) AS used, o.clerk_org_id, o.workspaces, o.audience
            FROM organizations o LEFT JOIN organization_members m ON m.org_id = o.id
            WHERE o.org_key = %s AND o.is_active AND NOT o.suspended GROUP BY o.id;
        """, (org_key,))
        row = cur.fetchone()
        if not row:
            raise ValueError("organisation not found, suspended or inactive")
        org_id, limit, used, clerk_org_id, workspaces_enabled, audience = row
        allowed = effective_workspaces(workspaces_enabled, audience)
        if workspaces is not None and not set(workspaces).issubset(allowed):
            raise ValueError("Seat workspaces must be enabled on the organisation.")

        # Re-activating someone who was removed does not consume a new seat check if
        # there is room; it is the same person coming back.
        cur.execute("SELECT id, is_active FROM organization_members WHERE org_id=%s AND email=%s;",
                    (org_id, email))
        existing = cur.fetchone()

        if (existing is None or not existing[1]) and limit is not None and used >= limit:
            raise ValueError(f"seat limit reached ({used}/{limit}) - upgrade the tier or "
                             f"remove a seat first")

        token = secrets.token_urlsafe(16)   # shown to the inviter once; only its hash is stored
        cur.execute("""
            INSERT INTO organization_members (org_id, email, role, invited_by, invite_token, workspaces)
            VALUES (%s,%s,%s,%s,%s,%s)
            ON CONFLICT (org_id, email) DO UPDATE
              SET role = EXCLUDED.role, is_active = TRUE,
                  invited_by = COALESCE(NULLIF(EXCLUDED.invited_by, ''), organization_members.invited_by),
                  workspaces = COALESCE(EXCLUDED.workspaces, organization_members.workspaces),
                  invite_token = EXCLUDED.invite_token
            RETURNING id, email, role, is_active, invite_token, accepted_at, workspaces;
        """, (org_id, email, role, invited_by, secret_box.hash_token(token), workspaces))
        member = _row(cur)
        member["invite_token"] = token
    conn.commit()
    log.info("seat granted: %s -> %s as %s", email, org_key, role)
    if clerk_org_id:
        member.update(_mirror_seat_to_clerk(conn, member["id"], clerk_org_id, email, role))
    return member


def _mirror_seat_to_clerk(conn, member_id: int, clerk_org_id: str, email: str, role: str) -> dict:
    """Add the person to the Clerk organisation: a direct membership if they have signed in
    before, otherwise an invitation that Clerk emails. A Clerk failure is reported to the
    operator, and the seat stays saved, so re-adding the seat retries the sync."""
    with conn.cursor() as cur:
        cur.execute("SELECT clerk_id FROM organization_members WHERE id = %s;", (member_id,))
        bound = (cur.fetchone() or [None])[0]
    try:
        if bound:
            mid = clerk_orgs.add_member(clerk_org_id, bound, role)
            col, val, status = "clerk_membership_id", mid, "member_added"
        else:
            inv = clerk_orgs.invite(clerk_org_id, email, role)
            col, val, status = "clerk_invitation_id", inv, "invitation_sent"
    except clerk_orgs.ClerkError as e:
        log.error("clerk seat sync failed for %s: %s", email, e)
        return {"clerk_sync": "failed", "clerk_error": str(e)[:200]}
    if not configured_clerk():
        return {"clerk_sync": "skipped"}
    with conn.cursor() as cur:
        cur.execute(f"UPDATE organization_members SET {col} = %s WHERE id = %s;", (val, member_id))
    conn.commit()
    return {"clerk_sync": status}


def configured_clerk() -> bool:
    return clerk_orgs.configured()


def remove_seat(conn, org_key: str, email: str) -> bool:
    """Deactivate a seat. Refuses to remove the last active admin."""
    email = (email or "").strip().lower()
    clerk_ref = None
    with conn.cursor() as cur:
        cur.execute("SELECT id, clerk_org_id FROM organizations WHERE org_key=%s;", (org_key,))
        row = cur.fetchone()
        if not row:
            return False
        org_id, clerk_org_id = row

        cur.execute("""
            SELECT role, clerk_id, clerk_membership_id, clerk_invitation_id
            FROM organization_members WHERE org_id=%s AND email=%s AND is_active;
        """, (org_id, email))
        target = cur.fetchone()
        if not target:
            return False
        clerk_ref = (clerk_org_id, target[1], target[2], target[3])

        if target[0] == "org_admin":
            cur.execute("""
                SELECT COUNT(*) FROM organization_members
                WHERE org_id=%s AND is_active AND role='org_admin';
            """, (org_id,))
            if (cur.fetchone()[0] or 0) <= 1:
                raise ValueError("cannot remove the last admin - promote someone else first")

        cur.execute("""
            UPDATE organization_members SET is_active = FALSE, clerk_membership_id = NULL,
                   clerk_invitation_id = NULL
            WHERE org_id=%s AND email=%s;
        """, (org_id, email))
    conn.commit()
    _unmirror_seat(clerk_ref)
    return True


def _unmirror_seat(clerk_ref) -> None:
    """Take a removed seat out of Clerk: remove the membership, or revoke a pending invitation."""
    if not clerk_ref or not clerk_ref[0]:
        return
    clerk_org_id, clerk_user_id, membership_id, invitation_id = clerk_ref
    try:
        if clerk_user_id:
            clerk_orgs.remove_member(clerk_org_id, clerk_user_id)
        elif invitation_id:
            clerk_orgs.revoke_invitation(clerk_org_id, invitation_id)
    except clerk_orgs.ClerkError as e:
        # The seat is already off in our database, so access is gone; Clerk is the one to fix.
        log.error("clerk unmirror failed (org %s): %s", clerk_org_id, e)


def list_seats(conn, org_key: str) -> list[dict]:
    with conn.cursor() as cur:
        cur.execute("""
            SELECT m.email, m.role, m.is_active, m.clerk_id, m.accepted_at, m.created_at,
                   m.suspended, m.clerk_membership_id, m.clerk_invitation_id, m.workspaces
            FROM organization_members m
            JOIN organizations o ON o.id = m.org_id
            WHERE o.org_key = %s ORDER BY m.is_active DESC, m.created_at;
        """, (org_key,))
        return _rows(cur)


def membership_for(conn, clerk_id: str, verified_email: str = "", org_key=None) -> Optional[dict]:
    """Legacy single-seat entitlement. Employer routes select the requested seat explicitly."""
    if org_key is None:
        return _legacy_membership_for(conn, clerk_id, verified_email)
    memberships = memberships_for(conn, clerk_id, verified_email, org_key)
    return memberships[0] if memberships else None


def _legacy_membership_for(conn, clerk_id: str, verified_email: str = "") -> Optional[dict]:
    """The org entitlement this person has, if any.

    Matched on clerk_id first, then email - a seat is usually granted before the person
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
                   o.created_at AS org_created_at, o.trial_ends_at, m.clerk_id AS bound_to,
                   o.audience, o.workspaces, m.workspaces AS seat_workspaces
            FROM organization_members m
            JOIN organizations o ON o.id = m.org_id
            WHERE m.is_active AND NOT m.suspended AND o.is_active AND NOT o.suspended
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
        m["workspaces"] = [key for key in effective_workspaces(m["workspaces"], m["audience"])
                           if m["seat_workspaces"] is None or key in m["seat_workspaces"]]
        st = trial_state(m["tier"], m.pop("org_created_at", None), m.pop("trial_ends_at", None))
        m["trial_ends_at"], m["trial_expired"] = st["trial_ends_at"], st["trial_expired"]
    return m



# --- Lifecycle: suspend and reinstate, without losing data -------------------------------

def memberships_for(conn, clerk_id: str, verified_email: str = "", org_key=None) -> list[dict]:
    """The org entitlement this person has, if any.

    Matched on clerk_id first, then email - a seat is usually granted before the person
    has ever signed in, so email is the only handle that exists at invite time. The
    clerk_id is bound on first match so later lookups are exact.

    `verified_email` MUST be the Clerk-verified address (dashboard.verified_email_for),
    never a value from the request. And an email match only claims a seat nobody has
    claimed yet: this used to accept a client-supplied `email` and rebind a seat already
    bound to someone else, so naming an analyst's address took over their seat and
    minted an org API key on it.
    """
    if not clerk_id:
        return []
    email = (verified_email or "").strip()
    with conn.cursor() as cur:
        cur.execute("""
            SELECT o.id AS org_id, o.org_key, o.clerk_org_id, o.name, o.tier, o.seats_limit,
                   m.role, m.email, m.id AS member_id, m.clerk_id AS bound_to,
                   o.audience, o.workspaces, o.trial_ends_at, o.created_at, m.workspaces AS seat_workspaces, m.invited_by
            FROM organization_members m
            JOIN organizations o ON o.id = m.org_id
            WHERE m.is_active AND NOT m.suspended AND o.is_active AND NOT o.suspended
              AND (%s::text IS NULL OR o.org_key = %s)
              AND (m.clerk_id = %s
                   OR (%s <> '' AND m.clerk_id IS NULL AND lower(m.email) = lower(%s)))
            ORDER BY (m.clerk_id = %s) DESC NULLS LAST, m.id
            FOR UPDATE OF m;
        """, (org_key, org_key, clerk_id, email, email, clerk_id))
        memberships = _rows(cur)
        for member in memberships:
            if member.pop("bound_to") is None:
                cur.execute("""
                    UPDATE organization_members
                    SET clerk_id = %s, accepted_at = COALESCE(accepted_at, NOW())
                    WHERE id = %s;
                """, (clerk_id, member["member_id"]))
            seat_workspaces = member.pop("seat_workspaces")
            org_workspaces = member["workspaces"] or ["edu", "gov", "vc", "quant"]
            member["workspaces"] = [
                value for value in org_workspaces
                if (seat_workspaces is None or value in seat_workspaces)
                and (value != "employers" or (seat_workspaces is not None and member["invited_by"] not in ("", "clerk", None)))
            ]
            member["entitlements"] = TIERS.get(member["tier"], TIERS["trial"])
            state = trial_state(member["tier"], member["created_at"], member["trial_ends_at"])
            member.update(state)
    conn.commit()
    return memberships



# --- Lifecycle: suspend and reinstate, without losing data -------------------------------

def _seat_id(cur, org_key: str, email: str):
    cur.execute("""SELECT m.id, m.role, m.suspended, o.id FROM organization_members m
                   JOIN organizations o ON o.id = m.org_id
                   WHERE o.org_key = %s AND m.email = %s AND m.is_active;""",
                (org_key, (email or "").strip().lower()))
    return cur.fetchone()


def set_seat_suspended(conn, org_key: str, email: str, suspended: bool) -> dict:
    """Suspend or reinstate one seat. Access stops at once (membership_for checks it); the
    Clerk membership is left alone so reinstating is one click, not a new invitation."""
    with conn.cursor() as cur:
        row = _seat_id(cur, org_key, email)
        if not row:
            raise ValueError("no active seat for that email")
        member_id, role, _was, org_id = row
        if suspended and role == "org_admin":
            cur.execute("""SELECT COUNT(*) FROM organization_members
                           WHERE org_id=%s AND is_active AND NOT suspended AND role='org_admin';""",
                        (org_id,))
            if (cur.fetchone()[0] or 0) <= 1:
                raise ValueError("cannot suspend the last active admin")
        cur.execute("UPDATE organization_members SET suspended = %s WHERE id = %s;",
                    (suspended, member_id))
    conn.commit()
    log.info("seat %s %s on %s", email, "suspended" if suspended else "reinstated", org_key)
    return {"email": email, "suspended": suspended}


def set_org_suspended(conn, org_key: str, suspended: bool, reason: str = "") -> bool:
    """Suspend or reinstate a whole organisation. Its seats stop working; nothing is deleted."""
    with conn.cursor() as cur:
        cur.execute("""UPDATE organizations SET suspended = %s, suspended_reason = %s
                       WHERE org_key = %s;""",
                    (suspended, (reason or "").strip()[:200] or None if suspended else None, org_key))
        ok = cur.rowcount == 1
    conn.commit()
    return ok


def remove_org(conn, org_key: str) -> dict:
    """Deactivate an organisation and every seat in it, and take its members out of Clerk.
    The Clerk organisation itself is kept, so the record survives and can be restored."""
    with conn.cursor() as cur:
        cur.execute("""SELECT o.id, o.clerk_org_id FROM organizations o WHERE o.org_key = %s;""",
                    (org_key,))
        row = cur.fetchone()
        if not row:
            return {"removed": False}
        org_id, clerk_org_id = row
        cur.execute("""SELECT email, clerk_id, clerk_membership_id, clerk_invitation_id
                       FROM organization_members WHERE org_id = %s AND is_active;""", (org_id,))
        seats = cur.fetchall()
        cur.execute("UPDATE organization_members SET is_active = FALSE WHERE org_id = %s;", (org_id,))
        cur.execute("UPDATE organizations SET is_active = FALSE WHERE id = %s;", (org_id,))
    conn.commit()
    for _email, clerk_user, membership, invitation in seats:
        _unmirror_seat((clerk_org_id, clerk_user, membership, invitation))
    return {"removed": True, "seats_removed": len(seats)}


# --- Clerk events: keep our rows in step with Clerk's own organisation model ------------

def sync_clerk_event(conn, evt_type: str, data: dict) -> dict:
    """Apply one Clerk organisation event to our tables. Unknown types are ignored. The
    webhook handler records every event first, so a redelivery is not applied twice."""
    if evt_type in ("organization.updated", "organization.created"):
        return _org_upsert(conn, data)
    if evt_type == "organization.deleted":
        with conn.cursor() as cur:
            cur.execute("UPDATE organizations SET is_active = FALSE WHERE clerk_org_id = %s;",
                        (data.get("id"),))
        conn.commit()
        return {"organization": "deactivated"}
    if evt_type in ("organizationMembership.created", "organizationMembership.updated"):
        return _membership_upserted(conn, data)
    if evt_type == "organizationMembership.deleted":
        return _membership_gone(conn, data)
    if evt_type == "organizationInvitation.accepted":
        return _invitation_accepted(conn, data)
    if evt_type == "organizationInvitation.revoked":
        return _invitation_revoked(conn, data)
    return {"ignored": evt_type}


def _org_for(cur, clerk_org_id: str):
    cur.execute("SELECT id, seats_limit, workspaces FROM organizations WHERE clerk_org_id = %s;", (clerk_org_id,))
    return cur.fetchone()


def _org_upsert(conn, data: dict) -> dict:
    clerk_id = data.get("id")
    if not clerk_id:
        return {"organization": "no id"}
    with conn.cursor() as cur:
        cur.execute("UPDATE organizations SET name = COALESCE(NULLIF(%s,''), name) "
                    "WHERE clerk_org_id = %s;", ((data.get("name") or "")[:120], clerk_id))
        hit = cur.rowcount
    conn.commit()
    return {"organization": "updated" if hit else "unknown to us"}


def _membership_upserted(conn, data: dict) -> dict:
    org_ref = (data.get("organization") or {}).get("id")
    user = data.get("public_user_data") or {}
    email = (user.get("identifier") or "").strip().lower()
    clerk_user = user.get("user_id") or ""
    membership_id = data.get("id") or ""
    role = "org_admin" if data.get("role") == "org:admin" else "analyst"
    with conn.cursor() as cur:
        org = _org_for(cur, org_ref)
        if not org:
            conn.rollback()
            return {"membership": "organisation not ours"}
        org_id, limit, workspaces = org
        cur.execute("""SELECT id FROM organization_members
                       WHERE org_id = %s AND (clerk_id = %s OR (clerk_id IS NULL AND lower(email) = %s))
                       ORDER BY (clerk_id = %s) DESC NULLS LAST LIMIT 1;""",
                    (org_id, clerk_user, email, clerk_user))
        seat = cur.fetchone()
        if seat:
            cur.execute("""UPDATE organization_members SET clerk_id = %s, clerk_membership_id = %s,
                           clerk_invitation_id = NULL, accepted_at = COALESCE(accepted_at, NOW()),
                           role = CASE WHEN %s THEN role ELSE %s END WHERE id = %s;""",
                        (clerk_user, membership_id, "employers" in workspaces, role, seat[0]))
            outcome = "linked"
        elif "employers" in workspaces:
            conn.rollback()
            return {"membership": "employer seat requires Ops registration"}
        else:
            # Joined in Clerk without a seat from us. Honour the limit: a membership we did not
            # grant is taken back out of Clerk rather than silently given a seat.
            cur.execute("SELECT COUNT(*) FROM organization_members WHERE org_id=%s AND is_active;",
                        (org_id,))
            used = cur.fetchone()[0]
            if limit is not None and used >= limit:
                conn.commit()
                try:
                    clerk_orgs.remove_member(org_ref, clerk_user)
                except clerk_orgs.ClerkError as e:
                    log.error("could not remove over-limit member: %s", e)
                return {"membership": "removed: no seat available"}
            cur.execute("""INSERT INTO organization_members (org_id, email, clerk_id, clerk_membership_id,
                           role, accepted_at, invited_by)
                           VALUES (%s,%s,%s,%s,%s,NOW(),'clerk');""",
                        (org_id, email or clerk_user, clerk_user, membership_id, role))
            outcome = "created"
    conn.commit()
    return {"membership": outcome}


def _membership_gone(conn, data: dict) -> dict:
    membership_id = data.get("id") or ""
    with conn.cursor() as cur:
        cur.execute("""UPDATE organization_members SET is_active = FALSE, clerk_membership_id = NULL
                       WHERE clerk_membership_id = %s;""", (membership_id,))
        hit = cur.rowcount
    conn.commit()
    return {"membership": "deactivated" if hit else "unknown to us"}


def _invitation_accepted(conn, data: dict) -> dict:
    email = (data.get("email_address") or "").strip().lower()
    with conn.cursor() as cur:
        cur.execute("""UPDATE organization_members SET accepted_at = COALESCE(accepted_at, NOW()),
                       clerk_invitation_id = NULL WHERE clerk_invitation_id = %s
                       OR (lower(email) = %s AND accepted_at IS NULL AND is_active);""",
                    (data.get("id") or "", email))
        hit = cur.rowcount
    conn.commit()
    return {"invitation": "accepted" if hit else "unknown to us"}


def _invitation_revoked(conn, data: dict) -> dict:
    with conn.cursor() as cur:
        cur.execute("""UPDATE organization_members SET is_active = FALSE, clerk_invitation_id = NULL
                       WHERE clerk_invitation_id = %s AND accepted_at IS NULL;""",
                    (data.get("id") or "",))
        hit = cur.rowcount
    conn.commit()
    return {"invitation": "revoked" if hit else "unknown to us"}
