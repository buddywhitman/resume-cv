#!/usr/bin/env bash
# Maintenance watchdog for the CareerAlerts edge node.
#
# autoheal already restarts a container whose healthcheck fails. This covers the
# failure modes that never trip a healthcheck — the silent ones, where the process
# is happily serving 200s while the product rots underneath it:
#
#   * the scraper cron dying, so the index quietly stops updating
#   * backups failing, discovered only when a restore is needed
#   * the disk filling, which takes Postgres down with it
#
# Alerts go to ntfy (a push notification), not a log file: this codebase's whole
# target_health design exists because a WARNING nobody reads is not observability.
set -uo pipefail

NTFY="http://localhost:8087/guaq-alerts"
ENV_FILE="/home/buddywhitman/job-alerts/scraper/.env"
BACKUP_DIR="/home/buddywhitman/backups/postgres/daily"
STATE="/home/buddywhitman/.watchdog_state"
PG_CONTAINER="guaq-ai-postgres-1"
PROBLEMS=()

alert() { PROBLEMS+=("$1"); }

# 1. Dashboard reachable
if ! curl -sf --max-time 10 http://localhost:8050/ -o /dev/null; then
  alert "dashboard NOT responding on :8050"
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
  alert "no jobs scraped in 26h — the 8-hourly scrape has stopped producing"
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
  curl -s -o /dev/null --max-time 10 \
    -H "Title: CareerAlerts: problem detected" -H "Priority: high" -H "Tags: warning" \
    -d "$MSG" "$NTFY"
elif [ "$NOW" = "ok" ] && [ "$PREV" = "bad" ]; then
  curl -s -o /dev/null --max-time 10 \
    -H "Title: CareerAlerts: recovered" -H "Tags: white_check_mark" \
    -d "all checks passing again" "$NTFY"
fi

[ "$NOW" = "ok" ] || { echo "$(date -Is) $MSG" >> /home/buddywhitman/watchdog.log; exit 1; }
exit 0
