"""corpus_archive.py against a real Postgres: each text once, every version findable, finished
days only, and the résumé snapshot carries no account id."""
import datetime as dt
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import corpus_archive  # noqa: E402
import datasets  # noqa: E402

DB = os.getenv("DATABASE_URL", "")
DAY1, DAY2, TODAY = dt.date(2026, 12, 3), dt.date(2026, 12, 4), dt.date(2026, 12, 5)


def at(day, hour=12):
    return dt.datetime.combine(day, dt.time(hour), dt.timezone.utc)


@unittest.skipUnless(DB, "needs DATABASE_URL")
class Archive(unittest.TestCase):
    def setUp(self):
        import psycopg2

        import db_schema
        import resume_corpus
        self.conn = psycopg2.connect(DB)
        with self.conn.cursor() as cur:
            cur.execute("CREATE SCHEMA corpus_test; SET search_path TO corpus_test")
            cur.execute("CREATE TABLE jobs (fingerprint TEXT, company TEXT, title TEXT, location TEXT,"
                        " url TEXT, target_id TEXT)")
            cur.execute(db_schema.JOB_DESCRIPTIONS_SQL)
            cur.execute(resume_corpus.SCHEMA_SQL)
        self.root = Path(tempfile.mkdtemp())

    def tearDown(self):
        self.conn.rollback()
        self.conn.close()

    def add(self, fp, sha_char, text, when, company="Acme"):
        with self.conn.cursor() as cur:
            cur.execute("INSERT INTO jobs VALUES (%s,%s,'Engineer','Pune','u','t')", (fp, company))
            cur.execute("INSERT INTO job_descriptions (fingerprint, description, desc_sha1, chars, changed_at)"
                        " VALUES (%s,%s,%s,%s,%s)", (fp, text, sha_char * 40, len(text), when))

    def texts(self, day):
        import pyarrow.parquet as pq
        p = self.root / "jd_text" / f"date={day}" / datasets.PART
        return pq.ParquetFile(p).read().to_pylist()

    def test_each_text_once_and_only_finished_days(self):
        self.add("a", "1", "Same company text", at(DAY1))
        self.add("b", "1", "Same company text", at(DAY1))
        self.add("c", "2", "Another posting", at(DAY2))
        self.add("d", "1", "Same company text", at(DAY2))
        self.add("e", "3", "Still being written", at(TODAY))
        out = corpus_archive.run(self.conn, self.root, today=TODAY, cfg={})
        self.assertEqual([(d["day"], d["postings"], d["new_texts"]) for d in out["days"]],
                         [("2026-12-03", 2, 1), ("2026-12-04", 2, 1)])
        self.assertEqual([r["text"] for r in self.texts(DAY2)], ["Another posting"])
        again = corpus_archive.run(self.conn, self.root, today=TODAY, cfg={})
        self.assertEqual(again["days"], [])

    def test_resume_snapshot_has_no_account_id_and_follows_deletions(self):
        import pyarrow.parquet as pq
        with self.conn.cursor() as cur:
            cur.execute("INSERT INTO resume_corpus (clerk_id, body, body_sha1, consent_version)"
                        " VALUES ('user_secret','[NAME] engineer','abc','v')")
        path, n = corpus_archive.snapshot_resumes(self.conn, self.root)
        self.assertEqual(n, 1)
        self.assertNotIn("user_secret", str(pq.ParquetFile(path).read().to_pylist()))
        with self.conn.cursor() as cur:
            cur.execute("DELETE FROM resume_corpus")
        path, n = corpus_archive.snapshot_resumes(self.conn, self.root)
        self.assertEqual(pq.ParquetFile(path).read().num_rows, 0)


class Bucket(unittest.TestCase):
    def test_the_private_bucket_is_never_the_datasets_one(self):
        keys = ("R2_ACCOUNT_ID", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "R2_BUCKET", "R2_PRIVATE_BUCKET")
        old = {k: os.environ.get(k) for k in keys}
        try:
            for k in keys:
                os.environ[k] = "x"
            self.assertIsNone(corpus_archive.private_r2())
            os.environ["R2_PRIVATE_BUCKET"] = "y"
            self.assertEqual(corpus_archive.private_r2()["bucket"], "y")
        finally:
            for k, v in old.items():
                os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)


if __name__ == "__main__":
    unittest.main()
