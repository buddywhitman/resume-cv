"""The ops console's pipelines: who the team is talking to, what happens next, and by when.

One table, five pipelines (sales, marketing, fundraising, grants, partnerships). Rows live only
in Postgres; nothing here is ever written to the repository. Every route that reaches these
functions is admin-only (dashboard.py).
"""
from __future__ import annotations

import csv
import datetime
import io
import re

PIPELINES = {
    "sales": ["new", "contacted", "replied", "demo", "pilot", "won", "lost"],
    "marketing": ["idea", "planned", "live", "done", "dropped"],
    "fundraising": ["research", "intro", "meeting", "diligence", "term_sheet", "closed", "passed"],
    "grants": ["research", "drafting", "submitted", "awarded", "rejected"],
    "partnerships": ["new", "talking", "agreed", "live", "dropped"],
}
# The last stages of each pipeline: a row there needs no next action.
CLOSED = {"won", "lost", "done", "dropped", "closed", "passed", "awarded", "rejected"}

FIELDS = ("org", "contact_name", "contact_email", "stage", "amount_note", "next_action",
          "next_action_at", "owner", "source_url", "notes")
_LIMITS = {"org": 160, "contact_name": 120, "contact_email": 200, "amount_note": 80,
           "next_action": 240, "owner": 80, "source_url": 500, "notes": 4000}
MAX_IMPORT_ROWS = 500

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS ops_leads (
    id             SERIAL PRIMARY KEY,
    pipeline       TEXT NOT NULL,
    org            TEXT NOT NULL,
    contact_name   TEXT,
    contact_email  TEXT,
    stage          TEXT NOT NULL,
    amount_note    TEXT,
    next_action    TEXT,
    next_action_at DATE,
    owner          TEXT,
    source_url     TEXT,
    notes          TEXT,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at     TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_ops_leads_pipeline ON ops_leads (pipeline, stage);
"""


def clean(data: dict) -> dict:
    """A row ready to store, or ValueError saying what is wrong."""
    pipeline = str(data.get("pipeline") or "").strip().lower()
    if pipeline not in PIPELINES:
        raise ValueError(f"pipeline must be one of {', '.join(PIPELINES)}")
    out = {"pipeline": pipeline}
    for k in FIELDS:
        out[k] = str(data.get(k) or "").strip()[:_LIMITS.get(k, 80)] or None
    if not out["org"]:
        raise ValueError("an organisation name is required")
    out["stage"] = (out["stage"] or PIPELINES[pipeline][0]).lower()
    if out["stage"] not in PIPELINES[pipeline]:
        raise ValueError(f"stage for {pipeline} must be one of {', '.join(PIPELINES[pipeline])}")
    if out["contact_email"] and not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", out["contact_email"]):
        raise ValueError("that contact email does not look like an address")
    if out["source_url"] and not re.match(r"^https?://", out["source_url"], re.I):
        raise ValueError("the source link must start with http:// or https://")
    if out["next_action_at"]:
        try:
            out["next_action_at"] = datetime.date.fromisoformat(out["next_action_at"])
        except ValueError as e:
            raise ValueError("the next action date must be YYYY-MM-DD") from e
    return out


def save(cur, data: dict) -> int:
    """Insert, or update when `id` names a row. Returns the row's id."""
    row = clean(data)
    cols = ["pipeline", *FIELDS]
    values = [row[c] for c in cols]
    if data.get("id"):
        cur.execute(f"UPDATE ops_leads SET {', '.join(c + ' = %s' for c in cols)}, updated_at = NOW() "
                    "WHERE id = %s RETURNING id", values + [int(data["id"])])
    else:
        cur.execute(f"INSERT INTO ops_leads ({', '.join(cols)}) VALUES "
                    f"({', '.join(['%s'] * len(cols))}) RETURNING id", values)
    got = cur.fetchone()
    if not got:
        raise ValueError("that row no longer exists")
    return got[0]


def delete(cur, row_id) -> None:
    cur.execute("DELETE FROM ops_leads WHERE id = %s", (int(row_id),))


def list_rows(cur, pipeline: str) -> list[dict]:
    """A pipeline's rows: overdue and soonest next actions first, closed rows last."""
    if pipeline not in PIPELINES:
        raise ValueError("unknown pipeline")
    cur.execute(f"SELECT id, pipeline, {', '.join(FIELDS)} FROM ops_leads WHERE pipeline = %s "
                "ORDER BY (stage = ANY(%s)), next_action_at NULLS LAST, updated_at DESC",
                (pipeline, sorted(CLOSED)))
    names = ["id", "pipeline", *FIELDS]
    rows = [dict(zip(names, r)) for r in cur.fetchall()]
    for r in rows:
        r["next_action_at"] = r["next_action_at"].isoformat() if r["next_action_at"] else None
    return rows


def due_counts(cur, today: datetime.date) -> dict:
    """pipeline -> rows whose next action is today or overdue and not closed."""
    cur.execute("SELECT pipeline, COUNT(*) FROM ops_leads WHERE next_action_at <= %s "
                "AND NOT (stage = ANY(%s)) GROUP BY 1", (today, sorted(CLOSED)))
    return dict(cur.fetchall())


def _cell(value) -> str:
    s = "" if value is None else str(value)
    # A spreadsheet runs a cell that starts like a formula.
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s


def to_csv(rows: list[dict]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(FIELDS)
    for r in rows:
        w.writerow([_cell(r.get(k)) for k in FIELDS])
    return buf.getvalue()


def from_csv(text: str, pipeline: str) -> list[dict]:
    """Rows from pasted CSV with a header line. Every row is validated before any is returned."""
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    if not reader.fieldnames or "org" not in [f.strip().lower() for f in reader.fieldnames]:
        raise ValueError("the first line must name the columns, including org")
    rows = []
    for i, raw in enumerate(reader, 2):
        if len(rows) >= MAX_IMPORT_ROWS:
            raise ValueError(f"import at most {MAX_IMPORT_ROWS} rows at a time")
        row = {(k or "").strip().lower(): v for k, v in raw.items() if k}
        try:
            clean(dict(row, pipeline=pipeline))
        except ValueError as e:
            raise ValueError(f"line {i}: {e}") from e
        rows.append(dict(row, pipeline=pipeline))
    return rows
