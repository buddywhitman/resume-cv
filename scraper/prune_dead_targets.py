"""Remove targets that cannot possibly produce a job, on hard evidence only.

`targets.json` was bulk-generated (see `generators/`), and a large share of it is
fabricated: 3,000 entries are literally `global-enterprise-1` … `global-enterprise-3000`
with invented URLs like `https://www.global-enterprise-2394.com/careers`, and hundreds
more real-sounding companies had their URL guessed as `https://www.<id>.com/careers`
(`www.eicher-motors.com`, `www.deere-company.com` — neither exists).

This matters three ways:

1. **Honesty.** The landing page advertises "4,962+ global company career pages". Most of
   them are not career pages. Same class of problem as the fabricated per-job metadata
   this codebase already removed, one level up.
2. **Coverage numbers are meaningless** while the denominator is mostly fiction —
   `playwright_html` reads as "6% of targets work" when most of its targets are invented.
3. **Runtime.** Every scrape spends most of its wall clock waiting for DNS to fail on
   domains that have never existed. That is the bulk of a pass.

Removal requires *all* of:
  - the hostname does not resolve (NXDOMAIN), checked twice, and
  - the target has never successfully scraped (`target_health.last_ok_at IS NULL` and
    no rows found), and
  - the target has no rows at all in `jobs`.

A target that ever worked is never removed, whatever DNS says today — transient DNS
failures and geo-restricted lookups are real, and deleting a working source to tidy a
list would be a far worse outcome than leaving a dead one in.

    python prune_dead_targets.py                 # report only
    python prune_dead_targets.py --apply         # write targets.json (backs up first)
"""
import argparse
import concurrent.futures as cf
import json
import os
import shutil
import socket
import sys
from datetime import datetime, timezone
from pathlib import Path

import psycopg2
from dotenv import load_dotenv

load_dotenv()
DB_DSN = os.getenv("DATABASE_URL", "postgresql://localhost/job_alerts")
TARGETS_FILE = Path(__file__).parent / "targets.json"


def hostname_of(target):
    for key in ("scrape_url", "careers_url"):
        url = target.get(key) or ""
        if "://" in url:
            return url.split("/")[2].split(":")[0]
    return None


def resolves(host, attempts=2):
    """True if the host resolves. Checked more than once: a single DNS failure is not
    evidence of anything, and this decides whether a source is deleted."""
    for _ in range(attempts):
        try:
            socket.setdefaulttimeout(6)
            socket.gethostbyname(host)
            return True
        except socket.gaierror:
            continue
        except Exception:
            return True  # anything other than "no such host" is inconclusive — keep it
    return False


def load_proven_targets():
    """Target ids that have ever produced anything, from either table. Never removed."""
    proven = set()
    try:
        with psycopg2.connect(DB_DSN, connect_timeout=8) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT DISTINCT target_id FROM jobs;")
                proven |= {r[0] for r in cur.fetchall()}
                cur.execute("SELECT to_regclass('target_health');")
                if cur.fetchone()[0] is not None:
                    cur.execute("SELECT target_id FROM target_health "
                                "WHERE last_ok_at IS NOT NULL OR jobs_found > 0;")
                    proven |= {r[0] for r in cur.fetchall()}
    except Exception as e:
        print(f"WARNING: could not read the database ({e}).")
        print("Refusing to prune without it — a target that has produced jobs must never "
              "be removed on DNS evidence alone.")
        sys.exit(1)
    return proven


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--workers", type=int, default=32)
    args = ap.parse_args()

    targets = json.loads(TARGETS_FILE.read_text(encoding="utf-8"))
    proven = load_proven_targets()
    print(f"targets: {len(targets)}   with a track record (never removed): {len(proven)}")

    candidates = [t for t in targets if t["id"] not in proven]
    print(f"candidates to check: {len(candidates)}")

    hosts = {}
    for t in candidates:
        h = hostname_of(t)
        if h:
            hosts.setdefault(h, []).append(t["id"])
    print(f"distinct hostnames to resolve: {len(hosts)}")

    with cf.ThreadPoolExecutor(args.workers) as ex:
        results = dict(zip(hosts, ex.map(resolves, hosts)))

    dead_hosts = {h for h, ok in results.items() if not ok}
    dead_ids = {i for h in dead_hosts for i in hosts[h]}
    print(f"\nhostnames that do not resolve: {len(dead_hosts)}")
    print(f"targets to remove:              {len(dead_ids)}")
    print(f"targets remaining:              {len(targets) - len(dead_ids)}")

    sample = sorted(dead_ids)[:10]
    print("\nexamples:")
    for i in sample:
        t = next(x for x in targets if x["id"] == i)
        print(f"   {i:32} {hostname_of(t)}")

    if not args.apply:
        print("\n(dry run — pass --apply to write targets.json)")
        return

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    backup = TARGETS_FILE.with_suffix(f".json.bak-{stamp}")
    shutil.copy2(TARGETS_FILE, backup)
    kept = [t for t in targets if t["id"] not in dead_ids]
    TARGETS_FILE.write_text(json.dumps(kept, indent=2), encoding="utf-8")
    print(f"\nbackup:  {backup}")
    print(f"written: {len(kept)} targets (removed {len(targets) - len(kept)})")


if __name__ == "__main__":
    main()
