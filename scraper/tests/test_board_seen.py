"""A complete read of a board writes one row (docs/database.md, "A read writes one row"): what it lists stays as it is, what it
dropped closes, what it lists again reopens, and jobs_now still says when each role was last seen. Needs Postgres."""
import ast
import datetime as dt
import glob
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from db_ready import dsn  # noqa: E402

DSN = dsn()
UTC = dt.timezone.utc


@unittest.skipUnless(DSN, "needs DATABASE_URL")
class Board(unittest.TestCase):
    T = "seen-test-board"

    @classmethod
    def setUpClass(cls):
        import scraper
        cls.db = scraper.DB(DSN)

    def setUp(self):
        self.tearDown()
        self.old = dt.datetime.now(UTC) - dt.timedelta(days=3)
        with self.db.conn.cursor() as cur:
            for fp, live in (("a", True), ("b", True), ("gone", True), ("back", False)):
                cur.execute("INSERT INTO jobs (fingerprint, target_id, company, title, url, is_active, last_seen_at, closed_at, closed_reason)"
                            " VALUES (%s, %s, 'Seen Test', %s, %s, %s, %s, %s, %s)",
                            ("seen-" + fp, self.T, "Role " + fp, "https://x.test/" + fp, live, self.old,
                             None if live else self.old, None if live else "board_diff"))

    def tearDown(self):
        with self.db.conn.cursor() as cur:
            cur.execute("DELETE FROM jobs WHERE target_id = %s", (self.T,))
            cur.execute("DELETE FROM board_seen WHERE target_id = %s", (self.T,))

    def rows(self, view="jobs_now"):
        with self.db.conn.cursor() as cur:
            cur.execute(f"SELECT substr(fingerprint, 6), is_active, last_seen_at, closed_reason FROM {view} WHERE target_id = %s", (self.T,))
            return {r[0]: r[1:] for r in cur.fetchall()}

    def versions(self):
        with self.db.conn.cursor() as cur:
            cur.execute("SELECT substr(fingerprint, 6), xmin::text FROM jobs WHERE target_id = %s", (self.T,))
            return dict(cur.fetchall())

    def test_a_complete_read_closes_reopens_and_confirms(self):
        before, start = self.versions(), dt.datetime.now(UTC)
        self.assertEqual(self.db.confirm_board(self.T, ["seen-a", "seen-b", "seen-back"], start), 1)
        now, after = self.rows(), self.versions()
        self.assertEqual({k: v[0] for k, v in now.items()}, {"a": True, "b": True, "back": True, "gone": False})
        self.assertEqual(now["gone"][2], "board_diff")
        self.assertIsNone(now["back"][2])
        for k in ("a", "b", "back"):
            self.assertGreaterEqual(now[k][1], start)
        self.assertEqual((after["a"], after["b"]), (before["a"], before["b"]))        # not one byte of them was written

    def test_a_role_that_closes_keeps_the_last_time_it_was_seen(self):
        self.db.confirm_board(self.T, ["seen-a", "seen-b", "seen-gone"], dt.datetime.now(UTC))
        seen = self.rows()["gone"][1]
        self.db.confirm_board(self.T, ["seen-a", "seen-b"], dt.datetime.now(UTC))
        self.assertEqual(self.rows()["gone"][:2], (False, seen))
        with self.db.conn.cursor() as cur:                                      # and so does one closed by anything else
            cur.execute("UPDATE jobs SET is_active = FALSE, closed_reason = 'liveness' WHERE fingerprint = 'seen-a'")
        self.assertGreaterEqual(self.rows("jobs")["a"][1], seen)

    def test_what_this_read_just_inserted_is_not_closed(self):
        start = dt.datetime.now(UTC) - dt.timedelta(minutes=1)
        with self.db.conn.cursor() as cur:
            cur.execute("UPDATE jobs SET last_seen_at = NOW() WHERE fingerprint = 'seen-gone'")
        self.assertEqual(self.db.confirm_board(self.T, ["seen-a", "seen-b"], start), 0)

    def test_an_empty_list_changes_nothing(self):
        self.assertEqual(self.db.confirm_board(self.T, [], dt.datetime.now(UTC)), 0)
        self.assertEqual({k: v[0] for k, v in self.rows().items()}, {"a": True, "b": True, "gone": True, "back": False})

    def test_a_failure_half_way_leaves_everything_as_it_was(self):
        with self.db.conn.cursor() as cur:
            cur.execute("ALTER TABLE board_seen ADD CONSTRAINT seen_test_fail CHECK (target_id <> 'seen-test-board')")
        try:
            self.assertEqual(self.db.confirm_board(self.T, ["seen-a"], dt.datetime.now(UTC)), 0)
            self.assertTrue(self.db.refresh_failed)
        finally:
            with self.db.conn.cursor() as cur:
                cur.execute("ALTER TABLE board_seen DROP CONSTRAINT seen_test_fail")
        self.assertTrue(self.rows()["gone"][0])
        self.assertTrue(self.db.conn.autocommit)

    def test_a_partial_read_stamps_a_row_once_in_ten_hours(self):
        self.assertEqual(self.db.touch_seen(self.T, ["seen-a", "seen-back"]), 2)
        self.assertEqual(self.db.touch_seen(self.T, ["seen-a", "seen-back"]), 0)
        self.assertTrue(self.rows()["gone"][0])


class Readers(unittest.TestCase):
    def test_every_query_about_when_a_role_was_seen_reads_the_view(self):
        """`jobs.last_seen_at` alone looks weeks old on a board that never changes: such a query would call its
        roles stale and hide or close them."""
        root, bad = os.path.join(HERE, ".."), []
        reads = re.compile(r"(?<!DELETE )\b(?:FROM|JOIN)\s+jobs\b(?!_)")
        for path in glob.glob(root + "/*.py") + glob.glob(root + "/scripts/*/*.py"):
            src = open(path, encoding="utf-8").read()
            if "last_seen_at" not in src or path.endswith(("/scraper.py", "/db_schema.py")):
                continue
            lines = src.split("\n")
            for node in ast.walk(ast.parse(src)):
                if isinstance(node, (ast.Constant, ast.JoinedStr)):
                    text = "\n".join(lines[node.lineno - 1:node.end_lineno]) if isinstance(node, ast.JoinedStr) else node.value
                    if isinstance(text, str) and len(text) < 20000 and "last_seen_at" in text and reads.search(text):
                        bad.append(f"{os.path.basename(path)}:{node.lineno}")
        self.assertEqual(bad, [])

    def test_queries_put_together_from_parts_too(self):
        read = lambda f: open(os.path.join(HERE, "..", f), encoding="utf-8").read()
        self.assertNotIn("{_SELECT} FROM jobs j", read("public_api.py"))
        self.assertNotIn("{_COLS} FROM jobs WHERE", read("lm_company.py") + read("instant_feed.py"))
        self.assertNotRegex(read("dashboard.py"), r"FROM jobs\s+\{(?:where_clause|stage_where)\}")


if __name__ == "__main__":
    unittest.main()
