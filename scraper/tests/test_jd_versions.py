"""Description versions against a real Postgres (description_store.py, docs/corpus.md "Versions in the database").

    DATABASE_URL=postgresql://admin:admin@localhost/job_alerts python -m unittest tests.test_jd_versions

Each test works in its own schema and drops it."""
import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

DB = os.getenv("DATABASE_URL", "")

V1 = "\n".join(["About Acme", "We build robots.", "- 3+ years of C++", "Pay: $120,000 - $150,000",
                "Remote in the United States.", "Acme is an equal opportunity employer."])
V2 = V1.replace("3+ years", "5+ years")
V3 = V2.replace("Remote in the United States.", "Hybrid, three days a week in Boston.")


@unittest.skipUnless(DB, "needs DATABASE_URL")
class Versions(unittest.TestCase):
    def setUp(self):
        import psycopg2

        import db_schema
        import description_store as ds
        self.ds = ds
        ds.HISTORY, ds.DELTAS = True, True
        self.conn = psycopg2.connect(DB)
        with self.conn.cursor() as cur:
            cur.execute("DROP SCHEMA IF EXISTS jd_versions_test CASCADE; CREATE SCHEMA jd_versions_test;"
                        " SET search_path TO jd_versions_test")
            cur.execute("CREATE TABLE jobs (id SERIAL PRIMARY KEY, fingerprint TEXT UNIQUE, company TEXT, title TEXT,"
                        " location TEXT, url TEXT, target_id TEXT, is_active BOOLEAN DEFAULT TRUE, closed_at TIMESTAMPTZ)")
            cur.execute(db_schema.JOB_DESCRIPTIONS_SQL)
            for fp in ("a", "b", "c"):
                cur.execute("INSERT INTO jobs (fingerprint, company, title, location, url, target_id)"
                            " VALUES (%s, 'Acme', 'Engineer', 'Pune', 'https://x.test', 't')", (fp,))
        self.conn.commit()

    def tearDown(self):
        self.conn.rollback()
        with self.conn.cursor() as cur:
            cur.execute("DROP SCHEMA jd_versions_test CASCADE")
        self.conn.commit()
        self.conn.close()

    def put(self, fp, text, source="ingest", evidence=None):
        with self.conn.cursor() as cur:
            self.ds.store(cur, [(fp, text, source, evidence)])
        self.conn.commit()

    def one(self, sql, args=()):
        with self.conn.cursor() as cur:
            cur.execute(sql, args)
            return cur.fetchone()

    def test_first_read_keeps_no_history(self):
        self.put("a", V1)
        self.assertEqual(self.one("SELECT COUNT(*) FROM jd_versions")[0], 0)
        self.assertEqual(self.one("SELECT COUNT(*) FROM jd_texts")[0], 0)

    def test_an_unchanged_read_writes_nothing(self):
        self.put("a", V1)
        before = self.one("SELECT xmin::text, stored_at FROM job_descriptions WHERE fingerprint = 'a'")
        self.put("a", V1)
        self.assertEqual(self.one("SELECT xmin::text, stored_at FROM job_descriptions WHERE fingerprint = 'a'"), before)

    def test_new_evidence_is_written_but_the_text_keeps_its_date(self):
        self.put("a", V1)
        changed = self.one("SELECT changed_at FROM job_descriptions WHERE fingerprint = 'a'")[0]
        self.put("a", V1, evidence={"education_policy": "degree"})
        row = self.one("SELECT evidence->>'education_policy', changed_at FROM job_descriptions WHERE fingerprint = 'a'")
        self.assertEqual(row, ("degree", changed))
        self.assertEqual(self.one("SELECT COUNT(*) FROM jd_versions")[0], 0)

    def test_edits_are_logged_and_every_text_comes_back(self):
        self.put("a", V1)
        self.put("a", V2, "refresh")
        self.put("a", V3, "refresh")
        with self.conn.cursor() as cur:
            h = self.ds.history(cur, "a")
        self.assertEqual([v["kind"] for v in h], ["first", "edit", "edit"])
        self.assertEqual([v["text"] for v in h], [V1, V2, V3])
        self.assertEqual(h[1]["changes"], {"years": [["3+years"], ["5+years"]]})
        self.assertEqual(set(h[2]["changes"]), {"work_mode"})
        self.assertEqual(h[2]["source"], "refresh")
        # V1 is kept as its difference from V2, which is itself an old text now: the chain is followed.
        self.assertIsNotNone(self.one("SELECT base_sha FROM jd_texts WHERE sha = %s",
                                      (bytes.fromhex(self.ds.digest(V1)),))[0])

    def test_a_revert_keeps_one_copy_of_each_text(self):
        for t in (V1, V2, V1, V2):
            self.put("a", t)
        self.assertEqual(self.one("SELECT COUNT(*) FROM jd_texts")[0], 2)
        with self.conn.cursor() as cur:
            h = self.ds.history(cur, "a")
        self.assertEqual([v["text"] for v in h], [V1, V2, V1, V2])

    def test_copies_of_one_role_share_the_old_text(self):
        self.put("a", V1)
        self.put("b", V1)
        with self.conn.cursor() as cur:
            self.ds.store(cur, [("a", V2, "refresh", None), ("b", V2, "refresh", None)])
        self.conn.commit()
        self.assertEqual(self.one("SELECT COUNT(*) FROM jd_texts")[0], 1)
        self.assertEqual(self.one("SELECT COUNT(*) FROM jd_versions")[0], 4)
        with self.conn.cursor() as cur:
            self.assertEqual(self.ds.history(cur, "b")[0]["text"], V1)

    def test_a_readable_rewrite_keeps_old_texts_readable(self):
        self.put("a", "<p>" + V1.replace("\n", "</p><p>") + "</p>")
        self.put("a", V2)
        self.put("a", V3)
        with self.conn.cursor() as cur:
            self.ds.rewrite(cur, "a", V3 + "\nApply by 31 January.")
        self.conn.commit()
        with self.conn.cursor() as cur:
            h = self.ds.history(cur, "a")
        self.assertEqual(h[1]["text"], V2)
        self.assertTrue(h[0]["text"].startswith("<p>About Acme"))
        self.assertEqual(h[2]["text"], V3)
        self.assertTrue(h[-1]["text"].endswith("Apply by 31 January."))

    def test_recent_changes_across_employers(self):
        self.put("a", V1)
        self.put("c", V1.replace("robots", "drones"))
        self.put("a", V2, "refresh")
        self.put("c", V1.replace("robots", "drones").replace("About Acme\n", "About Acme "), "refresh")
        with self.conn.cursor() as cur:
            all_ = self.ds.changes(cur, dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=1), substantive=False)
            real = self.ds.changes(cur, dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=1))
        self.assertEqual(len(all_), 2)
        self.assertEqual(len(real), 1)
        self.assertEqual(real[0]["kind"], "edit")

    def test_retention_takes_the_history_with_the_text(self):
        import retention
        self.put("a", V1)
        self.put("a", V2)
        self.put("b", V1)
        self.put("b", V3)
        with self.conn.cursor() as cur:
            cur.execute("UPDATE jobs SET is_active = FALSE, closed_at = NOW() - INTERVAL '90 days' WHERE fingerprint = 'a'")
            cur.execute("CREATE TABLE job_liveness (job_id BIGINT PRIMARY KEY, state TEXT)")
        self.conn.commit()
        # b's V1 may be stored against b's current text; a's history is what goes.
        archived = {self.ds.digest(t) for t in (V1, V2, V3)}
        with self.conn.cursor() as cur:
            gone = retention.drop_history(cur, ["a"], archived)
        self.conn.commit()
        self.assertEqual(self.one("SELECT COUNT(*) FROM jd_versions WHERE fingerprint = 'a'")[0], 0)
        self.assertEqual(gone, 0)                      # V1 is still b's old text
        with self.conn.cursor() as cur:
            self.assertEqual(self.ds.history(cur, "b")[0]["text"], V1)

    def test_a_base_that_leaves_is_stored_whole_first(self):
        self.put("a", V1)
        self.put("a", V2)
        with self.conn.cursor() as cur:
            self.assertEqual(self.ds.materialize(cur, [("a", self.ds.digest(V2))]), 1)
            cur.execute("DELETE FROM job_descriptions WHERE fingerprint = 'a'")
            self.assertEqual(self.ds.text_of(cur, bytes.fromhex(self.ds.digest(V1))), V1)
        self.conn.commit()

    def test_a_dict_cursor_works_too(self):
        import psycopg2.extras          # refresh_postings.py writes through a RealDictCursor
        self.put("a", V1)
        with self.conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            self.ds.store(cur, [("a", V2, "refresh", None)])
            self.ds.rewrite(cur, "a", V2 + "\nMore.")
            self.assertEqual(self.ds.history(cur, "a")[0]["text"], V1)
        self.conn.commit()

    def test_switched_off_it_is_the_old_behaviour(self):
        self.ds.HISTORY = False
        try:
            self.put("a", V1)
            self.put("a", V2)
        finally:
            self.ds.HISTORY = True
        self.assertEqual(self.one("SELECT COUNT(*) FROM jd_versions")[0], 0)
        self.assertEqual(self.one("SELECT description FROM job_descriptions WHERE fingerprint = 'a'")[0], V2)


if __name__ == "__main__":
    unittest.main()
