"""Digest cadence, rendering and the send loop, with fake feed and senders. No network."""
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import digest  # noqa: E402

NOW = datetime(2026, 10, 7, 12, 0, tzinfo=timezone.utc)


class Cadence(unittest.TestCase):
    def test_free_gets_fifteen_monthly_and_paid_gets_weekly(self):
        self.assertEqual(digest.rows_for("free"), 15)
        self.assertEqual(digest.cadence_for("pro"), "paid")
        self.assertEqual(digest.cadence_for("ultimate"), "paid")
        self.assertEqual(digest.cadence_for("free"), "free")

    def test_due_after_the_period_not_before(self):
        self.assertTrue(digest.is_due("free", None, NOW))
        self.assertFalse(digest.is_due("free", NOW - timedelta(days=29), NOW))
        self.assertTrue(digest.is_due("free", NOW - timedelta(days=30), NOW))
        self.assertFalse(digest.is_due("pro", NOW - timedelta(days=6), NOW))
        self.assertTrue(digest.is_due("ultimate", NOW - timedelta(days=7), NOW))


class Render(unittest.TestCase):
    ROLES = [{"title": "Backend <Eng>", "company": "Acme", "url": "https://x.test/1", "match": 91}]

    def test_paid_digest_is_titled_weekly_and_ranks_in_order(self):
        subject, text, body = digest.render(self.ROLES, "pro")
        self.assertIn("weekly", subject)
        self.assertIn("1. Backend <Eng> — Acme (91% match)", text)

    def test_free_digest_is_monthly_and_escapes_html(self):
        subject, text, body = digest.render(self.ROLES, "free")
        self.assertIn("monthly", subject)
        self.assertIn("Backend &lt;Eng&gt;", body)
        self.assertNotIn("<Eng>", body)

    def test_empty_digest_still_says_something(self):
        _, text, _ = digest.render([], "free")
        self.assertIn("No new roles", text)


class RunDue(unittest.TestCase):
    def _conn(self, last_sent=None):
        cur = mock.MagicMock()
        cur.fetchone.return_value = (last_sent,)
        conn = mock.MagicMock()
        conn.cursor.return_value.__enter__.return_value = cur
        return conn, cur

    def test_free_account_gets_fifteen_and_a_record(self):
        conn, cur = self._conn(last_sent=None)
        seen = []
        def feed(clerk, n):
            seen.append(n)
            return [{"title": f"r{i}", "company": "c", "url": "u"} for i in range(40)]
        rep = digest.run_due(conn, [{"clerk_id": "c1", "plan_tier": "free", "email": "a@b.co"}], feed,
                             now=NOW, send_email=lambda *a: None, send_telegram=None)
        self.assertEqual(seen, [15])
        self.assertEqual(rep["sent"], 1)
        inserts = [c for c in cur.execute.call_args_list if "INSERT INTO digest_sends" in str(c)]
        self.assertTrue(inserts)

    def test_recently_sent_account_is_skipped(self):
        conn, _ = self._conn(last_sent=NOW - timedelta(days=2))
        rep = digest.run_due(conn, [{"clerk_id": "c1", "plan_tier": "pro", "email": "a@b.co"}],
                             lambda c, n: [], now=NOW, send_email=lambda *a: None)
        self.assertEqual(rep["skipped"], 1)
        self.assertEqual(rep["sent"], 0)

    def test_a_failed_send_is_counted_and_not_recorded(self):
        conn, cur = self._conn(last_sent=None)
        def boom(*a):
            raise OSError("resend down")
        rep = digest.run_due(conn, [{"clerk_id": "c1", "plan_tier": "ultimate", "email": "a@b.co"}],
                             lambda c, n: [{"title": "t", "company": "c", "url": "u"}],
                             now=NOW, send_email=boom)
        self.assertEqual(rep["failed"], 1)
        self.assertFalse([c for c in cur.execute.call_args_list if "INSERT INTO digest_sends" in str(c)])


    def test_dry_run_counts_due_accounts_and_sends_nothing(self):
        conn, cur = self._conn(last_sent=None)
        called = []
        rep = digest.run_due(conn, [{"clerk_id": "c1", "plan_tier": "free", "email": "a@b.co"}],
                             lambda c, n: called.append(c) or [], now=NOW,
                             send_email=lambda *a: called.append(a), dry_run=True)
        self.assertEqual(rep["due"], 1)
        self.assertEqual(called, [])
        self.assertFalse([c for c in cur.execute.call_args_list if "INSERT INTO digest_sends" in str(c)])
        conn.commit.assert_not_called()


if __name__ == "__main__":
    unittest.main()
