"""Reads that may be a few seconds old go to a copy of the database (docs/database.md, "The replica").

Set DATABASE_REPLICA_URL and the feed index, the page lists and the hiring-intelligence answers read there; accounts, applications,
billing and everything a person has just changed stay on the primary. Demos stay there too, behind their own role. Unset, every read is on the primary, as before.

The replica is used only while it is worth using. Every CHECK_S one connection asks how far behind it is; past MAX_LAG_S, or when it
does not answer, reads go to the primary until it recovers. So a replica can be added, rebuilt or lost without a deploy.
"""
from __future__ import annotations

import logging
import os
import threading
import time

log = logging.getLogger("job_scraper.db")

DSN = os.getenv("DATABASE_REPLICA_URL", "").strip()
MAX_LAG_S = float(os.getenv("REPLICA_MAX_LAG_S", "60"))
CHECK_S = 10.0
CONNECTIONS = int(os.getenv("REPLICA_POOL_MAX", "20"))

# Not in recovery means it was promoted or is not a replica at all: its rows are then as good as any, and lag means nothing.
# A primary with nothing to write also makes the last replayed change look old; the two LSNs being equal says "caught up".
LAG_SQL = """
SELECT CASE WHEN NOT pg_is_in_recovery() THEN 0
            WHEN pg_last_wal_receive_lsn() = pg_last_wal_replay_lsn()
                 AND EXISTS (SELECT 1 FROM pg_stat_wal_receiver WHERE status = 'streaming') THEN 0
            ELSE COALESCE(EXTRACT(EPOCH FROM NOW() - pg_last_xact_replay_timestamp()), 1e9) END
"""


class ReadPool:
    """getconn/putconn like the primary's pool, over whichever of the two should answer now."""

    def __init__(self, primary, dsn: str = "", factory=None):
        self.primary, self.dsn, self.factory = primary, dsn, factory
        self._replica, self._until, self._ok = None, 0.0, False
        self._mine, self._lock = {}, threading.Lock()
        self.state = {"configured": bool(dsn), "used": False, "lag_s": None, "error": None}

    def _open(self):
        import psycopg2.pool
        kw = {"connection_factory": self.factory} if self.factory else {}
        return psycopg2.pool.ThreadedConnectionPool(
            1, CONNECTIONS, self.dsn, connect_timeout=3, keepalives_idle=15, keepalives_interval=5, keepalives_count=3,
            options="-c default_transaction_read_only=on", **kw)

    def _check(self) -> bool:
        """Whether the replica answers and is close enough. One thread asks; the others use the last answer."""
        if not self.dsn:
            return False
        if time.time() < self._until or not self._lock.acquire(blocking=False):
            return self._ok
        try:
            self._until = time.time() + CHECK_S
            was, lag, error = self._ok, None, None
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
                error = str(e).strip().splitlines()[0] if str(e).strip() else type(e).__name__
                self._drop()
            self._ok = error is None and lag <= MAX_LAG_S
            self.state.update(used=self._ok, lag_s=lag, error=error)
            if self._ok != was:
                log.warning("reads go to the %s (replica lag %s, error %s)", "replica" if self._ok else "primary", lag, error)
            return self._ok
        finally:
            self._lock.release()

    def _drop(self):
        """Forget the pool after a failure: its connections are likely dead. Those in use close when they come back."""
        old, self._replica = self._replica, None
        if old is not None:
            try:
                old.closeall()
            except Exception:
                pass

    def getconn(self, *a, **kw):
        if self._check():
            pool = self._replica
            try:
                conn = pool.getconn()
                self._mine[id(conn)] = pool
                return conn
            except Exception as e:          # all in use, or it went away a moment ago
                log.info("replica connection not available: %s", e)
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
