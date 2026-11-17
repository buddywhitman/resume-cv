"""load_profile_preferences: the one place the stored profile is shaped for the client and the feed."""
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
class LoadProfilePreferences(unittest.TestCase):
    def setUp(self):
        self.conn = psycopg2.connect(_DSN)
        self.clerk = "test_pref_" + uuid.uuid4().hex[:10]
        with self.conn.cursor() as cur:
            cur.execute("INSERT INTO users (clerk_id, email, name) VALUES (%s, %s, 'P') RETURNING id;",
                        (self.clerk, self.clerk + "@x.test"))
            self.uid = cur.fetchone()[0]
            cur.execute("INSERT INTO user_preferences (user_id, status, categories, fields, onboarding_completed, "
                        "telegram_chat_id, telegram_enabled) VALUES (%s, 'Professional', %s, %s, TRUE, '42', TRUE);",
                        (self.uid, ["engineering/core_eng"], ["Software"]))
        self.conn.commit()

    def tearDown(self):
        with self.conn.cursor() as cur:
            cur.execute("DELETE FROM user_preferences WHERE user_id = %s;", (self.uid,))
            cur.execute("DELETE FROM users WHERE id = %s;", (self.uid,))
        self.conn.commit()
        self.conn.close()

    def test_returns_the_stored_profile_in_client_shape(self):
        with self.conn.cursor() as cur:
            out = dashboard.load_profile_preferences(cur, self.uid)
        self.assertTrue(out["onboarding_completed"])
        prefs = out["preferences"]
        self.assertEqual(prefs["categories"], ["engineering/core_eng"])
        self.assertEqual(prefs["fields"], ["Software"])
        self.assertEqual(prefs["status"], "Professional")
        self.assertEqual(prefs["telegram"], {"chat_id": "42", "enabled": True})
        self.assertEqual(prefs["exp"], [0, 3])

    def test_no_row_returns_none(self):
        with self.conn.cursor() as cur:
            cur.execute("DELETE FROM user_preferences WHERE user_id = %s;", (self.uid,))
            self.assertIsNone(dashboard.load_profile_preferences(cur, self.uid))


if __name__ == "__main__":
    unittest.main()
