#!/usr/bin/env bash
# Become a streaming replica of PRIMARY_URL, or go on being one. Runs inside a Postgres image of the primary's major version
# (docker-compose.yml here). An empty data folder is filled from the primary first; that needs its size in free disk.
#
#   PRIMARY_URL   postgresql://replicator:...@primary:5432/   a role with REPLICATION (README.md)
#   SLOT          name of this copy's replication slot on the primary (default replica1)
set -euo pipefail
: "${PRIMARY_URL:?set PRIMARY_URL}" "${PGDATA:?set PGDATA}"
SLOT="${SLOT:-replica1}"

if [ ! -s "$PGDATA/PG_VERSION" ]; then
  if [ -n "$(ls -A "$PGDATA" 2>/dev/null)" ]; then
    echo "$PGDATA is neither empty nor a database: look at it before anything is copied over it" >&2; exit 1
  fi
  mkdir -p "$PGDATA"; chmod 700 "$PGDATA"
  # The slot survives a rebuild of this machine, so it is made only when it is not there.
  psql "$PRIMARY_URL" -v ON_ERROR_STOP=1 -v slot="$SLOT" -Atq <<'SQL'
SELECT pg_create_physical_replication_slot(:'slot') WHERE NOT EXISTS (SELECT 1 FROM pg_replication_slots WHERE slot_name = :'slot');
SQL
  pg_basebackup -d "$PRIMARY_URL" -D "$PGDATA" -R -S "$SLOT" -X stream --checkpoint=fast --progress
fi
[ -f "$PGDATA/standby.signal" ] || { echo "this copy was promoted: it is a primary now, and will not follow another one" >&2; [ "${ALLOW_PROMOTED:-0}" = 1 ] || exit 1; }

# hot_standby_feedback: the primary keeps rows a long analytics query here still reads, instead of cancelling the query.
exec postgres -D "$PGDATA" -c hot_standby=on -c hot_standby_feedback=on -c max_standby_streaming_delay=60s ${POSTGRES_ARGS:-}
