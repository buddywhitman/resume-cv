"""An Apply click waits at most a moment for the employer's site, and a crawler following the link waits for nothing."""
import os
import sys
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
os.environ.setdefault("SKIP_DB_POOL", "true")

import dashboard as d


class Cursor:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def execute(self, *a):
        pass

    def fetchone(self):
        # active, not seen lately, not checked lately: the case that asks the employer
        return ("https://example.com/job/1", "Acme", "Engineer", True, None, False, False, False)


class Conn:
    def cursor(self):
        return Cursor()

    def commit(self):
        pass

    rollback = commit


class ClickWait(unittest.TestCase):
    def setUp(self):
        self.stored = []
        pool = mock.Mock(getconn=Conn)
        self.enterContext(mock.patch.object(d, "db_pool", pool))
        self.enterContext(mock.patch.object(d, "LIVE_CHECK_ENABLED", True))

    def gate(self, answer, after, **kw):
        def check(url, *a):
            time.sleep(after)
            return {"state": answer}

        def store(conn, job_id, res):
            self.stored.append(res["state"])
            return res["state"] == "closed"
        with mock.patch.object(d.liveness, "check_now", side_effect=check) as asked, \
                mock.patch.object(d.liveness, "record_click_check", side_effect=store):
            t0 = time.time()
            out = d.job_liveness_gate(Conn(), 1, **kw)
            took = time.time() - t0
            time.sleep(max(0.0, after - took) + 0.2)
            return out, took, asked.called

    def test_a_role_the_employer_has_closed_is_caught(self):
        out, _took, _ = self.gate("closed", 0.05)
        self.assertEqual((out["state"], out["checked"], out["company"]), ("closed", True, "Acme"))

    def test_a_slow_site_does_not_hold_the_person_and_its_answer_is_kept(self):
        out, took, _ = self.gate("closed", 0.6, wait_s=0.2)
        self.assertLess(took, 0.45)
        self.assertEqual(out["state"], "unknown")           # they go through
        self.assertEqual(self.stored, ["closed"])           # and the next visitor is told

    def test_a_crawler_asks_nobody(self):
        out, took, asked = self.gate("closed", 0.3, wait_s=0)
        self.assertEqual((out["state"], asked), ("open", False))
        self.assertLess(took, 0.1)

    def test_a_role_seen_this_morning_is_rechecked_for_a_person_only(self):
        seen = ("https://example.com/job/1", "Acme", "Engineer", True, None, True, False, False)
        with mock.patch.object(Cursor, "fetchone", lambda self: seen), mock.patch.object(d, "_check_later") as later:
            d.job_liveness_gate(Conn(), 1, 0)
            later.assert_not_called()
            d.job_liveness_gate(Conn(), 1)
            later.assert_called_once()

    def test_only_a_followed_link_has_the_employer_asked(self):
        """Bots that give no name sent about 2,000 requests a day to /go/ (2 Jan 2027)."""
        browser = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/143.0 Safari/537.36"
        for headers, signed, wait in (({"User-Agent": browser}, False, 0), ({"User-Agent": browser}, True, d.CLICK_WAIT_S),
                                      ({"User-Agent": browser, "Sec-Fetch-Mode": "navigate"}, False, d.CLICK_WAIT_S),
                                      ({"User-Agent": "GPTBot/1.1", "Sec-Fetch-Mode": "navigate"}, False, 0)):
            h = mock.Mock(headers=headers)
            with mock.patch.object(d, "job_liveness_gate", return_value={"state": "closed"}) as gate, \
                    mock.patch.object(d.apply_tracking, "verify", return_value=signed):
                d.DashboardHandler._handle_go(h, "7", {})
            self.assertEqual(gate.call_args.args[2], wait, (headers, signed))
            self.assertEqual(h.send_html.call_args.args[1], 410)

    def test_when_every_slot_is_taken_the_person_still_goes_through(self):
        full = mock.Mock(acquire=mock.Mock(return_value=False))
        with mock.patch.object(d, "_ask_slots", full):
            out, took, asked = self.gate("closed", 0.0)
        self.assertEqual((out["state"], asked), ("unknown", False))


if __name__ == "__main__":
    unittest.main()
