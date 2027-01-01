"""Axiom log shipping: structured events, redaction, batching, and never blocking a request.
The HTTP calls are mocked. Nothing is sent."""
import json
import logging
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import axiom_sink  # noqa: E402


def _ok():
    cm = mock.MagicMock()
    cm.__enter__.return_value = cm
    cm.__exit__.return_value = False
    return cm


class Disabled(unittest.TestCase):
    def test_install_is_a_noop_without_a_token(self):
        with mock.patch.dict(os.environ, {}, clear=True), mock.patch.object(axiom_sink, "_HANDLER", None):
            self.assertIsNone(axiom_sink.install())


class Shipping(unittest.TestCase):
    def setUp(self):
        self.sent = []

        def fake_urlopen(req, timeout=None):
            self.sent.append((req.full_url, req.get_header("Authorization"), json.loads(req.data)))
            return _ok()

        self.patch = mock.patch("urllib.request.urlopen", side_effect=fake_urlopen)
        self.patch.start()
        self.handler = axiom_sink.AxiomHandler("xaat-test", "employed-server")
        self.logger = logging.getLogger("job_scraper_axiom_test")
        self.logger.setLevel(logging.INFO)
        self.logger.propagate = False
        self.logger.addHandler(self.handler)

    def tearDown(self):
        self.logger.removeHandler(self.handler)
        self.handler._stop.set()
        self.handler._wake.set()
        self.patch.stop()

    def _events(self):
        self.handler.flush()
        return [e for _, _, batch in self.sent for e in batch]

    def test_log_records_become_structured_events(self):
        self.logger.warning("feed served %s", "x")
        ev = self._events()[0]
        self.assertEqual(ev["kind"], "log")
        self.assertEqual(ev["level"], "WARNING")
        self.assertEqual(ev["message"], "feed served x")
        self.assertEqual(ev["logger"], "job_scraper_axiom_test")
        self.assertIn("_time", ev)
        self.assertEqual(ev["service"], axiom_sink.SERVICE)
        self.assertIn("func", ev)
        self.assertIn("line", ev)

    def test_extra_fields_become_top_level_keys(self):
        self.logger.info("billing", extra={"plan_tier": "pro", "Clerk Id": "user_1"})
        ev = self._events()[0]
        self.assertEqual(ev["plan_tier"], "pro")
        self.assertEqual(ev["clerk_id"], "user_1")  # field names are snake_cased

    def test_secret_fields_and_text_are_redacted(self):
        self.logger.info("call with Bearer eyJabcdefgh.ijklmnopq.rstuvwxyz and guaq_sk_abc123 for a@b.com",
                         extra={"api_key": "guaq_sk_zzz", "note": "mail a@b.com"})
        ev = self._events()[0]
        self.assertNotIn("abc123", ev["message"])
        self.assertNotIn("eyJabcdefgh", ev["message"])
        self.assertNotIn("a@b.com", ev["message"])
        self.assertEqual(ev["api_key"], "[redacted]")
        self.assertNotIn("a@b.com", ev["note"])

    def test_exceptions_carry_type_message_and_traceback(self):
        try:
            raise ValueError("bad thing")
        except ValueError:
            self.logger.exception("failed")
        ev = self._events()[0]
        self.assertEqual(ev["exc_type"], "ValueError")
        self.assertEqual(ev["exc_message"], "bad thing")
        self.assertIn("ValueError", ev["traceback"])

    def test_send_event_is_mirrored_as_an_event_kind(self):
        with mock.patch.object(axiom_sink, "_HANDLER", self.handler):
            axiom_sink.send_event("event", {"event": "feed_served", "distinct_id": "user_1",
                                            "match_total": 42, "api_key": "x"})
        ev = [e for e in self._events() if e["kind"] == "event"][0]
        self.assertEqual(ev["event"], "feed_served")
        self.assertEqual(ev["match_total"], 42)
        self.assertEqual(ev["api_key"], "[redacted]")

    def test_send_event_is_silent_when_axiom_is_off(self):
        with mock.patch.object(axiom_sink, "_HANDLER", None):
            axiom_sink.send_event("event", {"event": "x"})  # must not raise

    def test_full_batch_is_sent_by_the_background_thread(self):
        for i in range(axiom_sink.BATCH_MAX):
            self.logger.info("n%d", i)
        self.handler._wake.set()
        for _ in range(100):
            if self.sent:
                break
            import time
            time.sleep(0.05)
        self.assertTrue(self.sent)
        self.assertEqual(len(self.sent[0][2]), axiom_sink.BATCH_MAX)

    def test_a_shell_script_can_send_one_event(self):
        """maintenance.sh reports its steps this way. The process must not end before the event is sent."""
        import http.server
        import subprocess
        import threading
        import time
        got = []

        class H(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                time.sleep(0.5)
                got.extend(json.loads(body))
                self.send_response(200)
                self.end_headers()

            def log_message(self, *a):
                pass

        srv = http.server.HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        root = os.path.dirname(os.path.abspath(axiom_sink.__file__))
        run = (f"import sys; sys.path.insert(0, {root!r}); import axiom_sink as a; "
               f"a.AXIOM_URL = 'http://127.0.0.1:{srv.server_port}/{{dataset}}'; "
               "a.AxiomHandler.__init__.__defaults__ = (a.AXIOM_URL,); "
               "sys.exit(a.main(['maintenance_step', 'step=retag', 'rc=0', 'failed=x(rc=1) y']))")
        env = {**os.environ, "AXIOM_TOKEN": "t", "AXIOM_SERVICE": "employed-worker"}
        self.assertEqual(subprocess.run([sys.executable, "-c", run], env=env, timeout=30).returncode, 0)
        self.assertEqual([(e["event"], e["step"], e["rc"], e["failed"], e["service"]) for e in got],
                         [("maintenance_step", "retag", 0, "x(rc=1) y", "employed-worker")])
        self.assertEqual(axiom_sink.main([]), 2)
        self.assertEqual(axiom_sink.main(["x", "no-value"]), 2)

    def test_failed_send_is_dropped_not_raised(self):
        with mock.patch("urllib.request.urlopen", side_effect=OSError("axiom down")), \
             mock.patch("time.sleep"):
            self.logger.error("boom")
            self.handler.flush()  # must not raise

    def test_buffer_is_bounded_while_axiom_is_unreachable(self):
        with mock.patch.object(axiom_sink, "BUF_MAX", 400), mock.patch.object(self.handler._wake, "set"):
            for i in range(1000):
                self.handler.enqueue({"i": i})
        self.assertLessEqual(len(self.handler._buf), 400)
        self.assertGreater(self.handler.dropped, 0)
        self.assertEqual(self.handler._buf[-1], {"i": 999})   # newest kept, oldest dropped
        with self.handler._lock:   # or this handler's thread ships them into the next test
            self.handler._buf.clear()


if __name__ == "__main__":
    unittest.main()
