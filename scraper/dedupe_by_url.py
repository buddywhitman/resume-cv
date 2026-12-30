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
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit

import psycopg2
import psycopg2.extras
from dotenv import load_dotenv

load_dotenv()
DB_DSN = os.getenv("DATABASE_URL", "postgresql://localhost/job_alerts")

# Query parameters that say where a visitor came from, never which posting it is. Anything else
# stays: many career sites identify the job by a parameter (?gh_jid=123, ?jobId=...), so
# dropping the whole query string would merge different roles.
_TRACKING = re.compile(r"^(utm_.*|gh_src|src|source|ref|referrer|lever-source|lever-origin|"
                       r"fbclid|gclid|mc_.*|trk|trackingid)$", re.I)
_LOCALE = re.compile(r"^[a-z]{2}[-_][A-Za-z]{2}$")


def canonical_url(url: str) -> str:
    """One key for one posting however its URL is spelled.

    Folds what differs between copies of the same role: scheme, `www.`, host case, a trailing
    slash, the fragment, tracking parameters, and a leading locale segment (Workday serves the
    same posting at `/en-US/Site/job/X` and `/Site/job/X`, and two targets reading one tenant
    produced both - the largest class of cross-target duplicates in the staleness audit).
    Path case is kept: ATS job ids are case-sensitive.
    """
    p = urlsplit((url or "").strip())
    host = p.netloc.lower()
    host = host[4:] if host.startswith("www.") else host
    parts = [s for s in p.path.split("/") if s]
    if parts and _LOCALE.match(parts[0]):
        parts = parts[1:]
    query = urlencode(sorted((k, v) for k, v in parse_qsl(p.query, keep_blank_values=True)
                             if not _TRACKING.match(k)))
    return host + "/" + "/".join(parts) + ("?" + query if query else "")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--dsn", default=DB_DSN)
    args = ap.parse_args()

    conn = psycopg2.connect(args.dsn)
    # Keep the newest-confirmed row per canonical URL; the rest are the same posting. Streamed
    # through a server-side cursor: the key is computed in Python (the rules above are not
    # expressible as one safe SQL expression) and 700k rows must not sit in memory as tuples.
    best = {}                       # key -> (last_seen_ts, id, target_id)
    losers, cross_target = [], 0
    key_of = {}                     # loser's id -> key, to say which row stands for it
    with conn.cursor(name="dedupe_scan") as cur:
        cur.itersize = 20000
        cur.execute("SELECT id, url, target_id, EXTRACT(EPOCH FROM last_seen_at) FROM jobs_now "
                    "WHERE is_active AND url IS NOT NULL AND url <> ''")
        for jid, url, tid, ts in cur:
            k = canonical_url(url)
            cur_best = best.get(k)
            rank = (ts if ts is not None else -1.0, jid)
            if cur_best is None:
                best[k] = (rank, jid, tid)
            elif rank > cur_best[0]:
                losers.append(cur_best[1]); cross_target += cur_best[2] != tid; key_of[cur_best[1]] = k
                best[k] = (rank, jid, tid)
            else:
                losers.append(jid); cross_target += cur_best[2] != tid; key_of[jid] = k
    with conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM jobs WHERE is_active;")
        active = cur.fetchone()[0]
    conn.rollback()

    print(f"active rows:            {active}")
    print(f"redundant duplicates:   {len(losers)}  ({len(losers)/max(active,1):.1%})"
          f"  of which across different targets: {cross_target}")
    print(f"rows after collapse:    {active - len(losers)}")

    if not args.apply:
        print("\n(dry run - pass --apply to collapse)")
        return

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    undo = Path(__file__).parent / f"dedupe_undo_{stamp}.json"
    undo.write_text(json.dumps({"deactivated_ids": losers}))

    with conn.cursor() as cur:
        for i in range(0, len(losers), 5000):
            # Without this the copy's own board reopened it at its next read, every day.
            psycopg2.extras.execute_values(
                cur, "INSERT INTO job_sources (fingerprint, job_id, kind, target_id, url) "
                     "SELECT j.fingerprint, v.keep, 'copy', j.target_id, j.url FROM (VALUES %s) AS v(id, keep) JOIN jobs j ON j.id = v.id "
                     "ON CONFLICT (fingerprint) DO UPDATE SET job_id = EXCLUDED.job_id",
                [(x, best[key_of[x]][1]) for x in losers[i:i + 5000]])
            # The reason keeps our clean-up out of the employer's closes (market_panel.py).
            cur.execute("UPDATE jobs SET is_active = FALSE, closed_at = NOW(), "
                        "closed_reason = 'cleanup:duplicate' WHERE id = ANY(%s) AND is_active;",
                        (losers[i:i + 5000],))
            conn.commit()
    print(f"\nundo file: {undo}")
    print(f"collapsed {len(losers)} duplicate rows")


if __name__ == "__main__":
    main()
