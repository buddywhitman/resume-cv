"""Who just started hiring for a tool (adopters.py): gating, CSV, slugs, notes. No DB."""
import datetime
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import adopters  # noqa: E402

D1, D0 = datetime.date(2026, 12, 21), datetime.date(2026, 12, 7)
ROWS = [{"company": f"Co{i}", "mentions": 10 - i % 9, "open_roles": 50 + i, "first_seen": "2026-12-15"}
        for i in range(12)]
RES = {"tool": "snowflake", "as_of": D1.isoformat(), "since": D0.isoformat(), "rows": ROWS, "total": 12,
       "note": None, "country": None}


class FakeCur:
    def __init__(self, answers):
        self.answers = list(answers)
        self.last = None

    def execute(self, sql, *a):
        self.last = sql

    def fetchone(self):
        return self.answers.pop(0)

    def fetchall(self):
        return self.answers.pop(0)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FakeConn:
    def __init__(self, answers):
        self.cur = FakeCur(answers)

    def cursor(self):
        return self.cur


class Adopters(unittest.TestCase):
    def test_public_page_names_only_the_first_rows(self):
        page = adopters.render(RES, "https://jobs.guaqai.me", "hello@example.com")
        for r in ROWS[:adopters.PUBLIC_ROWS]:
            self.assertIn(r["company"], page["body"])
        for r in ROWS[adopters.PUBLIC_ROWS:]:
            self.assertNotIn(f">{r['company']}<", page["body"])   # not even hidden in the markup
        self.assertIn("7 more", page["body"])
        self.assertIn("mailto:hello@example.com", page["body"])
        self.assertEqual(page["canonical"], "https://jobs.guaqai.me/intel/adopters/snowflake")
        self.assertLessEqual(len(page["description"]), 160)

    def test_csv_has_every_row(self):
        text = adopters.to_csv(RES)
        self.assertEqual(text.count("\n"), len(ROWS) + 1)
        self.assertIn("Co11", text)

    def test_a_note_replaces_the_table(self):
        page = adopters.render({**RES, "rows": [], "total": 0, "note": "Not enough history yet."},
                               "https://x", "a@b.c")
        self.assertIn("Not enough history yet.", page["body"])
        self.assertTrue(page["thin"])
        self.assertFalse(adopters.render(RES, "https://x", "a@b.c")["thin"])
        self.assertNotIn("<table", page["body"])

    def test_slugs_round_trip_and_cover_every_tool(self):
        self.assertEqual(len(adopters.SLUG_TO_TOOL), len(adopters.TOOLS))
        for t in adopters.TOOLS:
            self.assertEqual(adopters.SLUG_TO_TOOL[adopters.slug(t)], t)
        self.assertIn("/intel/adopters/snowflake", adopters.urls())

    def test_no_history_and_unknown_vocabulary_return_notes(self):
        r = adopters.find(FakeConn([(D1,), (None,)]), "snowflake")
        self.assertEqual(r["note"], "Not enough history yet.")
        r = adopters.find(FakeConn([(D1,), (D0,), None]), "snowflake")
        self.assertIn("was not tagged anywhere before", r["note"])

    def test_rows_come_back_same_store_with_first_seen(self):
        conn = FakeConn([(D1,), (D0,), (1,), [("Acme", 4, 12, 2)], [("Acme", datetime.date(2026, 12, 16))]])
        with mock.patch("intel._new_board_companies", return_value=["NewBoard"]):
            r = adopters.find(conn, "snowflake")
        self.assertEqual(r["total"], 2)
        self.assertEqual(r["rows"], [{"company": "Acme", "mentions": 4, "open_roles": 12, "first_seen": "2026-12-16"}])

    def test_index_lists_every_tool(self):
        body = adopters.render_index("https://x")["body"]
        self.assertEqual(body.count('href="/intel/adopters/'), len(adopters.TOOLS))


if __name__ == "__main__":
    unittest.main()
