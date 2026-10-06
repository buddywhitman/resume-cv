"""Axiom log shipping: off without a token, batched and dropped-on-failure when on. The HTTP
calls are mocked. Nothing is sent."""
import json
import logging
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import axiom_sink  # noqa: E402


class Disabled(unittest.TestCase):
    def test_install_is_a_noop_without_a_token(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertIsNone(axiom_sink.install("job_scraper_test_off"))


class Shipping(unittest.TestCase):
    def setUp(self):
        self.sent = []

        def fake_urlopen(req, timeout=None):
            self.sent.append((req.full_url, req.get_header("Authorization"), json.loads(req.data)))
            return mock.MagicMock(__enter__=lambda s: s, __exit__=lambda s, *a: False)

        self.patch = mock.patch("urllib.request.urlopen", side_effect=fake_urlopen)
        self.patch.start()
        self.handler = axiom_sink.AxiomHandler("xaat-test", "employed-server")
        self.logger = logging.getLogger("job_scraper_axiom_test")
        self.logger.setLevel(logging.INFO)
        self.logger.addHandler(self.handler)

    def tearDown(self):
        self.logger.removeHandler(self.handler)
        self.handler._stop.set()
        self.patch.stop()

    def test_records_are_batched_and_sent_to_the_dataset(self):
        self.logger.warning("feed served %s", "x")
        self.logger.info("second")
        self.handler.flush()
        self.assertEqual(len(self.sent), 1)
        url, auth, events = self.sent[0]
        self.assertTrue(url.endswith("/v1/datasets/employed-server/ingest"))
        self.assertEqual(auth, "Bearer xaat-test")
        self.assertEqual([e["message"] for e in events], ["feed served x", "second"])
        self.assertEqual(events[0]["level"], "WARNING")
        self.assertIn("_time", events[0])

    def test_failed_send_is_dropped_not_raised(self):
        with mock.patch("urllib.request.urlopen", side_effect=OSError("axiom down")), \
             mock.patch("time.sleep"):
            self.logger.error("boom")
            self.handler.flush()  # must not raise

    def test_full_batch_flushes_immediately(self):
        for i in range(axiom_sink.BATCH_MAX):
            self.logger.info("n%d", i)
        self.assertEqual(len(self.sent), 1)
        self.assertEqual(len(self.sent[0][2]), axiom_sink.BATCH_MAX)


if __name__ == "__main__":
    unittest.main()
