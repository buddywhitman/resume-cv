#!/usr/bin/env python3
"""Drain Employed's heavy work queues while the laptop is online. Free, resumable, polite.

The edge node is a 24/7 box with limited hardware; GitHub's Free plan gives 2,000 hosted minutes
a month shared with CI. The laptop has the compute and is only sometimes there, so the work that
is not time-critical lives in queues in the database and the laptop drains them whenever it shows
up, for as long as it is told to stay:

    python ops/laptop/drain.py --minutes 90            # run what is due, stop after ~90 minutes
    python ops/laptop/drain.py --plan                  # show what would run, run nothing
    python ops/laptop/drain.py --only liveness,refresh

Steps, in priority order (each is resumable and safe to interrupt):
  1. liveness   `liveness.py sweep` over rows nothing has re-confirmed lately (taken-down roles)
  2. refresh    `refresh_postings.py` chunks: re-read stored postings, keep their descriptions
  3. bench      PersonaBench, at most weekly, appended to the research ledger
  4. packets    this week's 600 labelling packets -> research/packets/YYYY-Www.jsonl (weekly)
Nothing here writes outside the database except logs under ~/.employed-laptop/.

Needs: this repository's scraper/ on the path, `pip install -r scraper/requirements.txt`, and
DATABASE_URL pointing at the edge node's Postgres (over Tailscale: postgresql://...@100.109.10.43/job_alerts).
Never fights the edge node: it exits when the database is unreachable, and refuses to start twice.
"""
import argparse
import datetime as dt
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRAPER = ROOT / "scraper"
STATE_DIR = Path(os.environ.get("EMPLOYED_LAPTOP_DIR", Path.home() / ".employed-laptop"))
STATE_FILE = STATE_DIR / "state.json"
LOCK_FILE = STATE_DIR / "drain.lock"
BENCH_EVERY_S = 7 * 86400
LIVENESS_EVERY_S = 6 * 3600
LOCK_STALE_S = 6 * 3600

STEPS = ("liveness", "refresh", "bench", "packets")


def load_state() -> dict:
    try:
        return json.loads(STATE_FILE.read_text())
    except Exception:
        return {}


def save_state(state: dict) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(state, indent=1))


def acquire_lock() -> bool:
    """One drain at a time. A lock older than LOCK_STALE_S belongs to a crashed run."""
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    try:
        if LOCK_FILE.exists() and time.time() - LOCK_FILE.stat().st_mtime > LOCK_STALE_S:
            LOCK_FILE.unlink()
        fd = os.open(LOCK_FILE, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        os.write(fd, str(os.getpid()).encode())
        os.close(fd)
        return True
    except FileExistsError:
        return False


def release_lock() -> None:
    try:
        LOCK_FILE.unlink()
    except FileNotFoundError:
        pass


def db_reachable(dsn: str) -> bool:
    try:
        import psycopg2
        psycopg2.connect(dsn, connect_timeout=8).close()
        return True
    except Exception:
        return False


def due(step: str, state: dict, now: float) -> bool:
    last = state.get(step, {}).get("at", 0)
    if step == "liveness":
        return now - last >= LIVENESS_EVERY_S
    if step in ("bench", "packets"):
        return now - last >= BENCH_EVERY_S
    return True       # refresh: always, until its queue is empty


def commands(step: str, deadline: float) -> list[list[str]]:
    """The subprocess commands for a step. `deadline` is epoch seconds."""
    py = sys.executable
    if step == "liveness":
        return [[py, "liveness.py", "sweep", "--limit", "8000", "--concurrency", "16", "--apply"]]
    if step == "refresh":
        return [[py, "refresh_postings.py", "--apply", "--limit", "400", "--concurrency", "10"]]
    if step == "bench":
        return [[py, "-m", "personabench.run", "--out", str(STATE_DIR / "bench")]]
    if step == "packets":
        iso = dt.date.today().isocalendar()
        out = ROOT / "research" / "packets" / f"{iso[0]}-W{iso[1]:02d}.jsonl"
        out.parent.mkdir(parents=True, exist_ok=True)
        return [[py, "-m", "personabench.sample", "--out", str(out), "--week", f"{iso[0]}-W{iso[1]:02d}"]]
    return []


def run_step(step: str, deadline: float, log) -> dict:
    """Run a step until it finishes or the deadline passes. Returns {'ok', 'runs', 'empty'}."""
    runs, empty, ok = 0, False, True
    while time.time() < deadline:
        for cmd in commands(step, deadline):
            remaining = max(60, int(deadline - time.time()))
            log(f"$ {' '.join(cmd[1:])}")
            try:
                p = subprocess.run(cmd, cwd=SCRAPER, capture_output=True, text=True, timeout=remaining)
            except subprocess.TimeoutExpired:
                log("  step hit the time budget")
                return {"ok": ok, "runs": runs, "empty": False, "timeout": True}
            tail = (p.stdout or "")[-600:].strip()
            log("  " + tail.replace("\n", "\n  ") if tail else "  (no output)")
            if p.returncode:
                log(f"  exit {p.returncode}: {(p.stderr or '')[-300:].strip()}")
                ok = False
                return {"ok": ok, "runs": runs, "empty": False}
            runs += 1
            if step == "refresh" and ("not yet re-read: 0 " in (p.stdout or "")):
                empty = True
        if step != "refresh" or empty:
            break
        time.sleep(5)
    return {"ok": ok, "runs": runs, "empty": empty}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--minutes", type=int, default=90, help="stop starting new work after this long")
    ap.add_argument("--only", default="", help="comma list of steps: " + ",".join(STEPS))
    ap.add_argument("--plan", action="store_true", help="print what would run and exit")
    args = ap.parse_args(argv)

    try:
        from dotenv import load_dotenv
        load_dotenv(SCRAPER / ".env")
    except Exception:
        pass
    dsn = os.environ.get("DATABASE_URL", "")
    state, now = load_state(), time.time()
    wanted = [s for s in STEPS if not args.only or s in args.only.split(",")]
    todo = [s for s in wanted if due(s, state, now)]
    if args.plan:
        for s in wanted:
            print(f"{s:9} {'DUE' if s in todo else 'not yet'}  last: "
                  f"{dt.datetime.fromtimestamp(state.get(s, {}).get('at', 0)).isoformat(timespec='minutes') if state.get(s) else 'never'}")
        return 0
    if not dsn or not db_reachable(dsn):
        print("database unreachable (edge node offline or Tailscale down): nothing to do")
        return 0
    if not acquire_lock():
        print("another drain is running")
        return 0
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    logf = open(STATE_DIR / f"drain-{dt.date.today():%Y%m%d}.log", "a", encoding="utf-8")

    def log(msg: str) -> None:
        line = f"{dt.datetime.now():%H:%M:%S} {msg}"
        print(line)
        logf.write(line + "\n")
        logf.flush()

    deadline = now + args.minutes * 60
    try:
        log(f"drain start: due {todo or 'nothing'}, budget {args.minutes} min")
        for step in todo:
            if time.time() >= deadline:
                log("time budget used; remaining steps wait for the next visit")
                break
            if not db_reachable(dsn):
                log("database went away; stopping")
                break
            log(f"== {step}")
            res = run_step(step, deadline, log)
            if res["ok"] and not res.get("timeout"):
                state[step] = {"at": time.time(), **{k: v for k, v in res.items() if k != "ok"}}
                save_state(state)
        if "packets" in todo and state.get("packets"):
            log("packets written: commit and push research/packets/ so the weekly labelling session can read them")
        log("drain done")
    finally:
        logf.close()
        release_lock()
    return 0


if __name__ == "__main__":
    sys.exit(main())
