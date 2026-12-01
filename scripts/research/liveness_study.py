#!/usr/bin/env python3
"""Aggregates for Study 3 (research/studies/03-staleness-measurement.md). No row text, no URLs.

    python scripts/research/liveness_study.py --out research/results/liveness

Writes CSVs: closures by reason and ATS host family, age at closure (hours, quantiles) by reason,
closed share by aggregator vs direct, and the state/reason mix of the per-posting checks. Read-only.
Censoring and detection delay are the analyst's job (see the study plan): these are the raw tables.
"""
import argparse
import csv
import os
import sys
from pathlib import Path

HOST = "regexp_replace(substring(url from 'https?://([^/]+)'), '^.*?([^.]+\\.[^.]+)$', '\\1')"
QUERIES = {
    "closures_by_reason_and_host": f"""
        SELECT COALESCE(closed_reason, 'none') AS reason, {HOST} AS host_family, COUNT(*) AS rows
        FROM jobs WHERE closed_at IS NOT NULL GROUP BY 1, 2 ORDER BY rows DESC LIMIT 500""",
    "age_at_closure_hours_by_reason": """
        SELECT COALESCE(closed_reason, 'none') AS reason, COUNT(*) AS closed_rows,
               ROUND((percentile_cont(0.25) WITHIN GROUP (ORDER BY EXTRACT(EPOCH FROM closed_at - scraped_at) / 3600))::numeric, 1) AS p25_h,
               ROUND((percentile_cont(0.50) WITHIN GROUP (ORDER BY EXTRACT(EPOCH FROM closed_at - scraped_at) / 3600))::numeric, 1) AS p50_h,
               ROUND((percentile_cont(0.90) WITHIN GROUP (ORDER BY EXTRACT(EPOCH FROM closed_at - scraped_at) / 3600))::numeric, 1) AS p90_h
        FROM jobs WHERE closed_at IS NOT NULL AND closed_at >= scraped_at GROUP BY 1 ORDER BY closed_rows DESC""",
    "closed_share_aggregator_vs_direct": """
        SELECT is_aggregator, COUNT(*) AS rows, COUNT(*) FILTER (WHERE closed_at IS NOT NULL) AS closed_rows,
               ROUND(100.0 * COUNT(*) FILTER (WHERE closed_at IS NOT NULL) / NULLIF(COUNT(*), 0), 2) AS closed_pct
        FROM jobs GROUP BY 1""",
    "check_state_and_reason": """
        SELECT state, reason, COUNT(*) AS checks, SUM(unknown_runs) AS unknown_runs
        FROM job_liveness GROUP BY 1, 2 ORDER BY checks DESC LIMIT 200""",
}


def run(conn, out_dir: Path) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    counts = {}
    for name, sql in QUERIES.items():
        with conn.cursor() as cur:
            try:
                cur.execute(sql)
            except Exception as e:     # a table not created yet is an empty study, not a crash
                conn.rollback()
                counts[name] = f"skipped: {str(e).splitlines()[0][:60]}"
                continue
            cols = [d[0] for d in cur.description]
            rows = cur.fetchall()
        with open(out_dir / f"{name}.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(cols)
            w.writerows(rows)
        counts[name] = len(rows)
    return counts


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dsn", default=os.environ.get("DATABASE_URL", ""))
    ap.add_argument("--out", default="research/results/liveness")
    args = ap.parse_args(argv)
    import psycopg2
    conn = psycopg2.connect(args.dsn, connect_timeout=15)
    conn.set_session(readonly=True)
    print(run(conn, Path(args.out)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
