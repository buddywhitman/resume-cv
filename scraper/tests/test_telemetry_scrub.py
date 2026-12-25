"""telemetry._scrub / _scrub_log: credentials never leave the process in a Sentry event or log.

Pure functions, no Sentry connection needed.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import telemetry

KEY = "guaq_sk_AbCdEf123456_-xyz"


class TestScrubEvents(unittest.TestCase):
    def test_api_key_in_the_query_string_and_url_is_redacted(self):
        """`?api_key=` is a documented auth method; with send_default_pii it rode along
        in request.query_string on every /v1 error."""
        ev = {"request": {"query_string": f"api_key={KEY}&domain=tech",
                          "url": f"https://jobs.guaqai.me/v1/jobs?limit=5&api_key={KEY}"}}
        out = telemetry._scrub(ev, None)
        blob = repr(out)
        self.assertNotIn("AbCdEf123456", blob)
        self.assertIn("domain=tech", out["request"]["query_string"])
        self.assertIn("limit=5", out["request"]["url"])

    def test_token_and_key_params_are_redacted(self):
        ev = {"request": {"query_string": "token=s3cr3t&key=k3y&q=python"}}
        qs = telemetry._scrub(ev, None)["request"]["query_string"]
        self.assertNotIn("s3cr3t", qs)
        self.assertNotIn("k3y", qs)
        self.assertIn("q=python", qs)

    def test_headers_bodies_and_frame_locals_are_redacted(self):
        ev = {"request": {"headers": {"Authorization": f"Bearer {KEY}", "X-Api-Key": KEY,
                                      "Accept": "application/json"},
                          "data": {"resume_text": "my whole cv", "name": "A"}},
              "exception": {"values": [{"stacktrace": {"frames": [
                  {"vars": {"ADMIN_PASSWORD": "hunter2", "n": 3}}]}}]}}
        out = telemetry._scrub(ev, None)
        blob = repr(out)
        for secret in ("AbCdEf123456", "my whole cv", "hunter2"):
            self.assertNotIn(secret, blob)
        self.assertEqual(out["request"]["headers"]["Accept"], "application/json")
        self.assertEqual(out["request"]["data"]["name"], "A")

    def test_a_logged_password_in_a_breadcrumb_or_logentry_is_redacted(self):
        msg = "ADMIN_PASSWORD not set - generated a one-time admin password for this run: %s"
        ev = {"logentry": {"message": msg, "params": ["Zq9-pw"]},
              "breadcrumbs": {"values": [{"message": msg % "Zq9-pw"}]}}
        self.assertNotIn("Zq9-pw", repr(telemetry._scrub(ev, None)))

    def test_an_ordinary_event_passes_through(self):
        ev = {"message": "feed query took 3s", "tags": {"component": "dashboard"}}
        self.assertEqual(telemetry._scrub(dict(ev), None), ev)

    def test_client_disconnect_exceptions_are_dropped(self):
        ev = {"exception": {"values": [{"type": "BrokenPipeError", "value": "[Errno 32] Broken pipe"}]}}
        self.assertIsNone(telemetry._scrub(ev, {"exc_info": (BrokenPipeError, BrokenPipeError(), None)}))
        ev_reset = {"exception": {"values": [{"type": "ConnectionResetError", "value": "[Errno 104] Connection reset by peer"}]}}
        self.assertIsNone(telemetry._scrub(ev_reset, {"exc_info": (ConnectionResetError, ConnectionResetError(), None)}))


class TestScrubLogs(unittest.TestCase):
    def test_the_generated_admin_password_log_line_is_redacted(self):
        """dashboard.py logs a generated admin password at WARNING, and enable_logs ships
        WARNING+ to Sentry Logs, which never passes through before_send."""
        rec = {"body": "ADMIN_PASSWORD not set - generated a one-time admin password "
                       "for this run: Zq9-pw (set ADMIN_PASSWORD ...)",
               "attributes": {"sentry.message.template":
                              "ADMIN_PASSWORD not set - generated a one-time admin "
                              "password for this run: %s (set ...)",
                              "sentry.message.parameter.0": "Zq9-pw",
                              "logger.name": "job_scraper.dashboard"}}
        out = telemetry._scrub_log(rec, None)
        self.assertNotIn("Zq9-pw", repr(out))
        self.assertEqual(out["attributes"]["logger.name"], "job_scraper.dashboard")

    def test_a_url_with_a_key_in_a_log_line_is_redacted(self):
        out = telemetry._scrub_log({"body": f"v1 endpoint /v1/jobs?api_key={KEY} failed"}, None)
        self.assertNotIn("AbCdEf123456", out["body"])


class TestDefaults(unittest.TestCase):
    def test_pii_off_and_sampling_at_ten_percent_by_default(self):
        src = (Path(telemetry.__file__)).read_text(encoding="utf-8")
        self.assertIn('os.getenv("SENTRY_SEND_PII", "false")', src)
        self.assertIn('os.getenv("SENTRY_TRACES_SAMPLE_RATE", "0.1")', src)
        self.assertIn('os.getenv("SENTRY_PROFILE_SAMPLE_RATE", "0.1")', src)
        self.assertIn("before_send_log=_scrub_log", src)


class TestWatchlistsStayOut(unittest.TestCase):
    """A workspace request names what a fund is watching; that must not reach Sentry or Axiom."""

    def test_entities_leave_urls_and_harmless_parameters_stay(self):
        out = telemetry.redact_watchlist("GET /api/intel/series?entity=T:NVDA&days=90 HTTP/1.1")
        self.assertEqual(out, "GET /api/intel/series?days=90&[watchlist removed] HTTP/1.1")
        out = telemetry.redact_watchlist("/api/intel/batch?r=series%3Fentity%3DT%253ANVDA&r=news%3Fentity%3DAMD")
        self.assertNotIn("NVDA", out)
        self.assertNotIn("AMD", out)
        self.assertEqual(telemetry.redact_watchlist("https://x/#intel/compare?t.q=T:NVDA|T:AMD"), "https://x/#intel/compare")
        self.assertEqual(telemetry.redact_watchlist("/api/jobs?company=NVIDIA"), "/api/jobs?company=NVIDIA")

    def test_sentry_event_and_axiom_record(self):
        import axiom_sink
        ev = telemetry._scrub({"request": {"url": "https://x/api/intel/series", "query_string": "entity=T:NVDA&days=30"},
                               "breadcrumbs": {"values": [{"message": "/v1/intel/compare?entities=T:NVDA"}]}}, None)
        self.assertNotIn("NVDA", str(ev))
        self.assertNotIn("NVDA", axiom_sink.redact_text("GET /v1/intel/signals?entity=NVDA 200"))


class TestRouteNamesAndTransactions(unittest.TestCase):
    def test_ids_collapse_to_one_route(self):
        import telemetry
        self.assertEqual(telemetry.route_name("/api/support/tickets/42/reply"),
                         "/api/support/tickets/{id}/reply")
        self.assertEqual(telemetry.route_name("/api/jobs?limit=20&clerk_id=user_x"), "/api/jobs")
        self.assertEqual(telemetry.route_name("/api/user/user_3Id2EHD/profile"),
                         "/api/user/{id}/profile")

    def test_transaction_is_a_no_op_without_sentry(self):
        import telemetry
        with telemetry.transaction("GET", "/api/jobs") as tx:
            tx.set_status(200)


if __name__ == "__main__":
    unittest.main()
