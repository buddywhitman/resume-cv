"""Retro-applies the scraper's data-quality gate to rows already in Postgres.

`scraper.py`'s `is_valid_job_url` / `is_probably_a_job_title` / `clean_job_title` only
run at insert time, so every row scraped before a given fix stays in the feed forever —
the fixes don't reach backwards, and `purge_stale_target_listings` only ages out rows a
target stops returning (a career page that still links "Neck Creams" keeps re-serving
it). This script closes that gap.

Soft-deletes (`is_active = FALSE`, the same mechanism the scraper already uses for
stale rows) rather than DELETEs, and writes every affected id to a JSON file so a bad
run can be undone with --restore.

    python purge_junk_listings.py --dry-run          # report only (default)
    python purge_junk_listings.py --apply            # soft-delete + clean titles
    python purge_junk_listings.py --restore FILE     # undo a previous --apply
"""
import argparse
import json
import os
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import psycopg2
from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).parent))
from scraper import clean_job_title, is_probably_a_job_title, is_valid_job_url  # noqa: E402

load_dotenv()
DB_DSN = os.getenv("DATABASE_URL", "postgresql://localhost/job_alerts")


def classify(title, url):
    """Returns None if the row is fine, else the reason it should be dropped."""
    if not is_valid_job_url(url):
        return "bad_url"
    if not is_probably_a_job_title(title, url):
        return "not_a_job_title"
    return None


STALE_SQL = """
    SELECT j.id
    FROM jobs j
    JOIN target_health h ON h.target_id = j.target_id
    WHERE j.is_active
      -- The board was read AFTER we last saw this row, and did not list it.
      AND j.last_seen_at < h.last_run_at
      -- ...and that read is trustworthy. Same guard as the in-scrape purge, and for the
      -- same reason: a run that failed or came back empty tells us nothing about which
      -- postings are still open, and acting on it would retire an employer's whole
      -- catalogue over one rate-limited request.
      AND h.status = 'ok'
      AND COALESCE(h.jobs_kept, 0) > 0
"""


def purge_stale(conn, apply):
    """Retire rows whose board has been read since and no longer lists them.

    `DB.purge_stale_target_listings` now does this during the scrape, but it had no
    caller for a long time, so a backlog built up: 117,239 active rows had not been seen
    in 14 days and 9,929 not in 30. A stratified probe of 1,117 live apply links found
    8.4% already dead — a 404/410 or a "position has been filled" page behind a 200 —
    which is the "clicked apply and got a 404" report. The in-scrape purge only clears
    this as each target next runs and only for targets still producing rows; this sweeps
    what has already accumulated.
    """
    with conn.cursor() as cur:
        cur.execute(STALE_SQL)
        ids = [r[0] for r in cur.fetchall()]
        cur.execute("SELECT count(*) FROM jobs WHERE is_active;")
        total = cur.fetchone()[0]

    print(f"active rows: {total}")
    print(f"retire     : {len(ids)} ({len(ids)/max(total,1):.1%}) — board read since, "
          f"row not listed")
    if not apply:
        print("\n(dry run — pass --apply to write)")
        return

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    undo = Path(__file__).parent / f"stale_undo_{stamp}.json"
    undo.write_text(json.dumps({"deactivated_ids": ids}))
    print(f"\nundo file: {undo}   (restore with --restore that file)")

    with conn.cursor() as cur:
        for i in range(0, len(ids), 5000):
            cur.execute("UPDATE jobs SET is_active = FALSE WHERE id = ANY(%s);",
                        (ids[i:i + 5000],))
    conn.commit()
    print(f"applied: {len(ids)} listings retired")


def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--apply", action="store_true", help="actually write changes")
    g.add_argument("--restore", metavar="FILE", help="undo a previous --apply")
    ap.add_argument("--stale", action="store_true",
                    help="retire rows their board has stopped listing, instead of "
                         "applying the junk gate")
    ap.add_argument("--dsn", default=DB_DSN)
    args = ap.parse_args()

    conn = psycopg2.connect(args.dsn)
    conn.autocommit = False

    if args.restore:
        ids = json.loads(Path(args.restore).read_text())["deactivated_ids"]
        with conn.cursor() as cur:
            cur.execute("UPDATE jobs SET is_active = TRUE WHERE id = ANY(%s);", (ids,))
            print(f"restored {cur.rowcount} rows to is_active = TRUE")
        conn.commit()
        return

    if args.stale:
        return purge_stale(conn, args.apply)

    with conn.cursor() as cur:
        cur.execute("SELECT id, title, url FROM jobs WHERE is_active;")
        rows = cur.fetchall()
    print(f"scanned {len(rows)} active rows")

    to_drop, to_retitle, reasons = [], [], Counter()
    for jid, title, url in rows:
        # Clean BEFORE classifying, matching the scraper's own order (JobPosting
        # cleans in __post_init__, long before the ingest choke point validates).
        # Classifying the raw title instead lets a row survive whose *cleaned* title
        # is junk — e.g. '“ ... 2 days ago' passes, then cleans down to a bare '“'
        # that then sits in the feed as a job. Judge the value that will be stored.
        cleaned = clean_job_title(title)
        reason = classify(cleaned, url)
        if reason:
            to_drop.append(jid)
            reasons[reason] += 1
            continue
        if cleaned != title:
            to_retitle.append((jid, cleaned))

    kept = len(rows) - len(to_drop)
    print(f"\n  drop     {len(to_drop):7} ({len(to_drop)/max(len(rows),1):.1%})")
    for r, n in reasons.most_common():
        print(f"    - {r:18} {n}")
    print(f"  retitle  {len(to_retitle):7}")
    print(f"  keep     {kept:7} ({kept/max(len(rows),1):.1%})")

    if not args.apply:
        print("\n(dry run — pass --apply to write)")
        return

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    undo = Path(__file__).parent / f"purge_undo_{stamp}.json"
    undo.write_text(json.dumps({"deactivated_ids": to_drop}))
    print(f"\nundo file: {undo}")

    with conn.cursor() as cur:
        for i in range(0, len(to_drop), 5000):
            cur.execute("UPDATE jobs SET is_active = FALSE WHERE id = ANY(%s);", (to_drop[i:i + 5000],))
        for i in range(0, len(to_retitle), 5000):
            chunk = to_retitle[i:i + 5000]
            cur.execute(
                "UPDATE jobs SET title = v.title FROM (SELECT unnest(%s::int[]) AS id, unnest(%s::text[]) AS title) v WHERE jobs.id = v.id;",
                ([c[0] for c in chunk], [c[1] for c in chunk]),
            )
    conn.commit()
    print(f"applied: {len(to_drop)} deactivated, {len(to_retitle)} titles cleaned")


if __name__ == "__main__":
    main()
