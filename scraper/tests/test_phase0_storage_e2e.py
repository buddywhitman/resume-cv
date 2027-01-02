"""Phase 0 against a real Postgres: descriptions are stored at ingest, liveness closes and the
board scan revives. Needs DATABASE_URL (CI's Postgres service, or a local scratch database).

    DATABASE_URL=postgresql://postgres:postgres@localhost/job_alerts python -m unittest tests.test_phase0_storage_e2e
"""
import os
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

DSN = os.getenv("DATABASE_URL", "")


@unittest.skipUnless(DSN, "needs DATABASE_URL")
class TestPhase0Storage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import psycopg2
        import scraper as S
        import liveness as L
        cls.S, cls.L = S, L
        cls.db = S.DB(DSN)
        cls.conn = psycopg2.connect(DSN)
        cls.conn.autocommit = True
        cls.tid = f"phase0-test-{int(time.time())}"

    @classmethod
    def tearDownClass(cls):
        with cls.conn.cursor() as cur:
            cur.execute("DELETE FROM job_liveness WHERE job_id IN (SELECT id FROM jobs WHERE target_id = %s)", (cls.tid,))
            cur.execute("DELETE FROM job_descriptions WHERE fingerprint IN (SELECT fingerprint FROM jobs WHERE target_id = %s)",
                        (cls.tid,))
            cur.execute("DELETE FROM jobs WHERE target_id = %s", (cls.tid,))
        cls.conn.close()

    def posting(self, n, desc):
        p = self.S.JobPosting(target_id=self.tid, company="Acme", title=f"Data Analyst {n}",
                              url=f"https://boards.greenhouse.io/acme-phase0/jobs/{900000 + n}",
                              location="Bengaluru, India", description=desc)
        p.compute_fingerprint()
        return p

    def test_description_stored_with_trace_and_change_detection(self):
        p = self.posting(1, "A bachelor's degree is not required; equivalent experience welcome. "
                            "You will build dashboards in SQL for the payments team.")
        self.db.insert_many([p])
        with self.conn.cursor() as cur:
            cur.execute("SELECT description, evidence->>'education_policy', changed_at FROM job_descriptions "
                        "WHERE fingerprint = %s", (p.fingerprint,))
            text, policy, changed = cur.fetchone()
        self.assertIn("dashboards in SQL", text)
        self.assertEqual(policy, "negated")
        # Same text again: changed_at stays. New text: it moves.
        self.db.insert_many([p])
        with self.conn.cursor() as cur:
            cur.execute("SELECT changed_at FROM job_descriptions WHERE fingerprint = %s", (p.fingerprint,))
            self.assertEqual(cur.fetchone()[0], changed)
        p2 = self.posting(1, "Rewritten: you will own the SQL dashboards and the alerting for payments.")
        self.db.insert_many([p2])
        with self.conn.cursor() as cur:
            cur.execute("SELECT changed_at > %s FROM job_descriptions WHERE fingerprint = %s", (changed, p.fingerprint))
            self.assertTrue(cur.fetchone()[0])

    def test_stored_markup_is_read_again_from_our_copy(self):
        """refresh_postings --stored-markup corrects the tags and the text, and no longer picks the row."""
        import description_store as D
        import refresh_postings as R
        p = self.posting(4, "You will analyse retail data every day. 8+ years of experience in SQL, "
                            "including at least 2 years leading a team.")
        self.db.insert_many([p])
        raw = ("&lt;p&gt;You will analyse retail data every day.&lt;/p&gt;&lt;ul&gt;&lt;li&gt;8+ years of experience in SQL, "
               "including at least 2 years leading a team.&lt;/li&gt;&lt;/ul&gt;")
        with self.conn.cursor() as cur:
            cur.execute("UPDATE job_descriptions SET description = %s, desc_sha1 = %s WHERE fingerprint = %s RETURNING changed_at",
                        (raw, D.digest(raw), p.fingerprint))
            changed = cur.fetchone()[0]
            cur.execute("UPDATE jobs SET yoe_min = 2 WHERE fingerprint = %s", (p.fingerprint,))

        def row():
            with self.conn.cursor() as cur:
                cur.execute("SELECT j.yoe_min, d.description, d.changed_at FROM jobs j JOIN job_descriptions d USING (fingerprint)"
                            " WHERE fingerprint = %s", (p.fingerprint,))
                return cur.fetchone()

        import psycopg2
        conn = psycopg2.connect(DSN)
        undo = R._write_undo
        try:
            R._write_undo = lambda log: None
            R.stored_pass(conn, 5, apply=False)
            self.assertEqual(row()[:2], (2, raw))                       # a dry run writes nothing
            R.stored_pass(conn, 5, apply=True)
        finally:
            R._write_undo = undo
            conn.close()
        years, text, at = row()
        self.assertEqual(years, 8)
        self.assertNotIn("&lt;", text)
        self.assertEqual(at, changed)                                   # the employer changed nothing

    def test_pages_read_before_the_time_ran_out_are_kept(self):
        """refresh_postings saves each batch; a host that throttled one batch is left alone in the next."""
        import contextlib
        import io
        import sys
        from unittest import mock

        import refresh_postings as R
        posts = [self.posting(20 + i, f"Analyst role {i}. You will analyse payments data with SQL.") for i in range(3)]
        self.db.insert_many(posts)
        prints = [p.fingerprint for p in posts]
        with self.conn.cursor() as cur:
            cur.execute("UPDATE jobs SET refreshed_at = NOW() WHERE refreshed_at IS NULL AND NOT fingerprint = ANY(%s)"
                        " RETURNING id", (prints,))
            others = [r[0] for r in cur.fetchall()]
        seen = []

        async def chunk(rows, targets, concurrency, paused):
            seen.append((len(rows), dict(paused)))
            paused["slow.example"] = "60"
            clock[0] += 400
            return {}
        clock = [0.0]
        try:
            with mock.patch.object(R, "run_chunk", chunk), mock.patch.object(R.time, "monotonic", lambda: clock[0]), \
                    mock.patch.object(R, "BATCH_PER_WORKER", 1), contextlib.redirect_stdout(io.StringIO()) as out, \
                    mock.patch.object(sys, "argv", ["x", "--apply", "--limit", "3", "--concurrency", "1", "--minutes", "10",
                                                    "--dsn", DSN]):
                R.main()
            with self.conn.cursor() as cur:
                cur.execute("SELECT COUNT(*) FROM jobs WHERE refreshed_at IS NOT NULL AND fingerprint = ANY(%s)", (prints,))
                self.assertEqual(cur.fetchone()[0], 2)
        finally:
            with self.conn.cursor() as cur:
                cur.execute("UPDATE jobs SET refreshed_at = NULL WHERE id = ANY(%s)", (others,))
        self.assertEqual(seen, [(1, {}), (1, {"slow.example": "60"})])
        self.assertIn("time is up: 2 of 3 read", out.getvalue())

    def test_liveness_close_then_board_revives(self):
        p = self.posting(2, "Analyst role. You will analyse payments data with SQL and Python every day.")
        self.db.insert_many([p])
        with self.conn.cursor() as cur:
            cur.execute("SELECT id FROM jobs WHERE fingerprint = %s", (p.fingerprint,))
            jid = cur.fetchone()[0]
        now = time.time()
        res = [{"id": jid, "url": p.url, "state": self.L.CLOSED, "reason": "greenhouse_api_404",
                "http_status": 404, "checked_ts": now}]
        stats = self.L.apply_results(self.conn, res, apply=True)
        self.assertEqual(stats["closed"], 1)
        with self.conn.cursor() as cur:
            cur.execute("SELECT is_active, closed_reason FROM jobs WHERE id = %s", (jid,))
            self.assertEqual(cur.fetchone(), (False, "greenhouse_api_404"))
        # The board lists it again: touch_seen revives it and clears the close.
        self.db.touch_seen(self.tid, [p.fingerprint])
        with self.conn.cursor() as cur:
            cur.execute("SELECT is_active, closed_at FROM jobs WHERE id = %s", (jid,))
            self.assertEqual(cur.fetchone(), (True, None))

    def test_unknown_never_closes(self):
        p = self.posting(3, "Analyst role. You will analyse logistics data with SQL and Python every day.")
        self.db.insert_many([p])
        with self.conn.cursor() as cur:
            cur.execute("SELECT id FROM jobs WHERE fingerprint = %s", (p.fingerprint,))
            jid = cur.fetchone()[0]
        res = [{"id": jid, "url": p.url, "state": self.L.UNKNOWN, "reason": "http_429", "http_status": 429,
                "checked_ts": time.time()}]
        self.L.apply_results(self.conn, res, apply=True)
        with self.conn.cursor() as cur:
            cur.execute("SELECT j.is_active, l.state, l.unknown_runs FROM jobs j JOIN job_liveness l ON l.job_id = j.id "
                        "WHERE j.id = %s", (jid,))
            self.assertEqual(cur.fetchone(), (True, "unknown", 1))

    def test_export_selects_rows_without_a_clean_board_scan(self):
        rows = self.L.export_candidates(self.conn, 100000)
        self.assertTrue(any(r["target_id"] == self.tid for r in rows))


if __name__ == "__main__":
    unittest.main()
