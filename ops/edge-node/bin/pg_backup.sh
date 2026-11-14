#!/usr/bin/env bash
# Nightly Postgres backup for job_alerts.
#
# Exists because there were none: 396k job rows plus every user account, preference
# set and referral record lived on a single host with no copy anywhere. A disk
# failure, a bad migration or a mistyped DELETE would have ended the product.
#
# Runs pg_dump INSIDE the postgres container rather than from the host: the host has
# only the pg_wrapper stub (no postgresql-client-N package), and dumping from inside
# also guarantees the client major version always matches the server it is dumping.
#
# Keeps the newest 3 daily + 1 weekly (newest Sunday) dumps, gzipped custom-format (-Fc) so pg_restore
# can restore one table rather than all-or-nothing.
set -euo pipefail

PG_CONTAINER="guaq-ai-postgres-1"
BACKUP_DIR="/home/buddywhitman/backups/postgres"
ENV_FILE="/home/buddywhitman/guaq-ai/employed/scraper/.env"
LOG="/home/buddywhitman/ops/logs/backup-postgres.log"
KEEP_DAILY=3
KEEP_WEEKLY=1

mkdir -p "$BACKUP_DIR/daily" "$BACKUP_DIR/weekly"

# DATABASE_URL is the single source of truth for credentials - never a second copy
# here that can drift from what the app actually uses.
DB_URL="$(grep -m1 '^DATABASE_URL=' "$ENV_FILE" | cut -d= -f2-)"
if [ -z "$DB_URL" ]; then
  echo "$(date -Is) FATAL: no DATABASE_URL in $ENV_FILE" >> "$LOG"; exit 1
fi
# postgresql://user:pass@host/db
DB_USER="$(sed -E 's|^postgresql://([^:]+):.*|\1|' <<< "$DB_URL")"
DB_PASS="$(sed -E 's|^postgresql://[^:]+:([^@]*)@.*|\1|' <<< "$DB_URL")"
DB_NAME="$(sed -E 's|.*/([^/?]+)(\?.*)?$|\1|' <<< "$DB_URL")"

STAMP="$(date +%Y%m%d-%H%M%S)"
DOW="$(date +%u)"   # 7 = Sunday
OUT="$BACKUP_DIR/daily/${DB_NAME}-$STAMP.dump.gz"

if docker exec -e PGPASSWORD="$DB_PASS" "$PG_CONTAINER" \
     pg_dump -Fc -U "$DB_USER" -d "$DB_NAME" 2>>"$LOG" | gzip > "$OUT"; then
  SIZE=$(stat -c%s "$OUT")
  # A dump that is suspiciously small is a failed dump that exited 0 - a 396k-row
  # database does not compress to a few KB. Catch it here, not during a restore.
  if [ "$SIZE" -lt 1000000 ]; then
    echo "$(date -Is) FAIL: dump only ${SIZE}B - flagging: $OUT" >> "$LOG"; exit 1
  fi
  echo "$(date -Is) OK: $OUT ($(numfmt --to=iec "$SIZE"))" >> "$LOG"
else
  echo "$(date -Is) FAIL: pg_dump errored" >> "$LOG"; rm -f "$OUT"; exit 1
fi

# Sunday's dump is promoted to the weekly set before daily pruning can reach it.
[ "$DOW" = "7" ] && cp "$OUT" "$BACKUP_DIR/weekly/"

# Prune by count, not by age: an age filter deletes everything if backups stop running
# for a fortnight, which is exactly when the old ones matter most.
ls -t "$BACKUP_DIR/daily/"*.dump.gz 2>/dev/null | tail -n +$((KEEP_DAILY + 1)) | xargs -r rm -f
ls -t "$BACKUP_DIR/weekly/"*.dump.gz 2>/dev/null | tail -n +$((KEEP_WEEKLY + 1)) | xargs -r rm -f
exit 0
