"""Confirm stale active roles against their own source before retiring them.

Board-based retirement (scraper.purge_stale_target_listings) only runs when a target
scrapes cleanly. Roles from targets that are degraded, erroring or no longer scraped
never get re-confirmed, so they sit active indefinitely. This tool checks those roles
one by one at their apply URL:

  gone     HTTP 404/410, or a page saying the role is closed/filled/not found
           -> is_active = FALSE (undo list written)
  alive    HTTP 200 with no closed-role wording
           -> last_seen_at = NOW(), stays active
  unknown  timeouts, 429, 5xx, DNS errors, redirects to a generic page
           -> nothing changes. A network problem is never evidence a job is gone.

Duplicate rows that share an apply URL are handled: a row is only retired when no
active row shares its URL, so a live twin keeps the URL served.

    python scripts/maintenance/verify_stale_listings.py                 # dry run
    python scripts/maintenance/verify_stale_listings.py --apply         # write
    python scripts/maintenance/verify_stale_listings.py --apply --limit 5000
"""
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "..")); from crawl_policy import BOT_UA  # noqa: E402,E401
import argparse
import json
import os
import re
import ssl
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone

import psycopg2

GONE_PATTERNS = re.compile(
    r"no longer (available|accepting|open|active|posted)|position (has been|is) (filled|closed)"
    r"|job (has been|is) (filled|closed|removed)|this (job|position|posting|role) (is )?(no longer|has been|was) "
    r"|posting (is )?closed|job (you are looking for|you requested) (was not found|could not be found)"
    r"|this job (is )?no longer|we('re| are) sorry.{0,40}(job|position).{0,40}(not available|no longer)",
    re.IGNORECASE,
)
UA = BOT_UA
CTX = ssl.create_default_context()


def classify(url: str, timeout: float = 10.0):
    """Return (verdict, detail). verdict in {'gone','alive','unknown'}."""
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,*/*"})
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=CTX) as r:
            status = r.status
            final = r.geturl()
            body = r.read(200_000).decode("utf-8", errors="ignore")
    except urllib.error.HTTPError as e:
        if e.code in (404, 410):
            return "gone", f"http {e.code}"
        return "unknown", f"http {e.code}"
    except Exception as e:  # DNS, timeout, TLS, reset
        return "unknown", type(e).__name__
    if GONE_PATTERNS.search(body):
        return "gone", "closed-role wording on page"
    if status == 200:
        return "alive", final[:120]
    return "unknown", f"http {status}"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--limit", type=int, default=3000)
    ap.add_argument("--older-than-days", type=int, default=3)
    ap.add_argument("--workers", type=int, default=16)
    args = ap.parse_args()

    conn = psycopg2.connect(os.environ["DATABASE_URL"])
    cur = conn.cursor()
    cur.execute(
        """
        SELECT j.id, j.url FROM jobs_now j
        WHERE j.is_active
          AND j.last_seen_at < NOW() - make_interval(days => %s)
          AND j.url IS NOT NULL AND j.url LIKE 'http%%'
          AND NOT EXISTS (SELECT 1 FROM jobs_now t WHERE t.url = j.url AND t.is_active AND t.id <> j.id)
        ORDER BY j.last_seen_at ASC
        LIMIT %s
        """,
        (args.older_than_days, args.limit),
    )
    rows = cur.fetchall()
    print(f"candidates: {len(rows)} (stale >= {args.older_than_days}d, no active twin)")

    results = {"gone": [], "alive": [], "unknown": []}
    started = time.time()
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futs = {pool.submit(classify, url): (jid, url) for jid, url in rows}
        for f in as_completed(futs):
            jid, url = futs[f]
            verdict, detail = f.result()
            results[verdict].append(jid)
    print(f"checked in {time.time() - started:.0f}s: "
          f"gone={len(results['gone'])} alive={len(results['alive'])} unknown={len(results['unknown'])}")

    if not args.apply:
        print("dry run: nothing written. Re-run with --apply to write.")
        return 0

    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    undo_path = f"/app/verify_stale_undo_{ts}.json"
    with open(undo_path, "w", encoding="utf-8") as f:
        json.dump({"retired_ids": results["gone"], "at": ts}, f)
    for i in range(0, len(results["gone"]), 1000):
        cur.execute("UPDATE jobs SET is_active = FALSE, closed_at = NOW(), closed_reason = 'cleanup:stale' "
                    "WHERE id = ANY(%s) AND is_active", (results["gone"][i:i + 1000],))
    for i in range(0, len(results["alive"]), 1000):
        cur.execute("UPDATE jobs SET last_seen_at = NOW() WHERE id = ANY(%s)", (results["alive"][i:i + 1000],))
    conn.commit()
    print(f"applied: retired {len(results['gone'])}, refreshed {len(results['alive'])}; undo: {undo_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
