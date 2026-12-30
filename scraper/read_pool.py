"""The spare database (docs/database.md, "The spare"): reads move to it only while the main one is slow or locked.

The main database answers everything. When DATABASE_REPLICA_URL names a streaming copy, a thread asks the main one a tiny question about
`jobs` every CHECK_S. No answer within SLOW_S means it is overloaded, gone, or somebody holds a lock on the table: every reader would wait
behind it. Only then is the copy looked at. If that machine is on and its rows are recent enough, the reads that may be a little old go there:
the feed index, the page lists, public pages, the map, hiring intelligence. After OK_AGAIN good answers in a row they go back.

The copy may be a laptop that is often off: while all is well nobody connects to it, and when it is needed and absent, nothing changes.
Accounts, applications, billing and what a person has just changed never read from it. Demos do not either: they have their own role.
"""
from __future__ import annotations

import logging
import os
import threading
import time

log = logging.getLogger("job_scraper.db")

DSN = os.getenv("DATABASE_REPLICA_URL", "").strip()
MAX_LAG_S = float(os.getenv("REPLICA_MAX_LAG_S", "3600"))
CONNECTIONS = int(os.getenv("REPLICA_POOL_MAX", "20"))
CHECK_S, SLOW_S, OK_AGAIN = 5.0, 2.0, 3

# It reads one row of `jobs`, so it waits behind a lock on that table as every page does.
PROBE_SQL = "SELECT 1 FROM jobs LIMIT 1"

# Not in recovery means it was promoted or is not a replica at all: its rows are then as good as any, and lag means nothing.
# A primary with nothing to write also makes the last replayed change look old; the two LSNs being equal says "caught up".
LAG_SQL = """
SELECT CASE WHEN NOT pg_is_in_recovery() THEN 0
            WHEN pg_last_wal_receive_lsn() = pg_last_wal_replay_lsn()
                 AND EXISTS (SELECT 1 FROM pg_stat_wal_receiver WHERE status = 'streaming') THEN 0
            ELSE COALESCE(EXTRACT(EPOCH FROM NOW() - pg_last_xact_replay_timestamp()), 1e9) END
"""


def _reason(e: Exception) -> str:
    return (str(e).strip().splitlines() or [type(e).__name__])[0][:160]


class ReadPool:
    """getconn/putconn like the main pool. `watch=False` leaves the asking to the caller (tests)."""

    def __init__(self, primary, dsn: str = "", factory=None, primary_dsn: str = "", watch: bool = True):
        self.primary, self.dsn, self.factory, self.primary_dsn = primary, dsn, factory, primary_dsn
        self._replica, self._probe, self._good, self._use = None, None, 0, False
        self._mine = {}
        self.state = {"used": False, "main": "ok", "lag_s": None, "spare": None}
        if watch and dsn and primary_dsn:
            threading.Thread(target=self._watch, name="spare-db", daemon=True).start()

    def _watch(self):
        while True:
            try:
                self.check()
            except Exception as e:
                log.warning("the database check failed: %s", _reason(e))
            time.sleep(CHECK_S)

    # ---- asking ----------------------------------------------------------------------------
    def _main_trouble(self) -> str:
        """"" when the main database answers in time, else what is wrong. Its own connection: a full pool is not a slow database."""
        import psycopg2
        t0 = time.monotonic()
        try:
            if self._probe is None or self._probe.closed:
                self._probe = psycopg2.connect(self.primary_dsn, connect_timeout=int(SLOW_S) + 1, keepalives_idle=5, keepalives_interval=2,
                                               keepalives_count=2, application_name="spare-db check")
                self._probe.autocommit = True
                with self._probe.cursor() as cur:
                    cur.execute(f"SET statement_timeout = {int(SLOW_S * 1000)}")
                t0 = time.monotonic()
            with self._probe.cursor() as cur:
                cur.execute(PROBE_SQL)
                cur.fetchone()
        except psycopg2.errors.QueryCanceled:
            return "locked or overloaded"
        except Exception as e:
            try:
                self._probe and self._probe.close()
            except Exception:
                pass
            self._probe = None
            return _reason(e)
        return "slow" if time.monotonic() - t0 > SLOW_S else ""

    def _spare_ready(self) -> bool:
        """Whether that machine is on and its rows are recent enough."""
        lag, error = None, None
        try:
            if self._replica is None:
                self._replica = self._open()
            conn = self._replica.getconn()
            bad = True
            try:
                with conn.cursor() as cur:
                    cur.execute("SET LOCAL statement_timeout = '3s'")
                    cur.execute(LAG_SQL)
                    lag = float(cur.fetchone()[0])
                conn.rollback()
                bad = False
            finally:
                self._replica.putconn(conn, close=bad)
        except Exception as e:
            error = _reason(e)
            self._drop()
        self.state.update(lag_s=lag, spare=error or ("too far behind" if lag > MAX_LAG_S else "ready"))
        return error is None and lag <= MAX_LAG_S

    def check(self) -> bool:
        """Ask once and decide. True while reads go to the spare."""
        if not self.dsn:
            return False
        was, trouble = self._use, self._main_trouble()
        if trouble:
            self._good = 0
            self._use = self._spare_ready()
        else:
            self._good += 1
            if self._use and (self._good >= OK_AGAIN or not self._spare_ready()):
                self._use = False
            if not self._use:
                self._drop()                    # leave a laptop alone while it is not needed
        self.state.update(used=self._use, main=trouble or "ok")
        if self._use != was:
            log.warning("reads go to the %s (main database: %s; spare: %s, %s s behind)", "spare" if self._use else "main database",
                        self.state["main"], self.state["spare"], self.state["lag_s"])
        return self._use

    # ---- connections -----------------------------------------------------------------------
    def _open(self):
        import psycopg2.pool
        kw = {"connection_factory": self.factory} if self.factory else {}
        return psycopg2.pool.ThreadedConnectionPool(
            1, CONNECTIONS, self.dsn, connect_timeout=3, keepalives_idle=15, keepalives_interval=5, keepalives_count=3,
            options="-c default_transaction_read_only=on", **kw)

    def _drop(self):
        """Forget the spare's pool. Connections in use close when they come back."""
        old, self._replica = self._replica, None
        if old is not None:
            try:
                old.closeall()
            except Exception:
                pass

    def getconn(self, *a, **kw):
        pool = self._replica
        if self._use and pool is not None:
            try:
                conn = pool.getconn()
                self._mine[id(conn)] = pool
                return conn
            except Exception as e:          # all in use, or it went away a moment ago
                log.info("no connection to the spare database: %s", e)
        return self.primary.getconn(*a, **kw)

    def putconn(self, conn, *a, **kw):
        pool = self._mine.pop(id(conn), None)
        if pool is None:
            return self.primary.putconn(conn, *a, **kw)
        try:
            if not conn.closed:
                conn.rollback()
            pool.putconn(conn, *a, **kw)
        except Exception:                   # its pool was dropped meanwhile
            try:
                conn.close()
            except Exception:
                pass

    def is_replica(self, conn) -> bool:
        return id(conn) in self._mine
