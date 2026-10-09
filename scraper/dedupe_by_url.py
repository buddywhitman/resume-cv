"""Collapse rows that are the same posting stored more than once.

`fingerprint` used to be `sha1(target_id:url:title)`, so the same apply URL re-scraped with
a slightly different title - a card whose innerText shifted, a page rendering a different
heading - became a new row. Measured on the live index: **6,423 duplicate rows across
5,850 URLs**, with one Toast error-page URL stored 23 times under 23 different titles.

`compute_fingerprint` now keys on the URL alone so this stops happening going forward.
Rows already in Postgres keep their old fingerprints, so they need collapsing once.

Keeps the most recently seen row for each URL (it has the freshest `last_seen_at` and the
most current title) and deactivates the rest. Soft-delete via `is_active = FALSE`, the same
mechanism used everywhere else here, with an undo file.

    python dedupe_by_url.py            # report
    python dedupe_by_url.py --apply    # collapse
"""
import argparse
import json
import os
from datetime import datetime, timezone
from pathlib import Path

import psycopg2
from dotenv import load_dotenv

load_dotenv()
DB_DSN = os.getenv("DATABASE_URL", "postgresql://localhost/job_alerts")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--dsn", default=DB_DSN)
    args = ap.parse_args()

    conn = psycopg2.connect(args.dsn)
    with conn.cursor() as cur:
        # Keep the newest row per URL; everything older with that URL is the same posting.
        cur.execute(
            """
            SELECT id FROM (
                SELECT id,
                       ROW_NUMBER() OVER (
                           PARTITION BY rtrim(url, '/')
                           ORDER BY last_seen_at DESC NULLS LAST, id DESC
                       ) AS rn
                FROM jobs
                WHERE is_active AND url IS NOT NULL AND url <> ''
            ) x WHERE rn > 1;
            """
        )
        losers = [r[0] for r in cur.fetchall()]

        cur.execute("SELECT count(*) FROM jobs WHERE is_active;")
        active = cur.fetchone()[0]

    print(f"active rows:            {active}")
    print(f"redundant duplicates:   {len(losers)}  ({len(losers)/max(active,1):.1%})")
    print(f"rows after collapse:    {active - len(losers)}")

    if not args.apply:
        print("\n(dry run - pass --apply to collapse)")
        return

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    undo = Path(__file__).parent / f"dedupe_undo_{stamp}.json"
    undo.write_text(json.dumps({"deactivated_ids": losers}))

    with conn.cursor() as cur:
        for i in range(0, len(losers), 5000):
            cur.execute("UPDATE jobs SET is_active = FALSE WHERE id = ANY(%s);",
                        (losers[i:i + 5000],))
            conn.commit()
    print(f"\nundo file: {undo}")
    print(f"collapsed {len(losers)} duplicate rows")


if __name__ == "__main__":
    main()
