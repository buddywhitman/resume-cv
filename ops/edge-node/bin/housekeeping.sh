#!/usr/bin/env bash
# Boot-persistent housekeeping for the Employed / guaq-ai stack on the edge node.
#
# The existing pieces were already sound: pg_backup.sh takes a daily dump, promotes
# Sunday's to a weekly set, and prunes BY COUNT rather than by age (an age filter deletes
# everything if backups stop for a fortnight — exactly when the old ones matter most).
# Docker's own logs are bounded in docker-compose.yml, and scraper_cron.log is rotated
# weekly by its own cron line.
#
# What was missing, and what this adds:
#
#  1. CATCH-UP. Every backup is scheduled at a wall-clock time. If the box is off or
#     wedged at 02:30 the dump is simply skipped, silently, and nothing ever notices —
#     the failure is an absence, which is the hardest kind to see. This runs at boot and
#     hourly, and takes a dump only when the newest one is already older than 26 hours.
#
#  2. CLEANUP of things that accumulate without an owner: .env backups written by config
#     edits, and rows in user_preference_audit.
#
#  3. A VISIBLE HEARTBEAT. Writes the age of the newest dump to a status file so "are
#     backups actually running" is answerable without reading a log.
#
# Idempotent and safe to run at any time — that is why it can be attached to @reboot.
set -uo pipefail

HOME_DIR="/home/buddywhitman"
BACKUP_DIR="$HOME_DIR/backups/postgres/daily"
STATUS="$HOME_DIR/ops/state/backup-status.txt"
LOG="$HOME_DIR/ops/logs/housekeeping.log"
ENV_FILE="$HOME_DIR/guaq-ai/employed/scraper/.env"
MAX_AGE_HOURS=26
KEEP_ENV_BAKS=10
AUDIT_KEEP_DAYS=180

mkdir -p "$(dirname "$STATUS")"
log() { echo "$(date -Is) $*" >> "$LOG"; }

# --- 1. Catch-up dump ----------------------------------------------------------------
newest="$(ls -t "$BACKUP_DIR"/*.dump.gz 2>/dev/null | head -1)"
if [ -z "$newest" ]; then
  log "no dump found at all — running pg_backup.sh"
  "$HOME_DIR/ops/bin/pg_backup.sh" >/dev/null 2>&1 && log "catch-up backup OK" || log "catch-up backup FAILED"
else
  age_h=$(( ( $(date +%s) - $(stat -c %Y "$newest") ) / 3600 ))
  if [ "$age_h" -ge "$MAX_AGE_HOURS" ]; then
    log "newest dump is ${age_h}h old (>= ${MAX_AGE_HOURS}h) — running pg_backup.sh"
    "$HOME_DIR/ops/bin/pg_backup.sh" >/dev/null 2>&1 && log "catch-up backup OK" || log "catch-up backup FAILED"
  fi
fi

# --- 2. Cleanup ----------------------------------------------------------------------
# .env backups: written every time a credential is rotated, owned by nothing.
ls -t "$ENV_FILE".bak.* 2>/dev/null | tail -n +$((KEEP_ENV_BAKS + 1)) | xargs -r rm -f

# Preference-change audit. Append-only by design, so it needs a floor or it grows for
# ever; 180 days is far longer than any support question has ever looked back.
DB_URL="$(grep -m1 '^DATABASE_URL=' "$ENV_FILE" 2>/dev/null | cut -d= -f2-)"
if [ -n "${DB_URL:-}" ]; then
  docker exec job-scraper-dashboard python -c "
import os, psycopg2
c = psycopg2.connect(os.environ['DATABASE_URL']); c.autocommit = True
with c.cursor() as cur:
    cur.execute(\"DELETE FROM user_preference_audit WHERE written_at < NOW() - INTERVAL '$AUDIT_KEEP_DAYS days'\")
    print('pruned', cur.rowcount)
" >/dev/null 2>&1 || true
fi

# Every log cron writes lives in ~/ops/logs. Rotate any that passed 20 MB: copy, then
# truncate in place (the writers append with >>, so they keep their file handle), gzip
# the copy and keep the newest four. Replaces the one-off weekly crontab line that only
# rotated the scraper's log (about 17 MB a week; the rest grew without bound).
for f in "$HOME_DIR"/ops/logs/*.log; do
  [ -f "$f" ] || continue
  if [ "$(stat -c %s "$f")" -gt $((20 * 1024 * 1024)) ]; then
    ts="$(date +%Y%m%d-%H%M)"
    cp "$f" "$f.$ts" && : > "$f" && gzip -q "$f.$ts" && log "rotated $(basename "$f")"
    ls -t "$f".*.gz 2>/dev/null | tail -n +5 | xargs -r rm -f
  fi
done

# --- 3. Heartbeat --------------------------------------------------------------------
newest="$(ls -t "$BACKUP_DIR"/*.dump.gz 2>/dev/null | head -1)"
{
  echo "checked_at=$(date -Is)"
  if [ -n "$newest" ]; then
    echo "newest_dump=$(basename "$newest")"
    echo "newest_dump_age_hours=$(( ( $(date +%s) - $(stat -c %Y "$newest") ) / 3600 ))"
    echo "newest_dump_bytes=$(stat -c %s "$newest")"
    echo "daily_dumps=$(ls "$BACKUP_DIR"/*.dump.gz 2>/dev/null | wc -l)"
  else
    echo "newest_dump=NONE"
  fi
  echo "disk_used_pct=$(df --output=pcent / | tail -1 | tr -dc '0-9')"
} > "$STATUS"
exit 0
