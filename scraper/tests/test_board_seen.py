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

    def reread(self, stored, board_says, scope="us", guessed=False):
        """A role stored with `stored` as its place, read again from a board whose text is `board_says`, twice.
        What the row holds, and whether the second read wrote it again."""
        import scraper
        job = scraper.JobPosting(target_id=self.T, company="Seen Test", title="Warehouse Operative", url="https://x.test/place", location=board_says, job_id="p1")
        self.tearDown()
        self.db.insert_many([job])
        with self.db.conn.cursor() as cur:
            cur.execute("UPDATE jobs SET location = %s, location_scope = %s, location_scopes = %s, last_seen_at = NOW(), inferred_signals = "
                        "COALESCE(inferred_signals, '{}') || %s::text[] WHERE target_id = %s AND title = 'Warehouse Operative'",
                        (stored, scope, [scope], ["location_scope"] if guessed else [], self.T))
            row = "SELECT location, location_scope, location_scopes, 'location_scope' = ANY(inferred_signals), xmin::text FROM jobs " \
                  "WHERE target_id = %s AND title = 'Warehouse Operative'"
            cur.execute(row, (self.T,))
            before = cur.fetchone()
            self.db.insert_many([job])
            cur.execute(row, (self.T,))
            after = cur.fetchone()
        return after[:4], after[4] != before[4]

    def test_reading_a_board_again_keeps_the_country_found_elsewhere(self):
        # The board says "Remote"; the posting's own page said which country (refresh_postings.py --bare-remote).
        self.assertEqual(self.reread("Remote (United States)", "Remote"), (("Remote (United States)", "us", ["us"], False), False))
        # Deduced from the employer's other roles, and still marked as a deduction.
        self.assertEqual(self.reread("Evendale", "Evendale", guessed=True), (("Evendale", "us", ["us"], True), False))
        self.assertEqual(self.reread("4 Locations", "4 Locations", guessed=True), (("4 Locations", "us", ["us"], True), False))

    def test_a_country_the_board_states_replaces_a_deduced_one(self):
        (_, scope, scopes, guessed), _ = self.reread("Pune, India", "Pune, India", scope="us", guessed=True)
        self.assertEqual((scope, scopes, guessed), ("india", ["india"], False))

    def test_the_boards_workplace_type_replaces_an_older_one(self):
        for stored, says in (("New York, NY (Remote)", "New York, NY (Hybrid)"), ("New York, NY", "New York, NY (On-site)"),
                             ("New York, NY (Remote)", "New York, NY (Hybrid); Boston, MA"), ("New York, NY (Hybrid)", "New York, NY")):
            (place, scope, _, _), written = self.reread(stored, says)
            self.assertEqual((place, scope, written), (says, "us", True), stored)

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


@unittest.skipUnless(DSN, "needs DATABASE_URL")
class WhoMayTakeIt(unittest.TestCase):
    """feed_index.route_mask and dashboard.eligibility_route_sql are one rule written twice: same roles, same people."""
    T = "route-parity"

    def setUp(self):
        import itertools
        import psycopg2
        self.conn = psycopg2.connect(DSN)
        self.addCleanup(self.conn.close)            # never committed
        places = (("us", ["us"]), ("india", ["india"]), ("uk", ["uk"]), ("remote", []), ("unspecified", []), (None, None),
                  ("multiple", ["us", "india"]))
        with self.conn.cursor() as cur:
            cur.execute("UPDATE jobs SET is_active = FALSE WHERE is_active")
            for n, ((scope, scopes), clr, who, visa, hg) in enumerate(itertools.product(
                    places, ("none", None, "secret", "ts_sci"), ("none", None, "resident", "citizen"), (True, False, None), (True, None))):
                cur.execute("INSERT INTO jobs (fingerprint, target_id, company, title, url, location_scope, location_scopes, clearance_req, citizenship_req, "
                            "visa_supported, visa_likelihood, hires_globally) VALUES (%s, %s, 'Route Co', 'Engineer', %s, %s, %s, %s, %s, %s, %s, %s)",
                            (f"route-{n}", self.T, f"https://x.test/r{n}", scope, scopes, clr, who, visa, 0.9 if n % 2 else 0.1, hg))

    def test_the_engine_and_the_query_agree(self):
        import dashboard as D
        import feed_index as fi
        ix = fi.FeedIndex.load(self.conn, lambda v: None)
        whole = fi.FeedIndex.load_fast(self.conn, lambda v: None)       # the full build reads the same columns
        self.assertEqual(dict(zip(ix.id.tolist(), ix.grade.tolist())), dict(zip(whole.id.tolist(), whole.grade.tolist())))
        eng = fi.Engine({}, lambda: (), min_rows=1)
        people = [{"us": ["citizen"]}, {"us": ["h1b"]}, {"us": ["f1_opt"], "in": ["citizen"]}, {"in": ["citizen"]}, {"in": ["citizen"], "uk": ["authorised"]},
                  {"us": ["need_sponsorship"]}, {"us": ["green_card"], "in": ["oci"]}, {"de": ["blue_card"]}]
        for auth in people:
            p = {"work_auth": auth}
            for routes in (D.ELIGIBILITY_ROUTES, ("authorized",), ("sponsored",), ("borderless",), ("authorized", "borderless")):
                mine = {int(i) for i in ix.id[eng.route_mask(ix, p, routes)]}
                sql, params = D.eligibility_route_sql(routes, D.authorised_scopes(p), None, D.needs_sponsorship_everywhere(p), fi.clearable_scopes(p),
                                                      fi.citizen_scopes(p))
                with self.conn.cursor() as cur:
                    cur.execute("SELECT id FROM jobs WHERE is_active AND " + sql, params)
                    self.assertEqual(mine, {r[0] for r in cur.fetchall()}, (auth, routes))

    def test_a_remote_refusal_is_open_where_its_employer_hires(self):
        """A remote or unplaced role that refuses sponsorship names no country; its employer's
        other live roles say where it hires. Before, it was hidden from everyone."""
        import dashboard as D
        import feed_index as fi
        with self.conn.cursor() as cur:
            cur.execute("UPDATE jobs SET is_active = FALSE WHERE is_active")
            rows = (("home-us", "US Co", "us", None), ("remote-us", "US Co", "remote", False),
                    ("unspec-us", "US Co", "unspecified", False), ("remote-nowhere", "Only Remote Co", "remote", False),
                    ("remote-resident", "US Co", "remote", None))
            for fp, co, scope, visa in rows:
                cur.execute("INSERT INTO jobs (fingerprint, target_id, company, title, url, location_scope, visa_supported,"
                            " requires_local_residence) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                            (fp, self.T, co, fp, f"https://x.test/{fp}", scope, visa, fp == "remote-resident"))
        ix, eng = fi.FeedIndex.load(self.conn, lambda v: None), fi.Engine({}, lambda: (), min_rows=1)
        for auth, sees in (({"us": ["citizen"]}, {"home-us", "remote-us", "unspec-us", "remote-resident"}),
                           ({"in": ["citizen"]}, set())):
            p = {"work_auth": auth}
            mine = {ix.v_title.values[c] for c in ix.title[eng.route_mask(ix, p, ("authorized",))]}
            self.assertEqual(mine, sees, auth)
            sql, params = D.eligibility_route_sql(("authorized",), D.authorised_scopes(p), None)
            with self.conn.cursor() as cur:
                cur.execute("SELECT title FROM jobs WHERE is_active AND " + sql, params)
                self.assertEqual({r[0] for r in cur.fetchall()}, sees, auth)

    def test_a_visa_is_not_enough_where_citizens_are_asked_for(self):
        import feed_index as fi
        with self.conn.cursor() as cur:
            cur.execute("UPDATE jobs SET is_active = FALSE WHERE is_active")
            for who in ("none", "resident", "citizen"):
                cur.execute("INSERT INTO jobs (fingerprint, target_id, company, title, url, location_scope, location_scopes, citizenship_req)"
                            " VALUES (%s, %s, 'Route Co', %s, %s, 'us', '{us}', %s)", (f"who-{who}", self.T, who, f"https://x.test/{who}", who))
        ix, eng = fi.FeedIndex.load(self.conn, lambda v: None), fi.Engine({}, lambda: (), min_rows=1)
        for status, sees in (("citizen", {"none", "resident", "citizen"}), ("green_card", {"none", "resident"}), ("h1b", {"none"}),
                             ("f1_opt", {"none"}), ("authorised", {"none", "resident", "citizen"})):
            mask = eng.route_mask(ix, {"work_auth": {"us": [status]}}, ("authorized",))
            titles = {ix.v_title.values[c] for c in ix.title[mask]}
            self.assertEqual(titles, sees, status)


if __name__ == "__main__":
    unittest.main()
