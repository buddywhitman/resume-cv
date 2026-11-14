#!/bin/sh
# Re-read pass (refresh_postings.py): every stored posting read again and re-derived with the
# current code: unpaid wording, real places behind "5 Locations", field, level. Resumable
# (refreshed_at), so a restart never redoes work. Same shape as the description backfill it
# replaces (that pass is complete: every active row has been opened once):
# 400 rows x concurrency 10, committed per chunk, a pause between, stop when nothing is left.
LOG=/tmp/refresh.log
echo "=== refresh pass (re)started $(date -Iseconds) ===" >> "$LOG"
while true; do
  # Gentler while the 8-hourly scrape runs (it can take most of the gap between runs).
  C=10; ps aux | grep -q "[s]craper.py" && C=4
  out=$(cd /app && python refresh_postings.py --apply --limit 400 --concurrency $C 2>&1 | grep -v httpx)
  echo "--- $(date +%H:%M:%S) ---" >> "$LOG"
  echo "$out" | grep -E 'not yet re-read|re-read:|Traceback|Error' >> "$LOG"
  if echo "$out" | grep -q "not yet re-read: 0 "; then
    echo "=== finished $(date -Iseconds) ===" >> "$LOG"
    break
  fi
  sleep 5
done
