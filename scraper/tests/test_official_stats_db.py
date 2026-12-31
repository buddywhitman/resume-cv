"""Official figures against a real Postgres: a revision keeps the earlier value, a region with none of its own gets its
country's. Needs DATABASE_URL (tests/run_integration_tests.py)."""
import os
import sys
import unittest

import psycopg2

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import db_schema  # noqa: E402
import official_stats as o  # noqa: E402


def row(period, value, region="country:us", source="bls_jolts", **kw):
    return dict(dict.fromkeys(o.COLS), source=source, series="S", region=region, period=period, value=value, unit="vacancies", url="https://x.org", **kw)


@unittest.skipUnless(os.getenv("DATABASE_URL"), "needs DATABASE_URL")
class OfficialStatsDb(unittest.TestCase):
    def setUp(self):
        self.conn = psycopg2.connect(os.environ["DATABASE_URL"])
        with self.conn.cursor() as cur:           # a private schema: nothing of the real table is touched
            cur.execute("DROP SCHEMA IF EXISTS t_official CASCADE; CREATE SCHEMA t_official; SET search_path TO t_official;")
            for _ in range(2):
                cur.execute(db_schema.OFFICIAL_STATS_SQL)
        self.conn.commit()

    def tearDown(self):
        self.conn.rollback()
        with self.conn.cursor() as cur:
            cur.execute("DROP SCHEMA t_official CASCADE;")
        self.conn.commit()
        self.conn.close()

    def test_a_revision_keeps_the_earlier_figure(self):
        self.assertEqual(o.store(self.conn, [row("2026-09", 7.0), row("2026-10", 8.0, flag="provisional")]), {"new": 2, "revised": 0, "unchanged": 0})
        with self.conn.cursor() as cur:
            cur.execute("UPDATE official_stats SET retrieved_at = '2026-12-01', checked_at = '2026-12-01';")
        self.conn.commit()
        self.assertEqual(o.store(self.conn, [row("2026-09", 7.0), row("2026-10", 8.5)]), {"new": 0, "revised": 1, "unchanged": 1})
        f = o.for_regions(self.conn, [("country", "us")], {"us"})
        self.assertTrue(f["at_this_level"])
        f = f["figures"][0]
        self.assertEqual((f["period"], f["value"], f["flag"], f["earlier"]), ("2026-10", 8.5, None, {"value": 8.0, "retrieved_at": "2026-12-01"}))
        self.assertEqual([p["value"] for p in f["points"]], [7.0, 8.5])
        with self.conn.cursor() as cur:
            cur.execute("SELECT period, COUNT(*), MAX(checked_at) > '2026-12-02' FROM official_stats GROUP BY 1 ORDER BY 1;")
            self.assertEqual(cur.fetchall(), [("2026-09", 1, True), ("2026-10", 2, True)])

    def test_a_state_without_a_figure_gets_its_countrys_and_says_so(self):
        o.store(self.conn, [row("2026-10", 8.0), row("2026-10", 5.0, region="country:ca", source="statcan_jvws")])
        f = o.for_regions(self.conn, [("state", "us-nc")], {"us"})
        self.assertFalse(f["at_this_level"])
        self.assertEqual([x["region"] for x in f["figures"]], ["country:us"])
        o.store(self.conn, [row("2026", 3.0, region="state:us-nc", source="by_hand")])
        f = o.for_regions(self.conn, [("state", "us-nc")], {"us"})
        self.assertTrue(f["at_this_level"])
        self.assertEqual([(x["region"], x["credit"]) for x in f["figures"]], [("state:us-nc", "Source: by_hand.")])

    def test_a_country_with_none(self):
        self.assertEqual(o.for_regions(self.conn, [("country", "india")], {"india"}), {"at_this_level": False, "figures": []})
        self.assertIsNone(o.for_regions(self.conn, [("city", "x")], set()))


if __name__ == "__main__":
    unittest.main()
