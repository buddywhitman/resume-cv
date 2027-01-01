#!/bin/sh
# Re-read pass (refresh_postings.py): every stored posting read again and re-derived with the
# current code: unpaid wording, real places behind "5 Locations", field, level. Resumable
# (refreshed_at), so a restart never redoes work. Same shape as the description backfill it
# replaces (that pass is complete: every active row has been opened once):
# 400 rows x concurrency 10, committed per chunk, a pause between, stop when nothing is left.
#
# CPU budget (docs/deployment/edge_node.md, "CPU budget"): backfill_tick.sh starts this under
# nice/ionice, and every chunk sizes itself to the host's headroom. Once the backlog is a
# trickle (new postings only), it sleeps 10 minutes between chunks: each run starts with a
# "not yet re-read" count over jobs, and repeating that every 30 s for 3 rows cost more than
# the rows did.
LOG=/tmp/refresh.log

# Whole-host CPU busy % over 2 s. /proc/stat is not namespaced, so this is the host figure.
busy_pct() {
  set -- $(head -1 /proc/stat); t1=$(($2+$3+$4+$5+$6+$7+$8+$9)); i1=$(($5+$6))
  sleep 2
  set -- $(head -1 /proc/stat); t2=$(($2+$3+$4+$5+$6+$7+$8+$9)); i2=$(($5+$6))
  dt=$((t2-t1)); [ "$dt" -gt 0 ] || { echo 0; return; }
  echo $(( 100*(dt-(i2-i1))/dt ))
}

echo "=== refresh pass (re)started $(date -Iseconds) ===" >> "$LOG"
while true; do
  # Gentler while the 8-hourly scrape runs (it can take most of the gap between runs),
  # gentler still when the host is near its budget.
  # Visitor peak (10:00-15:00 UTC): wait it out. This pass is a backlog, never urgent.
  H=$(date -u +%H)
  if [ "$H" -ge 10 ] && [ "$H" -lt 15 ]; then sleep 600; continue; fi
  C=10
  if ps aux | grep -q "[s]craper.py"; then
    # Outside the fast hours (21:30-02:30 UTC) the container has 0.4 core: leave it to the scrape.
    HM=$(date -u +%H%M)
    if [ "$HM" -ge 0230 ] && [ "$HM" -lt 2130 ]; then sleep 600; continue; fi
    C=4
  fi
  B=$(busy_pct); PAUSE=5
  if [ "$B" -ge 85 ]; then C=2; PAUSE=60; fi
  out=$(cd /app && python refresh_postings.py --apply --limit 400 --concurrency $C 2>&1 | grep -v httpx)
  echo "--- $(date +%H:%M:%S) busy=${B}% c=$C ---" >> "$LOG"
  echo "$out" | grep -E 'not yet re-read|re-read:|Traceback|Error' >> "$LOG"
  if echo "$out" | grep -q "not yet re-read: 0 "; then
    echo "=== finished $(date -Iseconds) ===" >> "$LOG"
    break
  fi
  LEFT=$(echo "$out" | sed -n 's/.*not yet re-read: \([0-9]*\).*/\1/p' | head -1)
  [ -n "$LEFT" ] && [ "$LEFT" -lt 50 ] && PAUSE=600
  sleep $PAUSE
done
