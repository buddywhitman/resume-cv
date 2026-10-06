"""The digest's feed adapter: a user without a finished profile gets nothing, never a blank ranking."""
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

import dashboard  # noqa: E402


@unittest.skipUnless(_HAVE_DB, "needs a reachable Postgres (DATABASE_URL)")
class DigestFeedFor(unittest.TestCase):
    def setUp(self):
        self.conn = psycopg2.connect(_DSN)
        self.clerk = "test_dfeed_" + uuid.uuid4().hex[:10]
        with self.conn.cursor() as cur:
            cur.execute("INSERT INTO users (clerk_id, email, name) VALUES (%s, %s, 'D') RETURNING id;",
                        (self.clerk, self.clerk + "@x.test"))
            self.uid = cur.fetchone()[0]
        self.conn.commit()

    def tearDown(self):
        with self.conn.cursor() as cur:
            cur.execute("DELETE FROM user_preferences WHERE user_id = %s;", (self.uid,))
            cur.execute("DELETE FROM users WHERE id = %s;", (self.uid,))
        self.conn.commit()
        self.conn.close()

    def test_no_profile_means_no_digest_roles(self):
        with self.conn.cursor() as cur:
            self.assertEqual(dashboard.digest_feed_for(cur, self.clerk, 15), [])

    def test_unfinished_onboarding_means_no_digest_roles(self):
        with self.conn.cursor() as cur:
            cur.execute("INSERT INTO user_preferences (user_id, onboarding_completed) VALUES (%s, FALSE);", (self.uid,))
        self.conn.commit()
        with self.conn.cursor() as cur:
            self.assertEqual(dashboard.digest_feed_for(cur, self.clerk, 15), [])


if __name__ == "__main__":
    unittest.main()
