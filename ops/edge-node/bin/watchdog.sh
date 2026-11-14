#!/usr/bin/env bash
# Maintenance watchdog for the Employed by GuaqAI edge node.
#
# autoheal already restarts a container whose healthcheck fails. This covers the
# failure modes that never trip a healthcheck - the silent ones, where the process
# is happily serving 200s while the product rots underneath it:
#
#   * the scraper cron dying, so the index quietly stops updating
#   * backups failing, discovered only when a restore is needed
#   * the disk filling, which takes Postgres down with it
#
# Alerts go to ntfy (a push notification), not a log file: this codebase's whole
# target_health design exists because a WARNING nobody reads is not observability.
set -uo pipefail

# Alerts go out through notify.sh (email via Resend, ntfy best-effort).
source /home/buddywhitman/ops/bin/notify.sh
ENV_FILE="/home/buddywhitman/guaq-ai/employed/scraper/.env"
BACKUP_DIR="/home/buddywhitman/backups/postgres/daily"
STATE="/home/buddywhitman/ops/state/watchdog.state"
PG_CONTAINER="guaq-ai-postgres-1"
PROBLEMS=()

alert() { PROBLEMS+=("$1"); }

# 1. Dashboard serving FROM THE DATABASE. /healthz does a SELECT 1; `/` is a static page
#    and answered 200 for six hours on 2026-11-05 while the app had no database at all.
if ! curl -sf --max-time 15 http://localhost:8050/healthz -o /dev/null; then
  if curl -sf --max-time 10 http://localhost:8050/ -o /dev/null; then
    alert "dashboard is up but /healthz fails: the app cannot reach Postgres"
  else
    alert "dashboard NOT responding on :8050"
  fi
fi

# 2. Index actually still growing. The cron runs every 8h, so nothing new in 26h means
#    roughly three consecutive silent failures, not one slow night.
DB_URL="$(grep -m1 '^DATABASE_URL=' "$ENV_FILE" | cut -d= -f2-)"
DB_USER="$(sed -E 's|^postgresql://([^:]+):.*|\1|' <<< "$DB_URL")"
DB_PASS="$(sed -E 's|^postgresql://[^:]+:([^@]*)@.*|\1|' <<< "$DB_URL")"
DB_NAME="$(sed -E 's|.*/([^/?]+)(\?.*)?$|\1|' <<< "$DB_URL")"
FRESH=$(docker exec -e PGPASSWORD="$DB_PASS" "$PG_CONTAINER" \
        psql -tAqU "$DB_USER" -d "$DB_NAME" \
        -c "SELECT COUNT(*) FROM jobs WHERE scraped_at >= NOW() - INTERVAL '26 hours';" 2>/dev/null)
if [ -z "$FRESH" ]; then
  alert "cannot query Postgres (container $PG_CONTAINER)"
elif [ "$FRESH" -eq 0 ]; then
  alert "no jobs scraped in 26h - the 8-hourly scrape has stopped producing"
fi

# 3. Backups actually happening. Nightly, so >48h stale means at least one silent miss.
NEWEST=$(find "$BACKUP_DIR" -name '*.dump.gz' -mtime -2 2>/dev/null | head -1)
if [ -z "$NEWEST" ]; then
  alert "no database backup newer than 48h in $BACKUP_DIR"
fi

# 4. Disk. Postgres corrupts rather than degrades when it runs out.
USE=$(df --output=pcent / | tail -1 | tr -dc '0-9')
if [ "${USE:-0}" -ge 90 ]; then
  alert "disk ${USE}% full on /"
fi

# Report. Only notify on a *change* of state, so a persistent problem doesn't push a
# notification every 30 minutes and train the user to ignore them.
if [ ${#PROBLEMS[@]} -eq 0 ]; then
  NOW="ok"
  MSG=""
else
  NOW="bad"
  MSG=$(printf '%s\n' "${PROBLEMS[@]}")
fi
PREV=$(cat "$STATE" 2>/dev/null || echo "ok")
echo "$NOW" > "$STATE"

if [ "$NOW" = "bad" ] && [ "$PREV" = "ok" ]; then
  notify "Employed: problem detected" "$MSG" high
elif [ "$NOW" = "ok" ] && [ "$PREV" = "bad" ]; then
  notify "Employed: recovered" "all watchdog checks passing again"
fi

[ "$NOW" = "ok" ] || { echo "$(date -Is) $MSG" >> /home/buddywhitman/ops/logs/watchdog.log; exit 1; }
exit 0
