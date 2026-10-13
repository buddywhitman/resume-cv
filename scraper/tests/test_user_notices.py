"""Account notices (referrals, support tickets, suspension and appeal) share the notifications
list with company alerts. These tests run against a real Postgres and clean up after
themselves. Without a reachable database they skip, the same as the other DB suites."""
import os
import sys
import unittest
import uuid

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

try:
    import psycopg2
    _DSN = os.environ.get("DATABASE_URL", "postgresql://postgres@localhost/job_alerts")
    psycopg2.connect(_DSN, connect_timeout=3).close()
    _HAVE_DB = True
except Exception:
    _HAVE_DB = False

import company_alerts  # noqa: E402


@unittest.skipUnless(_HAVE_DB, "needs a reachable Postgres (DATABASE_URL)")
class UserNotices(unittest.TestCase):
    def setUp(self):
        self.conn = psycopg2.connect(_DSN)
        self.clerk = "test_notice_" + uuid.uuid4().hex[:10]
        with self.conn.cursor() as cur:
            cur.execute(company_alerts.SCHEMA_SQL)
            cur.execute(company_alerts.NOTICES_SQL)
        self.conn.commit()

    def tearDown(self):
        with self.conn.cursor() as cur:
            cur.execute("DELETE FROM user_notices WHERE clerk_id = %s;", (self.clerk,))
            cur.execute("DELETE FROM company_alert_notifications WHERE clerk_id = %s;", (self.clerk,))
        self.conn.commit()
        self.conn.close()

    def _add(self, kind, title, action=""):
        with self.conn.cursor() as cur:
            company_alerts.add_notice(cur, self.clerk, kind, title, "body text", action)
        self.conn.commit()

    def test_notice_lists_with_kind_title_and_action(self):
        self._add("account", "Account suspended", action="appeal")
        rows = company_alerts.list_notifications(self.conn, self.clerk)
        self.assertEqual(len(rows), 1)
        self.assertTrue(rows[0]["id"].startswith("n:"))
        self.assertEqual((rows[0]["kind"], rows[0]["title"], rows[0]["action"]),
                         ("account", "Account suspended", "appeal"))

    def test_unread_count_covers_notices(self):
        self._add("referral", "Referral received")
        self._add("support", "Support ticket updated")
        self.assertEqual(company_alerts.unread_count(self.conn, self.clerk), 2)

    def test_mark_one_notice_by_key_leaves_the_rest_unread(self):
        self._add("referral", "Referral received")
        self._add("support", "Support ticket updated")
        first = company_alerts.list_notifications(self.conn, self.clerk)[0]
        company_alerts.mark_read(self.conn, self.clerk, first["id"])
        self.assertEqual(company_alerts.unread_count(self.conn, self.clerk), 1)

    def test_mark_all_clears_notices(self):
        self._add("referral", "Referral received")
        company_alerts.mark_read(self.conn, self.clerk, None)
        self.assertEqual(company_alerts.unread_count(self.conn, self.clerk), 0)

    def test_mark_read_is_scoped_to_the_owner(self):
        self._add("referral", "Referral received")
        notice = company_alerts.list_notifications(self.conn, self.clerk)[0]
        company_alerts.mark_read(self.conn, "someone_else", notice["id"])
        self.assertEqual(company_alerts.unread_count(self.conn, self.clerk), 1)


if __name__ == "__main__":
    unittest.main()
