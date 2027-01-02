"""The shift a posting states, from ingest to the feed's SQL and the public API (shift_tags.py)."""
import os
import sys
import unittest

import psycopg2

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from db_ready import dsn  # noqa: E402

DSN = dsn()
NIGHT = "You will look after patients on the ward. Schedule: night shift, 7:00 PM to 7:00 AM, every other weekend."


@unittest.skipUnless(DSN, "needs DATABASE_URL")
class Stored(unittest.TestCase):
    T = "shift-test"

    @classmethod
    def setUpClass(cls):
        import scraper
        cls.S, cls.db = scraper, scraper.DB(DSN)

    def setUp(self):
        self.clean()
        self.addCleanup(self.clean)

    def clean(self):
        with self.db.conn.cursor() as cur:
            cur.execute("DELETE FROM job_descriptions WHERE fingerprint IN (SELECT fingerprint FROM jobs WHERE target_id = %s)", (self.T,))
            cur.execute("DELETE FROM job_roles WHERE job_id IN (SELECT id FROM jobs WHERE target_id = %s)", (self.T,))
            cur.execute("DELETE FROM jobs WHERE target_id = %s", (self.T,))

    def put(self, n, title, text=""):
        job = self.S.JobPosting(target_id=self.T, company="Shift Test Hospital", title=title, url=f"https://x.test/shift/{n}", location="Austin, TX",
                                job_id=str(n), description=text)
        job.compute_fingerprint()
        self.db.insert_many([job])
        return job

    def stored(self):
        with self.db.conn.cursor() as cur:
            cur.execute("SELECT job_id, shifts FROM jobs WHERE target_id = %s ORDER BY job_id", (self.T,))
            return dict(cur.fetchall())

    def test_read_at_ingest_and_kept_when_a_list_says_nothing(self):
        self.put(1, "Registered Nurse", NIGHT)
        self.put(2, "Registered Nurse Educator", "You will teach new nurses on the ward.")
        self.put(3, "Registered Nurse Manager")
        self.assertEqual(self.stored(), {"1": ["night", "weekend"], "2": [], "3": None})
        self.put(1, "Registered Nurse")                      # the board's list, without the text
        self.assertEqual(self.stored()["1"], ["night", "weekend"])
        self.put(1, "Registered Nurse", "Day shift, 7:00 AM to 3:00 PM.")
        self.assertEqual(self.stored()["1"], ["day"])

    def test_the_weekly_fill_reads_rows_stored_before_the_column(self):
        import retag_jobs
        self.put(1, "Night Auditor")
        with self.db.conn.cursor() as cur:
            cur.execute("UPDATE jobs SET shifts = NULL WHERE target_id = %s", (self.T,))
        conn = psycopg2.connect(DSN)
        self.addCleanup(conn.close)
        retag_jobs.shifts_pass(conn, False)
        self.assertIsNone(self.stored()["1"], "a dry run writes nothing")
        retag_jobs.shifts_pass(conn, True)
        self.assertEqual(self.stored()["1"], ["night"])

    def test_the_public_api_keeps_roles_that_state_one_of_the_shifts(self):
        import public_api
        self.put(1, "Registered Nurse", NIGHT)
        self.put(2, "Registered Nurse Educator", "You will teach new nurses on the ward.")
        ask = lambda **kw: [(j["title"], j["shifts"]) for j in public_api.search_jobs(self.db.conn, {"company": "Shift Test Hospital", **kw})["data"]]
        self.assertEqual(len(ask()), 2)
        self.assertEqual(ask(shift="night"), [("Registered Nurse", ["night", "weekend"])])
        self.assertEqual(ask(shift="day,weekend"), [("Registered Nurse", ["night", "weekend"])])
        self.assertEqual(ask(shift="day"), [])
        with self.assertRaises(public_api.ApiError):
            ask(shift="lunch")

    def test_the_saved_answer_in_sql_agrees_with_the_index(self):
        import dashboard
        self.put(1, "Registered Nurse", NIGHT)
        self.put(2, "Registered Nurse Educator", "You will teach new nurses on the ward.")
        self.put(3, "Registered Nurse - Days")
        for can, want in ((["day"], ["2", "3"]), (["night", "evening"], ["1", "2"]), (["day", "night"], ["1", "2", "3"])):
            sql, ps = dashboard.feed_exact_sql({"shifts": can})
            with self.db.conn.cursor() as cur:
                cur.execute(f"SELECT job_id FROM jobs WHERE target_id = %s AND {sql} ORDER BY job_id", [self.T, *ps])
                self.assertEqual([r[0] for r in cur.fetchall()], want, can)
        self.assertEqual(dashboard.feed_exact_sql({"shifts": ["day", "evening", "night", "rotating"]}), ("", []))


if __name__ == "__main__":
    unittest.main()
