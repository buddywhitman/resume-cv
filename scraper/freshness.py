"""How old is the data? One read-only summary shared by /v1/meta, /api/meta-style intel
payloads and the ops console, so every surface states the same numbers.

`as_of` is when this summary was computed; `last_read_at` is the newest successful board
read; per-source rows give API users the data age of each ATS family. Cached for a short
TTL because the console and /v1/meta are polled and the aggregates scan target_health
(15k rows) and one day-grouped slice of jobs.
"""
from __future__ import annotations

import threading
import time
from datetime import datetime, timezone

_TTL = 120.0
_cache: dict = {"at": 0.0, "val": None}
_lock = threading.Lock()


def _iso(v):
    return v.isoformat() if v is not None else None


def compute(cur) -> dict:
    cur.execute(
        "SELECT COUNT(*), COUNT(*) FILTER (WHERE last_run_at > NOW() - INTERVAL '24 hours'),"
        " COUNT(*) FILTER (WHERE last_ok_at > NOW() - INTERVAL '24 hours'),"
        " percentile_cont(0.5) WITHIN GROUP (ORDER BY EXTRACT(EPOCH FROM NOW() - last_ok_at)/3600),"
        " percentile_cont(0.9) WITHIN GROUP (ORDER BY EXTRACT(EPOCH FROM NOW() - last_ok_at)/3600),"
        " MAX(last_ok_at), MAX(last_run_at) FROM target_health")
    n, r24, ok24, med, p90, last_ok, last_run = cur.fetchone()
    cur.execute(
        "SELECT scrape_method, COUNT(*), MAX(last_ok_at),"
        " percentile_cont(0.5) WITHIN GROUP (ORDER BY EXTRACT(EPOCH FROM NOW() - last_ok_at)/3600),"
        " COUNT(*) FILTER (WHERE last_ok_at > NOW() - INTERVAL '24 hours')"
        " FROM target_health GROUP BY 1 ORDER BY 2 DESC LIMIT 15")
    sources = [{"source": m or "?", "targets": c, "last_read_at": _iso(mx),
                "median_age_hours": round(float(md), 1) if md is not None else None,
                "read_24h_share": round(ok / c, 3) if c else None}
               for m, c, mx, md, ok in cur.fetchall()]
    cur.execute(
        "SELECT date_trunc('day', scraped_at)::date, COUNT(*) FROM jobs"
        " WHERE scraped_at > NOW() - INTERVAL '10 days' GROUP BY 1 ORDER BY 1")
    per_day = [{"day": str(d), "first_seen": c} for d, c in cur.fetchall()]
    cur.execute("SELECT COUNT(*) FROM jobs WHERE scraped_at > NOW() - INTERVAL '24 hours'")
    added_24h = cur.fetchone()[0]
    return {
        "as_of": datetime.now(timezone.utc).isoformat(),
        "last_read_at": _iso(last_ok), "last_run_at": _iso(last_run),
        "targets": n, "targets_read_24h": ok24, "targets_attempted_24h": r24,
        "share_read_24h": round(ok24 / n, 3) if n else None,
        "median_age_hours": round(float(med), 1) if med is not None else None,
        "p90_age_hours": round(float(p90), 1) if p90 is not None else None,
        "postings_first_seen_24h": added_24h, "first_seen_per_day": per_day,
        "sources": sources,
    }


# What a read wrote down when the employer's system turned us away, and when we ran out of time.
REFUSED = r"\m(403|429)\M|rate.?limit|throttl|forbidden|backed off"
OUT_OF_TIME = r"time (budget|limit)|timed? ?out|stopped at page"


def pressure(cur, limit: int = 15) -> list[dict]:
    """Per source, the boards attempted in the last 48 hours and how many were refused or ran out of
    time, worst first: which system is slowing the scrape down today. For the ops console only."""
    cur.execute(
        "WITH h AS (SELECT scrape_method AS m, target_id, status,"
        "   COALESCE(error_message, '') || ' ' || COALESCE(degraded_reason, '') AS why"
        "  FROM target_health WHERE last_run_at > NOW() - INTERVAL '48 hours'),"
        " r AS (SELECT source_group AS m, percentile_cont(0.5) WITHIN GROUP (ORDER BY duration_s) AS med,"
        "   percentile_cont(0.95) WITHIN GROUP (ORDER BY duration_s) AS p95"
        "  FROM target_reads WHERE day >= CURRENT_DATE - 2 AND duration_s IS NOT NULL GROUP BY 1),"
        " c AS (SELECT m, COUNT(*) AS boards, COUNT(*) FILTER (WHERE status <> 'ok' AND why ~* %s) AS refused,"
        "   COUNT(*) FILTER (WHERE status <> 'ok' AND why !~* %s AND (status = 'timeout' OR why ~* %s)) AS slow"
        "  FROM h GROUP BY 1)"
        " SELECT c.m, boards, refused, slow, r.med, r.p95 FROM c LEFT JOIN r ON r.m = c.m"
        " WHERE refused + slow > 0 ORDER BY refused + slow DESC, boards DESC LIMIT %s",
        (REFUSED, REFUSED, OUT_OF_TIME, limit))
    return [{"source": m or "?", "boards": b, "refused": f, "out_of_time": s,
             "median_read_s": round(float(d), 1) if d is not None else None,
             "p95_read_s": round(float(p), 1) if p is not None else None} for m, b, f, s, d, p in cur.fetchall()]


def get(cur, ttl: float = _TTL) -> dict:
    """Cached summary; never raises (a freshness field must not break an endpoint)."""
    with _lock:
        if _cache["val"] is not None and time.monotonic() - _cache["at"] < ttl:
            return _cache["val"]
    try:
        val = compute(cur)
    except Exception as e:  # pragma: no cover - degraded, not fatal
        return {"error": f"freshness unavailable: {e}"[:160]}
    with _lock:
        _cache.update(at=time.monotonic(), val=val)
    return val
