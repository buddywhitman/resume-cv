"""Ship everything the dashboard logs, and every analytics event, to Axiom as structured JSON.

Off unless AXIOM_TOKEN is set. When on:

  * every record on the ROOT logger (dashboard, third-party libraries, HTTP access lines) is
    one event with kind="log", the standard fields below, and any `extra=` fields the call
    site passed, as their own top-level keys;
  * every analytics.capture() call is one event with kind="event", the event name, the
    distinct id and its properties;
  * every HTTP request the dashboard serves is one event with kind="http", with method,
    path (query secrets redacted), status and client address.

Secrets are redacted before send: bearer tokens, API keys (guaq_sk_…), JWTs, email addresses
inside free text, and any field whose name looks like a secret. Events are batched and sent
from one background thread. Nothing on the request path waits on the network: a full batch
only wakes the thread. A failed send is retried once and then dropped, on purpose.
"""
import atexit
import json
import logging
import os
import re
import socket
import threading
import time
import urllib.request

import telemetry

AXIOM_URL = "https://api.axiom.co/v1/datasets/{dataset}/ingest"
BATCH_MAX = 200
BUF_MAX = 5000
FLUSH_S = 5.0
SERVICE = os.getenv("AXIOM_SERVICE", "employed-dashboard")

# Fields a LogRecord already has. Anything else on a record came from `extra=`.
_STANDARD = set(vars(logging.LogRecord("", 0, "", 0, "", (), None))) | {"message", "asctime", "taskName"}
_SECRET_FIELD = re.compile(r"token|secret|password|passwd|api_?key|authorization|cookie|signing", re.I)
_REDACTIONS = [
    (re.compile(r"(api_key|token|key|clerk_id|email)=[^&\s\"']+", re.I), r"\1=[redacted]"),
    (re.compile(r"Bearer\s+[A-Za-z0-9._\-]+", re.I), "Bearer [redacted]"),
    (re.compile(r"guaq_sk_[A-Za-z0-9_\-]+"), "guaq_sk_[redacted]"),
    (re.compile(r"eyJ[A-Za-z0-9_\-]{5,}\.[A-Za-z0-9_\-]{5,}\.[A-Za-z0-9_\-]+"), "[jwt-redacted]"),
    (re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}"), "[email]"),
]


def redact_text(s: str) -> str:
    s = telemetry.redact_params(telemetry.redact_watchlist(s))
    for pat, rep in _REDACTIONS:
        s = pat.sub(rep, s)
    return s


def _clean(value, depth: int = 0):
    """JSON-safe value with text redacted. Dicts and lists are kept (Axiom stores them as
    structured fields); anything else exotic becomes a string."""
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        return redact_text(value)[:8000]
    if depth < 3 and isinstance(value, dict):
        return {str(k): ("[redacted]" if _SECRET_FIELD.search(str(k)) else _clean(v, depth + 1))
                for k, v in value.items()}
    if depth < 3 and isinstance(value, (list, tuple)):
        return [_clean(v, depth + 1) for v in value[:200]]
    return redact_text(str(value))[:8000]


def _snake(name: str) -> str:
    return re.sub(r"[^a-z0-9_]", "_", name.lower()).strip("_") or "field"


def build_log_event(record: logging.LogRecord) -> dict:
    event: dict = {
        "_time": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(record.created))
                 + f".{int(record.msecs):03d}Z",
        "kind": "log",
        "level": record.levelname,
        "logger": record.name,
        "message": redact_text(record.getMessage())[:8000],
        "module": record.module,
        "func": record.funcName,
        "line": record.lineno,
        "service": SERVICE,
        "env": os.getenv("APP_ENV", "production"),
        "version": os.getenv("APP_VERSION", "unknown"),
        "host": HOST,
        "pid": record.process,
        "thread": record.threadName,
    }
    for key, value in vars(record).items():
        if key in _STANDARD or key.startswith("_"):
            continue
        event[_snake(key)] = ("[redacted]" if _SECRET_FIELD.search(key) else _clean(value))
    if record.exc_info and record.exc_info[0] is not None:
        event["exc_type"] = record.exc_info[0].__name__
        event["exc_message"] = redact_text(str(record.exc_info[1]))[:2000]
        event["traceback"] = redact_text(logging.Formatter().formatException(record.exc_info))[-6000:]
    return event


HOST = socket.gethostname()


class AxiomHandler(logging.Handler):
    def __init__(self, token: str, dataset: str, url_template: str = AXIOM_URL):
        super().__init__(level=logging.INFO)
        self.token = token
        self.url = url_template.format(dataset=dataset)
        self._buf: list[dict] = []
        self.dropped = 0
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="axiom-sink", daemon=True)
        self._thread.start()

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self.enqueue(build_log_event(record))
        except Exception:
            self.handleError(record)

    def enqueue(self, event: dict) -> None:
        with self._lock:
            # Bounded: while Axiom is unreachable a flush takes up to ~21 s (two 10 s
            # timeouts), and a busy dashboard queues faster than that. Past BUF_MAX the
            # oldest events go first and are counted, rather than growing the process.
            if len(self._buf) >= BUF_MAX:
                del self._buf[:BATCH_MAX]
                self.dropped += BATCH_MAX
            self._buf.append(event)
            full = len(self._buf) >= BATCH_MAX
        if full:
            self._wake.set()

    def flush(self) -> None:
        with self._lock:
            batch, self._buf = self._buf, []
        if not batch:
            return
        body = json.dumps(batch, default=str).encode("utf-8")
        for attempt in (1, 2):
            try:
                req = urllib.request.Request(self.url, data=body, method="POST", headers={
                    "Authorization": f"Bearer {self.token}", "Content-Type": "application/json"})
                with urllib.request.urlopen(req, timeout=10):
                    return
            except Exception:
                if attempt == 2:
                    return  # dropped on purpose: see the module docstring
                time.sleep(1)

    def _run(self) -> None:
        while not self._stop.is_set():
            self._wake.wait(FLUSH_S)
            self._wake.clear()
            self.flush()

    def close(self) -> None:
        self._stop.set()
        self._wake.set()
        # The thread may already hold the last batch; leaving now would end the process with it unsent.
        if self._thread is not threading.current_thread():
            self._thread.join(timeout=22)
        self.flush()
        super().close()


_HANDLER: AxiomHandler | None = None


def install() -> AxiomHandler | None:
    """Attach the handler to the root logger when AXIOM_TOKEN is set. Idempotent."""
    global _HANDLER
    if _HANDLER is not None:
        return _HANDLER
    # httpx/httpcore log one INFO line per outbound request: 247k of 345k events a day
    # (72% of everything shipped) were "HTTP Request: GET ... 200 OK" from scraping. Their
    # warnings and errors still come through.
    for noisy in ("httpx", "httpcore"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    token = os.getenv("AXIOM_TOKEN", "").strip()
    if not token:
        return None
    _HANDLER = AxiomHandler(token, os.getenv("AXIOM_DATASET", "employed-server"))
    logging.getLogger().addHandler(_HANDLER)
    atexit.register(_HANDLER.close)
    return _HANDLER


def send_event(kind: str, fields: dict) -> None:
    """Queue one non-log event (analytics, HTTP). Silent when Axiom is off."""
    if _HANDLER is None:
        return
    event: dict = {"_time": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime()) + ".000Z",
             "kind": kind, "service": SERVICE, "env": os.getenv("APP_ENV", "production"),
             "version": os.getenv("APP_VERSION", "unknown"), "host": HOST}
    for key, value in (fields or {}).items():
        event[_snake(str(key))] = ("[redacted]" if _SECRET_FIELD.search(str(key)) else _clean(value))
    _HANDLER.enqueue(event)


def main(argv: list[str]) -> int:
    """`python axiom_sink.py <event> key=value ...`: one event from a shell script (maintenance.sh)."""
    if not argv or any("=" not in pair for pair in argv[1:]):
        print("usage: axiom_sink.py <event> key=value ...")
        return 2
    if install() is None:
        return 1
    fields = {k: int(v) if v.isdecimal() else v for k, _, v in (pair.partition("=") for pair in argv[1:])}
    send_event("event", {**fields, "event": argv[0]})
    _HANDLER.close()
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main(sys.argv[1:]))
