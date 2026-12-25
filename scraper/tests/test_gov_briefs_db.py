"""Regional briefs against a real Postgres: the schema change on an older table, ownership, freezing and
revoking. Needs DATABASE_URL (tests/run_integration_tests.py)."""
import os
import sys
import unittest

import psycopg2

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import briefs  # noqa: E402
from test_briefs import GovIntel, region_card  # noqa: E402

OLD_TABLE = """CREATE TABLE briefs (slug TEXT PRIMARY KEY, kind TEXT NOT NULL CHECK (kind IN ('vc', 'uni')), title TEXT NOT NULL,
  spec JSONB NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), created_by TEXT, views INTEGER NOT NULL DEFAULT 0, last_viewed_at TIMESTAMPTZ);"""


@unittest.skipUnless(os.getenv("DATABASE_URL"), "needs DATABASE_URL")
class GovBriefsDb(unittest.TestCase):
    def setUp(self):
        self.conn = psycopg2.connect(os.environ["DATABASE_URL"])
        with self.conn.cursor() as cur:           # a private schema: nothing of the real table is touched
            cur.execute("DROP SCHEMA IF EXISTS t_gov_briefs CASCADE; CREATE SCHEMA t_gov_briefs; SET search_path TO t_gov_briefs;")
            cur.execute(OLD_TABLE)
            for _ in range(2):                    # runs at every start
                cur.execute(briefs.SCHEMA_SQL)
        self.conn.commit()
        self.fetch = GovIntel({"state:in-ka": region_card()})
        self.body = {"title": "Cabinet note", "region": ["state:in-ka"]}

    def tearDown(self):
        self.conn.rollback()
        with self.conn.cursor() as cur:
            cur.execute("DROP SCHEMA t_gov_briefs CASCADE;")
        self.conn.commit()
        self.conn.close()

    def test_life_of_a_brief(self):
        c = self.conn
        live = briefs.create(c, "gov", self.body, "u1", "org-a")["slug"]
        self.assertRegex(live, r"^cabinet-note-[0-9a-f]{8}$")
        with self.assertRaises(LookupError):
            briefs.freeze(c, live, self.fetch, "u2", "org-b")
        frozen = briefs.freeze(c, live, self.fetch, "u1", "org-a")["slug"]
        with self.assertRaises(ValueError):
            briefs.freeze(c, frozen, self.fetch, "u1", "org-a")
        page = lambda s: briefs.render(briefs.load(c, "gov", s), self.fetch)[2]
        before = page(frozen)
        self.fetch.cards["state:in-ka"] = region_card(total=2000)       # the index rebuilt
        self.assertEqual(page(frozen), before)
        self.assertIn("2,000", page(live))
        self.assertEqual({b["slug"] for b in briefs.org_list(c, "org-a")}, {live, frozen})
        self.assertEqual(briefs.org_list(c, "org-b"), [])
        with self.assertRaises(LookupError):
            briefs.revoke(c, live, "org-b")
        briefs.revoke(c, live, "org-a")
        self.assertIsNone(briefs.load(c, "gov", live))                  # the page answers 404
        self.assertIsNotNone(briefs.load(c, "gov", frozen))             # a frozen copy is its own link
        self.assertEqual([b["slug"] for b in briefs.org_list(c, "org-a")], [frozen])

    def test_nothing_is_frozen_without_figures(self):
        live = briefs.create(self.conn, "gov", self.body, "u1", "org-a")["slug"]
        with self.assertRaises(RuntimeError):
            briefs.freeze(self.conn, live, lambda s, q: (503, {}), "u1", "org-a")


if __name__ == "__main__":
    unittest.main()
