#!/usr/bin/env bash
# Nightly Postgres backup for events_db (the Guaq AI Events platform).
# Mirrors pg_backup.sh's design (see that file for rationale) — same
# container, different database, since events_db was previously not
# backed up at all despite living on the same shared Postgres instance.
set -euo pipefail

PG_CONTAINER="guaq-ai-postgres-1"
BACKUP_DIR="/home/buddywhitman/backups/postgres-events"
ENV_FILE="/home/buddywhitman/guaq-ai/clients/events/apps/api/.env"
LOG="/home/buddywhitman/ops/logs/backup-events.log"
KEEP_DAILY=14
KEEP_WEEKLY=8

mkdir -p "$BACKUP_DIR/daily" "$BACKUP_DIR/weekly"

DB_URL="$(grep -m1 '^DATABASE_URL=' "$ENV_FILE" | cut -d= -f2- | cut -d'?' -f1)"
if [ -z "$DB_URL" ]; then
  echo "$(date -Is) FATAL: no DATABASE_URL in $ENV_FILE" >> "$LOG"; exit 1
fi
DB_USER="$(sed -E 's|^postgresql://([^:]+):.*|\1|' <<< "$DB_URL")"
DB_PASS="$(sed -E 's|^postgresql://[^:]+:([^@]*)@.*|\1|' <<< "$DB_URL")"
DB_NAME="$(sed -E 's|.*/([^/?]+)(\?.*)?$|\1|' <<< "$DB_URL")"

STAMP="$(date +%Y%m%d-%H%M%S)"
DOW="$(date +%u)"
OUT="$BACKUP_DIR/daily/${DB_NAME}-$STAMP.dump.gz"

if docker exec -e PGPASSWORD="$DB_PASS" "$PG_CONTAINER"      pg_dump -Fc -U "$DB_USER" -d "$DB_NAME" 2>>"$LOG" | gzip > "$OUT"; then
  SIZE=$(stat -c%s "$OUT")
  if [ "$SIZE" -lt 1000 ]; then
    echo "$(date -Is) FAIL: dump only ${SIZE}B — flagging: $OUT" >> "$LOG"; exit 1
  fi
  echo "$(date -Is) OK: $OUT ($(numfmt --to=iec "$SIZE"))" >> "$LOG"
else
  echo "$(date -Is) FAIL: pg_dump errored" >> "$LOG"; rm -f "$OUT"; exit 1
fi

[ "$DOW" = "7" ] && cp "$OUT" "$BACKUP_DIR/weekly/"
ls -t "$BACKUP_DIR/daily/"*.dump.gz 2>/dev/null | tail -n +$((KEEP_DAILY + 1)) | xargs -r rm -f
ls -t "$BACKUP_DIR/weekly/"*.dump.gz 2>/dev/null | tail -n +$((KEEP_WEEKLY + 1)) | xargs -r rm -f
exit 0
