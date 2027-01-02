"""migrate.py: a step runs once, the history table is split by month without losing a row, a trigger or a grant, and the
months ahead exist before anyone writes into them. Needs Postgres; works in a schema-less scratch database of its own."""
import datetime as dt
import os
import sys
import unittest
import uuid

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import migrate

from db_ready import dsn  # noqa: E402

DSN = dsn()


class Months(unittest.TestCase):
    def test_month_arithmetic(self):
        self.assertEqual(migrate.month(dt.date(2026, 12, 30), 1), dt.date(2027, 1, 1))
        self.assertEqual(migrate.month(dt.date(2027, 1, 31), -1), dt.date(2026, 12, 1))

    def test_steps_are_numbered_once_and_in_order(self):
        nums = [s[0] for s in migrate.STEPS]
        self.assertEqual(nums, sorted(set(nums)))


@unittest.skipUnless(DSN, "needs DATABASE_URL")
class Split(unittest.TestCase):
    def setUp(self):
        import psycopg2
        import db_schema
        import logging
        self.name = "mig_" + uuid.uuid4().hex[:10]
        self.admin = psycopg2.connect(DSN)
        self.admin.autocommit = True
        with self.admin.cursor() as cur:
            cur.execute(f"CREATE DATABASE {self.name}")
        self.conn = psycopg2.connect(DSN.rsplit("/", 1)[0] + "/" + self.name)
        db_schema.apply_jobs_schema(self.conn, logging.getLogger("t"))
        self.today = dt.date.today()
        with self.conn.cursor() as cur:
            for back in (0, 1, 40):
                cur.execute("INSERT INTO company_daily (snapshot_date, company, open_roles, opened, closed) VALUES (%s, 'Acme', 5, 0, 0)",
                            (self.today - dt.timedelta(days=back),))
            cur.execute("SELECT version FROM panel_versions WHERE snapshot_date = %s", (self.today,))
            self.version = cur.fetchone()[0]
        self.conn.commit()

    def tearDown(self):
        self.conn.close()
        with self.admin.cursor() as cur:
            cur.execute(f"DROP DATABASE IF EXISTS {self.name} WITH (FORCE)")
        self.admin.close()

    def one(self, sql, *a):
        with self.conn.cursor() as cur:
            cur.execute(sql, a)
            row = cur.fetchone()
        self.conn.commit()
        return row[0] if row else None

    def test_the_split_keeps_rows_triggers_and_the_upsert(self):
        names = [s[1] for s in migrate.STEPS]
        self.assertEqual(migrate.run_steps(self.conn, check=True), names)
        self.assertEqual(migrate.run_steps(self.conn), names)
        self.assertEqual(migrate.run_steps(self.conn), [])
        import intel
        self.assertEqual(self.one(intel.PLACE_DAY_SQL), self.today, "the day the change reached this database")
        self.assertEqual(self.one("SELECT COUNT(*) FROM company_daily"), 3)
        nxt = migrate.month(self.today, 1)
        up = ("INSERT INTO company_daily (snapshot_date, company, open_roles, opened, closed) VALUES (%s, 'Acme', %s, 0, 0) "
              "ON CONFLICT (snapshot_date, company) DO UPDATE SET open_roles = EXCLUDED.open_roles RETURNING open_roles")
        self.assertEqual(self.one(up, self.today, 6), 6)
        self.assertGreater(self.one("SELECT version FROM panel_versions WHERE snapshot_date = %s", self.today), self.version)
        self.assertEqual(self.one(up, nxt, 9), 9)
        self.assertEqual(self.one("SELECT tableoid::regclass::text FROM company_daily WHERE snapshot_date = %s", nxt), f"company_daily_{nxt:%Y_%m}")

    def test_months_are_added_as_time_passes(self):
        migrate.run_steps(self.conn)
        later = migrate.month(self.today, 8)
        with self.conn.cursor() as cur:
            migrate.ensure_months(cur, later)
            migrate.ensure_months(cur, later)
        self.conn.commit()
        self.assertEqual(self.one("INSERT INTO company_daily (snapshot_date, company, open_roles, opened, closed) VALUES (%s, 'B', 1, 0, 0) RETURNING 1",
                                  migrate.month(self.today, 10)), 1)

    def test_a_table_that_is_not_split_is_left_alone(self):
        with self.conn.cursor() as cur:
            migrate.ensure_months(cur, self.today)
        self.conn.commit()
        self.assertFalse(self.one("SELECT relkind = 'p' FROM pg_class WHERE relname = 'company_daily'"))


@unittest.skipUnless(DSN, "needs Postgres")
class PhenomLinks(unittest.TestCase):
    WRONG = "https://careers.cisco.com/global/en/job/"

    def setUp(self):
        import psycopg2
        self.conn, self.schema = psycopg2.connect(DSN), "mig_" + uuid.uuid4().hex[:10]
        with self.conn.cursor() as cur:
            cur.execute(f"CREATE SCHEMA {self.schema}; SET search_path TO {self.schema}; "
                        "CREATE TABLE jobs (id INT PRIMARY KEY, target_id TEXT, url TEXT, fingerprint TEXT UNIQUE);"
                        "CREATE TABLE job_descriptions (fingerprint TEXT PRIMARY KEY, description TEXT)")
            for i, (target, job) in enumerate([("quest-global", "P-1"), ("ucb", "94763"), ("cisco", "77"), ("quest-global", "P-2")]):
                cur.execute("INSERT INTO jobs VALUES (%s, %s, %s, %s)", (i, target, self.WRONG + job, f"old{i}"))
                cur.execute("INSERT INTO job_descriptions VALUES (%s, %s)", (f"old{i}", job))
            right = "https://careers.quest-global.com/global/en/job/P-2"            # a scrape got here first
            cur.execute("INSERT INTO jobs VALUES (9, 'quest-global', %s, %s)", (right, self.sha(right)))
        self.conn.commit()

    @staticmethod
    def sha(u):
        return __import__("hashlib").sha1(u.encode()).hexdigest()

    def tearDown(self):
        self.conn.rollback()
        with self.conn.cursor() as cur:
            cur.execute(f"DROP SCHEMA {self.schema} CASCADE")
        self.conn.commit()
        self.conn.close()

    def test_places_lose_their_markup(self):
        with self.conn.cursor() as cur:
            cur.execute("ALTER TABLE jobs ADD COLUMN location TEXT; UPDATE jobs SET location = CASE id WHEN 0 THEN 'Western MA &amp; CT' "
                        "WHEN 1 THEN 'Val d&#39;Oise' ELSE 'R&D Park; Pune' END")
        self.conn.commit()
        migrate.plain_places(self.conn)
        with self.conn.cursor() as cur:
            cur.execute("SELECT location FROM jobs ORDER BY id LIMIT 3")
            self.assertEqual([r[0] for r in cur.fetchall()], ["Western MA & CT", "Val d'Oise", "R&D Park; Pune"])

    def test_each_role_gets_its_own_employers_page_and_keeps_its_row_and_text(self):
        for _ in range(2):
            migrate.phenom_links(self.conn)
        with self.conn.cursor() as cur:
            cur.execute("SELECT j.id, j.url, j.fingerprint, d.description FROM jobs j LEFT JOIN job_descriptions d USING (fingerprint) ORDER BY 1")
            got = {r[0]: r[1:] for r in cur.fetchall()}
        quest, ucb = "https://careers.quest-global.com/global/en/job/P-1", "https://careers.ucb.com/global/en/job/94763"
        self.assertEqual(got[0], (quest, self.sha(quest), "P-1"))
        self.assertEqual(got[1], (ucb, self.sha(ucb), "94763"))
        self.assertEqual(got[2], (self.WRONG + "77", "old2", "77"))                  # Cisco's own
        self.assertEqual(got[3], (self.WRONG + "P-2", "old3", "P-2"))                # the right row exists; this one goes at the next scrape

if __name__ == "__main__":
    unittest.main()
