"""The free tier's ten roles, counted per visitor across every surface.

Before this the cap lived in each endpoint: the feed cut its own list to ten, and the map cut
each pin to a few. Both reset whenever the question changed, so a free visitor could see a
different ten by switching pins, editing the onboarding answers, changing the sort or paging
the filters. A free visitor now has one ledger of the roles the product has shown them. Once it
holds the cap, nothing new is shown to them anywhere: the same roles keep appearing, wherever
they are asked for, and every other role stays behind the upgrade.

* signed-in free account -> keyed by the account, so a second browser or device shares it;
* anonymous visitor -> keyed by a salted hash of the address (not the browser: a user agent is
  one header away from a fresh ledger).
* A role leaves the ledger when the employer takes it down (so the slot is not wasted on a dead
  posting) and 24 hours after it was first shown (WINDOW_DAYS): the free tier is ten roles a day.

Paid accounts never touch it. The pick itself is a pure function, `pick`, so the rule is
testable without a database.
"""
import hashlib
import os

CAP = int(os.getenv("FREE_TIER_ROWS", "10"))
WINDOW_DAYS = int(os.getenv("FREE_REVEAL_WINDOW_DAYS", "1"))   # ten roles per day, not per lifetime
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
