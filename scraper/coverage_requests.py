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
ALTER TABLE coverage_requests ADD COLUMN IF NOT EXISTS domain TEXT;
ALTER TABLE coverage_requests ADD COLUMN IF NOT EXISTS stage TEXT NOT NULL DEFAULT 'queued';
ALTER TABLE coverage_requests ADD COLUMN IF NOT EXISTS stage_detail TEXT;
ALTER TABLE coverage_requests ADD COLUMN IF NOT EXISTS target_id TEXT;
ALTER TABLE coverage_requests ADD COLUMN IF NOT EXISTS roles INTEGER;
ALTER TABLE coverage_requests ADD COLUMN IF NOT EXISTS attempts INTEGER NOT NULL DEFAULT 0;
ALTER TABLE coverage_requests ADD COLUMN IF NOT EXISTS checked_at TIMESTAMPTZ;
CREATE INDEX IF NOT EXISTS idx_coverage_requests_stage ON coverage_requests (stage, checked_at);
CREATE INDEX IF NOT EXISTS idx_coverage_requests_status ON coverage_requests (status, name_norm);
"""
STATUSES = ("open", "scheduled", "added", "declined")
# What the requester sees. The worker (coverage_worker.py) moves a request through these:
# queued -> searching -> found_board -> reading -> live, or no_board (retried every RETRY_DAYS).
STAGES = ("queued", "searching", "found_board", "reading", "live", "no_board")
STAGE_LABELS = {
    "queued": "Queued: we will look for a public careers board",
    "searching": "Searching for a public careers board",
    "found_board": "Found a board: it will be read in the next scrape",
    "reading": "Reading the board",
    "live": "Live",
    "no_board": "No public board found (we retry weekly)",
}
RETRY_DAYS = 7
MAX_PER_CALL = 100


_TWO_PART = {"co", "com", "org", "net", "ac", "gov", "edu", "ltd"}
_DOMAIN = re.compile(r"^(?:https?://)?(?:[a-z0-9-]+\.)+[a-z]{2,}(?::\d+)?(?:[/?#].*)?$", re.I)


def parse_company(raw: str) -> dict:
    """One pasted item -> {name, domain}. A website or bare domain resolves to its careers page far more
    reliably than a name, so the domain is kept; the name is the registrable label ("acme-robotics.io"
    -> "acme robotics")."""
    t = str(raw or "").strip().strip("\"' \t")
    if t and " " not in t and _DOMAIN.match(t):
        host = re.sub(r"^https?://", "", t, flags=re.I).split("/")[0].split("?")[0].split("#")[0].split(":")[0].lower()
        parts = host.split(".")
        if parts and parts[0] == "www":
            parts = parts[1:]
        if len(parts) < 2:
            return {"name": t, "domain": None}
        dom = ".".join(parts)
        core = parts[:-2] if len(parts) >= 3 and parts[-2] in _TWO_PART else parts[:-1]
        label = core[-1] if core else parts[0]
        return {"name": label.replace("-", " ").replace("_", " ").strip(), "domain": dom}
    return {"name": t, "domain": None}


def norm(name: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9&+ ]+", " ", (name or "").lower())).strip()


def ensure(conn):
    with conn.cursor() as cur:
        cur.execute(SCHEMA_SQL)
    conn.commit()


def record(conn, clerk_id: str, names, org_key: str = None, persona: str = None, note: str = None) -> dict:
    """Store the requests of one seat; returns {recorded, repeated, stored, names}.
    At most MAX_PER_CALL are taken per call; `stored` says how many were, and a longer list is sent in batches."""
    clean, seen = [], set()
    for raw in names or []:
        pc = parse_company(raw)
        n = pc["name"][:120]
        k = norm(n)
        if len(k) >= 2 and k not in seen:
            seen.add(k)
            clean.append((k, n, pc["domain"]))
    clean = clean[:MAX_PER_CALL]
    if not clean:
        raise ValueError("names must hold at least one company name.")
    ensure(conn)
    new = rep = 0
    with conn.cursor() as cur:
        for k, n, dom in clean:
            cur.execute("""INSERT INTO coverage_requests (name_norm, name, clerk_id, org_key, persona, note, domain)
                           VALUES (%s, %s, %s, %s, %s, %s, %s)
                           ON CONFLICT (name_norm, clerk_id) DO UPDATE SET times = coverage_requests.times + 1,
                               updated_at = NOW(), note = COALESCE(EXCLUDED.note, coverage_requests.note),
                               domain = COALESCE(EXCLUDED.domain, coverage_requests.domain),
                               stage = CASE WHEN EXCLUDED.domain IS NOT NULL AND coverage_requests.stage = 'no_board'
                                            THEN 'queued' ELSE coverage_requests.stage END
                           RETURNING (xmax = 0);""",
                        (k, n, clerk_id, (org_key or None), (persona or None), (str(note)[:300] if note else None), dom))
            if cur.fetchone()[0]:
                new += 1
            else:
                rep += 1
    conn.commit()
    return {"recorded": new, "repeated": rep, "stored": len(clean), "names": [n for _k, n, _d in clean],
            "domains": {n: d for _k, n, d in clean if d}}


def my_requests(conn, clerk_id: str, names=None, limit: int = 500) -> dict:
    """The requester's own requests with their stage, so the UI can show queued / found board / live."""
    ensure(conn)
    args = [clerk_id]
    where = ""
    keys = [norm(parse_company(n)["name"]) for n in (names or []) if n]
    if keys:
        where = "AND name_norm = ANY(%s)"
        args.append(keys)
    with conn.cursor() as cur:
        cur.execute(f"""SELECT name_norm, name, domain, stage, stage_detail, target_id, roles, updated_at, created_at
                        FROM coverage_requests WHERE clerk_id = %s {where}
                        ORDER BY updated_at DESC LIMIT %s;""", args + [max(1, min(int(limit), 1000))])
        rows = cur.fetchall()
    conn.commit()
    return {"requests": [{"name_norm": r[0], "name": r[1], "domain": r[2], "stage": r[3],
                          "stage_label": STAGE_LABELS.get(r[3], r[3]), "detail": r[4], "target_id": r[5],
                          "roles": r[6], "updated": r[7].isoformat(), "requested": r[8].isoformat()} for r in rows]}


def pending(conn, limit: int = 40) -> list:
    """Distinct names the worker should look at: new ones, retries of no_board after RETRY_DAYS, and
    found boards waiting to turn live."""
    ensure(conn)
    with conn.cursor() as cur:
        cur.execute(f"""SELECT name_norm, MIN(name), MAX(domain), MIN(stage), MAX(target_id), MAX(attempts)
                        FROM coverage_requests
                        WHERE status IN ('open','scheduled') AND (
                              stage IN ('queued','searching')
                           OR (stage IN ('found_board','reading') AND (checked_at IS NULL OR checked_at < NOW() - INTERVAL '6 hours'))
                           OR (stage = 'no_board' AND (checked_at IS NULL OR checked_at < NOW() - INTERVAL '{RETRY_DAYS} days')))
                        GROUP BY name_norm
                        ORDER BY COUNT(DISTINCT clerk_id) DESC, MIN(created_at) LIMIT %s;""", [int(limit)])
        rows = cur.fetchall()
    conn.commit()
    return [{"name_norm": r[0], "name": r[1], "domain": r[2], "stage": r[3], "target_id": r[4], "attempts": r[5] or 0}
            for r in rows]


def update_stage(conn, name_norm: str, stage: str, detail: str = None, target_id: str = None, roles: int = None) -> int:
    if stage not in STAGES:
        raise ValueError("stage must be one of " + ", ".join(STAGES))
    ensure(conn)
    with conn.cursor() as cur:
        cur.execute("""UPDATE coverage_requests SET stage = %s, stage_detail = %s,
                              target_id = COALESCE(%s, target_id), roles = COALESCE(%s, roles),
                              attempts = attempts + 1, checked_at = NOW(), updated_at = NOW(),
                              status = CASE WHEN %s = 'live' THEN 'added' ELSE status END
                       WHERE name_norm = %s;""", (stage, (detail or None), target_id, roles, stage, norm(name_norm)))
        n = cur.rowcount
    conn.commit()
    return n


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
