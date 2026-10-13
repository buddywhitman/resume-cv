"""Which of the configured targets are actually working, and which are silently dead.

`scraper.py` records one `target_health` row per target per run. This turns that into the
question that matters for coverage: *of the ~4,960 employers we claim to index, how many
are we really getting jobs from, and what is wrong with the rest?* Before this existed
the only answer available was "~1,800 targets have rows in `jobs`", with no way to tell a
genuinely-empty careers page from a scraper that has been throwing for a month.

    python target_health_report.py              # summary + worst offenders
    python target_health_report.py --status error --limit 50
    python target_health_report.py --never-run  # configured but never attempted
"""
import argparse
import json
import os
import sys
from collections import Counter
from pathlib import Path

import psycopg2
from dotenv import load_dotenv

load_dotenv()
DB_DSN = os.getenv("DATABASE_URL", "postgresql://localhost/job_alerts")
TARGETS_FILE = Path(__file__).parent / "targets.json"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--status", help="only show one status (ok/empty/error/timeout)")
    ap.add_argument("--limit", type=int, default=25)
    ap.add_argument("--never-run", action="store_true",
                    help="list targets in targets.json with no health row at all")
    ap.add_argument("--dsn", default=DB_DSN)
    args = ap.parse_args()

    conn = psycopg2.connect(args.dsn)
    with conn.cursor() as cur:
        cur.execute("SELECT to_regclass('target_health');")
        if cur.fetchone()[0] is None:
            print("target_health table does not exist yet - run a scrape first "
                  "(or import dashboard.py once to apply the schema).")
            return
        cur.execute("""
            SELECT target_id, name, scrape_method, status, jobs_found, jobs_inserted,
                   consecutive_failures, last_run_at, last_ok_at, error_message
            FROM target_health;
        """)
        rows = cur.fetchall()

    targets = json.loads(TARGETS_FILE.read_text(encoding="utf-8"))
    seen = {r[0] for r in rows}
    never = [t for t in targets if t["id"] not in seen]

    if args.never_run:
        print(f"{len(never)} configured targets have never been attempted:")
        for t in never[:args.limit]:
            print(f"   {t['id']:28} {t.get('scrape_method','?'):18} {t.get('name','')[:38]}")
        return

    by_status = Counter(r[3] for r in rows)
    total_cfg = len(targets)
    print(f"configured targets      {total_cfg}")
    print(f"with a health record    {len(rows)}")
    print(f"never attempted         {len(never)}")
    print("\nlast-run status:")
    for st, n in by_status.most_common():
        print(f"   {st or 'unknown':10} {n:6}  ({n/max(len(rows),1):5.1%})")

    producing = sum(1 for r in rows if (r[4] or 0) > 0)
    print(f"\nproduced >0 roles on last run: {producing} "
          f"({producing/max(total_cfg,1):.1%} of everything configured)")

    # Where the coverage is actually being lost, by scrape method.
    per_method = {}
    for _, _, method, status, found, *_ in rows:
        d = per_method.setdefault(method or "?", {"n": 0, "ok": 0, "found": 0})
        d["n"] += 1
        d["ok"] += 1 if status == "ok" else 0
        d["found"] += found or 0
    print("\nby scrape method:")
    print(f"   {'method':22} {'targets':>8} {'ok':>6} {'ok%':>7} {'roles':>8}")
    for m, d in sorted(per_method.items(), key=lambda kv: -kv[1]["found"]):
        print(f"   {m:22} {d['n']:8} {d['ok']:6} {d['ok']/max(d['n'],1):6.0%} {d['found']:8}")

    shown = [r for r in rows if not args.status or r[3] == args.status]
    shown.sort(key=lambda r: (-(r[6] or 0), r[0]))
    label = args.status or "failing"
    if not args.status:
        # `degraded` targets deliberately never accumulate consecutive_failures (ADR 024
        # - they're reachable and stay at full scrape frequency), so filtering on that
        # alone would make the exact case this report exists to surface disappear from
        # its own default view.
        shown = [r for r in shown if (r[6] or 0) > 0 or r[3] == "degraded"]
    print(f"\nworst {label} targets (by consecutive failures):")
    for tid, name, method, status, found, ins, fails, last_run, last_ok, err in shown[:args.limit]:
        print(f"   {tid:26} {method or '?':16} {status or '?':8} fails={fails or 0:<4} "
              f"found={found or 0:<5} {(err or '')[:58]}")
    if not shown:
        print("   (none)")


if __name__ == "__main__":
    main()
