"""Coverage requests: employers an analyst needs that we do not cover yet.

Portfolio mode (lm_pf.py) shows `not_covered` for a name with no record. The "request coverage"
action stores the name here so the ingestion team has one list to work from, ranked by how many
distinct seats asked. One row per (normalised name, requesting seat); asking again only bumps
`times`. Nothing here changes the index or the targets: the ingestion team reads
GET /api/admin/coverage-requests and sets a status when the board is added or declined.
"""
from __future__ import annotations

import re

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS coverage_requests (
    id          SERIAL PRIMARY KEY,
    name_norm   TEXT NOT NULL,
    name        TEXT NOT NULL,
    clerk_id    TEXT NOT NULL,
    org_key     TEXT,
    persona     TEXT,
    note        TEXT,
    status      TEXT NOT NULL DEFAULT 'open',
    times       INTEGER NOT NULL DEFAULT 1,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (name_norm, clerk_id)
);
ALTER TABLE coverage_requests ADD COLUMN IF NOT EXISTS org_key TEXT;
ALTER TABLE coverage_requests ADD COLUMN IF NOT EXISTS persona TEXT;
ALTER TABLE coverage_requests ADD COLUMN IF NOT EXISTS note TEXT;
CREATE INDEX IF NOT EXISTS idx_coverage_requests_status ON coverage_requests (status, name_norm);
"""
STATUSES = ("open", "scheduled", "added", "declined")
MAX_PER_CALL = 100


def norm(name: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9&+ ]+", " ", (name or "").lower())).strip()


def ensure(conn):
    with conn.cursor() as cur:
        cur.execute(SCHEMA_SQL)
    conn.commit()


def record(conn, clerk_id: str, names, org_key: str = None, persona: str = None, note: str = None) -> dict:
    """Store the requests of one seat; returns {recorded, repeated, names}."""
    clean, seen = [], set()
    for n in names or []:
        n = str(n).strip()[:120]
        k = norm(n)
        if len(k) >= 2 and k not in seen:
            seen.add(k)
            clean.append((k, n))
    clean = clean[:MAX_PER_CALL]
    if not clean:
        raise ValueError("names must hold at least one company name.")
    ensure(conn)
    new = rep = 0
    with conn.cursor() as cur:
        for k, n in clean:
            cur.execute("""INSERT INTO coverage_requests (name_norm, name, clerk_id, org_key, persona, note)
                           VALUES (%s, %s, %s, %s, %s, %s)
                           ON CONFLICT (name_norm, clerk_id) DO UPDATE SET times = coverage_requests.times + 1,
                               updated_at = NOW(), note = COALESCE(EXCLUDED.note, coverage_requests.note)
                           RETURNING (xmax = 0);""",
                        (k, n, clerk_id, (org_key or None), (persona or None), (str(note)[:300] if note else None)))
            if cur.fetchone()[0]:
                new += 1
            else:
                rep += 1
    conn.commit()
    return {"recorded": new, "repeated": rep, "names": [n for _k, n in clean]}


def admin_list(conn, status: str = "open", limit: int = 200) -> dict:
    ensure(conn)
    with conn.cursor() as cur:
        args = []
        where = ""
        if status and status != "all":
            where = "WHERE status = %s"
            args.append(status)
        cur.execute(f"""SELECT name_norm, MIN(name), COUNT(DISTINCT clerk_id), COUNT(DISTINCT org_key), SUM(times),
                               MIN(created_at), MAX(updated_at), MIN(status), ARRAY_AGG(DISTINCT persona) FILTER (WHERE persona IS NOT NULL)
                        FROM coverage_requests {where} GROUP BY name_norm
                        ORDER BY COUNT(DISTINCT clerk_id) DESC, MAX(updated_at) DESC LIMIT %s;""", args + [max(1, min(int(limit), 1000))])
        rows = cur.fetchall()
        cur.execute("SELECT status, COUNT(DISTINCT name_norm) FROM coverage_requests GROUP BY status;")
        counts = dict(cur.fetchall())
    conn.commit()
    return {"status": status, "counts": counts,
            "requests": [{"name_norm": r[0], "name": r[1], "seats": r[2], "organisations": r[3], "asks": int(r[4] or 0),
                          "first_requested": r[5].isoformat(), "last_requested": r[6].isoformat(), "status": r[7],
                          "personas": r[8] or []} for r in rows]}


def set_status(conn, name_norm: str, status: str) -> dict:
    if status not in STATUSES:
        raise ValueError("status must be one of " + ", ".join(STATUSES))
    k = norm(name_norm)
    ensure(conn)
    with conn.cursor() as cur:
        cur.execute("UPDATE coverage_requests SET status = %s, updated_at = NOW() WHERE name_norm = %s;", (status, k))
        n = cur.rowcount
    conn.commit()
    if not n:
        raise LookupError(f"No coverage request named {name_norm!r}.")
    return {"name_norm": k, "status": status, "updated": n}
