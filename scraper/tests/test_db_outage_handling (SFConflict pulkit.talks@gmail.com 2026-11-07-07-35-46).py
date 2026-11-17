"""The app with no database must say so, never answer as though the person had no profile.

2026-11-05: Postgres could not start after a reboot (a bind-mount source had been deleted),
the dashboard booted without a pool and never retried, and for hours:
  * GET  /api/user/profile answered 200 with defaults (onboarding_completed=False), so every
    signed-in user was sent back into the onboarding wizard;
  * POST /api/user/onboarding crashed on an unbound `signup_notice` (64 x HTTP 500,
    "Something went wrong on our side"), and before that crash it had been claiming success
    for a write that never happened;
  * the container healthcheck probed `/`, a static page, so nothing restarted anything.
"""
import inspect
import io
import json
import os
import sys
import unittest
from email.message import Message
from pathlib import Path
from unittest import mock

os.environ.setdefault("SKIP_DB_POOL", "true")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import dashboard  # noqa: E402

REAL_USER = "user_outage_test_123"


def call(method, path, body=None):
    h = object.__new__(dashboard.DashboardHandler)
    raw = json.dumps(body or {}).encode()
    h.rfile, h.wfile = io.BytesIO(raw), io.BytesIO()
    h.path, h.command = path, method
    h.request_version, h.requestline = "HTTP/1.1", f"{method} {path} HTTP/1.1"
    h.client_address = ("127.0.0.1", 0)
    h.headers = Message()
    h.headers["Accept-Encoding"] = "identity"
    h.headers["Content-Type"] = "application/json"
    h.headers["Content-Length"] = str(len(raw))
    h.log_message = lambda *a, **k: None
    with mock.patch.object(dashboard.DashboardHandler, "resolve_clerk_id", lambda self, c: REAL_USER), \
         mock.patch.object(dashboard.DashboardHandler, "refuse_anonymous_write", lambda self, c: False), \
         mock.patch.object(dashboard, "db_pool", None):
        (h._do_GET if method == "GET" else h._do_POST)()
    out = h.wfile.getvalue().decode("latin-1")
    head, _, payload = out.partition("\r\n\r\n")
    return int(head.split()[1]), json.loads(payload or "{}")


class NoDatabase(unittest.TestCase):
    def test_profile_is_503_not_defaults(self):
        status, body = call("GET", f"/api/user/profile?clerk_id={REAL_USER}")
        self.assertEqual(status, 503, body)
        self.assertNotIn("onboarding_completed", body)
        self.assertTrue(body.get("unavailable"))

    def test_onboarding_is_503_not_a_crash_or_a_fake_success(self):
        status, body = call("POST", "/api/user/onboarding",
                            {"clerk_id": REAL_USER, "status": "Student", "completed": True})
        self.assertEqual(status, 503, body)
        self.assertNotIn("success", body)
        self.assertTrue(body.get("unavailable"))


class PoolRecovery(unittest.TestCase):
    def test_recovery_runs_the_boot_steps_once_a_pool_exists(self):
        calls = []
        fake_pool = object()

        def fake_init(retries=None, quiet=False, **_):
            calls.append(("init", quiet))
            dashboard.db_pool = fake_pool
            return fake_pool

        with mock.patch.object(dashboard, "db_pool", None), \
             mock.patch.object(dashboard, "init_pool", fake_init), \
             mock.patch.object(dashboard, "init_db_schema", lambda: calls.append("schema")), \
             mock.patch.object(dashboard, "start_feed_index", lambda: calls.append("feed_index")), \
             mock.patch.object(dashboard, "_safe_warm", lambda: calls.append("warm")):
            self.assertTrue(dashboard.recover_db_pool())
            # Already up: no second schema run.
            self.assertTrue(dashboard.recover_db_pool())
        self.assertEqual(calls, [("init", True), "schema", "feed_index", "warm"])

    def test_a_failed_attempt_reports_false_and_does_nothing_else(self):
        with mock.patch.object(dashboard, "db_pool", None), \
             mock.patch.object(dashboard, "init_pool", lambda **k: None), \
             mock.patch.object(dashboard, "init_db_schema", lambda: self.fail("schema without a pool")):
            self.assertFalse(dashboard.recover_db_pool())

    def test_run_server_starts_the_recovery_loop_when_boot_had_no_pool(self):
        src = inspect.getsource(dashboard.run_server)
        self.assertIn("_recover_db_pool_forever", src)


class HealthcheckProbesTheDatabase(unittest.TestCase):
    def test_image_and_compose_probe_healthz(self):
        dep = Path(dashboard.__file__).parent / "deployment"
        for name in ("Dockerfile", "docker-compose.yml"):
            text = (dep / name).read_text(encoding="utf-8")
            self.assertIn("localhost:8050/healthz", text, name)
            self.assertNotIn("curl -f http://localhost:8050/ ", text, name)


class ClientDoesNotRouteOnA503(unittest.TestCase):
    def test_profile_503_retries_instead_of_opening_the_wizard(self):
        html = dashboard.DASHBOARD_HTML_FILE.read_text(encoding="utf-8")
        start = html.index("var loadProfile = function(attempt)")
        block = html[start:start + 1500]
        self.assertIn("r.status === 503", block)
        self.assertIn("loadProfile((attempt || 0) + 1)", block)
        self.assertIn("if (!prof) return;", block)


if __name__ == "__main__":
    unittest.main()
