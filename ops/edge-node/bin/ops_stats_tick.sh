#!/usr/bin/env bash
# Host-side sampler for the ops console's "Live ops" view. The dashboard container cannot
# see its siblings, so this runs on the edge host, reads `docker stats` and the worker's
# process list, and upserts both into ops_resources (db_schema.OPS_PROGRESS_SQL).
#
# Install (cron, every minute; the loop below samples every 15s within it):
#   * * * * * /home/buddywhitman/ops/bin/ops_stats_tick.sh >/dev/null 2>&1
#
# Read-only on Docker, one tiny upsert per sample. Never exits non-zero: a missed sample
# shows up in the console as an age ("sampled 3m ago"), which is the honest signal.
set -u
PG=guaq-ai-postgres-1
WORKER=job-scraper-worker

sample() {
  local stats procs
  stats=$(docker stats --no-stream --format '{{.Name}}|{{.CPUPerc}}|{{.MemPerc}}|{{.MemUsage}}' 2>/dev/null)
  procs=$(docker exec "$WORKER" ps -eo etimes,args 2>/dev/null)
  STATS="$stats" PROCS="$procs" python3 - <<'PY' | docker exec -i "$PG" psql -U admin job_alerts -q >/dev/null 2>&1
import json, os, re

def pct(s):
    try:
        return float(s.strip().rstrip("%"))
    except ValueError:
        return 0.0

containers = []
for line in os.environ.get("STATS", "").splitlines():
    p = line.split("|")
    if len(p) < 4:
        continue
    used, _, limit = p[3].partition(" / ")
    containers.append({"name": p[0], "cpu_pct": pct(p[1]), "mem_pct": pct(p[2]),
                       "mem_used": used.strip(), "mem_limit": limit.strip()})
# The containers this product runs on first, then the busiest of the rest.
mine = ("job-scraper", "guaq-ai-postgres", "events")
containers.sort(key=lambda c: (not c["name"].startswith(mine), -c["cpu_pct"]))

KINDS = [("scrape", r"python scraper\.py"), ("retag", r"retag_jobs\.py"),
         ("backfill", r"refresh_postings\.py|backfill_descriptions\.py|rb3\.sh"),
         ("discovery", r"discover_\w+\.py|verify_targets\.py|probe_employer_boards\.py"),
         ("maintenance", r"maintenance\.sh|dedupe_by_url\.py|purge_junk_listings\.py")]
procs = []
for line in os.environ.get("PROCS", "").splitlines()[1:]:
    secs, _, cmd = line.strip().partition(" ")
    if not secs.isdigit():
        continue
    for kind, rx in KINDS:
        if re.search(rx, cmd):
            procs.append({"kind": kind, "secs": int(secs), "cmd": cmd[:160]})
            break

def q(v):
    return "'" + json.dumps(v).replace("'", "''") + "'::jsonb"

for source, data in (("containers", containers), ("processes", procs)):
    print(f"INSERT INTO ops_resources (source, updated_at, data) VALUES ('{source}', NOW(), {q(data)}) "
          f"ON CONFLICT (source) DO UPDATE SET updated_at = NOW(), data = EXCLUDED.data;")
PY
}

for _ in 1 2 3 4; do
  sample
  sleep 15
done
exit 0
