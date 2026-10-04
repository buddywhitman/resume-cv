#!/usr/bin/env bash
# Rebuild the staging database as a copy of production's job_alerts.
#
# Run ON the edge node. Production is only read: pg_dump takes a consistent snapshot
# while the scraper keeps writing, and the restore goes into a fresh database.
#
#   SRC_URL=postgresql://user:pass@127.0.0.1:5432/job_alerts \
#   DST_URL=postgresql://user:pass@127.0.0.1:5432/job_alerts_staging \
#   scripts/staging/refresh_clone.sh
#
# DST_URL's database is dropped and recreated, so it must never point at production.
# Credentials come from the environment only; never commit them.
set -euo pipefail

: "${SRC_URL:?set SRC_URL to the production database URL}"
: "${DST_URL:?set DST_URL to the staging database URL}"

DST_DB=$(printf '%s' "$DST_URL" | sed -E 's#.*/([^/?]+)(\?.*)?$#\1#')
SRC_DB=$(printf '%s' "$SRC_URL" | sed -E 's#.*/([^/?]+)(\?.*)?$#\1#')
if [ "$DST_DB" = "$SRC_DB" ]; then
  echo "refusing: DST_URL and SRC_URL point at the same database ($DST_DB)" >&2
  exit 1
fi
if [ "$DST_DB" != "job_alerts_staging" ]; then
  echo "refusing: staging database must be job_alerts_staging, got $DST_DB" >&2
  exit 1
fi

ADMIN_URL=$(printf '%s' "$DST_URL" | sed -E 's#(/[^/?]+)(\?.*)?$#/postgres\2#')
DUMP="${TMPDIR:-/tmp}/job_alerts_$(date -u +%Y%m%dT%H%M%SZ).dump"

echo "dumping $SRC_DB (snapshot; production keeps running)"
pg_dump -Fc --no-owner --no-privileges -d "$SRC_URL" -f "$DUMP"

echo "recreating $DST_DB"
psql -v ON_ERROR_STOP=1 -d "$ADMIN_URL" \
  -c "DROP DATABASE IF EXISTS $DST_DB WITH (FORCE);" \
  -c "CREATE DATABASE $DST_DB;"

echo "restoring into $DST_DB"
pg_restore --no-owner --no-privileges -d "$DST_URL" "$DUMP"
rm -f "$DUMP"
echo "done: $DST_DB refreshed from $SRC_DB"
