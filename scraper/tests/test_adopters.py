"""Who just started hiring for a tool (adopters.py): gating, CSV, slugs, notes. No DB."""
import datetime
import os
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import adopters  # noqa: E402
import demo_videos  # noqa: E402

D1, D0 = datetime.date(2026, 12, 21), datetime.date(2026, 12, 7)
ROWS = [{"company": f"Co{i}", "mentions": 10 - i % 9, "open_roles": 50 + i, "first_seen": "2026-12-15"}
        for i in range(12)]
RES = {"tool": "snowflake", "as_of": D1.isoformat(), "since": D0.isoformat(), "rows": ROWS, "total": 12,
       "note": None, "country": None}


class DayCur:
    """company_daily by day: rows keyed by date; `days` answers _days()."""
    def __init__(self, rows, days=(D1, D0)):
        self.rows, self.days, self.sql, self.day = rows, list(days), [], None

    def execute(self, sql, params=None):
        self.sql.append(sql)
        self.day = params[0] if params else None

    def fetchone(self):
        return (self.days.pop(0),)

    def fetchall(self):
        rows = self.rows.get(self.day, [])
        if "open_roles" in self.sql[-1]:
            return rows
        if "jsonb_object_keys" in self.sql[-1]:
            return [(r[0], list(r[1])) for r in rows]
        return [(r[0],) for r in rows]

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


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

    def test_one_pass_computes_every_tool(self):
        cur = DayCur({D1: [("Acme", {"snowflake": 4, "python": 2}, 12, {"india": 3}), ("Old", {"snowflake": 9}, 20, {}),
                           ("NewBoard", {"snowflake": 7}, 90, {})],
                      D0: [("Acme", ["python"]), ("Old", ["snowflake"]), ("NewBoard", [])],
                      datetime.date(2026, 12, 16): [("Acme", ["snowflake"])]})
        conn = mock.MagicMock()
        conn.cursor.return_value = cur
        with mock.patch("intel._new_board_companies", return_value=["NewBoard"]):
            res = adopters.compute_all(conn)
        self.assertEqual(set(res), set(adopters.TOOLS))
        self.assertEqual(res["snowflake"]["rows"], [{"company": "Acme", "mentions": 4, "open_roles": 12,
                                                     "first_seen": "2026-12-16", "countries": ["india"]}])
        self.assertEqual(res["snowflake"]["total"], 1)
        self.assertIn("was not tagged anywhere before", res["databricks"]["note"])
        self.assertIn("statement_timeout", cur.sql[0])

    def test_no_history_returns_a_note(self):
        conn = mock.MagicMock()
        conn.cursor.return_value = DayCur({}, days=(D1, None))
        self.assertEqual(adopters.compute_all(conn)["snowflake"]["note"], "Not enough history yet.")

    def test_index_lists_every_tool(self):
        body = adopters.render_index("https://x")["body"]
        self.assertEqual(body.count('href="/intel/adopters/'), len(adopters.TOOLS))


class Cached(unittest.TestCase):
    def setUp(self):
        adopters._CACHE.clear()
        p = mock.patch.object(adopters, "refresh_async")
        self.refresh = p.start()
        self.addCleanup(p.stop)
        self.pool = mock.MagicMock()
        self.cur = self.pool.getconn.return_value.cursor.return_value.__enter__.return_value
        self.cur.fetchone.return_value = (RES,)

    def test_reads_the_stored_result_and_filters_by_country(self):
        self.assertEqual(adopters.cached(self.pool, "snowflake")["total"], 12)
        self.assertEqual(adopters.cached(self.pool, "snowflake", "india")["total"], 0)

    def test_a_failed_read_serves_the_last_good_result(self):
        adopters._CACHE["snowflake"] = (0, RES)          # expired
        self.pool.getconn.side_effect = RuntimeError("canceling statement due to statement timeout")
        self.assertIs(adopters.cached(self.pool, "snowflake"), RES)
        self.refresh.assert_called_once()

    def test_nothing_stored_is_unavailable_not_missing(self):
        self.cur.fetchone.return_value = None
        with self.assertRaises(adopters.Unavailable):
            adopters.cached(self.pool, "snowflake")
        self.pool.getconn.side_effect = RuntimeError("timeout")
        with self.assertRaises(adopters.Unavailable):
            adopters.cached(self.pool, "snowflake")

    def test_route_answers_503_with_retry_after(self):
        with open(os.path.join(os.path.dirname(__file__), "..", "dashboard.py"), encoding="utf-8") as f:
            self.assertIn("except adopters.Unavailable:\n                self._noindex = True\n"
                          "                self.send_html(render_b2b_page(), status=503, retry_after=120)", f.read())

    def test_film_shows_only_once_uploaded(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(demo_videos, "ROOT", pathlib.Path(d)):
            self.assertNotIn("<video", adopters.render_index("https://x")["body"])
            (pathlib.Path(d) / "saas").mkdir()
            (pathlib.Path(d) / "saas" / "teaser.mp4").write_bytes(b"x")
            self.assertIn("/media/demo/adopters/teaser.mp4?v=", adopters.render_index("https://x")["body"])


if __name__ == "__main__":
    unittest.main()
