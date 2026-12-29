"""The campus batch report built from real rows: which roles count as India, and that a branch means
its own categories. Needs a reachable Postgres (DATABASE_URL), like the other DB-backed suites."""
import datetime
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import campus_report
import campus_seats

TAG = "test_campus_report_zz"


class BatchReportFromRows(unittest.TestCase):
    def setUp(self):
        import psycopg2
        try:
            self.conn = psycopg2.connect(os.getenv("DATABASE_URL", "postgresql://localhost/job_alerts"))
        except psycopg2.OperationalError as e:
            self.skipTest(f"no database configured: {e}")
        self.cur = self.conn.cursor()
        self.cur.execute(campus_seats.SCHEMA_SQL)

    def tearDown(self):
        if hasattr(self, "conn"):
            self.conn.rollback()        # nothing this test writes is kept
            self.conn.close()

    def _job(self, n, scope, scopes, category="engineering/core_eng/civil/structural", role="new_grad"):
        self.cur.execute("""INSERT INTO jobs (fingerprint, target_id, company, title, url, role_type, category_path,
                                location_scope, location_scopes, tech_stack, is_active, is_aggregator)
                            VALUES (%s, %s, 'Test Co', 'Graduate Engineer', %s, %s, %s, %s, %s, %s, TRUE, FALSE)""",
                         (f"{TAG}{n}", TAG, f"https://example.com/{TAG}/{n}", role, category, scope, scopes, ["autocad"]))

    def _open(self, branches, country="india"):
        c = campus_seats.create_cohort(self.cur, "Test College", branches=branches, country=country)
        self.cur.execute("SELECT syllabus_skills FROM campus_cohorts WHERE id = %s", (c["id"],))
        c["syllabus_skills"] = self.cur.fetchone()[0]
        return campus_report.build(self.cur, c, datetime.datetime.now(datetime.timezone.utc))

    def test_only_india_roles_count_including_multi_country_ones(self):
        # Shared database: read what is there first, then count what each insert adds.
        def civil():
            return self._open(["Civil"])["open_roles"][0]["open"]
        base = civil()
        self._job(1, "india", ["india"])
        self._job(2, "uk", ["uk"])
        self.assertEqual(civil() - base, 1)
        self._job(3, "multiple", ["uk", "india"])
        self.assertEqual(civil() - base, 2)
        self._job(4, "india", ["india"], category="engineering/software/backend")   # another branch
        self._job(5, "india", ["india"], role="senior")                             # not entry level
        self.assertEqual(civil() - base, 2)

    def test_a_cohort_abroad_reads_its_own_country(self):
        def civil(country):
            return self._open(["civil"], country)
        base = {c: civil(c)["open_roles"][0]["open"] for c in ("my", "nz")}
        self._job(1, "my", ["my"])
        self._job(2, "india", ["india"])
        r = civil("my")
        self.assertEqual((r["open_roles"][0]["open"] - base["my"], r["country"]), (1, "Malaysia"))
        self.assertEqual(civil("nz")["open_roles"][0]["open"], base["nz"])
        self.assertIn("roles in Malaysia, by branch", campus_report.render(r)["body"])
        with self.assertRaises(ValueError):
            civil("IN")

    def test_skills_come_from_the_same_roles(self):
        self._job(1, "india", ["india"])
        self._job(2, "uk", ["uk"])
        self.cur.execute("DELETE FROM jobs WHERE target_id <> %s AND category_path LIKE 'engineering/core_eng/civil%%'", (TAG,))
        r = self._open(["civil"])
        self.assertEqual(r["postings_read"], 1)
        self.assertEqual([(s["skill"], s["demand"]) for s in r["skills"]], [("autocad", 100)])


if __name__ == "__main__":
    unittest.main()
