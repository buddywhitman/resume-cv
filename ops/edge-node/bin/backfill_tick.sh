#!/bin/sh
# One tick of the re-read (refresh_postings) supervisor. Idempotent — run it from cron.
#
# Not a daemon, deliberately. A long-running process inside the container was killed by
# every deploy (deploy.ps1 ends in `docker restart`), and one started over SSH died with
# the session. A cron tick has neither problem: it checks the world and corrects it.
#
# Two rules:
#   * yield to the 8-hourly scrape — both want the same home connection, the scrape is
#     the more valuable job, and this link has been knocked over once by running too much
#     at once.
#   * otherwise make sure the backfill is running.
#
# Resumable by construction: description_fetched_at means a restart never redoes work.
C=job-scraper-worker
LOG=/home/buddywhitman/ops/logs/employed-backfill.log

log() { echo "$(date -Iseconds) $*" >> "$LOG"; }
inside() { docker exec "$C" sh -c "$1" 2>/dev/null; }

docker ps --format '{{.Names}}' | grep -qx "$C" || { log "container down"; exit 0; }

# Hand-over switch: `touch ~/ops/state/refresh-offloaded` once the laptop (ops/laptop/drain.py) is
# doing the bulk re-read, so the two never read the same rows twice; remove the file to take it back.
# The limited edge hardware is the wrong place for the bulk fetching once a stronger machine exists.
if [ -f /home/buddywhitman/ops/state/refresh-offloaded ]; then
  inside 'pkill -f "[r]b3.sh"' && log "stopped local backfill: offloaded to Actions"
  exit 0
fi

# The pass keeps running during a scrape, at lower concurrency (see rb3.sh).

if inside 'ps aux | grep -q "[r]b3.sh"'; then
  exit 0
fi

# /tmp inside the container is wiped by a restart, so keep the runner on the host and
# re-copy it whenever it has gone.
inside 'test -f /tmp/rb3.sh' || {
  docker cp /home/buddywhitman/ops/bin/rb3.sh "$C":/tmp/rb3.sh >/dev/null 2>&1 && log "restored rb3.sh"
}
# Batch priority (docs/deployment/edge_node.md, "CPU budget"): niced and idle-class I/O, so
# anything else in the worker container, and the live site, goes first.
docker exec -d "$C" sh -c 'nohup setsid nice -n 15 ionice -c3 sh /tmp/rb3.sh >/dev/null 2>&1 &'
log "started backfill"
