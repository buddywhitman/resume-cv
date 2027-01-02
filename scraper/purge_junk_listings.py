"""Retro-applies the scraper's data-quality gate to rows already in Postgres.

`scraper.py`'s `is_valid_job_url` / `is_probably_a_job_title` / `clean_job_title` only
run at insert time, so every row scraped before a given fix stays in the feed forever -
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
from scraper import clean_job_title, drop_reason  # noqa: E402

load_dotenv()
DB_DSN = os.getenv("DATABASE_URL", "postgresql://localhost/job_alerts")


def classify(title, url, method=None):
    """Returns None if the row is fine, else the reason it should be dropped. `method` is the board's reader: without it
    this pass would retire, every night, the openings the scraper keeps because they came from a job system's records."""
    why = drop_reason(title, url, method)
    return {"": None, "link": "bad_url"}.get(why, "not_a_job_title")


STALE_SQL = """
    SELECT j.id
    FROM jobs_now j
    JOIN target_health h ON h.target_id = j.target_id
    WHERE j.is_active
      -- The board was read AFTER we last saw this row, and did not list it.
      --
      -- MARGIN. `last_run_at` is stamped by record_target_health AFTER that run's rows
      -- are written, so a bare `last_seen_at < last_run_at` also matches rows
      -- re-confirmed seconds earlier in the very same pass. Without the margin this
      -- query proposed retiring 304,298 rows - 60.8% of the index. 24h is generous
      -- against the 8-hourly cron and the 90s per-target timeout: a row qualifies only
      -- after being absent across roughly three consecutive successful reads.
      AND j.last_seen_at < h.last_run_at - INTERVAL '24 hours'

      -- TRUSTWORTHY READ. Same guard as the in-scrape purge: a failed or empty run says
      -- nothing about which postings are still open.
      AND h.status = 'ok'
      AND COALESCE(h.jobs_kept, 0) > 0

      -- PROOF THAT last_seen_at MEANS ANYTHING FOR THIS TARGET.
      --
      -- This is the important one, and it exists because the obvious version of this
      -- query was measured and found catastrophically wrong. `last_seen_at` used to be
      -- set only on first insert: the ingest loop skips fingerprints already in
      -- Postgres, so they never reached the upsert that refreshes it. Every row a board
      -- listed unchanged for months looked untouched-for-months. A live probe of 220
      -- rows this query would have retired found **92% of them still open** - it was
      -- about to delete ~168,000 live jobs and call it cleanup.
      --
      -- `DB.touch_seen` now stamps re-confirmed rows during the scrape, but only from
      -- the run in which it shipped. Rather than hardcode that date, require the target
      -- to prove it: at least one of its rows must carry a last_seen_at from its most
      -- recent run. If none does, the refresh has not reached this target yet (or has
      -- regressed) and we cannot tell "closed" from "never re-stamped" - so we leave it
      -- alone. A few stale rows cost a click; deleting live employers is unrecoverable.
      AND EXISTS (
            SELECT 1 FROM jobs_now f
            WHERE f.target_id = j.target_id
              AND f.last_seen_at >= h.last_run_at - INTERVAL '24 hours'
      )
"""


def purge_stale(conn, apply):
    """Retire rows whose board has been read since and no longer lists them.

    `DB.purge_stale_target_listings` now does this during the scrape, but it had no
    caller for a long time, so closed roles accumulated: a stratified probe of 1,117
    live apply links found 8.4% already dead (a 404/410, or a "position has been filled"
    page behind a 200), which is the "clicked apply and got a 404" report.

    Read the guards in STALE_SQL before touching this. The first version of this query
    looked obviously right and was measured to be catastrophically wrong - it would have
    retired ~168,000 rows that a live probe showed were 92% still open, because
    `last_seen_at` was only ever written on first insert. The apparent "117,239 rows
    unseen for 14 days" was an artefact of that, not a backlog of dead jobs. Expect this
    sweep to report a SMALL number once the guards are satisfied; a large one means
    something upstream has broken again, not that there is a lot to clean up.
    """
    with conn.cursor() as cur:
        cur.execute(STALE_SQL)
        ids = [r[0] for r in cur.fetchall()]
        cur.execute("SELECT count(*) FROM jobs WHERE is_active;")
        total = cur.fetchone()[0]

    print(f"active rows: {total}")
    print(f"retire     : {len(ids)} ({len(ids)/max(total,1):.1%}) - board read since, "
          f"row not listed")
    if not apply:
        print("\n(dry run - pass --apply to write)")
        return

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    undo = Path(__file__).parent / f"stale_undo_{stamp}.json"
    undo.write_text(json.dumps({"deactivated_ids": ids}))
    print(f"\nundo file: {undo}   (restore with --restore that file)")

    with conn.cursor() as cur:
        for i in range(0, len(ids), 5000):
            cur.execute("UPDATE jobs SET is_active = FALSE, closed_at = NOW(), "
                        "closed_reason = 'cleanup:stale' WHERE id = ANY(%s) AND is_active;",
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
            cur.execute("UPDATE jobs SET is_active = TRUE, closed_at = NULL, closed_reason = NULL "
                        "WHERE id = ANY(%s);", (ids,))
            print(f"restored {cur.rowcount} rows to is_active = TRUE")
        conn.commit()
        return

    if args.stale:
        return purge_stale(conn, args.apply)

    with conn.cursor() as cur:
        cur.execute("SELECT j.id, j.title, j.url, h.scrape_method FROM jobs j"
                    " LEFT JOIN target_health h ON h.target_id = j.target_id WHERE j.is_active;")
        rows = cur.fetchall()
    print(f"scanned {len(rows)} active rows")

    to_drop, to_retitle, reasons = [], [], Counter()
    for jid, title, url, method in rows:
        # Clean BEFORE classifying, matching the scraper's own order (JobPosting
        # cleans in __post_init__, long before the ingest choke point validates).
        # Classifying the raw title instead lets a row survive whose *cleaned* title
        # is junk - e.g. '“ ... 2 days ago' passes, then cleans down to a bare '“'
        # that then sits in the feed as a job. Judge the value that will be stored.
        cleaned = clean_job_title(title)
        reason = classify(cleaned, url, method)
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
        print("\n(dry run - pass --apply to write)")
        return

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    undo = Path(__file__).parent / f"purge_undo_{stamp}.json"
    undo.write_text(json.dumps({"deactivated_ids": to_drop}))
    print(f"\nundo file: {undo}")

    with conn.cursor() as cur:
        for i in range(0, len(to_drop), 5000):
            # The reason keeps our clean-up out of the employer's closes (market_panel.py).
            cur.execute("UPDATE jobs SET is_active = FALSE, closed_at = NOW(), "
                        "closed_reason = 'cleanup:junk' WHERE id = ANY(%s) AND is_active;", (to_drop[i:i + 5000],))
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
