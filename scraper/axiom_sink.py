"""Ship the dashboard's structured logs to Axiom, so an incident can be replayed from one place.

Off unless AXIOM_TOKEN is set. Then every `job_scraper` log record becomes one JSON event
in the AXIOM_DATASET dataset (default employed-server). Records are batched and sent from a
background thread, so a slow or down Axiom never slows a request. A failed send is dropped
after one retry. A log line is not worth blocking the server for.

Sentry keeps errors. PostHog keeps product events. Axiom keeps the server's own log trail,
including auth, billing and feed decisions, so a bug report can be reconstructed afterwards.
"""
import json
import logging
import os
import threading
import time
import urllib.request

AXIOM_URL = "https://api.axiom.co/v1/datasets/{dataset}/ingest"
BATCH_MAX = 200
FLUSH_S = 5.0


class AxiomHandler(logging.Handler):
    def __init__(self, token: str, dataset: str, url_template: str = AXIOM_URL):
        super().__init__(level=logging.INFO)
        self.token = token
        self.url = url_template.format(dataset=dataset)
        self._buf: list[dict] = []
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="axiom-sink", daemon=True)
        self._thread.start()

    def emit(self, record: logging.LogRecord) -> None:
        try:
            event = {
                "_time": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(record.created))
                         + f".{int(record.msecs):03d}Z",
                "level": record.levelname,
                "logger": record.name,
                "message": record.getMessage(),
                "service": "employed-dashboard",
                "env": os.getenv("APP_ENV", "production"),
            }
            if record.exc_info:
                event["exception"] = self.format(record).split("\n", 1)[-1][:4000]
            with self._lock:
                self._buf.append(event)
                full = len(self._buf) >= BATCH_MAX
            if full:
                self.flush()
        except Exception:
            self.handleError(record)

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
        while not self._stop.wait(FLUSH_S):
            self.flush()

    def close(self) -> None:
        self._stop.set()
        self.flush()
        super().close()


def install(logger_name: str = "job_scraper") -> AxiomHandler | None:
    """Attach the handler when AXIOM_TOKEN is set. Returns it, or None when disabled."""
    token = os.getenv("AXIOM_TOKEN", "").strip()
    if not token:
        return None
    handler = AxiomHandler(token, os.getenv("AXIOM_DATASET", "employed-server"))
    logging.getLogger(logger_name).addHandler(handler)
    return handler
