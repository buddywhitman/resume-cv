"""Reminder email: budget gate, batching, once-a-week rule and rendering. No network, no DB."""
import os
import sys
import unittest
from unittest import mock
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import reminder_email as R  # noqa: E402

NOW = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)


def usage(n):
    return lambda: {"data": [{"created_at": "2026-12-06 08:00:00+00"}] * n}


class Budget(unittest.TestCase):
    def test_leaves_the_reserve_for_other_mail(self):
        self.assertEqual(R.budget(NOW, usage(10)), R.DAILY_CAP)
        self.assertEqual(R.budget(NOW, usage(40)), 5)   # 100 - 55 - 40
        self.assertEqual(R.budget(NOW, usage(60)), 0)

    def test_yesterdays_mail_is_not_counted(self):
        old = lambda: {"data": [{"created_at": "2026-12-05 23:59:00+00"}] * 99}  # noqa: E731
        self.assertEqual(R.budget(NOW, old), R.DAILY_CAP)

    def test_unreadable_usage_sends_nothing(self):
        def boom():
            raise OSError("down")
        self.assertEqual(R.budget(NOW, boom), 0)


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
    def test_sends_within_budget_in_batches_and_defers_the_rest(self):
        class Cur:
            def __init__(s): s.q = ""; s.n = 0
            def __enter__(s): return s
            def __exit__(s, *a): pass
            def execute(s, q, p=None): s.q = q
            def fetchall(s):
                if "FROM user_job_applications" in s.q:
                    return [(i, "saved", NOW - timedelta(days=9), i, "T", "Co", "https://x", True) for i in range(1, 6)]
                if "FROM users u" in s.q:
                    return [(i, f"c{i}", f"u{i}@x.co", "free", None) for i in range(1, 6)]
                return []
        class Conn:
            def cursor(s): return Cur()
            def commit(s): pass
        sent, pauses = [], []
        with mock.patch.object(R.notification_prefs, "is_enabled", return_value=True),                 mock.patch.object(R, "DAILY_CAP", 3), mock.patch.object(R, "BATCH", 2):
            rep = R.run(Conn(), NOW, fetch=usage(0), send=lambda *a, **k: sent.append(a[0]), sleep=pauses.append)
        self.assertEqual((rep["sent"], rep["deferred"]), (3, 2))
        self.assertEqual(len(sent), 3)
        self.assertIn(5, pauses)           # a pause between batches


if __name__ == "__main__":
    unittest.main()
