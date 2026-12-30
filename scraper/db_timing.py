"""Per-request database timing, slow-query logging and an opt-in query capture for CI.

Installed once on the connection pool (dashboard.init_pool passes TimedConnection as the
connection factory), so every cursor any route opens is measured, including the ones created
with an explicit cursor_factory such as RealDictCursor.

- Per request: the handler calls begin(path) when the request is admitted and reads
  server_timing() when it writes headers, which adds `db;dur=<ms>;desc="<n> queries"` to the
  Server-Timing header. Browsers show it in the network panel and the CI perf suite budgets it.
- Slow queries: anything over DB_SLOW_MS (default 500) is logged with its normalised SQL and
  the route that ran it. Axiom ships those log lines, so a slow query has a name and a page.
- Capture: with QUERY_CAPTURE=<file>, each distinct statement shape is written once as a JSON
  line (the SQL with its real parameters, the route, the thread). tests/test_query_plans_e2e.py
  replays the captured SELECTs through EXPLAIN to prove each one can use an index; a request
  that ran more than DB_MANY_QUERIES statements (default 25) is written there too, and logged.

Measuring costs two perf_counter calls and a thread-local add per query.
"""
import json
import logging
import os
import re
import threading
import time

import psycopg2.extensions

log = logging.getLogger("job_scraper.db")

SLOW_MS = float(os.getenv("DB_SLOW_MS", "500"))
# More statements than this in one request is the shape of a query per row (N+1).
MANY = int(os.getenv("DB_MANY_QUERIES", "25"))
CAPTURE_PATH = os.getenv("QUERY_CAPTURE", "")

_local = threading.local()
_capture_lock = threading.Lock()
_captured = set()


def begin(path: str = "") -> None:
    """Start counting for the request this thread is about to serve."""
    _local.n, _local.ms, _local.path = 0, 0.0, (path or "").split("?", 1)[0]      # a query can name the person


def end() -> None:
    _local.path = ""


def stats():
    """(queries, milliseconds) since begin() on this thread."""
    return getattr(_local, "n", 0), getattr(_local, "ms", 0.0)


def server_timing() -> str:
    """The Server-Timing entry for this request's database work, or '' when there was none."""
    n, ms = stats()
    if not n:
        return ""
    if n > MANY:
        route = getattr(_local, "path", "") or "?"
        log.warning("%d queries (%.0f ms) in one request on %s", n, ms, route)
        if CAPTURE_PATH:
            with _capture_lock:
                try:
                    with open(CAPTURE_PATH, "a", encoding="utf-8") as f:
                        f.write(json.dumps({"route": route.split("?")[0], "queries": n, "ms": round(ms, 1)}) + "\n")
                except OSError:
                    pass
    return f'db;dur={ms:.1f};desc="{n} quer{"y" if n == 1 else "ies"}"'


_WS = re.compile(r"\s+")
_LIT = re.compile(r"'(?:[^']|'')*'|\b\d+(?:\.\d+)?\b")


def shape(sql: str) -> str:
    """The statement with literals and whitespace normalised: one key per query shape."""
    return _LIT.sub("?", _WS.sub(" ", sql)).strip()[:2000]


def _record(cur, sql, ms):
    _local.n = getattr(_local, "n", 0) + 1
    _local.ms = getattr(_local, "ms", 0.0) + ms
    if ms < SLOW_MS and not CAPTURE_PATH:
        return
    try:
        text = sql.decode("utf-8", "replace") if isinstance(sql, bytes) else str(sql)
    except Exception:
        return
    route = getattr(_local, "path", "") or "background:" + threading.current_thread().name
    if ms >= SLOW_MS:
        log.warning("slow query %.0f ms on %s: %s", ms, route, shape(text)[:300])
    if CAPTURE_PATH:
        key = (route.split("?")[0], shape(text))
        with _capture_lock:
            if key in _captured:
                return
            _captured.add(key)
            try:
                with open(CAPTURE_PATH, "a", encoding="utf-8") as f:
                    f.write(json.dumps({"route": key[0], "ms": round(ms, 2), "sql": text}) + "\n")
            except OSError:
                pass


class _TimedMixin:
    def execute(self, query, vars=None):
        t0 = time.perf_counter()
        try:
            return super().execute(query, vars)
        finally:
            ms = (time.perf_counter() - t0) * 1e3
            try:
                sql = self.query if self.query is not None else query
            except Exception:
                sql = query
            _record(self, sql, ms)

    def executemany(self, query, vars_list):
        t0 = time.perf_counter()
        try:
            return super().executemany(query, vars_list)
        finally:
            _record(self, query, (time.perf_counter() - t0) * 1e3)


_timed_classes = {}


def _timed(cls):
    """A subclass of the given cursor class that measures execute(); cached per class."""
    if issubclass(cls, _TimedMixin):
        return cls
    sub = _timed_classes.get(cls)
    if sub is None:
        sub = type("Timed" + cls.__name__, (_TimedMixin, cls), {})
        _timed_classes[cls] = sub
    return sub


class TimedConnection(psycopg2.extensions.connection):
    """A connection whose every cursor is timed, whatever cursor_factory the caller asks for."""

    def cursor(self, *args, **kwargs):
        cf = kwargs.get("cursor_factory") or self.cursor_factory or psycopg2.extensions.cursor
        kwargs["cursor_factory"] = _timed(cf)
        return super().cursor(*args, **kwargs)
