"""A university's programmes, shared by every seat of the organisation (GET and POST /api/edu/programmes).

Before this a syllabus lived in one person's settings, so the dean could not see what a head of department had
uploaded. Now a programme belongs to the organisation. Each save is a new version with its author and time, a
save made on an old version is refused with the newer one, and nothing is ever overwritten: earlier versions stay.

Who may do what is decided by `may` and nowhere else:

    org_admin                      everything, including departments and what each seat may change
    analyst, academic desk         publishes in their own department; with no department, everywhere
    analyst, any other desk        proposes; someone who may publish there accepts or declines
    viewer                         reads

A seat with no desk set counts as academic, so a small team works without any set-up. The desk here is set by
an admin and carries rights; `persona_prefs.edu.desk` is what a person says of themselves and only picks the tab
that opens first. The organisation comes from the signed-in seat, never from the request.

Someone without a university seat (staff, a demo link) has no shared list: `state` is None and the workspace
keeps to the programmes in their own settings.
"""
from __future__ import annotations

import json
from typing import Optional

DESKS = ("leadership", "academic", "placement", "faculty")
MAX_PROGRAMMES = 60          # labour_market_edu.MAX_FIELDS: one question can name no more
MAX_UNITS = 40
MAX_BATCH = 30

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS edu_units (
    id          SERIAL PRIMARY KEY,
    org_id      INTEGER NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    name        TEXT NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (org_id, name)
);
CREATE TABLE IF NOT EXISTS edu_programmes (
    org_id      INTEGER NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    id          TEXT NOT NULL,
    unit_id     INTEGER REFERENCES edu_units(id) ON DELETE SET NULL,
    version     INTEGER,                      -- the published version; NULL while it is only proposed
    removed_at  TIMESTAMPTZ,
    PRIMARY KEY (org_id, id)
);
CREATE TABLE IF NOT EXISTS edu_programme_versions (
    org_id        INTEGER NOT NULL,
    programme_id  TEXT NOT NULL,
    version       INTEGER NOT NULL,
    base_version  INTEGER,                    -- the published version it was made from
    state         TEXT NOT NULL CHECK (state IN ('proposed', 'published', 'declined', 'withdrawn')),
    body          JSONB NOT NULL,
    author        TEXT,                       -- Clerk id
    created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    decided_by    TEXT,
    decided_at    TIMESTAMPTZ,
    PRIMARY KEY (org_id, programme_id, version),
    FOREIGN KEY (org_id, programme_id) REFERENCES edu_programmes (org_id, id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_edu_versions_author ON edu_programme_versions (author);
CREATE INDEX IF NOT EXISTS idx_edu_versions_open ON edu_programme_versions (org_id) WHERE state = 'proposed';
ALTER TABLE organization_members ADD COLUMN IF NOT EXISTS desk TEXT;
-- No ON DELETE: an empty unit_id means the whole institution, so deleting a department must not widen anyone.
ALTER TABLE organization_members ADD COLUMN IF NOT EXISTS unit_id INTEGER REFERENCES edu_units(id);
"""


class Conflict(Exception):
    """Someone published first. `current` is what they published, by programme id."""

    def __init__(self, current: dict):
        super().__init__("changed since you opened it")
        self.current = current


def seat_of(cur, member_id: int, clerk_id: str) -> dict:
    """The rights a seat carries, read from its own row."""
    cur.execute("SELECT org_id, role, lower(email), COALESCE(desk, 'academic'), unit_id FROM organization_members WHERE id = %s", (member_id,))
    return dict(zip(("org_id", "role", "email", "desk", "unit_id"), cur.fetchone()), clerk_id=clerk_id)


def may(who: dict, action: str, unit_id: Optional[int] = None) -> bool:
    """`publish` and `propose` a programme of department `unit_id` (None: the institution's own), or `manage`
    departments and seats."""
    if who["role"] == "org_admin":
        return True
    if who["role"] != "analyst" or action == "manage":
        return False
    if action == "propose":
        return True
    return action == "publish" and who["desk"] == "academic" and who["unit_id"] in (None, unit_id)


def _need(who: dict, action: str, unit_id: Optional[int] = None) -> None:
    if not may(who, action, unit_id):
        raise PermissionError({"publish": "Your seat cannot change this programme. Propose the change instead.",
                               "propose": "Your seat can read programmes. Ask your organisation admin to change it.",
                               "manage": "Only an organisation admin can change departments and seats."}[action])


def _unit(cur, who: dict, raw) -> Optional[int]:
    if raw in (None, ""):
        return None
    try:
        unit = int(raw)
    except (TypeError, ValueError):
        raise ValueError("unit_id must be a number.") from None
    cur.execute("SELECT 1 FROM edu_units WHERE id = %s AND org_id = %s", (unit, who["org_id"]))
    if not cur.fetchone():
        raise ValueError("That department is not in your organisation.")
    return unit


def _clean(raw) -> dict:
    import intel
    recs = intel.clean_edu_programmes([raw])
    if not recs:
        raise ValueError("A programme needs a name.")
    return recs[0]


# ---- reading ---------------------------------------------------------------------------------
_PUBLISHED = """SELECT p.id, p.unit_id, v.version, v.body, v.created_at, m.email
                FROM edu_programmes p
                JOIN edu_programme_versions v ON v.org_id = p.org_id AND v.programme_id = p.id AND v.version = p.version
                LEFT JOIN LATERAL (SELECT lower(email) AS email FROM organization_members
                                   WHERE org_id = p.org_id AND clerk_id = v.author LIMIT 1) m ON TRUE
                WHERE p.org_id = %s AND p.removed_at IS NULL"""


def _published(cur, who: dict, ids=None) -> list:
    cur.execute(_PUBLISHED + (" AND p.id = ANY(%s)" if ids is not None else "") + " ORDER BY lower(v.body->>'name'), p.id",
                (who["org_id"],) + ((list(ids),) if ids is not None else ()))
    return [{**body, "id": pid, "unit_id": unit, "version": ver, "changed_by": by, "changed_at": at.isoformat(),
             "can_edit": may(who, "publish", unit)} for pid, unit, ver, body, at, by in cur.fetchall()]


def state(cur, who: Optional[dict]) -> Optional[dict]:
    """Everything the workspace shows, already cut to what this seat may see and do."""
    if not who:
        return None
    progs = _published(cur, who)
    by_id = {p["id"]: p for p in progs}
    cur.execute("""SELECT v.programme_id, v.version, v.base_version, v.body, v.created_at, v.author, p.unit_id,
                          (SELECT lower(email) FROM organization_members WHERE org_id = v.org_id AND clerk_id = v.author LIMIT 1)
                   FROM edu_programme_versions v JOIN edu_programmes p ON p.org_id = v.org_id AND p.id = v.programme_id
                   WHERE v.org_id = %s AND v.state = 'proposed' ORDER BY v.created_at DESC""", (who["org_id"],))
    proposals = []
    for pid, ver, base, body, at, author, unit, by in cur.fetchall():
        now = (by_id.get(pid) or {}).get("skills") or []
        proposals.append({"id": pid, "version": ver, "name": body["name"], "unit_id": unit, "new": pid not in by_id,
                          "added": [s for s in body["skills"] if s not in now], "dropped": [s for s in now if s not in body["skills"]],
                          "by": by, "at": at.isoformat(), "mine": author == who["clerk_id"], "body": body,
                          "stale": base != (by_id.get(pid) or {}).get("version"), "can_decide": may(who, "publish", unit)})
    cur.execute("SELECT id, name FROM edu_units WHERE org_id = %s ORDER BY lower(name)", (who["org_id"],))
    units = [{"id": i, "name": n} for i, n in cur.fetchall()]
    cur.execute("SELECT COUNT(*) FROM campus_cohorts WHERE org_id = %s AND is_active", (who["org_id"],))
    cohorts = cur.fetchone()[0]
    out = {"cohorts": cohorts, "programmes": progs, "proposals": proposals, "units": units,
           "me": {"email": who["email"], "desk": who["desk"], "unit_id": who["unit_id"]}, "desks": list(DESKS),
           "can": {"propose": may(who, "propose"), "publish": may(who, "publish", who["unit_id"]),
                   "institution": may(who, "publish"), "manage": may(who, "manage")}}
    if out["can"]["manage"]:
        cur.execute("""SELECT lower(email), role, COALESCE(desk, 'academic'), unit_id FROM organization_members
                       WHERE org_id = %s AND is_active ORDER BY 1""", (who["org_id"],))
        out["seats"] = [dict(zip(("email", "role", "desk", "unit_id"), r)) for r in cur.fetchall()]
    return out


# ---- writing ---------------------------------------------------------------------------------
def _lock(cur, who: dict, ids: list) -> dict:
    """The rows being changed, held in one order until commit: {id: (unit_id, live version or None)}."""
    cur.execute("SELECT id, unit_id, CASE WHEN removed_at IS NULL THEN version END FROM edu_programmes "
                "WHERE org_id = %s AND id = ANY(%s) ORDER BY id FOR UPDATE", (who["org_id"], list(ids)))
    return {i: (u, v) for i, u, v in cur.fetchall()}


def _check(cur, who: dict, rows: dict, asked: dict) -> None:
    stale = [i for i, base in asked.items() if (rows.get(i) or (None, None))[1] != base]
    if stale:
        raise Conflict({p["id"]: p for p in _published(cur, who, stale)})


def _add_version(cur, who: dict, pid: str, body: dict, base: Optional[int], publish: bool) -> int:
    cur.execute("""INSERT INTO edu_programme_versions (org_id, programme_id, version, base_version, state, body, author)
                   SELECT %s, %s, COALESCE(MAX(version), 0) + 1, %s, %s, %s, %s FROM edu_programme_versions
                   WHERE org_id = %s AND programme_id = %s RETURNING version""",
                (who["org_id"], pid, base, "published" if publish else "proposed", json.dumps(body), who["clerk_id"], who["org_id"], pid))
    return cur.fetchone()[0]


def save(cur, who: dict, items: list) -> dict:
    """Each item is {programme, base_version, unit_id?}; all are saved or none. Published where this seat may
    publish, otherwise proposed. Returns {"published": [ids], "proposed": [ids]}."""
    _need(who, "propose")
    if not isinstance(items, list) or not 1 <= len(items) <= MAX_BATCH or not all(isinstance(i, dict) for i in items):
        raise ValueError(f"Send between 1 and {MAX_BATCH} programmes.")
    recs = {}
    for it in items:
        rec = _clean(it.get("programme"))
        recs[rec["id"]] = (rec, it)
    cur.execute("SELECT 1 FROM organizations WHERE id = %s FOR NO KEY UPDATE", (who["org_id"],))      # the cap, and two first saves of one id
    rows = _lock(cur, who, recs)
    _check(cur, who, rows, {i: it.get("base_version") for i, (_r, it) in recs.items()})
    cur.execute("SELECT COUNT(*) FROM edu_programmes WHERE org_id = %s AND removed_at IS NULL AND version IS NOT NULL AND id <> ALL(%s)",
                (who["org_id"], list(recs)))
    if cur.fetchone()[0] + len(recs) > MAX_PROGRAMMES:
        raise ValueError(f"An organisation holds {MAX_PROGRAMMES} programmes.")
    out = {"published": [], "proposed": []}
    for pid, (rec, it) in recs.items():
        old_unit, live = rows.get(pid) or (None, None)
        # A new programme from someone in a department belongs to that department.
        unit = _unit(cur, who, it["unit_id"]) if "unit_id" in it else old_unit if live else who["unit_id"]
        publish = may(who, "publish", unit) and (live is None or may(who, "publish", old_unit))
        if live and not publish:
            unit = old_unit                                     # a proposal changes the syllabus, not where it belongs
        cur.execute("""INSERT INTO edu_programmes (org_id, id, unit_id) VALUES (%s, %s, %s) ON CONFLICT (org_id, id) DO NOTHING""",
                    (who["org_id"], pid, unit))
        if not publish:                                         # one open proposal per person: the latest
            cur.execute("""UPDATE edu_programme_versions SET state = 'withdrawn', decided_at = NOW() WHERE org_id = %s AND programme_id = %s
                           AND state = 'proposed' AND author = %s""", (who["org_id"], pid, who["clerk_id"]))
        ver = _add_version(cur, who, pid, rec, live, publish)
        if publish:
            cur.execute("UPDATE edu_programmes SET version = %s, unit_id = %s, removed_at = NULL WHERE org_id = %s AND id = %s",
                        (ver, unit, who["org_id"], pid))
        elif live is None:
            cur.execute("UPDATE edu_programmes SET unit_id = %s WHERE org_id = %s AND id = %s", (unit, who["org_id"], pid))
        out["published" if publish else "proposed"].append(pid)
    return out


def decide(cur, who: dict, pid, version, accept: bool) -> None:
    """Accept or decline a proposal. Its author may withdraw it."""
    pid = str(pid or "")
    unit, live = _lock(cur, who, [pid]).get(pid) or (None, None)
    cur.execute("""SELECT base_version, author FROM edu_programme_versions WHERE org_id = %s AND programme_id = %s AND version = %s
                   AND state = 'proposed'""", (who["org_id"], pid, version if isinstance(version, int) else -1))
    row = cur.fetchone()
    if not row:
        raise ValueError("That proposal has already been decided.")
    base, author = row
    own = author == who["clerk_id"]
    if accept or not own:
        _need(who, "publish", unit)
    if accept:
        if base != live:
            raise Conflict({p["id"]: p for p in _published(cur, who, [pid])})
        cur.execute("UPDATE edu_programmes SET version = %s, removed_at = NULL WHERE org_id = %s AND id = %s", (version, who["org_id"], pid))
    cur.execute("""UPDATE edu_programme_versions SET state = %s, decided_by = %s, decided_at = NOW()
                   WHERE org_id = %s AND programme_id = %s AND version = %s""",
                ("published" if accept else "withdrawn" if own else "declined", who["clerk_id"], who["org_id"], pid, version))


def remove(cur, who: dict, items: list) -> int:
    """Take programmes off the list. Their versions stay, and saving the same id brings one back."""
    if not isinstance(items, list) or len(items) > MAX_PROGRAMMES or not all(isinstance(i, dict) for i in items):
        raise ValueError("remove must be a list of {id, base_version}.")
    asked = {str(i.get("id") or ""): i.get("base_version") for i in items}
    rows = _lock(cur, who, asked)
    for i in asked:
        _need(who, "publish", (rows.get(i) or (None, None))[0])
    _check(cur, who, rows, asked)
    cur.execute("UPDATE edu_programmes SET removed_at = NOW() WHERE org_id = %s AND id = ANY(%s)", (who["org_id"], list(asked)))
    return cur.rowcount


def set_unit(cur, who: dict, body: dict) -> None:
    """{name} adds a department; {id, remove: true} deletes one that no seat belongs to."""
    _need(who, "manage")
    if body.get("remove") is True:
        unit = _unit(cur, who, body.get("id"))
        cur.execute("SELECT COUNT(*) FROM organization_members WHERE unit_id = %s AND is_active", (unit,))
        n = cur.fetchone()[0]
        if n:
            raise ValueError(f"{n} seat{'s belong' if n > 1 else ' belongs'} to this department. Move {'them' if n > 1 else 'it'} first.")
        # A seat that was removed may come back: with the least it could do, not the most.
        cur.execute("UPDATE organization_members SET unit_id = NULL, desk = 'faculty' WHERE unit_id = %s", (unit,))
        cur.execute("DELETE FROM edu_units WHERE id = %s AND org_id = %s", (unit, who["org_id"]))
        return
    name = " ".join(str(body.get("name") or "").replace("\x00", "").split())[:80]
    if not name:
        raise ValueError("A department needs a name.")
    cur.execute("SELECT COUNT(*) FROM edu_units WHERE org_id = %s", (who["org_id"],))
    if cur.fetchone()[0] >= MAX_UNITS:
        raise ValueError(f"An organisation holds {MAX_UNITS} departments.")
    cur.execute("INSERT INTO edu_units (org_id, name) VALUES (%s, %s) ON CONFLICT DO NOTHING", (who["org_id"], name))


def set_seat(cur, who: dict, body: dict) -> None:
    """{email, desk, unit_id}: what an analyst seat may change. Roles and seats themselves are not touched here."""
    _need(who, "manage")
    if body.get("desk") not in DESKS:
        raise ValueError("desk must be one of: " + ", ".join(DESKS) + ".")
    cur.execute("UPDATE organization_members SET desk = %s, unit_id = %s WHERE org_id = %s AND lower(email) = lower(%s) AND is_active",
                (body["desk"], _unit(cur, who, body.get("unit_id")), who["org_id"], str(body.get("email") or "")))
    if cur.rowcount != 1:
        raise ValueError("That person has no seat in your organisation.")


def set_cohort(cur, who: dict, body: dict) -> None:
    """{id, link: bool} opens or closes the student cohort's report link (an admin). {id, programmes: [ids]} says which
    of the organisation's programmes the cohort is taught (someone who may publish for the whole institution)."""
    def change(col, value):
        cur.execute(f"UPDATE campus_cohorts SET {col} = %s WHERE id = %s AND org_id = %s AND is_active",
                    (value, body["id"] if isinstance(body.get("id"), int) else -1, who["org_id"]))
        if cur.rowcount != 1:
            raise ValueError("That cohort is not in your organisation.")
    if isinstance(body.get("link"), bool):
        _need(who, "manage")
        change("link_off", not body["link"])
    if isinstance(body.get("programmes"), list):
        _need(who, "publish")
        progs = _published(cur, who, [str(i) for i in body["programmes"][:MAX_PROGRAMMES]])
        if not progs:
            raise ValueError("Choose at least one of your organisation's programmes.")
        change("syllabus_skills", sorted({s for p in progs for s in p["skills"]}))


def apply(cur, who: Optional[dict], body: dict) -> dict:
    """One POST. Returns what was done; the caller adds the new state."""
    if not who:
        raise PermissionError("Sharing programmes needs a university seat.")
    out: dict = {}
    if "remove" in body:
        out["removed"] = remove(cur, who, body["remove"])
    if "save" in body:
        out.update(save(cur, who, body["save"]))
    if isinstance(body.get("decide"), dict):
        decide(cur, who, body["decide"].get("id"), body["decide"].get("version"), body["decide"].get("accept") is True)
    if isinstance(body.get("unit"), dict):
        set_unit(cur, who, body["unit"])
    if isinstance(body.get("seat"), dict):
        set_seat(cur, who, body["seat"])
    if isinstance(body.get("cohort"), dict):
        set_cohort(cur, who, body["cohort"])
    return out


# ---- a person's own data ---------------------------------------------------------------------
def export(cur, clerk_id: str) -> list:
    cur.execute("""SELECT programme_id, version, state, body, created_at FROM edu_programme_versions WHERE author = %s
                   ORDER BY created_at""", (clerk_id,))
    return [dict(zip(("programme", "version", "state", "body", "created_at"), r)) for r in cur.fetchall()]


def forget(cur, clerk_id: str) -> int:
    """The programmes belong to the organisation; the person's name comes off them."""
    cur.execute("UPDATE edu_programme_versions SET author = NULL WHERE author = %s", (clerk_id,))
    n = cur.rowcount
    cur.execute("UPDATE edu_programme_versions SET decided_by = NULL WHERE decided_by = %s", (clerk_id,))
    return n + cur.rowcount
