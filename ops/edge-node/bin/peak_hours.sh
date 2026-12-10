#!/usr/bin/env bash
# Peak-hours CPU caps for batch containers. Usage: peak_hours.sh {on|off|status}
#
# Visitors come mostly between 10:00 and 15:00 UTC (15:30-20:30 IST on this host): PostHog,
# 28 days to 2026-12-10, has 55-60% of each day's events in those five hours. The scrape is
# scheduled outside that window (crontab), but a long run can still reach into it. So, while
# the window is open, the batch containers get a smaller CPU cap. Their work slows down; it is
# never stopped, so nothing is half-written. The caps go back up at 15:00 UTC.
# See docs/deployment/edge_node.md, "CPU budget".
set -u
LOG=/home/buddywhitman/ops/logs/peak-hours.log
log() { echo "$(date -Iseconds) $*" >> "$LOG"; }

case "${1:-status}" in
  on)
    docker update --cpus 0.5 job-scraper-worker >/dev/null 2>&1 && log "peak on: worker 0.5 cpu"
    docker update --cpus 0.25 job-scraper-beta >/dev/null 2>&1 && log "peak on: beta 0.25 cpu"
    ;;
  off)
    docker update --cpus 1.5 job-scraper-worker >/dev/null 2>&1 && log "peak off: worker 1.5 cpu"
    docker update --cpus 0.5 job-scraper-beta >/dev/null 2>&1 && log "peak off: beta 0.5 cpu"
    ;;
  status)
    for c in job-scraper-worker job-scraper-beta; do
      echo "$c $(docker inspect -f '{{.HostConfig.NanoCpus}}' "$c" 2>/dev/null)"
    done
    ;;
  *) echo "usage: $0 {on|off|status}" >&2; exit 2 ;;
esac
exit 0
