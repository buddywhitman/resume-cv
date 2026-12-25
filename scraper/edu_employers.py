"""The placement office's own employer list: a stage, an owner, a next step and a contact for each
employer, shared by every seat of an organisation (GET and POST /api/edu/employers).

The market side of the Employers page comes from lm_programme and lm_unit; this holds only what the
office typed. A contact is always typed by a person: we never suggest, look up or fill one in.

One row per (scope, company). The scope is `org:<id>` for a seat and `user:<clerk id>` for someone with no
organisation (staff, or a person trying the workspace), so two seats see the same row and no other
organisation can name it: the scope is worked out from the signed-in seat, never read from the request.
"""
from __future__ import annotations

import datetime
from typing import Optional

STAGES = ("To contact", "Contacted", "Meeting booked", "Visiting campus", "Recruited", "Not this year")
MAX_ROWS = 2000          # one organisation's list
MAX_MOVE = 500
LIMITS = {"company": 200, "contact": 200, "note": 1000, "owner": 254}

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS edu_employers (
    scope         TEXT NOT NULL,               -- org:<organizations.id> or user:<clerk_id>
    company       TEXT NOT NULL,
    stage         TEXT NOT NULL DEFAULT 'To contact',
    owner         TEXT,                        -- a seat's email in the same organisation
    next_step_on  DATE,
    contact       TEXT,                        -- typed by the office, never suggested
    note          TEXT,
    updated_by    TEXT,                        -- the Clerk id of the last person to change it
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (scope, company)
);
CREATE INDEX IF NOT EXISTS idx_edu_employers_updated_by ON edu_employers (updated_by);
"""
_COLS = "company, stage, owner, next_step_on, contact, note, updated_at"


def desk(seat: Optional[dict], clerk_id: str) -> dict:
    """{scope, can_write, shared, me} for a caller already let through the workspace gate. A viewer reads."""
    if not seat:
        return {"scope": f"user:{clerk_id}", "can_write": True, "shared": False, "me": ""}
    return {"scope": f"org:{int(seat['org_id'])}", "can_write": seat.get("role") in ("org_admin", "analyst"), "shared": True,
            "me": (seat.get("email") or "").lower()}


def owners(cur, scope: str) -> list:
    """The active seats a row can be given to."""
    if not scope.startswith("org:"):
        return []
    cur.execute("SELECT lower(email) FROM organization_members WHERE org_id = %s AND is_active AND NOT suspended ORDER BY 1",
                (int(scope[4:]),))
    return [r[0] for r in cur.fetchall()]


def _out(r) -> dict:
    d = dict(zip([c.strip() for c in _COLS.split(",")], r))
    d["next_step_on"] = d["next_step_on"].isoformat() if d["next_step_on"] else None
    d["updated_at"] = d["updated_at"].isoformat() if d["updated_at"] else None
    return d


def rows(cur, scope: str) -> list:
    cur.execute(f"SELECT {_COLS} FROM edu_employers WHERE scope = %s ORDER BY lower(company) LIMIT %s", (scope, MAX_ROWS))
    return [_out(r) for r in cur.fetchall()]


def _text(v, n: int) -> Optional[str]:
    return (str(v).replace("\x00", "").strip()[:n] or None) if v is not None else None


def clean(body: dict, allowed_owners: list) -> dict:
    """Only the fields that were sent, validated. ValueError says what is wrong."""
    out: dict = {}
    if "stage" in body:
        if body["stage"] not in STAGES:
            raise ValueError("stage must be one of: " + ", ".join(STAGES) + ".")
        out["stage"] = body["stage"]
    if "owner" in body:
        o = (_text(body["owner"], LIMITS["owner"]) or "").lower() or None
        if o and o not in allowed_owners:
            raise ValueError("The owner must be a member of your organisation.")
        out["owner"] = o
    if "next_step_on" in body:
        v = body["next_step_on"]
        try:
            out["next_step_on"] = datetime.date.fromisoformat(str(v)) if v else None
        except ValueError:
            raise ValueError("next_step_on must be a date, YYYY-MM-DD.") from None
    for k in ("contact", "note"):
        if k in body:
            out[k] = _text(body[k], LIMITS[k])
    return out


def save(cur, scope: str, company: str, fields: dict, clerk_id: str) -> dict:
    """Create the row or change the fields sent; the others stay as a colleague left them."""
    company = _text(company, LIMITS["company"])
    if not company:
        raise ValueError("company is required.")
    cur.execute("SELECT COUNT(*) FROM edu_employers WHERE scope = %s AND company <> %s", (scope, company))
    if cur.fetchone()[0] >= MAX_ROWS:
        raise ValueError(f"A list holds {MAX_ROWS:,} employers.")
    cols = list(fields)
    cur.execute(f"""INSERT INTO edu_employers (scope, company, updated_by{''.join(', ' + c for c in cols)})
                    VALUES (%s, %s, %s{', %s' * len(cols)})
                    ON CONFLICT (scope, company) DO UPDATE SET updated_by = EXCLUDED.updated_by, updated_at = NOW()
                    {''.join(f', {c} = EXCLUDED.{c}' for c in cols)} RETURNING {_COLS}""",
                [scope, company, clerk_id] + [fields[c] for c in cols])
    return _out(cur.fetchone())


def remove(cur, scope: str, company: str) -> bool:
    cur.execute("DELETE FROM edu_employers WHERE scope = %s AND company = %s", (scope, company))
    return cur.rowcount == 1


def move(cur, scope: str, companies: list, clerk_id: str) -> int:
    """Bring a personal saved list in as "To contact". Never changes an employer already on the list."""
    names = list(dict.fromkeys(x for x in (_text(c, LIMITS["company"]) for c in (companies or [])[:MAX_MOVE]) if x))
    cur.execute("""INSERT INTO edu_employers (scope, company, updated_by) SELECT %s, n, %s FROM unnest(%s::text[]) AS n
                   ON CONFLICT DO NOTHING""", (scope, clerk_id, names))
    return cur.rowcount


# ---- a person's own data ---------------------------------------------------------------------
def export(cur, clerk_id: str, email: str = "") -> list:
    """Rows this person kept alone, and rows of a shared list they own or last changed."""
    cur.execute(f"""SELECT scope, {_COLS} FROM edu_employers
                    WHERE scope = %s OR updated_by = %s OR (%s <> '' AND owner = lower(%s))""",
                (f"user:{clerk_id}", clerk_id, email or "", email or ""))
    return [dict(zip(["scope"] + [c.strip() for c in _COLS.split(",")], r)) for r in cur.fetchall()]


def forget(cur, clerk_id: str, email: str = "") -> int:
    """Delete the person's own list; take their name off a shared one, which belongs to the organisation."""
    cur.execute("DELETE FROM edu_employers WHERE scope = %s", (f"user:{clerk_id}",))
    n = cur.rowcount
    cur.execute("UPDATE edu_employers SET updated_by = NULL WHERE updated_by = %s", (clerk_id,))
    if email:
        cur.execute("UPDATE edu_employers SET owner = NULL WHERE owner = lower(%s)", (email,))
    return n
