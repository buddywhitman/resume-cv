"""Gmail tracker (gmail_tracker.py): what is asked for, what is kept, and when a stage moves. No network."""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import account_deletion  # noqa: E402
import gmail_tracker as G  # noqa: E402

ENV = {"GMAIL_TRACKER": "1", "CLERK_SECRET_KEY": "sk_test"}


class Classify(unittest.TestCase):
    def test_stages(self):
        for text, stage in (
                ("Thank you for applying to Acme", "applied"),
                ("We have received your application", "applied"),
                ("Your coding challenge from Acme", "oa"),
                ("Invitation to interview", "technical_interview"),
                ("Unfortunately we will not be moving forward with your application", "rejected"),
                ("Thank you for your application. We decided to proceed with other candidates", "rejected"),
                ("We are pleased to offer you the role", "offer"),
                ("Our December newsletter", None)):
            self.assertEqual(G.classify(text, ""), stage, text)

    def test_employer_name(self):
        self.assertEqual(G.company_of("no-reply@us.greenhouse-mail.io", "Thank you for applying to Acme Robotics!"),
                         "Acme Robotics")
        self.assertEqual(G.company_of('"Globex Hiring Team" <no-reply@hire.lever.co>', "An update"), "Globex")
        self.assertEqual(G.company_of("initech@myworkday.com", "An update"), "initech")
        self.assertEqual(G.company_of("no-reply@greenhouse.io", "An update"), "")


class Matching(unittest.TestCase):
    APPS = [(1, "Acme Inc.", "Backend Engineer", "applied"), (2, "Globex", "Analyst", "applied"),
            (3, "Globex", "Designer", "applied")]

    def test_only_an_unambiguous_role_matches(self):
        self.assertEqual(G.match("Acme", "hello", self.APPS), 1)
        self.assertIsNone(G.match("Globex", "An update", self.APPS))
        self.assertEqual(G.match("Globex", "Your Designer application", self.APPS), 3)
        self.assertIsNone(G.match("Umbrella", "", self.APPS))

    def test_a_stage_never_moves_backwards(self):
        self.assertTrue(G.moves_forward("applied", "oa"))
        self.assertTrue(G.moves_forward("onsite", "rejected"))
        self.assertFalse(G.moves_forward("technical_interview", "applied"))
        self.assertFalse(G.moves_forward("offer", "rejected"))
        self.assertFalse(G.moves_forward("rejected", "oa"))


class Privacy(unittest.TestCase):
    def test_only_application_systems_are_searched(self):
        self.assertIn("from:greenhouse.io", G.QUERY)
        self.assertIn("newer_than:60d", G.QUERY)
        for token in G.QUERY.split(" ", 1)[1].strip("{}").split():
            self.assertTrue(token.startswith("from:"), token)

    def test_nothing_from_the_message_text_is_stored(self):
        columns = G.SCHEMA_SQL.lower()
        for word in ("subject", "snippet", "preview", "sender", "body"):
            self.assertNotIn(word, columns)

    def test_account_deletion_covers_it(self):
        self.assertIn("gmail_links", account_deletion.BY_CLERK_ID)
        self.assertIn("gmail_updates", account_deletion.BY_CLERK_ID)


@mock.patch.dict(os.environ, ENV)
class Access(unittest.TestCase):
    def test_off_unless_switched_on(self):
        with mock.patch.dict(os.environ, {"GMAIL_TRACKER": ""}):
            self.assertFalse(G.enabled())
        self.assertTrue(G.enabled())

    def test_only_a_token_that_carries_the_gmail_scope_is_used(self):
        for scopes, want in ((["openid", "email"], None), ([G.SCOPE], "tok")):
            with mock.patch.object(G.clerk_oauth, "_clerk_get", return_value=[{"token": "tok", "scopes": scopes}]):
                self.assertEqual(G._clerk_token("user_1"), want)

    def test_nothing_is_recorded_without_access(self):
        cur = mock.Mock()
        self.assertFalse(G.connect(cur, "user_1", token_for=lambda c: None))
        cur.execute.assert_not_called()

    def test_no_token_is_stored(self):
        self.assertNotIn("refresh_token TEXT", G.SCHEMA_SQL)


if __name__ == "__main__":
    unittest.main()
