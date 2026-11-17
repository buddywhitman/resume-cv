"""Data export: collects the same tables account_deletion would have deleted, zips them,
and emails without raising when there's no API key (same no-op convention as the other mailers)."""
import json
import os
import sys
import unittest
import zipfile
from io import BytesIO

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import data_export  # noqa: E402


class _FakeCursor:
    """Returns one row for user_preferences, empty for every other table, matching whatever
    column names SELECT * would ask the real driver for."""
    def __init__(self):
        self.description = None
        self._rows = []

    def execute(self, sql, params=None):
        if "information_schema.tables" in sql:
            import account_deletion as ad
            names = (set(ad.BY_USER_ID) | set(ad.BY_CLERK_ID) | set(ad.REPORTS)
                     | {"support_tickets", "support_ticket_replies"})
            self.description = [type("Col", (), {"name": "table_name"})]
            self._rows = [(n,) for n in sorted(names)]
        elif "user_preferences" in sql:
            self.description = [type("Col", (), {"name": "user_id"}), type("Col", (), {"name": "track"})]
            self._rows = [(params[0], "swe")]
        elif "FROM users WHERE id" in sql:
            self.description = [type("Col", (), {"name": "email"}), type("Col", (), {"name": "name"}),
                                 type("Col", (), {"name": "resume_text"}), type("Col", (), {"name": "plan_tier"}),
                                 type("Col", (), {"name": "created_at"})]
            self._rows = [("a@b.co", "A", None, "free", None)]
        else:
            self.description = [type("Col", (), {"name": "id"})]
            self._rows = []

    def fetchall(self):
        return self._rows

    def fetchone(self):
        return self._rows[0] if self._rows else None


class Collect(unittest.TestCase):
    def test_collects_every_table_and_the_account_row(self):
        cur = _FakeCursor()
        data = data_export.collect(cur, 1, "clerk_1")
        self.assertEqual(data["user_preferences"], [{"user_id": 1, "track": "swe"}])
        self.assertEqual(data["account"]["email"], "a@b.co")
        for table in ("tracked_companies", "user_notices", "active_sessions"):
            self.assertIn(table, data)


class Zip(unittest.TestCase):
    def test_build_zip_round_trips_the_data(self):
        data = {"user_preferences": [{"a": 1}], "account": {"email": "a@b.co"}}
        blob = data_export.build_zip(data)
        with zipfile.ZipFile(BytesIO(blob)) as zf:
            names = zf.namelist()
            self.assertIn("user_preferences.json", names)
            self.assertEqual(json.loads(zf.read("account.json")), {"email": "a@b.co"})


class Send(unittest.TestCase):
    def test_no_api_key_is_a_no_op_not_a_failure(self):
        import email_alerts
        old = email_alerts.RESEND_API_KEY
        email_alerts.RESEND_API_KEY = ""
        try:
            self.assertEqual(data_export.send("a@b.co", b"zipbytes"), "")
        finally:
            email_alerts.RESEND_API_KEY = old

    def test_configured_sender_gets_the_attachment(self):
        calls = []
        def fake_sender(to, subject, text, html_body, attachments=None):
            calls.append((to, attachments))
            return "email_123"
        rid = data_export.send("a@b.co", b"zipbytes", sender=fake_sender)
        self.assertEqual(rid, "email_123")
        self.assertEqual(calls[0][0], "a@b.co")
        self.assertEqual(calls[0][1][0]["filename"], "my-data.zip")


if __name__ == "__main__":
    unittest.main()
