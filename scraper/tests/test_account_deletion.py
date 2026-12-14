"""Data and account deletion against a real Postgres. Skipped when no database is reachable."""
import os
import sys
import unittest
import uuid
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

try:
    import psycopg2
    _DSN = os.environ.get("DATABASE_URL", "postgresql://postgres@localhost/job_alerts")
    psycopg2.connect(_DSN, connect_timeout=3).close()
    _HAVE_DB = True
except Exception:
    _HAVE_DB = False

import account_deletion  # noqa: E402
import company_alerts  # noqa: E402


@unittest.skipUnless(_HAVE_DB, "needs a reachable Postgres (DATABASE_URL)")
class DeleteData(unittest.TestCase):
    def setUp(self):
        self.conn = psycopg2.connect(_DSN)
        self.clerk = "test_del_" + uuid.uuid4().hex[:10]
        with self.conn.cursor() as cur:
            cur.execute(company_alerts.NOTICES_SQL)
            cur.execute("INSERT INTO users (clerk_id, email, name, resume_text) VALUES (%s, %s, 'D', 'cv text') RETURNING id;",
                        (self.clerk, self.clerk + "@x.test"))
            self.uid = cur.fetchone()[0]
            cur.execute("INSERT INTO referral_payout_details (user_id, country, method, currency, upi_id) "
                        "VALUES (%s, 'IN', 'upi', 'INR', 'a@b');", (self.uid,))
            company_alerts.add_notice(cur, self.clerk, "account", "Hello", "body")
        self.conn.commit()

    def tearDown(self):
        with self.conn.cursor() as cur:
            cur.execute("DELETE FROM referral_payout_details WHERE user_id = %s;", (self.uid,))
            cur.execute("DELETE FROM user_notices WHERE clerk_id IN (%s, %s);", (self.clerk, f"deleted-{self.uid}"))
            cur.execute("DELETE FROM users WHERE id = %s;", (self.uid,))
        self.conn.commit()
        self.conn.close()

    def test_delete_data_removes_payout_and_notices_but_keeps_the_account(self):
        with self.conn.cursor() as cur:
            counts = account_deletion.delete_data(cur, self.uid, self.clerk)
            cur.execute("SELECT clerk_id, resume_text FROM users WHERE id = %s;", (self.uid,))
            clerk_now, resume = cur.fetchone()
            cur.execute("SELECT COUNT(*) FROM referral_payout_details WHERE user_id = %s;", (self.uid,))
            payout_left = cur.fetchone()[0]
        self.conn.commit()
        self.assertEqual(clerk_now, self.clerk)  # account kept
        self.assertIsNone(resume)
        self.assertEqual(payout_left, 0)
        self.assertGreaterEqual(counts["referral_payout_details"], 1)

    def test_tombstone_removes_identity_and_keeps_the_row(self):
        with self.conn.cursor() as cur:
            account_deletion.tombstone(cur, self.uid, self.clerk)
            cur.execute("SELECT clerk_id, email, name, plan_tier FROM users WHERE id = %s;", (self.uid,))
            row = cur.fetchone()
        self.conn.commit()
        self.assertEqual(row[0], f"deleted-{self.uid}")
        self.assertIsNone(row[1])
        self.assertEqual((row[2], row[3]), ("Deleted account", "free"))


class TombstoneBlanksEveryEmail(unittest.TestCase):
    def test_verified_email_is_cleared_with_email(self):
        # users.verified_email (written by the Clerk webhook) used to survive deletion.
        class Cur:
            def __init__(self): self.sql = []
            def execute(self, q, *a): self.sql.append(q)
            def fetchall(self): return []
            def fetchone(self): return None
            rowcount = 0
        cur = Cur()
        account_deletion.tombstone(cur, 1, "user_x")
        update = [q for q in cur.sql if "name = 'Deleted account'" in q][0]
        self.assertIn("email = NULL", update)
        self.assertIn("verified_email = NULL", update)


class ClerkDelete(unittest.TestCase):
    def test_no_key_means_no_call_and_false(self):
        with mock.patch("urllib.request.urlopen") as op:
            self.assertFalse(account_deletion.delete_clerk_user("user_x", secret_key=""))
            op.assert_not_called()

    def test_refuses_non_clerk_ids_without_calling(self):
        with mock.patch("urllib.request.urlopen") as op:
            self.assertFalse(account_deletion.delete_clerk_user("deleted-12", secret_key="sk_test"))
            op.assert_not_called()


if __name__ == "__main__":
    unittest.main()
