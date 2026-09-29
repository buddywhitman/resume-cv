"""
review.py — Morning review CLI.

Usage:
    python review.py              # show all unreviewed from last 24h
    python review.py --all        # show all unreviewed ever
    python review.py --mark 42    # mark job id 42 as reviewed
    python review.py --applied 42 # mark job id 42 as applied
    python review.py --stats      # show stats by company/track
"""

import os
import sys
from datetime import datetime

import psycopg2
from dotenv import load_dotenv

load_dotenv()
DB_DSN = os.getenv("DATABASE_URL", "postgresql://localhost/job_alerts")


RESET   = "\033[0m"
BOLD    = "\033[1m"
GREEN   = "\033[32m"
YELLOW  = "\033[33m"
CYAN    = "\033[36m"
RED     = "\033[31m"
DIM     = "\033[2m"


def connect():
    return psycopg2.connect(DB_DSN)


def show_jobs(all_time: bool = False):
    conn = connect()
    with conn.cursor() as cur:
        interval = "1000 years" if all_time else "24 hours"
        cur.execute(
            f"""
            SELECT id, company, title, location, url, scraped_at
            FROM jobs
            WHERE reviewed = FALSE
              AND applied = FALSE
              AND scraped_at > NOW() - INTERVAL '{interval}'
            ORDER BY scraped_at DESC
            """,
        )
        rows = cur.fetchall()

    if not rows:
        print(f"{GREEN}✓ No unreviewed jobs.{RESET}")
        return

    print(f"\n{BOLD}{'='*70}{RESET}")
    print(f"{BOLD}  UNREVIEWED JOBS — {datetime.now().strftime('%Y-%m-%d %H:%M')}{RESET}")
    print(f"{BOLD}{'='*70}{RESET}\n")

    for row in rows:
        job_id, company, title, location, url, scraped_at = row
        age = datetime.now(scraped_at.tzinfo) - scraped_at
        age_str = f"{age.seconds // 3600}h ago" if age.days == 0 else f"{age.days}d ago"

        print(f"{BOLD}[{job_id}] {company}{RESET}  {DIM}{age_str}{RESET}")
        print(f"  {CYAN}{title}{RESET}")
        print(f"  📍 {location or 'unknown'}")
        print(f"  🔗 {url}")
        print()

    print(f"{DIM}Total: {len(rows)} unreviewed roles{RESET}")
    print(f"{DIM}Commands: python review.py --mark <id>  |  --applied <id>{RESET}\n")
    conn.close()


def mark_reviewed(job_id: int):
    conn = connect()
    with conn.cursor() as cur:
        cur.execute("UPDATE jobs SET reviewed = TRUE WHERE id = %s", (job_id,))
    conn.commit()
    print(f"{GREEN}✓ Job {job_id} marked as reviewed.{RESET}")
    conn.close()


def mark_applied(job_id: int):
    conn = connect()
    with conn.cursor() as cur:
        cur.execute("UPDATE jobs SET applied = TRUE, reviewed = TRUE WHERE id = %s", (job_id,))
    conn.commit()
    print(f"{GREEN}✓ Job {job_id} marked as applied.{RESET}")
    conn.close()


def show_stats():
    conn = connect()
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT company, 
                   COUNT(*) as total,
                   SUM(CASE WHEN applied THEN 1 ELSE 0 END) as applied,
                   SUM(CASE WHEN reviewed AND NOT applied THEN 1 ELSE 0 END) as skipped,
                   SUM(CASE WHEN NOT reviewed THEN 1 ELSE 0 END) as pending
            FROM jobs
            GROUP BY company
            ORDER BY total DESC
            LIMIT 30
            """
        )
        rows = cur.fetchall()

    print(f"\n{BOLD}{'Company':<35} {'Total':>6} {'Applied':>8} {'Skipped':>8} {'Pending':>8}{RESET}")
    print("-" * 70)
    for company, total, applied, skipped, pending in rows:
        print(f"{company:<35} {total:>6} {GREEN}{applied:>8}{RESET} {DIM}{skipped:>8}{RESET} {YELLOW}{pending:>8}{RESET}")
    conn.close()


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--all", action="store_true", help="Show all unreviewed ever")
    parser.add_argument("--mark", type=int, help="Mark job ID as reviewed")
    parser.add_argument("--applied", type=int, help="Mark job ID as applied")
    parser.add_argument("--stats", action="store_true", help="Show company stats")
    args = parser.parse_args()

    if args.mark:
        mark_reviewed(args.mark)
    elif args.applied:
        mark_applied(args.applied)
    elif args.stats:
        show_stats()
    else:
        show_jobs(all_time=args.all)
