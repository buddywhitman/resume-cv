"""The nightly half of "one role, one row" (role_identity.py; docs/database.md). Ingest stops new copies; this handles the rest.

  0. a role stored under its job board gets its employer's name, so step 2 can find the employer's own posting; an employer whose
     name we corrected, or whose board we read twice (data/employer_names.json), gets one name everywhere, history included
  1. every live posting has its key in job_roles, and a posting whose employer or title was corrected gets its new one
  2. a live copy of a live role is closed (`cleanup:duplicate`, which is never counted as the employer's close) and noted in
     job_sources. A copy somebody saved, applied to or asked about is left alone: their list must not say "closed".
  3. lines in job_sources whose role is gone are dropped, so the next read of that source stores its own row

    python dedupe_roles.py            # report
    python dedupe_roles.py --apply    # writes, and an undo file with the ids it closed
"""
import argparse
import datetime as dt
import json
import os
import sys
from pathlib import Path

import psycopg2
import psycopg2.extras

import role_identity

BATCH = 5000
# Tables where a person points at a posting.
PERSONAL = ("user_job_applications", "apply_events", "reported_roles", "gmail_updates")


def corrections() -> dict:
    """{"names": {as stored: as it should read}, "boards": {id no longer read: id that reads the same board}}"""
    return json.loads((Path(__file__).parent / "data" / "employer_names.json").read_text(encoding="utf-8"))


def _board_names() -> dict:
    return {t["id"]: t["name"] for t in json.loads((Path(__file__).parent / "targets.json").read_text(encoding="utf-8"))}


def join_boards(conn, apply: bool, boards: dict, names: dict) -> int:
    """Rows of a board entry we dropped go to the entry that reads the same board, under its name. They take along the time their own
    board was last read, which is kept per board (board_seen)."""
    n = 0
    for gone, kept in boards.items():
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM jobs WHERE target_id = %s", (gone,))
            ids = [r[0] for r in cur.fetchall()]
        conn.rollback()
        n += len(ids)
        for i in range(0, len(ids) if apply else 0, BATCH):
            with conn.cursor() as cur:
                cur.execute("UPDATE jobs j SET target_id = %s, company = COALESCE(%s, j.company), last_seen_at = CASE WHEN j.is_active THEN "
                            "GREATEST(j.last_seen_at, (SELECT seen_at FROM board_seen WHERE target_id = %s)) ELSE j.last_seen_at END "
                            "WHERE j.id = ANY(%s)", (kept, names.get(kept), gone, ids[i:i + BATCH]))
            conn.commit()
    return n


def _add(a, b):
    """Two halves of one employer's day: counts add up, whatever is nested in them too."""
    if isinstance(a, dict) or isinstance(b, dict):
        a, b = a or {}, b or {}
        return {k: _add(a.get(k), b.get(k)) for k in {**a, **b}}
    return b if a is None else a if b is None else a + b


def join_history(conn, old: str, new: str) -> None:
    """One employer's past under one name. The two names held different rows of `jobs`, so on a day that has both the counts add up;
    how the day was read comes from the larger half. What a person typed or chose is renamed, never deleted."""
    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute("SELECT o.* FROM company_daily o JOIN company_daily n USING (snapshot_date) WHERE o.company = %s AND n.company = %s",
                    (old, new))
        halves = {r["snapshot_date"]: dict(r) for r in cur.fetchall()}
        if halves:
            cur.execute("SELECT * FROM company_daily WHERE company = %s AND snapshot_date = ANY(%s)", (new, list(halves)))
            for r in cur.fetchall():
                a, b = dict(r), halves[r["snapshot_date"]]
                big = a if (a["open_roles"] or 0) >= (b["open_roles"] or 0) else b
                row = {**big, "company": new}
                for k in a:
                    if k.startswith("by_") or k in ("open_roles", "opened", "closed"):
                        row[k] = _add(a[k], b[k])
                row["observed"] = bool(a["observed"] or b["observed"])
                row["reader_changed"] = bool(a["reader_changed"] or b["reader_changed"])
                cols = [k for k in row if k not in ("company", "snapshot_date")]
                cur.execute("UPDATE company_daily SET " + ", ".join(f"{k} = %s" for k in cols) + " WHERE company = %s AND snapshot_date = %s",
                            [psycopg2.extras.Json(row[k]) if k.startswith("by_") and row[k] is not None else row[k] for k in cols]
                            + [new, row["snapshot_date"]])
            cur.execute("DELETE FROM company_daily WHERE company = %s AND snapshot_date = ANY(%s)", (old, list(halves)))
        cur.execute("UPDATE company_daily SET company = %s WHERE company = %s", (new, old))
        for table, key in (("panel_steps", "snapshot_date"), ("company_events", "type, event_date")):       # written by us, from the above
            cur.execute(f"DELETE FROM {table} WHERE company = %s AND ({key}) IN (SELECT {key} FROM {table} WHERE company = %s)", (old, new))
            cur.execute(f"UPDATE {table} SET company = %s WHERE company = %s", (new, old))
        for table, key in (("tracked_companies", "clerk_id"), ("edu_employers", "scope"), ("company_offices", "label")):
            cur.execute(f"UPDATE {table} SET company = %s WHERE company = %s AND {key} NOT IN (SELECT {key} FROM {table} WHERE company = %s)",
                        (new, old, new))
        # What we believed about the employer before the new name existed stays readable under it.
        cur.execute("UPDATE company_entity_versions SET raw_company = %s WHERE raw_company = %s AND knowledge_ts < "
                    "COALESCE((SELECT MIN(knowledge_ts) FROM company_entity_versions WHERE raw_company = %s), 'infinity')", (new, old, new))
        cur.execute("UPDATE company_entities SET raw_company = %s WHERE raw_company = %s AND NOT EXISTS "
                    "(SELECT 1 FROM company_entities WHERE raw_company = %s)", (new, old, new))
        cur.execute("DELETE FROM company_entities WHERE raw_company = %s", (old,))


def rename_employers(conn, apply: bool, names: dict) -> int:
    with conn.cursor() as cur:
        cur.execute("SELECT id, company FROM jobs WHERE company = ANY(%s)", (list(names),))
        rows = cur.fetchall()
        cur.execute("SELECT DISTINCT company FROM company_daily WHERE company = ANY(%s)", (list(names),))
        past = {r[0] for r in cur.fetchall()}
    conn.rollback()
    if apply:
        for i in range(0, len(rows), BATCH):
            with conn.cursor() as cur:
                psycopg2.extras.execute_values(cur, "UPDATE jobs j SET company = v.name FROM (VALUES %s) v(id, name) WHERE j.id = v.id",
                                               [(jid, names[c]) for jid, c in rows[i:i + BATCH]], page_size=BATCH)
            conn.commit()
        for old in sorted(past | {c for _, c in rows}):
            join_history(conn, old, names[old])
            conn.commit()
    return len(rows)


def name_employers(conn, apply: bool) -> int:
    with conn.cursor() as cur:
        cur.execute("SELECT id, company, title, url FROM jobs WHERE is_active AND company ILIKE 'unstop%'")
        named = [(n, jid) for jid, company, title, url in cur.fetchall()
                 if (n := role_identity.employer_from_link(company, title, url)) != company]
        if apply:
            psycopg2.extras.execute_batch(cur, "UPDATE jobs SET company = %s WHERE id = %s", named)
    conn.commit()
    return len(named)


def fill_keys(conn, apply: bool) -> int:
    """How many keys were missing or out of date."""
    todo = []
    with conn.cursor(name="role_keys") as cur:
        cur.itersize = 20000
        cur.execute("SELECT j.id, j.company, j.title, r.role_key FROM jobs j LEFT JOIN job_roles r ON r.job_id = j.id WHERE j.is_active")
        for jid, company, title, have in cur:
            k = role_identity.role_key(company, title)
            if k is not None and k != have:
                todo.append((jid, k))
    conn.rollback()
    if apply:
        for i in range(0, len(todo), BATCH):
            with conn.cursor() as cur:
                psycopg2.extras.execute_values(cur, "INSERT INTO job_roles (job_id, role_key) VALUES %s ON CONFLICT (job_id) "
                                                    "DO UPDATE SET role_key = EXCLUDED.role_key", todo[i:i + BATCH])
            conn.commit()
    return len(todo)


def personal_ids(cur) -> set:
    out = set()
    for table in PERSONAL:                  # a table that is not there stops the run: better no clean-up than a wrong one
        cur.execute(f"SELECT DISTINCT job_id FROM {table} WHERE job_id IS NOT NULL")
        out.update(int(r[0]) for r in cur.fetchall())
    return out


def copies(cur) -> list:
    """[(copy's row, id of the row that stays, kind)] among live rows, oldest row first so that the first one found stays."""
    cur.execute("""SELECT r.role_key, j.id, COALESCE(j.is_aggregator, FALSE), j.location_scope, j.location, j.job_id, j.target_id,
                          j.fingerprint, j.url, j.location_scopes
                   FROM job_roles r JOIN jobs j ON j.id = r.job_id AND j.is_active
                   WHERE r.role_key IN (SELECT r2.role_key FROM job_roles r2 JOIN jobs j2 ON j2.id = r2.job_id AND j2.is_active
                                        GROUP BY 1 HAVING COUNT(*) > 1)
                   ORDER BY r.role_key, COALESCE(j.is_aggregator, FALSE), j.id""")
    names = ("id", "is_aggregator", "location_scope", "location", "job_id", "target_id", "fingerprint", "url", "location_scopes")
    out, key, kept = [], None, []
    for row in cur.fetchall():
        if row[0] != key:
            key, kept = row[0], []
        r = dict(zip(names, row[1:]))
        stays, kind = role_identity.match(r, kept)
        if stays is None:
            kept.append(r)
        else:
            out.append((r, stays, kind))
    return out


def run(conn, apply: bool, undo_dir: Path = Path(__file__).parent) -> dict:
    fix = corrections()
    report = {"boards_joined": join_boards(conn, apply, fix["boards"], _board_names()),
              "renamed": rename_employers(conn, apply, fix["names"]),
              "named": name_employers(conn, apply), "keys": fill_keys(conn, apply)}
    with conn.cursor() as cur:
        found = copies(cur)
        mine = personal_ids(cur)
        close = [x for x in found if x[0]["id"] not in mine]
        report.update(copies=len(found), left_for_people=len(found) - len(close),
                      reposts=sum(k == "repost" for _, _, k in close), other_boards=sum(k == "copy" for _, _, k in close))
        cur.execute("SELECT COUNT(*) FROM job_sources s WHERE NOT EXISTS (SELECT 1 FROM jobs j WHERE j.id = s.job_id AND j.is_active)")
        report["sources_without_a_role"] = cur.fetchone()[0]
    conn.rollback()
    if not apply:
        return report
    if close:
        undo = undo_dir / f"dedupe_undo_{dt.datetime.now(dt.timezone.utc):%Y%m%dT%H%M%SZ}.json"
        undo.write_text(json.dumps({"deactivated_ids": [r["id"] for r, _, _ in close]}))
        report["undo"] = str(undo)
    for i in range(0, len(close), BATCH):
        part = close[i:i + BATCH]
        with conn.cursor() as cur:
            psycopg2.extras.execute_values(
                cur, "INSERT INTO job_sources (fingerprint, job_id, kind, target_id, url) VALUES %s ON CONFLICT (fingerprint) "
                     "DO UPDATE SET job_id = EXCLUDED.job_id, kind = EXCLUDED.kind",
                [(r["fingerprint"], stays, kind, r["target_id"], r["url"]) for r, stays, kind in part])
            cur.execute("UPDATE jobs SET is_active = FALSE, closed_at = NOW(), closed_reason = 'cleanup:duplicate' "
                        "WHERE id = ANY(%s) AND is_active", ([r["id"] for r, _, _ in part],))
        conn.commit()
    with conn.cursor() as cur:
        cur.execute("DELETE FROM job_sources s WHERE NOT EXISTS (SELECT 1 FROM jobs j WHERE j.id = s.job_id AND j.is_active)")
        cur.execute("DELETE FROM job_roles r WHERE NOT EXISTS (SELECT 1 FROM jobs j WHERE j.id = r.job_id)")
    conn.commit()
    return report


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args(argv)
    conn = psycopg2.connect(os.environ["DATABASE_URL"])
    try:
        print(json.dumps(run(conn, args.apply)))
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
