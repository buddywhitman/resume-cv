"""Confirms record_target_health() actually persists the drift classification, not just
that classify_health_status() is correct in isolation - the class of bug this whole
feature exists to catch is a wired-looking function nothing calls with real values.

Needs a reachable Postgres (DATABASE_URL / .env), like the other DB-backed suites.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import scraper as S


class TestRecordTargetHealthDrift(unittest.TestCase):
    def setUp(self):
        dsn = os.getenv("DATABASE_URL", "postgresql://localhost/job_alerts")
        try:
            self.db = S.DB(dsn)
        except Exception as e:
            self.skipTest(f"no database configured: {e}")
        self.target_id = "test_drift_target_zz"
        with self.db.conn.cursor() as cur:
            cur.execute("DELETE FROM target_health WHERE target_id = %s;", (self.target_id,))
        self.db.conn.commit()

    def tearDown(self):
        with self.db.conn.cursor() as cur:
            cur.execute("DELETE FROM target_health WHERE target_id = %s;", (self.target_id,))
            cur.execute("DELETE FROM target_reads WHERE target_id = %s;", (self.target_id,))
            cur.execute("DELETE FROM target_repairs WHERE target_id = %s;", (self.target_id,))
        self.db.conn.commit()
        self.db.conn.close()

    def _row(self):
        with self.db.conn.cursor() as cur:
            cur.execute(
                "SELECT status, jobs_found_max, apply_host, prev_apply_host, degraded_reason "
                "FROM target_health WHERE target_id = %s;", (self.target_id,))
            return cur.fetchone()

    def test_healthy_history_then_a_collapse_is_stored_as_degraded(self):
        target = {"id": self.target_id, "name": "Drift Test Co", "scrape_method": "greenhouse_api"}

        # Three healthy runs build up jobs_found_max.
        for _ in range(3):
            self.db.record_target_health(target, "ok", jobs_found=800, jobs_inserted=0,
                                         jobs_kept=800, apply_host="boards.greenhouse.io")
        status, jobs_max, host, prev_host, reason = self._row()
        self.assertEqual(status, "ok")
        self.assertEqual(jobs_max, 800)
        self.assertEqual(host, "boards.greenhouse.io")

        # A vendor migration: same mechanical "ok", collapsed count, new host.
        self.db.record_target_health(target, "ok", jobs_found=1, jobs_inserted=0,
                                     jobs_kept=1, apply_host="www.bing.com")
        status, jobs_max, host, prev_host, reason = self._row()
        self.assertEqual(status, "degraded")
        self.assertEqual(prev_host, "boards.greenhouse.io", "prev_apply_host must lag by one run")
        self.assertIn("apply host changed", reason)
        # History must not have been erased by the bad run - a later real fix needs it.
        self.assertEqual(jobs_max, 800)

    def test_what_the_gate_refused_is_kept_with_the_read(self):
        target = {"id": self.target_id, "name": "Drift Test Co", "scrape_method": "custom_site"}
        self.db.record_target_health(target, "ok", jobs_found=5, jobs_kept=2,
                                     read={"dropped": {"title": 2, "link": 1, "titles": ["Neck Creams", "Investors"]}})
        self.db.record_target_health(target, "ok", jobs_found=2, jobs_kept=2, read={"dropped": {}})
        with self.db.conn.cursor() as cur:
            cur.execute("SELECT dropped FROM target_reads WHERE target_id = %s ORDER BY run_at", (self.target_id,))
            self.assertEqual([r[0] for r in cur.fetchall()], [{"title": 2, "link": 1, "titles": ["Neck Creams", "Investors"]}, None])

    def test_degraded_does_not_increment_consecutive_failures(self):
        """A degraded target is still reachable; it must be scraped at full frequency,
        not backed off like a genuinely dead host."""
        target = {"id": self.target_id, "name": "Drift Test Co", "scrape_method": "greenhouse_api"}
        self.db.record_target_health(target, "ok", jobs_found=800, jobs_kept=800,
                                     apply_host="boards.greenhouse.io")
        self.db.record_target_health(target, "ok", jobs_found=1, jobs_kept=1,
                                     apply_host="www.bing.com")
        backoff = self.db.load_target_backoff()
        self.assertEqual(backoff.get(self.target_id, (0, 0))[0], 0,
                         "a degraded (but mechanically ok) run must not count as a failure")

    def test_a_genuine_error_after_history_is_error_not_degraded(self):
        """The mechanical status still wins when the scraper actually failed - drift
        classification only applies to status == 'ok'."""
        target = {"id": self.target_id, "name": "Drift Test Co", "scrape_method": "greenhouse_api"}
        self.db.record_target_health(target, "ok", jobs_found=800, jobs_kept=800,
                                     apply_host="boards.greenhouse.io")
        self.db.record_target_health(target, "error", jobs_found=0, error_message="boom")
        status, *_ = self._row()
        self.assertEqual(status, "error")


if __name__ == "__main__":
    unittest.main(verbosity=2)
