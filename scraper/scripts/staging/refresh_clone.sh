#!/usr/bin/env bash
# Rebuild the staging database as a copy of production's job_alerts.
#
# Run ON the edge node. Stops nothing: pg_dump takes a consistent snapshot while the
# scraper keeps writing, and the restore goes into a fresh database, so production is
# only read.
#
#   scripts/staging/refresh_clone.sh            # refresh job_alerts_staging
#
# Requires the postgres superuser password in the environment (PGPASSWORD) or a
# ~/.pgpass entry. Never commit the password.
set -euo pipefail

SRC_DB=job_alerts
DST_DB=job_alerts_staging
DUMP="${TMPDIR:-/tmp}/job_alerts_$(date -u +%Y%m%dT%H%M%SZ).dump"

echo "dumping $SRC_DB (consistent snapshot, production keeps running)"
pg_dump -h 127.0.0.1 -U postgres -Fc -d "$SRC_DB" -f "$DUMP"

echo "recreating $DST_DB"
psql -h 127.0.0.1 -U postgres -d postgres -v ON_ERROR_STOP=1 \
  -c "DROP DATABASE IF EXISTS $DST_DB WITH (FORCE);" \
  -c "CREATE DATABASE $DST_DB;"

echo "restoring into $DST_DB"
pg_restore -h 127.0.0.1 -U postgres -d "$DST_DB" --no-owner --no-privileges "$DUMP"
rm -f "$DUMP"
echo "done: $DST_DB refreshed from $SRC_DB"
