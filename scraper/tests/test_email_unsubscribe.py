"""Unsubscribe tokens: deterministic, scoped, and the DB state they set. No real email is touched."""
import os
import sys
import unittest
import uuid

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import email_unsubscribe as eu  # noqa: E402

try:
    import psycopg2
    _DSN = os.environ.get("DATABASE_URL", "postgresql://postgres@localhost/job_alerts")
    psycopg2.connect(_DSN, connect_timeout=3).close()
    _HAVE_DB = True
except Exception:
    _HAVE_DB = False


class Token(unittest.TestCase):
    def test_same_email_and_scope_always_verifies(self):
        t = eu.token("a@b.co", "campaign")
        self.assertTrue(eu.verify("a@b.co", "campaign", t))

    def test_case_and_whitespace_insensitive_on_the_email(self):
        t = eu.token("a@b.co", "campaign")
        self.assertTrue(eu.verify(" A@B.CO ", "campaign", t))

    def test_wrong_scope_does_not_verify(self):
        t = eu.token("a@b.co", "campaign")
        self.assertFalse(eu.verify("a@b.co", "digest", t))

    def test_wrong_email_does_not_verify(self):
        t = eu.token("a@b.co", "campaign")
        self.assertFalse(eu.verify("other@b.co", "campaign", t))

    def test_garbage_token_does_not_verify(self):
        self.assertFalse(eu.verify("a@b.co", "campaign", "not-a-real-token"))


class Headers(unittest.TestCase):
    def test_list_unsubscribe_headers_are_rfc8058_shaped(self):
        h = eu.mail_headers("https://jobs.guaqai.me", "a@b.co", "campaign")
        self.assertIn("https://jobs.guaqai.me/unsubscribe?", h["List-Unsubscribe"])
        self.assertIn("mailto:unsubscribe@guaqai.me", h["List-Unsubscribe"])
        self.assertEqual(h["List-Unsubscribe-Post"], "List-Unsubscribe=One-Click")

    def test_unsubscribe_url_carries_a_verifiable_token(self):
        url = eu.unsubscribe_url("https://jobs.guaqai.me", "a@b.co", "digest")
        import urllib.parse
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(url).query))
        self.assertTrue(eu.verify(q["email"], q["scope"], q["token"]))


@unittest.skipUnless(_HAVE_DB, "needs a reachable Postgres (DATABASE_URL)")
class DatabaseState(unittest.TestCase):
    def setUp(self):
        self.conn = psycopg2.connect(_DSN)
        self.email = f"unsub_{uuid.uuid4().hex[:10]}@x.test"

    def tearDown(self):
        with self.conn.cursor() as cur:
            cur.execute("DELETE FROM email_unsubscribes WHERE email = %s;", (self.email,))
        self.conn.commit()
        self.conn.close()

    def test_unsubscribe_is_scoped_not_global(self):
        with self.conn.cursor() as cur:
            self.assertFalse(eu.is_unsubscribed(cur, self.email, "campaign"))
            eu.unsubscribe(cur, self.email, "campaign")
        self.conn.commit()
        with self.conn.cursor() as cur:
            self.assertTrue(eu.is_unsubscribed(cur, self.email, "campaign"))
            self.assertFalse(eu.is_unsubscribed(cur, self.email, "digest"))

    def test_unsubscribing_twice_does_not_error(self):
        with self.conn.cursor() as cur:
            eu.unsubscribe(cur, self.email, "digest")
            eu.unsubscribe(cur, self.email, "digest")  # must not raise
        self.conn.commit()

    def test_resubscribe_undoes_an_unsubscribe(self):
        with self.conn.cursor() as cur:
            eu.unsubscribe(cur, self.email, "campaign")
        self.conn.commit()
        with self.conn.cursor() as cur:
            self.assertTrue(eu.is_unsubscribed(cur, self.email, "campaign"))
            eu.resubscribe(cur, self.email, "campaign")
        self.conn.commit()
        with self.conn.cursor() as cur:
            self.assertFalse(eu.is_unsubscribed(cur, self.email, "campaign"))

    def test_resubscribe_when_never_unsubscribed_does_not_error(self):
        with self.conn.cursor() as cur:
            eu.resubscribe(cur, self.email, "digest")  # must not raise


if __name__ == "__main__":
    unittest.main()
