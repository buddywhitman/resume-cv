"""Every query a request ran in CI must be able to use an index on the tables that grow.

CI sets QUERY_CAPTURE for the integration and browser jobs, so every dashboard.py those suites
start writes each distinct statement it runs (db_timing.py). This replays the captured
statements that requests ran (background builders are allowed to read whole tables) through
EXPLAIN with sequential scans switched off. Postgres still answers with a Seq Scan only when no
index can serve the query at all: on a table of millions of rows that is the query that is fine
in CI and slow in production. Nothing is executed: EXPLAIN without ANALYZE only plans.

It also reports the slowest captured statements, and fails on any request that ran more than
db_timing.MANY statements (DB_MANY_QUERIES, default 25): the shape of a query per row.

    QUERY_CAPTURE=/tmp/q.jsonl python tests/run_integration_tests.py
    python tests/check_query_plans.py /tmp/q.jsonl            # DATABASE_URL: the same database

tests/query_plan_known.json lists accepted exceptions, each with a reason; it only shrinks.
An entry names a statement shape and table, or (for a staff-only report whose job is to count
whole tables) a "route" with table "*", which covers every statement that route runs.
"""
import json
import os
import re
import sys
from collections import defaultdict
from pathlib import Path

import psycopg2

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import db_timing  # noqa: E402

# Tables that grow with postings, users or days. A full scan of any of these on a request path
# is a production-only slowdown waiting to happen. Small lookup tables are fine to scan.
LARGE = {
    "jobs", "job_descriptions", "job_liveness", "company_daily", "company_offices", "target_health",
    "user_job_applications", "apply_events", "swap_views", "intel_snapshots", "source_windows",
    "user_preferences", "users", "active_sessions", "referrals", "referral_rewards", "free_reveals",
    "reported_roles", "support_tickets", "user_preference_audit", "subscriptions",
}
KNOWN = Path(__file__).resolve().parent / "query_plan_known.json"
EXPLAINABLE = re.compile(r"^\s*(?:/\*.*?\*/\s*)*(SELECT|WITH|UPDATE|DELETE)\b", re.I | re.S)


def seq_scans(plan, out):
    if plan.get("Node Type") == "Seq Scan" and plan.get("Relation Name") in LARGE:
        out.append(plan["Relation Name"])
    for child in plan.get("Plans", []) or []:
        seq_scans(child, out)
    return out


def main(path):
    rows = [json.loads(l) for l in Path(path).read_text(encoding="utf-8").splitlines() if l.strip()]
    known = json.loads(KNOWN.read_text()) if KNOWN.exists() else []
    by_shape, per_route, many, routes_of = {}, defaultdict(set), [], defaultdict(set)
    for r in rows:
        if "queries" in r:
            many.append(r)
            continue
        if r["route"].startswith("background:"):
            continue
        sh = db_timing.shape(r["sql"])
        per_route[r["route"]].add(sh)
        if EXPLAINABLE.match(r["sql"]):
            by_shape.setdefault(sh, r)
            routes_of[sh].add(r["route"])

    conn = psycopg2.connect(os.environ["DATABASE_URL"])
    findings, skipped = [], 0
    for sh, r in by_shape.items():
        try:
            with conn.cursor() as cur:
                cur.execute("SET LOCAL enable_seqscan = off")
                cur.execute("EXPLAIN (FORMAT JSON) " + r["sql"])
                plan = cur.fetchone()[0][0]["Plan"]
            conn.rollback()
        except Exception:
            # A temp table, a statement that only made sense mid-transaction, a dropped test
            # fixture: not plannable out of context. Counted, not failed.
            conn.rollback()
            skipped += 1
            continue
        tables = sorted(set(seq_scans(plan, [])))
        if not tables:
            continue
        if any(re.search(k["shape"], sh) and k.get("table") in tables for k in known if "shape" in k):
            continue
        # A route exemption covers that route only: the same statement on any other route
        # (a job seeker's request, say) is still a finding.
        exposed = sorted(rt for rt in routes_of[sh]
                         if not any(re.search(k["route"], rt) for k in known if "route" in k))
        if not exposed:
            continue
        findings.append((exposed[0], tables, sh))
    conn.close()

    print(f"query plans: {len(rows)} captured, {len(by_shape)} request-path statements planned, "
          f"{skipped} not plannable out of context, {len(per_route)} routes")
    slow = sorted((r for r in rows if "sql" in r and not r["route"].startswith("background:")),
                  key=lambda r: -r["ms"])[:5]
    for r in slow:
        print(f"  slowest  {r['ms']:>8.1f} ms  {r['route']:<34} {db_timing.shape(r['sql'])[:90]}")
    for r in many:
        if not any(re.search(k.get("shape") or k["route"], r["route"])
                   and k.get("table") in ("(queries)", "*") for k in known):
            findings.append((r["route"], ["(queries)"], f"{r['queries']} statements in one request "
                                                         f"> {db_timing.MANY}: likely a query per row"))
    for route, tables, sh in findings:
        print(f"  FAIL {route:<34} full scan of {','.join(tables)}: {sh[:220]}")
    print(f"query plans: {len(findings)} problems")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else os.environ["QUERY_CAPTURE"]))
