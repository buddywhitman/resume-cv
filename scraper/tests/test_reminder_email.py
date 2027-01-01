"""Reminder email: batching and rendering. No network, no DB."""
import os
import sys
import unittest
from unittest import mock
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import reminder_email as R  # noqa: E402

NOW = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)


class Render(unittest.TestCase):
    def test_escapes_and_counts_both_kinds(self):
        items = [{"id": 1, "title": "R&D <Lead>", "company": "A&B", "url": "https://x/1", "kind": "open", "days": 9},
                 {"id": 2, "title": "Dev", "company": "C", "url": "https://x/2", "kind": "followup", "days": 12}]
        subject, text, body = R.render(items, "a@b.co", "")
        self.assertIn("1 saved role still open", subject)
        self.assertIn("1 application to follow up", subject)
        self.assertIn("R&amp;D &lt;Lead&gt;", body)
        self.assertNotIn("<Lead>", body)
        self.assertIn("Turn off", text)


class Run(unittest.TestCase):
    def test_an_unanswered_open_is_asked_about_by_name(self):
        items = [{"id": 1, "title": "Analyst", "company": "Acme", "url": "https://x/1", "kind": "ask", "days": 4}]
        subject, text, _ = R.render(items, "a@b.co", "u1")
        self.assertEqual(subject, "Did you apply to Analyst at Acme?")
        self.assertIn("/go/1?s=reminder_email", text)

    def test_sends_half_the_room_in_batches_and_defers_the_rest(self):
        conn = mock.MagicMock()
        cur = conn.cursor.return_value.__enter__.return_value
        cur.fetchall.return_value = [(i, f"c{i}", f"u{i}@x.co", "free") for i in range(1, 6)]
        item = {"id": 1, "title": "T", "company": "Co", "url": "https://x", "kind": "open", "days": 9}
        pool, pauses = mock.Mock(left=6, **{"send.return_value": ("brevo", "id")}), []
        with mock.patch.object(R.notification_prefs, "may_email", return_value=True), mock.patch.object(R, "BATCH", 2), \
                mock.patch.object(R, "due_items", return_value={i: [item] for i in range(1, 6)}), \
                mock.patch.object(R.mail_budget, "history", return_value={}), mock.patch.object(R.notify_events, "sent"):
            rep = R.run(conn, NOW, pool=pool, sleep=pauses.append)
        self.assertEqual((rep["sent"], rep["deferred"]), (3, 2))
        self.assertEqual(pool.send.call_count, 3)
        self.assertIn(5, pauses)           # a pause between batches


if __name__ == "__main__":
    unittest.main()
