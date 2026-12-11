"""Zero-downtime restarts for the dashboard container.

`docker restart` closes port 8050 for the whole cold start (60-90 s on the edge node while it
also scrapes): Cloudflare answers 502 and the app shows "Couldn't load jobs". Instead, PID 1's
child is this small supervisor. It owns the LISTENING SOCKET and runs the real server
(`dashboard.py`) as a worker that inherits the socket.

To deploy, send the supervisor SIGUSR2 (`docker kill -s USR2 job-scraper-dashboard`):

  1. it starts a second worker, reading the new code from disk, on the same socket;
  2. that worker loads, warms and builds its feed index while the old one keeps answering;
     it does not call accept() until it has written its ready file;
  3. once it is ready the old worker gets SIGTERM, stops accepting, drains in-flight
     requests and exits. Connections that arrive in between wait in the kernel's backlog of
     the shared socket, so none is refused.

If the new worker dies or never gets ready the old one keeps serving and the status file says
so. A worker that crashes (OOM kill) is respawned at once on the same socket.

Only the supervisor's own code needs a real `docker restart` (this file changing). Memory
doubles during the overlap, hence the 3 GB container limit.

Enabled automatically inside a container; `DASHBOARD_HANDOFF=0/1` overrides.
"""
import logging
import os
import signal
import socket
import subprocess
import sys
import time

log = logging.getLogger("handoff")

STATUS_FILE = os.getenv("HANDOFF_STATUS_FILE", "/tmp/handoff.status")
READY_TIMEOUT_S = float(os.getenv("HANDOFF_READY_TIMEOUT_S", "420"))
DRAIN_KILL_S = float(os.getenv("HANDOFF_DRAIN_KILL_S", "40"))


def enabled() -> bool:
    v = os.getenv("DASHBOARD_HANDOFF")
    if v is not None:
        return v.strip().lower() in ("1", "true", "yes")
    return os.path.exists("/.dockerenv")


def worker_env() -> dict:
    """What a worker needs to know: the inherited socket fd, its generation, the ready file."""
    fd = os.getenv("HANDOFF_FD")
    return {"fd": int(fd) if fd and fd.isdigit() else None,
            "gen": int(os.getenv("HANDOFF_GEN", "0") or 0),
            "ready_file": os.getenv("HANDOFF_READY_FILE") or None}


def adopt_socket(fd: int) -> socket.socket:
    """The listening socket a worker serves on. Non-blocking, because two workers share it
    during a handoff: both selectors see one incoming connection, one accept() wins it and
    the other would block in accept() with nothing to take - unable to notice SIGTERM until
    the next visitor arrived. Non-blocking, the loser gets EAGAIN, which socketserver ignores."""
    sock = socket.socket(fileno=fd)
    sock.setblocking(False)
    return sock


def _write_status(gen: int, state: str, detail: str = ""):
    try:
        with open(STATUS_FILE, "w") as f:
            f.write(f"gen={gen} state={state} at={int(time.time())} {detail}\n")
    except OSError:
        pass


def supervise(port: int, script: str) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s handoff: %(message)s")
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("", port))
    sock.listen(128)
    sock.set_inheritable(True)
    fd = sock.fileno()
    state = {"gen": 0, "current": None, "pending": None, "pending_since": 0.0,
             "pending_ready": "", "retiring": [], "want": False, "stop": False,
             "last_start": 0.0, "fast_deaths": 0}

    def spawn(wait_ready: bool):
        state["gen"] += 1
        gen = state["gen"]
        env = dict(os.environ, HANDOFF_FD=str(fd), HANDOFF_GEN=str(gen))
        ready = f"/tmp/handoff.ready.{gen}"
        env.pop("HANDOFF_READY_FILE", None)
        if wait_ready:
            try:
                os.unlink(ready)
            except OSError:
                pass
            env["HANDOFF_READY_FILE"] = ready
        proc = subprocess.Popen([sys.executable, script, "--port", str(port)], env=env, pass_fds=[fd])
        log.info("worker gen %s started (pid %s, wait_ready=%s)", gen, proc.pid, wait_ready)
        return proc, ready

    def on_usr2(*_):
        state["want"] = True

    def on_term(*_):
        state["stop"] = True

    signal.signal(signal.SIGUSR2, on_usr2)
    signal.signal(signal.SIGTERM, on_term)
    signal.signal(signal.SIGINT, on_term)

    state["current"], _ = spawn(wait_ready=False)
    state["last_start"] = time.time()
    _write_status(state["gen"], "ok", "first start")

    while not state["stop"]:
        time.sleep(0.5)
        now = time.time()
        if state["want"] and state["pending"] is None:
            state["want"] = False
            state["pending"], state["pending_ready"] = spawn(wait_ready=True)
            state["pending_since"] = now
            _write_status(state["gen"], "pending", "handoff started")
        p = state["pending"]
        if p is not None:
            gen = state["gen"]
            if p.poll() is not None:
                log.error("new worker gen %s exited %s before it was ready; keeping the old one", gen, p.returncode)
                _write_status(gen, "failed", f"exit={p.returncode}")
                state["pending"] = None
            elif os.path.exists(state["pending_ready"]):
                old = state["current"]
                state["current"], state["pending"] = p, None
                state["last_start"], state["fast_deaths"] = now, 0
                log.info("worker gen %s ready; retiring the old worker", gen)
                if old is not None and old.poll() is None:
                    old.terminate()
                    state["retiring"].append((old, now + DRAIN_KILL_S))
                _write_status(gen, "ok", "handoff done")
            elif now - state["pending_since"] > READY_TIMEOUT_S:
                log.error("new worker gen %s not ready after %ss; killing it", gen, READY_TIMEOUT_S)
                p.kill()
                _write_status(gen, "failed", "ready timeout")
                state["pending"] = None
        keep = []
        for proc, deadline in state["retiring"]:
            if proc.poll() is None:
                if now > deadline:
                    proc.kill()
                    proc.wait()
                else:
                    keep.append((proc, deadline))
        state["retiring"] = keep
        cur = state["current"]
        if cur is not None and cur.poll() is not None and state["pending"] is None:
            lived = now - state["last_start"]
            state["fast_deaths"] = state["fast_deaths"] + 1 if lived < 20 else 0
            delay = min(30.0, 1.0 * (2 ** min(state["fast_deaths"], 5)))
            log.error("worker exited %s after %.0fs; respawning in %.0fs", cur.returncode, lived, delay)
            time.sleep(delay)
            state["current"], _ = spawn(wait_ready=False)
            state["last_start"] = time.time()
            _write_status(state["gen"], "ok", "respawned after exit")

    log.info("stopping: forwarding SIGTERM to workers")
    procs = [state["current"], state["pending"]] + [p for p, _ in state["retiring"]]
    for proc in procs:
        if proc is not None and proc.poll() is None:
            proc.terminate()
    end = time.time() + DRAIN_KILL_S
    for proc in procs:
        if proc is not None:
            try:
                proc.wait(max(0.1, end - time.time()))
            except subprocess.TimeoutExpired:
                proc.kill()
    return 0
