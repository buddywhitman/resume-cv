"""The stored whole-market series equals a direct read of the panel, always.

Builds a random panel in a schema of its own (so the comparison covers every row there is), reads
each window and dimension both ways, then changes the past, the present and the boards in the ways
production does and compares again. Also asserts that an unchanged day is never read twice."""
import datetime as dt
import json
import os
import random
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import psycopg2
from psycopg2.extras import execute_values

import db_schema
import intel

SCHEMA = "t_market_series"
READS = [(None, ""), ("country", "us"), ("function", "engineering"), ("skill", "python"), ("skill", "nosuchskill")]


class MarketSeriesStore(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.conn = psycopg2.connect(os.environ["DATABASE_URL"])
        with cls.conn.cursor() as cur:
            cur.execute(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE; CREATE SCHEMA {SCHEMA}; SET search_path TO {SCHEMA}, public;")
            cur.execute("CREATE TABLE jobs (id SERIAL PRIMARY KEY, company TEXT, target_id TEXT, scraped_at TIMESTAMPTZ);")
            cur.execute(db_schema.MARKET_PANEL_SQL)
        cls.conn.commit()

    @classmethod
    def tearDownClass(cls):
        cls.conn.rollback()
        with cls.conn.cursor() as cur:
            cur.execute(f"DROP SCHEMA {SCHEMA} CASCADE")
        cls.conn.commit()
        cls.conn.close()

    def setUp(self):
        self.r = random.Random(11)
        intel._BOARDS_MEMO.clear()
        with self.conn.cursor() as cur:
            cur.execute("TRUNCATE company_daily, market_series_daily, panel_steps; DELETE FROM jobs; SELECT CURRENT_DATE")
            self.today = cur.fetchone()[0]
            rows, jobs = [], []
            for c in range(60):
                lvl, born = self.r.choice([0, 3, 40, 400, 3000]), self.r.choice([90, 90, 90, 30, 5])
                jobs.append((f"Co {c}", f"b{c}", self.at(born)))
                if self.r.random() < .3:
                    jobs.append((f"Co {c}", f"b{c}x", self.at(self.r.randint(0, 80))))
                for back in range(born, -1, -1):
                    if back in (17, 18):        # days nobody wrote
                        continue
                    lvl = max(0, lvl + self.r.randint(-4, 5) + (lvl if self.r.random() < .01 else 0))
                    rows.append(self.row(back, f"Co {c}", lvl, self.r.random() > .1))
            execute_values(cur, "INSERT INTO jobs (company, target_id, scraped_at) VALUES %s", jobs)
            execute_values(cur, "INSERT INTO company_daily (snapshot_date, company, open_roles, opened, closed, by_country, "
                                "by_function, by_skill, observed, read_state, reader_changed) VALUES %s", rows)
        self.conn.commit()

    def at(self, back):
        return dt.datetime.combine(self.today - dt.timedelta(days=back), dt.time(9), tzinfo=dt.timezone.utc)

    def row(self, back, co, lvl, observed=True):
        part = lambda: self.r.randint(0, lvl) if lvl else 0       # noqa: E731
        return (self.today - dt.timedelta(days=back), co, lvl, self.r.randint(0, 5), self.r.randint(0, 5),
                json.dumps({"us": part()}), json.dumps({"engineering": part()}), json.dumps({"python": part()}), observed,
                self.r.choice([None, "complete", "complete", "partial"]), self.r.choice([None, False, False, False, False, True]))

    def same(self, days=(2, 30, 60, 91, 180)):
        for n in days:
            for dim, key in READS:
                with self.subTest(days=n, dim=dim, key=key):
                    self.assertEqual(intel.series(self.conn, None, n, dim, key),
                                     intel.series(self.conn, None, n, dim, key, direct=True))

    def run_sql(self, sql, *args):
        with self.conn.cursor() as cur:
            cur.execute(sql, args)
        self.conn.commit()

    def computed(self):
        """Days read from the panel by one 91-day read, and that read's answer."""
        seen, real = [], intel._store_market_days

        def spy(conn, rows):
            seen.extend(r[2] for r in rows)
            return real(conn, rows)
        intel._store_market_days = spy
        try:
            intel.series(self.conn, None, 91)
        finally:
            intel._store_market_days = real
        return sorted((self.today - d).days for d in seen)

    def test_identical_cold_and_warm(self):
        self.same()
        self.same()                       # now from the store
        intel._BOARDS_MEMO.clear()        # and in a new process
        self.same()

    def test_unchanged_days_are_read_once(self):
        self.assertEqual(len(self.computed()), 89)      # 91 days, two never written
        self.assertEqual(self.computed(), [])
        intel._BOARDS_MEMO.clear()
        self.assertEqual(self.computed(), [])

    def test_a_new_snapshot_reads_one_day_and_a_repair_reads_two(self):
        self.computed()
        self.run_sql("UPDATE company_daily SET open_roles = open_roles + 7, observed = TRUE "
                     "WHERE snapshot_date = %s", self.today)
        self.assertEqual(self.computed(), [0])
        self.run_sql("UPDATE company_daily SET open_roles = open_roles + 9 WHERE snapshot_date = %s AND company = 'Co 7'",
                     self.today - dt.timedelta(days=40))
        self.assertEqual(self.computed(), [39, 40])     # that day, and the day measured against it
        self.same()

    def test_every_way_the_past_changes(self):
        self.same((60, 91))
        day = lambda n: self.today - dt.timedelta(days=n)      # noqa: E731
        for what, sql, args in (
                ("a whole day removed", "DELETE FROM company_daily WHERE snapshot_date = %s", (day(12),)),
                ("one employer removed", "DELETE FROM company_daily WHERE company = 'Co 3' AND snapshot_date > %s", (day(20),)),
                ("a missing day filled in", "INSERT INTO company_daily (snapshot_date, company, open_roles) "
                                            "SELECT %s, company, open_roles FROM company_daily WHERE snapshot_date = %s", (day(17), day(16))),
                ("an overnight jump confirmed", "INSERT INTO panel_steps (company, snapshot_date, before_roles, after_roles, status) "
                                                "SELECT company, snapshot_date, 1, 2, 'employer' FROM company_daily; "
                                                "UPDATE panel_versions SET version = nextval('panel_version_seq') WHERE snapshot_date > %s", (day(90),)),
                ("a day moved", "UPDATE company_daily SET snapshot_date = %s WHERE snapshot_date = %s", (day(18), day(19))),
                ("an upsert", "INSERT INTO company_daily (snapshot_date, company, open_roles) VALUES (%s, 'Co 1', 999) "
                              "ON CONFLICT (snapshot_date, company) DO UPDATE SET open_roles = 999", (day(5),))):
            self.run_sql(sql, *args)
            with self.subTest(what):
                self.same((60, 91))

    def test_a_new_board_today_is_left_out_before_the_next_snapshot(self):
        self.same((30,))
        self.run_sql("INSERT INTO jobs (company, target_id, scraped_at) VALUES ('Co 2', 'brand-new', NOW())")
        self.same((30,))
        # A board found to be older than we thought moves two past days once the panel is written again.
        self.run_sql("UPDATE jobs SET scraped_at = scraped_at - INTERVAL '3 days' WHERE target_id = 'b9'")
        self.run_sql("UPDATE company_daily SET opened = opened WHERE snapshot_date = %s", self.today)
        self.same((30, 91))

    def test_a_reader_that_may_not_write_still_gets_the_answer(self):
        with self.conn.cursor() as cur:
            cur.execute("SET TRANSACTION READ ONLY")
        got = intel.series(self.conn, None, 91)
        self.conn.rollback()
        self.assertEqual(got, intel.series(self.conn, None, 91, direct=True))
        with self.conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM market_series_daily")
            self.assertEqual(cur.fetchone()[0], 0)

    def test_a_key_that_does_not_exist_is_not_stored(self):
        intel.series(self.conn, None, 91, "skill", "nosuchskill")
        with self.conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM market_series_daily")
            self.assertEqual(cur.fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
