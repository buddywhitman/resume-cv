"""What a free account gets: every list is its best FREE_TIER_ROWS (15) matches, and it may
apply to APPLY_LIMIT (10) different roles a day. The 11th asks for a plan.

Until 2026-12-24 the feed itself ran on a ledger of ten roles a day. It left people with one or
two roles: the onboarding wizard loaded a feed behind itself with a blank profile, those ten
filled the day's ledger, and the real feed could then show only the few that overlapped. The
feed no longer has a ledger; the gate moved to Apply.

* signed-in free account -> keyed by the account, so a second browser or device shares it;
* anonymous visitor -> keyed by a salted hash of the address (not the browser: a user agent is
  one header away from a fresh ledger).
* A ledger entry expires 24 hours after it was made (WINDOW_DAYS).

The map is the exception: it keeps a ledger of the roles it has shown (its own `surface`), so a
free visitor cannot walk every pin. Paid accounts touch neither. The pick itself is a pure
function, `pick`, so the rule is testable without a database.
"""
import hashlib
import os

CAP = max(15, int(os.getenv("FREE_TIER_ROWS", "15")))
WINDOW_DAYS = int(os.getenv("FREE_REVEAL_WINDOW_DAYS", "1"))   # per day, not per lifetime
APPLY_LIMIT = int(os.getenv("FREE_APPLY_LIMIT", "10"))
_SALT = os.getenv("FREE_REVEAL_SALT", "employed-free-reveals-v1")

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS free_reveals (
    visitor    TEXT        NOT NULL,
    job_id     BIGINT      NOT NULL,
    first_seen TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (visitor, job_id)
);
CREATE INDEX IF NOT EXISTS idx_free_reveals_seen ON free_reveals (first_seen);
"""


def visitor_key(clerk_id: str, ip: str, surface: str = "") -> str:
    """`u:<id>` for a signed-in account, `a:<hash>` for an address. Never the raw address.

    `surface` gives a surface its own ten (the map counts separately from the feed and the
    swipe stack, so spending the map's ten never empties the feed). "" is the feed ledger."""
    tag = ("|" + surface) if surface else ""
    if clerk_id and clerk_id.startswith("user_"):
        return "u:" + clerk_id + tag
    return "a:" + hashlib.sha256(f"{_SALT}|{ip or 'unknown'}{tag}".encode("utf-8")).hexdigest()[:24]


def pick(candidates, held, cap=CAP):
    """Which of `candidates` (ids, best first) this visitor may see.

    Roles already in the ledger stay visible wherever they are asked for; new ones fill the
    slots that are left, best first; nothing else is let through. The result keeps the order of
    `candidates`, so the page still reads as ranked."""
    held = set(held)
    room = max(0, cap - len(held))
    allowed, fresh = set(), []
    for jid in candidates:
        if jid is None or jid in allowed:
            continue
        if jid in held:
            allowed.add(jid)
        elif room > 0:
            allowed.add(jid)
            fresh.append(jid)
            room -= 1
    out, seen = [], set()
    for j in candidates:
        if j in allowed and j not in seen:
            seen.add(j)
            out.append(j)
    return out, fresh


def admit(conn, visitor: str, candidates, cap: int = CAP):
    """`admit_left` without the count of slots left (the original signature)."""
    visible, withheld, _ = admit_left(conn, visitor, candidates, cap)
    return visible, withheld


def left(conn, visitor: str, cap: int = CAP) -> int:
    """How many fresh roles this visitor may still be shown (read-only)."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT COUNT(*) FROM free_reveals fr JOIN jobs j ON j.id = fr.job_id AND j.is_active "
            "WHERE fr.visitor = %s AND fr.first_seen >= NOW() - make_interval(days => %s)",
            (visitor, WINDOW_DAYS))
        held = cur.fetchone()[0]
    conn.rollback()
    return max(0, cap - int(held))


def admit_left(conn, visitor: str, candidates, cap: int = CAP, rotate: bool = False):
    """Run `pick` against the stored ledger and record what it newly let through.

    Returns (visible ids in candidate order, how many candidates were withheld, slots still
    free after this call). `rotate` (the feed, not the map) lets the ledger move to this list when it
    would otherwise show nothing. Serialised per
    visitor with an advisory lock, so two tabs asking at once cannot both claim the last slot."""
    ids = [int(c) for c in candidates if c is not None]
    with conn.cursor() as cur:
        cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (visitor,))
        cur.execute(
            "DELETE FROM free_reveals fr WHERE fr.visitor = %s AND ("
            "fr.first_seen < NOW() - make_interval(days => %s) OR NOT EXISTS ("
            "SELECT 1 FROM jobs j WHERE j.id = fr.job_id AND j.is_active))",
            (visitor, WINDOW_DAYS))
        cur.execute("SELECT job_id FROM free_reveals WHERE visitor = %s", (visitor,))
        held = {r[0] for r in cur.fetchall()}
        visible, fresh = pick(ids, held, cap)
        if rotate and ids and not visible and held:
            # The day's ten were spent on other roles (another view, the map, an earlier profile)
            # and none of them is in this list: the visitor would see an empty page while the
            # header counts hundreds of matches. A free account always sees its ten, so the
            # ledger moves on to this list instead (the old ones leave it; the cap is unchanged).
            cur.execute("DELETE FROM free_reveals WHERE visitor = %s", (visitor,))
            held = set()
            visible, fresh = pick(ids, held, cap)
        for jid in fresh:
            cur.execute("INSERT INTO free_reveals (visitor, job_id) VALUES (%s, %s) "
                        "ON CONFLICT DO NOTHING", (visitor, jid))
    conn.commit()
    return visible, len(set(ids)) - len(visible), max(0, cap - len(held) - len(fresh))


def _held_applies(cur, visitor: str):
    cur.execute("SELECT job_id FROM free_reveals WHERE visitor = %s "
                "AND first_seen >= NOW() - make_interval(days => %s)", (visitor, WINDOW_DAYS))
    return [r[0] for r in cur.fetchall()]


def applied(conn, visitor: str):
    """The roles this visitor has used an application on today (read-only)."""
    with conn.cursor() as cur:
        ids = _held_applies(cur, visitor)
    conn.rollback()
    return ids


def claim_apply(conn, visitor: str, job_id: int, limit: int = APPLY_LIMIT):
    """(allowed, ids used today). Opening a role already counted is free; a new one takes a
    slot while there is one. Serialised per visitor, so two tabs cannot both take the last."""
    with conn.cursor() as cur:
        cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (visitor,))
        cur.execute("DELETE FROM free_reveals WHERE visitor = %s "
                    "AND first_seen < NOW() - make_interval(days => %s)", (visitor, WINDOW_DAYS))
        ids = _held_applies(cur, visitor)
        allowed = job_id in ids or len(ids) < limit
        if allowed and job_id not in ids:
            cur.execute("INSERT INTO free_reveals (visitor, job_id) VALUES (%s, %s) "
                        "ON CONFLICT DO NOTHING", (visitor, job_id))
            ids = ids + [job_id]
    conn.commit()
    return allowed, ids
