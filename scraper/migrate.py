"""Changes to the database, applied once per deploy and by one process (docs/database.md, "Migrations").

    python migrate.py              # apply what is missing; exit 1 if anything could not be
    python migrate.py --check      # say what is missing; exit 1 if anything is

The deploy runs it between putting the new files in place and starting the new server, so the server finds the database ready and
runs no ALTER of its own. Two parts, in this order:

  the shape     the CREATE ... IF NOT EXISTS scripts the modules own, run when their text changed (dashboard.init_db_schema)
  the steps     STEPS below: numbered, each run once ever and recorded in schema_migrations

Rules for a step. The old server keeps running while it is applied, so add, never rename or drop what the old code reads. Ask for
locks briefly (`_quick`), build an index on a big table CONCURRENTLY, and move rows in batches outside a step (dedupe_roles.py does). A step is
never edited after a release: write the next one.
"""
from __future__ import annotations

import datetime as dt
import logging
import os
import sys
import time

import psycopg2

log = logging.getLogger("migrate")
LOCK = 727402
TRIES, WAIT, PAUSE = 60, "2s", 3.0


def _quick(conn, fn, what: str):
    """Run fn(cur) in one transaction that never waits long for a lock: the queue behind it moves on in between."""
    for attempt in range(1, TRIES + 1):
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT set_config('lock_timeout', %s, true)", (WAIT,))
                out = fn(cur)
            conn.commit()
            return out
        except (psycopg2.errors.LockNotAvailable, psycopg2.errors.DeadlockDetected) as e:
            conn.rollback()
            if attempt == TRIES:
                raise
            log.info("%s waits for a free moment (%d of %d): %s", what, attempt, TRIES, str(e).splitlines()[0])
            time.sleep(PAUSE)
        except BaseException:
            conn.rollback()
            raise


# --- company_daily by month ----------------------------------------------------------------------------------------------
def month(d: dt.date, plus: int = 0) -> dt.date:
    n = d.year * 12 + d.month - 1 + plus
    return dt.date(n // 12, n % 12 + 1, 1)


def is_partitioned(cur, table: str) -> bool:
    cur.execute("SELECT relkind = 'p' FROM pg_class WHERE oid = to_regclass(%s)", (table,))
    row = cur.fetchone()
    return bool(row and row[0])


def ensure_months(cur, today: dt.date, ahead: int = 2):
    """The partitions of company_daily for this month and the next `ahead`. Cheap: market_panel.py calls it before it writes."""
    if not is_partitioned(cur, "company_daily"):
        return
    cur.execute("""SELECT MAX((regexp_match(pg_get_expr(c.relpartbound, c.oid), 'TO \\(''([0-9-]+)''\\)'))[1]::date)
                   FROM pg_inherits h JOIN pg_class c ON c.oid = h.inhrelid WHERE h.inhparent = 'company_daily'::regclass""")
    end = cur.fetchone()[0]                 # the partitions follow each other, so the last one says it all
    while end and end <= month(today, ahead):
        after = month(end, 1)
        cur.execute(f"CREATE TABLE IF NOT EXISTS company_daily_{end:%Y_%m} PARTITION OF company_daily FOR VALUES FROM ('{end}') TO ('{after}')")
        end = after


def partition_company_daily(conn):
    """The table so far becomes the first partition, untouched; each month from the next one gets its own."""
    import db_schema
    with conn.cursor() as cur:
        done = is_partitioned(cur, "company_daily")
        cur.execute("SELECT CURRENT_DATE, COALESCE(MAX(snapshot_date), CURRENT_DATE) FROM company_daily")
        today, newest = cur.fetchone()
    conn.rollback()
    if done:
        return
    bound, old = month(max(today, newest), 1), "company_daily_first"
    # Checked beforehand without blocking anyone, so attaching it does not have to read the table.
    _quick(conn, lambda cur: cur.execute(
        "ALTER TABLE company_daily DROP CONSTRAINT IF EXISTS company_daily_bound; "
        f"ALTER TABLE company_daily ADD CONSTRAINT company_daily_bound CHECK (snapshot_date < '{bound}') NOT VALID"), "company_daily")
    with conn.cursor() as cur:
        cur.execute("ALTER TABLE company_daily VALIDATE CONSTRAINT company_daily_bound")
    conn.commit()

    def split(cur):
        cur.execute("SELECT tgname FROM pg_trigger WHERE tgrelid = 'company_daily'::regclass AND NOT tgisinternal")
        for (t,) in cur.fetchall():
            cur.execute(f'DROP TRIGGER "{t}" ON company_daily')
        cur.execute("SELECT DISTINCT grantee, privilege_type FROM information_schema.role_table_grants "
                    "WHERE table_schema = 'public' AND table_name = 'company_daily' AND grantee <> current_user AND grantee <> 'PUBLIC'")
        grants = cur.fetchall()
        cur.execute(f"ALTER TABLE company_daily RENAME TO {old}")
        cur.execute("""SELECT c.relname, pg_get_indexdef(i.indexrelid), i.indisprimary FROM pg_index i
                       JOIN pg_class c ON c.oid = i.indexrelid WHERE i.indrelid = %s::regclass""", (old,))
        indexes = cur.fetchall()
        for name, _, _ in indexes:
            cur.execute(f'ALTER INDEX "{name}" RENAME TO "{name}_first"')
        cur.execute(f"CREATE TABLE company_daily (LIKE {old} INCLUDING DEFAULTS INCLUDING STORAGE) PARTITION BY RANGE (snapshot_date)")
        cur.execute("ALTER TABLE company_daily ADD CONSTRAINT company_daily_pkey PRIMARY KEY (snapshot_date, company)")
        for name, ddl, primary in indexes:
            if not primary:
                cur.execute(ddl.replace(f"ON public.{old} ", "ON public.company_daily "))
        cur.execute(f"ALTER TABLE company_daily ATTACH PARTITION {old} FOR VALUES FROM (MINVALUE) TO ('{bound}')")
        cur.execute(f"ALTER TABLE {old} DROP CONSTRAINT company_daily_bound")
        for who, what in grants:            # read through the parent only: a role must not see a table it was not given
            cur.execute(f'GRANT {what} ON company_daily TO "{who}"')
            cur.execute(f'REVOKE ALL ON {old} FROM "{who}"')
        cur.execute(db_schema.MARKET_PANEL_SQL)              # its triggers, on the new parent
        ensure_months(cur, bound, 2)
    _quick(conn, split, "company_daily by month")


def every_place_read(conn) -> None:
    """Nothing to change: the date this is recorded is the day the Ashby, Lever and Workable readers began to keep every
    place of a posting, not only the first. intel.change_log reads it, because roles in several countries left the country
    counts that day."""


def remote_countries_read(conn) -> None:
    """Nothing to change: the date from which a posting's page is read for the country a "Remote" role is open to.
    refresh_postings --bare-remote re-reads the rows last read before it, once."""


STEPS = (
    (1, "company_daily by month", partition_company_daily),
    (2, "every place read", every_place_read),
    (3, "remote countries read", remote_countries_read),
)


def applied(conn) -> set:
    import db_schema
    with conn.cursor() as cur:
        cur.execute(db_schema.MIGRATIONS_SQL)
        cur.execute("SELECT step FROM schema_migrations")
        out = {r[0] for r in cur.fetchall()}
    conn.commit()
    return out


def run_steps(conn, check: bool = False) -> list:
    """The names of the steps applied, or still missing with `check`."""
    with conn.cursor() as cur:
        cur.execute("SELECT pg_advisory_lock(%s)", (LOCK,))
    conn.commit()
    try:
        have, out = applied(conn), []
        for step, name, fn in STEPS:
            if step in have:
                continue
            out.append(name)
            if check:
                continue
            t0 = time.time()
            log.info("step %d: %s", step, name)
            fn(conn)
            with conn.cursor() as cur:
                cur.execute("INSERT INTO schema_migrations (step, name, ms) VALUES (%s, %s, %s)",
                            (step, name, int((time.time() - t0) * 1000)))
            conn.commit()
            log.info("step %d done in %.1fs", step, time.time() - t0)
        return out
    finally:
        conn.rollback()
        with conn.cursor() as cur:
            cur.execute("SELECT pg_advisory_unlock(%s)", (LOCK,))
        conn.commit()


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    check = "--check" in argv
    os.environ["DASHBOARD_SCHEMA_INIT"] = "0"               # importing it must not apply anything by itself
    import dashboard
    if dashboard.db_pool is None:
        log.error("no database")
        return 1
    missing = [] if dashboard.schema_is_current() else ["the shape"]
    if missing and not check:
        dashboard.init_db_schema()
        if not dashboard.schema_is_current():
            log.error("the shape could not be applied; see the warning above")
            return 1
    conn = psycopg2.connect(os.environ.get("DATABASE_URL") or dashboard.DB_DSN)
    try:
        missing += run_steps(conn, check)
    finally:
        conn.close()
    print(("missing: " if check else "applied: ") + (", ".join(missing) or "nothing"))
    return 1 if check and missing else 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    sys.exit(main())
