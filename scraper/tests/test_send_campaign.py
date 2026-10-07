"""Campaign recipient selection: real accounts only, no test or synthetic identities."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

try:
    import psycopg2
    _DSN = os.environ.get("DATABASE_URL", "postgresql://postgres@localhost/job_alerts")
    psycopg2.connect(_DSN, connect_timeout=3).close()
    _HAVE_DB = True
except Exception:
    _HAVE_DB = False

import send_campaign  # noqa: E402


@unittest.skipUnless(_HAVE_DB, "needs a reachable Postgres (DATABASE_URL)")
class Recipients(unittest.TestCase):
    def setUp(self):
        self.conn = psycopg2.connect(_DSN)
        self.real = "realuser_send_check"
        self.test_clerk = "t_e2e_sendcamp"
        self.test_email_acct = "test_send_fake"
        with self.conn.cursor() as cur:
            cur.execute("DELETE FROM users WHERE clerk_id IN (%s, %s, %s, 'dev_admin_fixture');",
                        (self.real, self.test_clerk, self.test_email_acct))
            cur.execute("INSERT INTO users (clerk_id, email, name) VALUES (%s, 'real.person@gmail.com', 'R');",
                        (self.real,))
            cur.execute("INSERT INTO users (clerk_id, email, name) VALUES (%s, 'anything@gmail.com', 'T');",
                        (self.test_clerk,))
            cur.execute("INSERT INTO users (clerk_id, email, name) VALUES (%s, 'someone@x.test', 'E');",
                        (self.test_email_acct,))
        self.conn.commit()

    def tearDown(self):
        with self.conn.cursor() as cur:
            cur.execute("DELETE FROM users WHERE clerk_id IN (%s, %s, %s);",
                        (self.real, self.test_clerk, self.test_email_acct))
        self.conn.commit()
        self.conn.close()

    def test_real_account_is_included(self):
        out = {r["clerk_id"] for r in send_campaign.recipients(self.conn)}
        self.assertIn(self.real, out)

    def test_test_prefixed_clerk_id_is_excluded(self):
        out = {r["clerk_id"] for r in send_campaign.recipients(self.conn)}
        self.assertNotIn(self.test_clerk, out)

    def test_test_domain_email_is_excluded(self):
        out = {r["clerk_id"] for r in send_campaign.recipients(self.conn)}
        self.assertNotIn(self.test_email_acct, out)


if __name__ == "__main__":
    unittest.main()
