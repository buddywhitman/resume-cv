#!/usr/bin/env bash
# Rebuild beta's database from production's: the public job index only.
#
# Run ON the edge node. Production is only read (pg_dump takes a consistent snapshot while the
# scraper keeps writing); the restore goes into a database that is dropped and recreated first.
#
# What is copied is an ALLOWLIST of tables that hold no personal data. Every other table (users,
# resumes, preferences, applications, subscriptions, referrals, API keys, emails, support
# tickets, device and risk logs, ...) is created from the schema with NO rows, so beta can
# never show, leak or email a real person's data, and a table added later is private by default.
#
#   scripts/beta/refresh_clone.sh          # URLs come from production's .env
#   SRC_URL=... DST_URL=... scripts/beta/refresh_clone.sh
set -euo pipefail

DATA_TABLES="jobs job_descriptions job_liveness target_health target_repairs source_windows company_daily company_entities panel_coverage intel_news_cache skill_candidates schema_meta"

BETA_HOME="${BETA_HOME:-$HOME/guaq-ai/beta}"
PROD_ENV="${PROD_ENV:-$HOME/guaq-ai/employed/scraper/.env}"
if [ -z "${SRC_URL:-}" ]; then
  SRC_URL=$(grep -E '^DATABASE_URL=' "$PROD_ENV" | head -1 | cut -d= -f2- | tr -d '"'"'")
fi
if [ -z "${DST_URL:-}" ]; then
  DST_URL=$(grep -E '^DATABASE_URL=' "$BETA_HOME/env/beta.env" | head -1 | cut -d= -f2-)
fi
: "${SRC_URL:?could not find production DATABASE_URL}"
: "${DST_URL:?could not find beta DATABASE_URL}"

dbname() { printf '%s' "$1" | sed -E 's#.*/([^/?]+)(\?.*)?$#\1#'; }
SRC_DB=$(dbname "$SRC_URL"); DST_DB=$(dbname "$DST_URL")
if [ "$DST_DB" = "$SRC_DB" ]; then echo "refusing: source and destination are the same database ($DST_DB)" >&2; exit 1; fi
if [ "$DST_DB" != "job_alerts_beta" ]; then echo "refusing: destination must be job_alerts_beta, got $DST_DB" >&2; exit 1; fi

ADMIN_URL=$(printf '%s' "$DST_URL" | sed -E 's#(/[^/?]+)(\?.*)?$#/postgres\2#')
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT

echo "dumping schema of $SRC_DB"
nice -n 15 pg_dump -Fc --schema-only --no-owner --no-privileges -n public -d "$SRC_URL" -f "$WORK/schema.dump"

echo "dumping rows of: $DATA_TABLES"
TARGS=""
for t in $DATA_TABLES; do TARGS="$TARGS -t public.$t"; done
# shellcheck disable=SC2086
nice -n 15 pg_dump -Fc --data-only --no-owner --no-privileges $TARGS -d "$SRC_URL" -f "$WORK/data.dump"

echo "recreating $DST_DB"
psql -v ON_ERROR_STOP=1 -d "$ADMIN_URL" \
  -c "DROP DATABASE IF EXISTS $DST_DB WITH (FORCE);" \
  -c "CREATE DATABASE $DST_DB;"

echo "restoring schema, then the public rows"
pg_restore --no-owner --no-privileges -d "$DST_URL" "$WORK/schema.dump"
pg_restore --no-owner --no-privileges -d "$DST_URL" "$WORK/data.dump"

echo "done: $DST_DB holds the public index of $SRC_DB, nothing else"
