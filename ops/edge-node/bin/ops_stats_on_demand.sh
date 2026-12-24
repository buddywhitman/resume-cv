#!/bin/sh
# Container stats for the ops console, sampled only while the console is open: follows the dashboard's access log
# and runs one sample per minute at most when /api/admin/ops/live is requested. Idle = no work.
last=0
docker logs -f --since 1s job-scraper-dashboard 2>&1 | grep --line-buffered '/api/admin/ops/live' | while read -r _; do
  now=$(date +%s)
  if [ $((now - last)) -ge 60 ]; then
    last=$now
    /home/buddywhitman/ops/bin/ops_stats_tick.sh </dev/null >/dev/null 2>&1
  fi
done
