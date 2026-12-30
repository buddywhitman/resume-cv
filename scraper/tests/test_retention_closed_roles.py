"""What leaves the database when a role has been closed for a while, and what must not (retention.py --closed-roles). Needs Postgres."""
import hashlib
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, HERE)

import dedupe_roles
import retention
from db_ready import dsn

DSN = dsn()


class Bucket(unittest.TestCase):
    """Only a text whose archive file is in the bucket, whole, counts as kept."""

    def test_missing_and_cut_files_do_not_count(self):
        import pyarrow as pa
        import pyarrow.parquet as pq
        from pyarrow import fs
        with tempfile.TemporaryDirectory() as d:
            here, there = Path(d) / "here", Path(d) / "bucket" / "corpus"
            for day, sha in (("2026-10-01", "aa"), ("2026-10-02", "bb"), ("2026-10-03", "cc")):
                for root in (here, there):
                    p = root / "jd_text" / f"date={day}" / "part-0.parquet"
                    p.parent.mkdir(parents=True)
                    pq.write_table(pa.table({"desc_sha1": [sha], "text": ["x"]}), p)
            (there / "jd_text/date=2026-10-02/part-0.parquet").unlink()
            with open(there / "jd_text/date=2026-10-03/part-0.parquet", "r+b") as f:
                f.truncate(10)
            cfg = {"bucket": str(Path(d) / "bucket"), "prefix": "corpus"}
            self.assertEqual(retention.texts_in_bucket(here, cfg, fs.LocalFileSystem()), {"aa"})
            self.assertEqual(retention.texts_in_bucket(here, {**cfg, "prefix": "nothing"}, fs.LocalFileSystem()), set())

    def test_without_a_bucket_no_text_goes(self):
        import corpus_archive
        seen = {}
        with mock.patch.object(corpus_archive, "private_r2", lambda: None), mock.patch("psycopg2.connect"), \
                mock.patch.dict(os.environ, {"DATABASE_URL": "x"}), \
                mock.patch.object(retention, "closed_roles", lambda c, archived, apply: seen.update(a=archived) or {}):
            retention.main_closed(True)
        self.assertEqual(seen["a"], set())


@unittest.skipUnless(DSN, "needs DATABASE_URL")
class ClosedRoles(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import psycopg2
        import db_schema
        cls.conn = psycopg2.connect(DSN, options="-c search_path=retention_test")
        with cls.conn.cursor() as cur:
            cur.execute("DROP SCHEMA IF EXISTS retention_test CASCADE; CREATE SCHEMA retention_test")
            cur.execute(db_schema.JOBS_FULL_SCHEMA_SQL)
            for t in dedupe_roles.PERSONAL:
                cur.execute(f"CREATE TABLE IF NOT EXISTS {t} (job_id INTEGER)")
        cls.conn.commit()

    @classmethod
    def tearDownClass(cls):
        cls.conn.rollback()
        with cls.conn.cursor() as cur:
            cur.execute("DROP SCHEMA retention_test CASCADE")
        cls.conn.commit()
        cls.conn.close()

    def setUp(self):
        self.ids, self.shas = {}, {}
        with self.conn.cursor() as cur:
            cur.execute("TRUNCATE jobs, job_descriptions, job_liveness, " + ", ".join(dedupe_roles.PERSONAL))
            for name, live, days in (("live", True, None), ("old", False, 90), ("recent", False, 10), ("applied", False, 90), ("unarchived", False, 90)):
                cur.execute("INSERT INTO jobs (fingerprint, target_id, company, title, url, is_active, closed_at) VALUES (%s, 't', 'C', 'T', 'https://x.test', %s,"
                            " NOW() - make_interval(days => %s)) RETURNING id", (name, live, days))
                self.ids[name] = cur.fetchone()[0]
                self.shas[name] = hashlib.sha1(name.encode()).hexdigest()
                cur.execute("INSERT INTO job_descriptions (fingerprint, description, desc_sha1, chars) VALUES (%s, 'text', %s, 4)", (name, self.shas[name]))
                cur.execute("INSERT INTO job_liveness (job_id, state) VALUES (%s, 'closed')", (self.ids[name],))
            cur.execute("INSERT INTO job_liveness (job_id, state) VALUES (999999, 'closed')")
            cur.execute(f"INSERT INTO {dedupe_roles.PERSONAL[0]} (job_id) VALUES (%s)", (self.ids["applied"],))
        self.conn.commit()
        self.archived = {v for k, v in self.shas.items() if k != "unarchived"}

    def left(self):
        with self.conn.cursor() as cur:
            cur.execute("SELECT fingerprint FROM job_descriptions")
            texts = {r[0] for r in cur.fetchall()}
            cur.execute("SELECT job_id FROM job_liveness")
            checks = {r[0] for r in cur.fetchall()}
            cur.execute("SELECT COUNT(*) FROM jobs")
            return texts, checks, cur.fetchone()[0]

    def test_counting_deletes_nothing(self):
        before = self.left()
        out = retention.closed_roles(self.conn, self.archived)
        self.assertEqual((out["texts"], out["texts_not_archived"], out["checks"]), (1, 1, 4))
        self.assertEqual(self.left(), before)

    def test_only_what_is_old_archived_and_nobodys_goes(self):
        out = retention.closed_roles(self.conn, self.archived, apply=True)
        texts, checks, jobs = self.left()
        self.assertEqual(texts, {"live", "recent", "applied", "unarchived"})
        self.assertEqual(checks, {self.ids["live"], self.ids["recent"]})
        self.assertEqual((jobs, out["texts"], out["checks"]), (5, 1, 4))
        self.assertEqual(retention.closed_roles(self.conn, self.archived, apply=True)["texts"], 0)


if __name__ == "__main__":
    unittest.main()
