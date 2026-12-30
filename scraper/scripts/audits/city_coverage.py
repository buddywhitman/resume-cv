#!/usr/bin/env python3
"""Per-city coverage, freshness and known-gap report (read-only).

    python scripts/audits/city_coverage.py                     # DATABASE_URL, read-only session
    python scripts/audits/city_coverage.py --psql-cmd "ssh host docker exec -i -e PGOPTIONS='-c default_transaction_read_only=on' pg psql -U admin job_alerts"
    python scripts/audits/city_coverage.py --city bengaluru --json out.json

Prints: freshness (share of targets read in 24h, median age of last read, postings first
seen per day), live roles / employers / new-in-7d / seen-in-24h per Indian city, how many of
the employers in data/bangalore_employers.json have a target and live Bengaluru roles, and
the gap list (targets whose live count is far below their own peak, large employers read
by a generic page scraper that returns a handful of roles, configured boards that are empty).
Only SELECTs are issued. Never constructs the app's DB class.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import os
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent.parent
CITIES = {
    "Bengaluru": r"bengaluru|bangalore|bengalooru", "Hyderabad": r"hyderabad|secunderabad",
    "Pune": r"\mpune\M", "Chennai": r"chennai|madras",
    "Mumbai": r"mumbai|bombay|navi mumbai|thane",
    "Delhi NCR": r"delhi|gurgaon|gurugram|noida|ghaziabad|faridabad",
    "Kolkata": r"kolkata|calcutta", "Ahmedabad": r"ahmedabad|gandhinagar",
    "Kochi": r"kochi|cochin|ernakulam|trivandrum|thiruvananthapuram", "Jaipur": r"\mjaipur\M",
    "Chandigarh": r"chandigarh|mohali|panchkula", "Coimbatore": r"coimbatore",
    "Indore": r"\mindore\M", "Bhubaneswar": r"bhubaneswar", "Nagpur": r"\mnagpur\M",
    "Lucknow": r"\mlucknow\M", "Visakhapatnam": r"visakhapatnam|vizag",
    "Mysuru": r"\mmysuru\M|\mmysore\M", "Vadodara": r"vadodara|baroda", "Surat": r"\msurat\M",
}
BLR = CITIES["Bengaluru"]


def run_sql(sql: str, psql_cmd: str | None) -> list[dict]:
    if psql_cmd:
        out = subprocess.run(psql_cmd + " --csv", shell=True, input=sql, text=True, encoding="utf-8",
                             capture_output=True, check=True).stdout
        return list(csv.DictReader(io.StringIO(out)))
    import psycopg2
    import psycopg2.extras
    conn = psycopg2.connect(os.environ["DATABASE_URL"])
    conn.set_session(readonly=True, autocommit=True)
    with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute(sql)
        return [dict(r) for r in cur.fetchall()]


def norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def employer_pattern(e: dict) -> re.Pattern:
    root = norm(re.sub(r"\(.*?\)", "", e["name"]))
    return re.compile(r"(?:^| )" + re.escape(root) + r"(?: |$)")


def freshness(q) -> dict:
    t = q("SELECT COUNT(*) n, COUNT(*) FILTER (WHERE last_run_at > now()-interval '24 hours') r24,"
          " COUNT(*) FILTER (WHERE last_ok_at > now()-interval '24 hours') ok24,"
          " percentile_cont(0.5) WITHIN GROUP (ORDER BY extract(epoch FROM now()-last_run_at)/3600) med_h,"
          " percentile_cont(0.9) WITHIN GROUP (ORDER BY extract(epoch FROM now()-last_run_at)/3600) p90_h"
          " FROM target_health")[0]
    days = q("SELECT date_trunc('day', scraped_at)::date d, COUNT(*) n FROM jobs"
             " WHERE scraped_at > now()-interval '10 days' GROUP BY 1 ORDER BY 1")
    meth = q("SELECT scrape_method m, COUNT(*) n,"
             " ROUND(100.0*COUNT(*) FILTER (WHERE last_run_at > now()-interval '24 hours')/COUNT(*)) pct24,"
             " ROUND((percentile_cont(0.5) WITHIN GROUP (ORDER BY extract(epoch FROM now()-last_run_at)/3600))::numeric,1) med_h"
             " FROM target_health GROUP BY 1 ORDER BY 2 DESC LIMIT 12")
    return {"targets": t, "first_seen_per_day": days, "by_method": meth}


def cities(q, only: str | None) -> list[dict]:
    out = []
    for name, rx in CITIES.items():
        if only and only.lower() not in name.lower():
            continue
        r = q("SELECT COUNT(*) live, COUNT(DISTINCT company) employers,"
              " COUNT(*) FILTER (WHERE scraped_at > now()-interval '7 days') new7d,"
              " COUNT(*) FILTER (WHERE last_seen_at > now()-interval '24 hours') seen24"
              f" FROM jobs_now WHERE is_active AND location ~* '{rx}'")[0]
        r["city"] = name
        out.append(r)
    return out


def employer_coverage(q) -> dict:
    emps = json.loads((HERE / "data" / "bangalore_employers.json").read_text(encoding="utf-8"))
    comp = q("SELECT company, COUNT(*) live, COUNT(*) FILTER (WHERE location ~* "
             f"'{BLR}') blr FROM jobs WHERE is_active GROUP BY 1")
    comp = [(norm(r["company"]), int(r["live"]), int(r["blr"])) for r in comp]
    targets = json.loads((HERE / "targets.json").read_text(encoding="utf-8"))
    tnames = [(norm(t["id"]), norm(t["name"])) for t in targets]
    rows = []
    for e in emps:
        pat = employer_pattern(e)
        live = blr = 0
        for c, n, b in comp:
            if pat.search(c):
                live += n
                blr += b
        root = norm(e["id"])
        has_t = any(root == a or pat.search(b) or root == b for a, b in tnames)
        rows.append({"id": e["id"], "name": e["name"], "sector": e["sector"],
                     "has_target": has_t, "live": live, "bengaluru": blr})
    held = sum(1 for r in rows if r["bengaluru"] > 0)
    return {"listed": len(rows), "with_bengaluru_roles": held,
            "no_target": [r for r in rows if not r["has_target"]],
            "target_but_no_blr": [r for r in rows if r["has_target"] and r["bengaluru"] == 0],
            "rows": rows}


def gaps(q) -> dict:
    shrunk = q("SELECT th.target_id, th.scrape_method m, th.status, th.jobs_found, th.jobs_found_max peak"
               " FROM target_health th WHERE th.jobs_found_max >= 100 AND"
               " (th.status IN ('error','timeout') OR th.jobs_found < 0.6*th.jobs_found_max)"
               " ORDER BY th.jobs_found_max DESC LIMIT 40")
    return {"shrunk_or_failing": shrunk}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--psql-cmd", default=os.environ.get("COVERAGE_PSQL_CMD"))
    ap.add_argument("--city")
    ap.add_argument("--json")
    a = ap.parse_args()

    def q(sql):
        return run_sql(sql, a.psql_cmd)

    rep = {"freshness": freshness(q), "cities": cities(q, a.city),
           "employers": employer_coverage(q), "gaps": gaps(q)}
    f = rep["freshness"]["targets"]
    n = int(f["n"])
    print(f"FRESHNESS  targets {n}  read<24h {f['r24']} ({100*int(f['r24'])/n:.0f}%)  "
          f"ok<24h {f['ok24']}  median age {float(f['med_h']):.1f}h  p90 {float(f['p90_h']):.1f}h")
    print("first seen per day:", ", ".join(f"{r['d']}:{r['n']}" for r in rep["freshness"]["first_seen_per_day"]))
    for r in rep["freshness"]["by_method"]:
        print(f"  {r['m']:<22} n={r['n']:<6} read<24h {r['pct24']}%  median age {r['med_h']}h")
    print("\nCITY               live  employers  new7d  seen<24h")
    for r in rep["cities"]:
        print(f"{r['city']:<16} {r['live']:>6} {r['employers']:>10} {r['new7d']:>6} {r['seen24']:>9}")
    e = rep["employers"]
    print(f"\nBENGALURU EMPLOYER LIST: {e['listed']} listed, {e['with_bengaluru_roles']} with live Bengaluru roles, "
          f"{len(e['no_target'])} without any target, {len(e['target_but_no_blr'])} with a target but 0 Bengaluru roles")
    for k, title in (("no_target", "no target"), ("target_but_no_blr", "target, 0 Bengaluru roles")):
        print(f"  [{title}] " + ", ".join(r["id"] for r in e[k][:80]))
    print("\nGAPS shrunk/failing (found vs own peak):")
    for r in rep["gaps"]["shrunk_or_failing"]:
        print(f"  {r['target_id']:<36} {r['m']:<20} {r['status']:<9} {r['jobs_found']}/{r['peak']}")
    if a.json:
        Path(a.json).write_text(json.dumps(rep, indent=1, default=str), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
