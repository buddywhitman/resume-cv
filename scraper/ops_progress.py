"""Live progress for long-running jobs, read by the ops console.

A job (today: the 8-hourly scrape) creates a RunTracker, calls begin()/end() around each
unit of work and note() with its outcome. The tracker upserts one `ops_runs` row at most
every FLUSH_SECS, so the console can draw a progress bar and an ETA without parsing logs.

Never raises: progress reporting must not be able to fail the job it reports on.
"""
import asyncio
import gc
import json
import logging
import os
import time

log = logging.getLogger("job_scraper.ops")

FLUSH_SECS = 3.0
IN_FLIGHT_CAP = 16
SLOWEST_CAP = 8

UPSERT_SQL = """
INSERT INTO ops_runs (run_id, kind, label, status, started_at, updated_at, total, done, detail)
VALUES (%s, %s, %s, %s, NOW(), NOW(), %s, %s, %s)
ON CONFLICT (run_id) DO UPDATE SET
    updated_at = NOW(), status = EXCLUDED.status, total = EXCLUDED.total,
    done = EXCLUDED.done, detail = EXCLUDED.detail,
    finished_at = CASE WHEN EXCLUDED.status <> 'running' THEN NOW() ELSE NULL END
"""


MEM_GUARD_PCT = float(os.getenv("MEM_GUARD_PCT", "85"))


def _read_int(path):
    with open(path) as f:
        v = f.read().strip()
    return None if v == "max" else int(v)


def cgroup_mem():
    """(anonymous bytes, limit bytes) of this container's cgroup, or None where it cannot
    be read (laptop, CI). Anonymous memory is what the OOM killer cannot reclaim: page cache
    from the bind-mounted checkout is excluded so it does not look like pressure."""
    try:
        limit = _read_int("/sys/fs/cgroup/memory.max")
        if not limit:
            return None
        anon = 0
        with open("/sys/fs/cgroup/memory.stat") as f:
            for line in f:
                k, _, v = line.partition(" ")
                if k in ("anon", "shmem"):
                    anon += int(v)
        return anon, limit
    except Exception:
        return None


async def wait_for_memory(max_wait=120, step=5):
    """Hold a new target back while the container is close to its limit, so in-flight work
    can finish and free memory rather than the kernel killing the whole run (the 2026-10-12
    runs died at ~1,500 targets with oom_kill and no log line). Bounded: it never blocks
    forever, and only waits when there is something to wait for."""
    waited = 0
    while waited < max_wait:
        m = cgroup_mem()
        if not m or m[0] / m[1] * 100 < MEM_GUARD_PCT:
            return waited
        gc.collect()
        await asyncio.sleep(step)
        waited += step
    return waited


def eta_seconds(done, total, elapsed):
    """Seconds left at the pace so far, or None when there is nothing to extrapolate from."""
    if done <= 0 or total <= done or elapsed <= 0:
        return None
    return (total - done) * elapsed / done


class RunTracker:
    def __init__(self, conn, kind, label, total, run_id, concurrency=0):
        self.conn, self.kind, self.label, self.total, self.run_id = conn, kind, label, total, run_id
        self.concurrency = concurrency
        self.done = 0
        self.inserted = 0
        self.jobs_found = 0
        self.statuses = {}
        self.methods = {}
        self.in_flight = {}
        self.slowest = []
        self._last_flush = 0.0
        self.mem_peak = 0
        self.mem_waits = 0
        self._t0 = time.monotonic()

    def close_orphans(self, quiet_secs=1800):
        """Rows left `running` by a process that was killed (OOM, restart) never get a
        finish(); mark those failed once they have been silent for `quiet_secs`. Only runs
        of the same kind, and never this run. Best effort like every write here."""
        try:
            with self.conn.cursor() as cur:
                cur.execute("UPDATE ops_runs SET status = 'failed', finished_at = NOW() "
                            "WHERE kind = %s AND status = 'running' AND run_id <> %s "
                            "AND updated_at < NOW() - make_interval(secs => %s)",
                            (self.kind, self.run_id, quiet_secs))
        except Exception as e:
            log.debug(f"ops orphan close skipped: {e}")

    def begin(self, target_id, method=""):
        self.in_flight[target_id] = (time.monotonic(), method or "")
        self.flush()

    def end(self, target_id):
        self.in_flight.pop(target_id, None)
        self.done += 1
        self.flush()

    def note(self, target_id, method, status, secs, jobs):
        """The outcome of one target. Targets skipped before a scrape (rate window, DNS)
        never reach here, so statuses can sum to less than `done`."""
        self.statuses[status] = self.statuses.get(status, 0) + 1
        self.jobs_found += jobs
        m = self.methods.setdefault(method or "?", {"n": 0, "secs": 0.0, "jobs": 0, "bad": 0})
        m["n"] += 1
        m["secs"] += secs
        m["jobs"] += jobs
        if status in ("error", "timeout"):
            m["bad"] += 1
        self.slowest.append((round(secs, 1), target_id, method or "?", status))
        self.slowest = sorted(self.slowest, reverse=True)[:SLOWEST_CAP]

    def add_inserted(self, n):
        self.inserted += n

    def detail(self):
        now = time.monotonic()
        flight = sorted(((round(now - t0, 1), tid, meth) for tid, (t0, meth) in self.in_flight.items()),
                        reverse=True)[:IN_FLIGHT_CAP]
        m = cgroup_mem()
        if m:
            self.mem_peak = max(self.mem_peak, m[0])
        return {
            "mem": {"anon_mb": round(m[0] / 1048576), "limit_mb": round(m[1] / 1048576),
                    "peak_mb": round(self.mem_peak / 1048576), "waits": self.mem_waits} if m else None,
            "concurrency": self.concurrency, "statuses": self.statuses,
            "jobs_found": self.jobs_found, "inserted": self.inserted,
            "methods": {k: {"n": v["n"], "avg_secs": round(v["secs"] / v["n"], 1) if v["n"] else 0,
                            "jobs": v["jobs"], "bad": v["bad"]} for k, v in self.methods.items()},
            "in_flight": [{"id": t, "method": m, "secs": s} for s, t, m in flight],
            "slowest": [{"id": t, "method": m, "secs": s, "status": st} for s, t, m, st in self.slowest],
        }

    def flush(self, force=False, status="running"):
        now = time.monotonic()
        if not force and now - self._last_flush < FLUSH_SECS:
            return
        self._last_flush = now
        try:
            with self.conn.cursor() as cur:
                cur.execute(UPSERT_SQL, (self.run_id, self.kind, self.label, status, self.total,
                                         self.done, json.dumps(self.detail())))
        except Exception as e:
            log.debug(f"ops progress write skipped: {e}")

    def finish(self, status="finished"):
        self.in_flight.clear()
        self.flush(force=True, status=status)
