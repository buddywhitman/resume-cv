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
#   scripts/beta/refresh_clone.sh --if-missing    # only when job_alerts_beta does not exist yet
set -euo pipefail
IF_MISSING=0
[ "${1:-}" = "--if-missing" ] && IF_MISSING=1

DATA_TABLES="target_health board_seen schema_migrations target_repairs source_windows company_daily company_entities panel_versions panel_coverage intel_news_cache skill_candidates schema_meta"
# One employer in ten, each with all its roles (1 = everyone). Beta's container has 384 MB, and with
# all 806,000 rows its feed index lived in swap: a build took 15 minutes and most analyses timed out
# (29 Dec 2026). Speed at full size is measured on a full-size copy, not here.
SAMPLE="${BETA_SAMPLE:-10}"
case "$SAMPLE" in ''|*[!0-9]*|0) echo "BETA_SAMPLE must be a whole number of 1 or more" >&2; exit 1 ;; esac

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
chmod 777 "$WORK"
trap 'rm -rf "$WORK"' EXIT

# The edge host has no PostgreSQL client (only postgresql-common's wrapper, which errors), so
# the tools run from the official image on the host network, with the work dir mounted at the
# same path. The client's major version must equal the server's: a newer pg_dump writes
# settings an older server rejects on restore (17 emits SET transaction_timeout, which 16
# does not know), so the image is picked from the server's own version. PG_IMAGE overrides.
# Any working host client can read the server version; only one of the same major may dump.
HOST_DUMP=$(command -v pg_dump 2>/dev/null || true)
LOCAL_OK=""
if [ -n "$HOST_DUMP" ] && "$HOST_DUMP" --version >/dev/null 2>&1; then LOCAL_OK=1; fi
PG_IMAGE_SET="${PG_IMAGE:-}"
PG_IMAGE="${PG_IMAGE:-postgres:17-alpine}"        # only for the version probe below
pgtool() {
  local tool="$1"; shift
  if [ -n "$LOCAL_OK" ]; then nice -n 15 "$tool" "$@"
  else nice -n 15 docker run --rm --network host -v "$WORK:$WORK" "$PG_IMAGE" "$tool" "$@"; fi
}
SRV_NUM=$(pgtool psql -tAc "SHOW server_version_num" -d "$SRC_URL" | tr -d '[:space:]')
SRV_MAJOR=$(( ${SRV_NUM:-0} / 10000 ))
if [ "$SRV_MAJOR" -lt 10 ]; then echo "could not read the server version (got '$SRV_NUM')" >&2; exit 1; fi
PG_IMAGE="${PG_IMAGE_SET:-postgres:${SRV_MAJOR}-alpine}"
if [ -n "$LOCAL_OK" ] && ! "$HOST_DUMP" --version | grep -qE " ${SRV_MAJOR}(\.|$| )"; then LOCAL_OK=""; fi
if [ -n "$LOCAL_OK" ]; then CLIENT="host $HOST_DUMP"; else CLIENT="$PG_IMAGE"; fi
echo "source server is PostgreSQL $SRV_MAJOR; client: $CLIENT"

# "Missing" means no COMPLETE clone, not no database: the first beta deploy created
# job_alerts_beta, died in pg_restore, and every later --if-missing run skipped the
# half-built database because it existed. A clone counts only once the last step below has
# stamped it, so an interrupted one is rebuilt on the next deploy.
CLONE_MARK="beta clone complete"
if [ "$IF_MISSING" = 1 ] && pgtool psql -tAc "SELECT shobj_description(oid, 'pg_database') FROM pg_database WHERE datname='$DST_DB'" -d "$ADMIN_URL" | grep -q "$CLONE_MARK"; then
  echo "$DST_DB holds a complete clone; nothing to do (run without --if-missing to rebuild it)"
  exit 0
fi

echo "dumping schema of $SRC_DB"
pgtool pg_dump -Fc --schema-only --no-owner --no-privileges -n public -d "$SRC_URL" -f "$WORK/schema.dump"

echo "dumping rows of: $DATA_TABLES"
TARGS=""
for t in $DATA_TABLES; do TARGS="$TARGS -t public.$t"; done
# One table per month (migrate.py): naming the parent alone dumps no rows.
TARGS="$TARGS -t public.company_daily_*"
# shellcheck disable=SC2086
pgtool pg_dump -Fc --data-only --no-owner --no-privileges $TARGS -d "$SRC_URL" -f "$WORK/data.dump"

# The roles, by employer, with the two tables that hang off them.
echo "copying the roles of 1 employer in $SAMPLE"
PICK="FROM public.jobs WHERE abs(hashtext(lower(COALESCE(company, ''))) % $SAMPLE) = 0"
cols() {   # the columns a COPY can write: a generated one cannot
  pgtool psql -tAc "SELECT string_agg(quote_ident(column_name), ', ' ORDER BY ordinal_position) FROM information_schema.columns WHERE table_schema = 'public' AND table_name = '$1' AND is_generated = 'NEVER'" -d "$SRC_URL"
}
JOB_COLS=$(cols jobs); DESC_COLS=$(cols job_descriptions); LIVE_COLS=$(cols job_liveness)
{
  echo "BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;"
  echo "\\copy (SELECT $JOB_COLS $PICK) TO '$WORK/jobs.copy'"
  echo "\\copy (SELECT $DESC_COLS FROM public.job_descriptions WHERE fingerprint IN (SELECT fingerprint $PICK)) TO '$WORK/job_descriptions.copy'"
  echo "\\copy (SELECT $LIVE_COLS FROM public.job_liveness WHERE job_id IN (SELECT id $PICK)) TO '$WORK/job_liveness.copy'"
  echo "COMMIT;"
} > "$WORK/out.sql"
{
  echo "\\copy public.jobs ($JOB_COLS) FROM '$WORK/jobs.copy'"
  echo "\\copy public.job_descriptions ($DESC_COLS) FROM '$WORK/job_descriptions.copy'"
  echo "\\copy public.job_liveness ($LIVE_COLS) FROM '$WORK/job_liveness.copy'"
  echo "SELECT setval(pg_get_serial_sequence('public.jobs', 'id'), (SELECT COALESCE(MAX(id), 1) FROM public.jobs));"
} > "$WORK/in.sql"
chmod 644 "$WORK/out.sql" "$WORK/in.sql"
pgtool psql -q -v ON_ERROR_STOP=1 -d "$SRC_URL" -f "$WORK/out.sql"

# Demo links made on beta (demo_links.py) live only there: keep them across a rebuild. The copy
# stays in $BETA_HOME, because a run that failed after dropping the database lost every link.
KEPT="$BETA_HOME/demo_links.dump"
HAVE=$(pgtool psql -tAc "SELECT COUNT(*) FROM public.demo_links" -d "$DST_URL" 2>/dev/null | tr -d '[:space:]' || true)
if [ "${HAVE:-0}" -gt 0 ] 2>/dev/null; then
  pgtool pg_dump -Fc --data-only --no-owner --no-privileges -t public.demo_links -d "$DST_URL" -f "$WORK/demo_links.dump"
  mkdir -p "$BETA_HOME" && cp "$WORK/demo_links.dump" "$KEPT"
elif [ -f "$KEPT" ]; then
  cp "$KEPT" "$WORK/demo_links.dump" && chmod 644 "$WORK/demo_links.dump"
fi

echo "recreating $DST_DB"
pgtool psql -v ON_ERROR_STOP=1 -d "$ADMIN_URL" \
  -c "DROP DATABASE IF EXISTS $DST_DB WITH (FORCE);" \
  -c "CREATE DATABASE $DST_DB;"
# The dump (-n public) recreates schema public; a fresh database already has it, and that one
# error makes pg_restore exit non-zero, which under `set -e` stopped the run before any rows.
pgtool psql -v ON_ERROR_STOP=1 -d "$DST_URL" -c "DROP SCHEMA public CASCADE;"
# A -n public dump carries no CREATE EXTENSION, and the drop above removed any that lived in
# public (pg_trgm backs the company/title trigram indexes), so recreate the source's own set.
EXTS=$(pgtool psql -tAc "SELECT extname FROM pg_extension WHERE extname <> 'plpgsql' ORDER BY 1" -d "$SRC_URL")
pgtool psql -v ON_ERROR_STOP=1 -d "$DST_URL" -c "CREATE SCHEMA public;"
for ext in $EXTS; do
  pgtool psql -v ON_ERROR_STOP=1 -d "$DST_URL" -c "CREATE EXTENSION IF NOT EXISTS \"$ext\" SCHEMA public;"
done
# The schema now exists, so its own CREATE SCHEMA entry is left out of the restore list.
pgtool pg_restore -l "$WORK/schema.dump" | grep -vE '^[0-9]+; [0-9]+ [0-9]+ SCHEMA - public ' > "$WORK/schema.list"

# Tables, then rows, then indexes, constraints and triggers. With the triggers already there, a
# copied row fired one that looks its table up by a bare name, and a restore has an empty
# search_path: company_daily failed and beta kept half a database (27 Dec 2026). Building the
# indexes once at the end is also quicker than keeping them up to date for every row.
echo "restoring tables, then the public rows, then indexes and triggers"
pgtool pg_restore --exit-on-error --no-owner --no-privileges --section=pre-data -L "$WORK/schema.list" -d "$DST_URL" "$WORK/schema.dump"
# The running beta app can reconnect to the new database and write its own schema_meta rows before
# the copy gets there (25 Dec 2026: duplicate key, and every table after it stayed empty).
pgtool psql -v ON_ERROR_STOP=1 -d "$DST_URL" -c "TRUNCATE public.schema_meta;"
pgtool pg_restore --exit-on-error --no-owner --no-privileges -d "$DST_URL" "$WORK/data.dump"
pgtool psql -q -v ON_ERROR_STOP=1 -d "$DST_URL" -f "$WORK/in.sql" >/dev/null
pgtool pg_restore --exit-on-error --no-owner --no-privileges --section=post-data -L "$WORK/schema.list" -d "$DST_URL" "$WORK/schema.dump"

# The copied days carry production's version numbers: a day changed on beta must get a higher one.
pgtool psql -d "$DST_URL" -c "SELECT setval('public.panel_version_seq', (SELECT COALESCE(MAX(version), 0) + 1 FROM public.panel_versions));" >/dev/null \
  || echo "panel version counter not moved"
if [ -f "$WORK/demo_links.dump" ]; then
  # The table is there only when production's schema has it.
  (cd "$(dirname "$0")/../.." && python3 - <<'PY'
import re
print(re.search(r'SCHEMA_SQL = """(.*?)"""', open("demo_links.py", encoding="utf-8").read(), re.S).group(1))
PY
  ) > "$WORK/demo_links.sql" && chmod 644 "$WORK/demo_links.sql" && pgtool psql -q -d "$DST_URL" -f "$WORK/demo_links.sql"
  pgtool pg_restore --data-only --no-owner --no-privileges -d "$DST_URL" "$WORK/demo_links.dump" || echo "demo links not restored"
fi

pgtool psql -v ON_ERROR_STOP=1 -d "$ADMIN_URL" \
  -c "COMMENT ON DATABASE \"$DST_DB\" IS '$CLONE_MARK: $(date -u +%Y-%m-%dT%H:%MZ) from $SRC_DB';"
pgtool psql -d "$DST_URL" -c "ANALYZE;" >/dev/null
echo "done: $DST_DB holds $(pgtool psql -tAc 'SELECT COUNT(*) FROM public.jobs' -d "$DST_URL") roles of the public index of $SRC_DB, nothing else"
