"""The new-account nudge: who gets it, how often, and what it says."""
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import activation_email as A
import apply_tracking

NOW = datetime(2026, 12, 23, 6, 0, tzinfo=timezone.utc)
DAY = timedelta(days=1)


class Due(unittest.TestCase):
    def test_first_nudge_after_three_quiet_days(self):
        self.assertFalse(A.due(0, None, None, NOW - 2 * DAY, NOW))
        self.assertTrue(A.due(0, None, None, NOW - 3 * DAY, NOW))

    def test_second_waits_ten_days_and_there_is_no_third(self):
        self.assertFalse(A.due(1, NOW - 9 * DAY, None, NOW - 20 * DAY, NOW))
        self.assertTrue(A.due(1, NOW - 10 * DAY, None, NOW - 20 * DAY, NOW))
        self.assertFalse(A.due(2, NOW - 40 * DAY, None, NOW - 40 * DAY, NOW))

    def test_not_on_top_of_a_digest(self):
        self.assertFalse(A.due(0, None, NOW - DAY, NOW - 5 * DAY, NOW))
        self.assertTrue(A.due(0, None, NOW - 4 * DAY, NOW - 5 * DAY, NOW))


class Letter(unittest.TestCase):
    def _letter(self, idle=5, age=9, new=0, last_any=None, dormant=0, tracker=None, last_dormant=None, kept=False):
        return A.letter(NOW, NOW - idle * DAY, NOW - age * DAY, new, last_any, dormant, tracker,
                        last_dormant, None, kept)

    def test_a_kept_role_that_is_still_open_comes_first_and_weekly(self):
        self.assertEqual(self._letter(kept=True), "tracker")
        self.assertEqual(self._letter(age=90, kept=True, tracker=NOW - 8 * DAY, last_any=NOW - 8 * DAY), "tracker")
        self.assertEqual(self._letter(age=90, idle=5, kept=True, tracker=NOW - 6 * DAY, last_any=NOW - 6 * DAY), "")

    def test_older_quiet_accounts_hear_twice_at_most(self):
        self.assertEqual(self._letter(idle=20, age=90), "dormant")
        self.assertEqual(self._letter(idle=10, age=90), "")
        self.assertEqual(self._letter(idle=60, age=90, dormant=2), "")
        self.assertEqual(self._letter(idle=30, age=90, dormant=1, last_dormant=NOW - 10 * DAY), "")

    def test_never_two_letters_within_four_days(self):
        self.assertEqual(self._letter(kept=True, last_any=NOW - 2 * DAY), "")


class Send(unittest.TestCase):
    ROLES = [{"id": 7, "title": "Data Analyst", "company": "Acme", "url": "https://acme.test/7"},
             {"id": 8, "title": "SRE", "company": "Beta", "url": "https://beta.test/8"}]

    def _conn(self, people):
        cur = mock.MagicMock()
        cur.__enter__.return_value = cur
        cur.fetchall.return_value = people
        conn = mock.MagicMock()
        conn.cursor.return_value = cur
        return conn, cur

    def test_sends_tracked_matches_once_and_records_it(self):
        conn, cur = self._conn([("u1", "a@example.com", 0, None, None, NOW - 5 * DAY, NOW - 9 * DAY, 0, None, None)])
        send = mock.MagicMock()
        with mock.patch.object(A.notification_prefs, "is_enabled", return_value=True), \
                mock.patch.object(A, "budget", return_value=5), mock.patch.object(A.analytics, "capture") as cap:
            report = A.run(conn, lambda c, n: self.ROLES, now=NOW, send=send, sleep=lambda s: None)
        self.assertEqual(report["sent"], 1)
        to, subject, text, body = send.call_args[0]
        self.assertEqual(to, "a@example.com")
        self.assertIn("Data Analyst at Acme", subject)
        self.assertIn("/go/7?s=activation_email", text)
        self.assertIn("List-Unsubscribe", send.call_args[1]["headers"])
        self.assertTrue(any("INSERT INTO activation_sends" in c[0][0] for c in cur.execute.call_args_list))
        cap.assert_called_once()

    def test_no_profile_or_no_budget_sends_nothing(self):
        person = [("u1", "a@example.com", 0, None, None, NOW - 5 * DAY, NOW - 9 * DAY, 0, None, None)]
        for feed, left, key in ((lambda c, n: [], 5, "no_matches"), (lambda c, n: self.ROLES, 0, "deferred")):
            conn, _ = self._conn(person)
            send = mock.MagicMock()
            with mock.patch.object(A.notification_prefs, "is_enabled", return_value=True), \
                    mock.patch.object(A, "budget", return_value=left):
                report = A.run(conn, feed, now=NOW, send=send, sleep=lambda s: None)
            self.assertEqual(report[key], 1)
            send.assert_not_called()

    def test_unreadable_resend_closes_the_gate(self):
        with mock.patch.object(A.reminder_email, "resend_sent_today", return_value=None):
            self.assertEqual(A.budget(NOW), 0)

    def test_the_surface_is_trackable_and_cron_runs_it(self):
        self.assertIn("activation_email", apply_tracking.SURFACES)
        cron = open(os.path.join(os.path.dirname(__file__), "..", "..", "ops", "edge-node", "crontab")).read()
        self.assertIn("/app/activation_email.py", cron)


if __name__ == "__main__":
    unittest.main()
