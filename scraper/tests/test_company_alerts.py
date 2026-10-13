"""company_alerts.py - company-wise tracking and the notification log it feeds.

The one thing that actually mattered to get right: tracking a company must NOT flood
the new subscriber with every pre-existing posting at that company as if each were a
fresh "new role" notification. sync_notifications() scans forward from a per-user
watermark, and track() seeds that watermark to "now" specifically so history never
counts as new. This needs a real Postgres (uses live jobs rows for realistic company
names), so it's skipped when one isn't reachable rather than mocked - the watermark
math is exactly the kind of off-by-one that a mock would paper over.
"""
import os
import sys
import unittest
import uuid

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import dashboard as d
import company_alerts as ca


class TestCompanyAlerts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not d.db_pool:
            raise unittest.SkipTest("no reachable Postgres")
        cls.conn = d.db_pool.getconn()
        with cls.conn.cursor() as cur:
            cur.execute(ca.SCHEMA_SQL)
            cur.execute("SELECT company FROM jobs WHERE is_active LIMIT 1;")
            row = cur.fetchone()
        if not row:
            raise unittest.SkipTest("no active jobs to test against")
        cls.conn.commit()
        cls.company = row[0]

    @classmethod
    def tearDownClass(cls):
        d.db_pool.putconn(cls.conn)

    def setUp(self):
        self.clerk_id = f"test_ca_{uuid.uuid4().hex[:12]}"

    def tearDown(self):
        with self.conn.cursor() as cur:
            cur.execute("DELETE FROM company_alert_notifications WHERE clerk_id = %s", (self.clerk_id,))
            cur.execute("DELETE FROM tracked_companies WHERE clerk_id = %s", (self.clerk_id,))
            cur.execute("DELETE FROM company_alert_sync_state WHERE clerk_id = %s", (self.clerk_id,))
            cur.execute("DELETE FROM jobs WHERE fingerprint LIKE %s", (f"test-ca-fp-{self.clerk_id}%",))
        self.conn.commit()

    def test_track_and_untrack_round_trip(self):
        tracked = ca.track(self.conn, self.clerk_id, self.company)
        self.assertIn(self.company, tracked)
        tracked = ca.untrack(self.conn, self.clerk_id, self.company)
        self.assertNotIn(self.company, tracked)

    def test_tracking_twice_is_idempotent(self):
        first = ca.track(self.conn, self.clerk_id, self.company)
        second = ca.track(self.conn, self.clerk_id, self.company)
        self.assertEqual(first, second)

    def test_tracking_a_company_does_not_flood_with_its_history(self):
        """The regression this whole module exists to prevent: a company with existing
        postings must not dump all of them as "new" notifications the moment someone
        tracks it."""
        ca.track(self.conn, self.clerk_id, self.company)
        ca.sync_notifications(self.conn, self.clerk_id)
        notifs = ca.list_notifications(self.conn, self.clerk_id)
        self.assertEqual(notifs, [])

    def test_a_genuinely_new_posting_after_tracking_does_notify(self):
        ca.track(self.conn, self.clerk_id, self.company)
        ca.sync_notifications(self.conn, self.clerk_id)
        fp = f"test-ca-fp-{self.clerk_id}"
        with self.conn.cursor() as cur:
            cur.execute("SELECT COALESCE(MAX(id), 0) + 1 FROM jobs;")
            new_id = cur.fetchone()[0]
            cur.execute(
                "INSERT INTO jobs (id, fingerprint, target_id, company, title, url, "
                "is_active, scraped_at, last_seen_at) "
                "VALUES (%s, %s, 'test-target', %s, 'New Test Role', "
                "'https://example.com/x', TRUE, NOW(), NOW());",
                (new_id, fp, self.company))
        self.conn.commit()

        ca.sync_notifications(self.conn, self.clerk_id)
        notifs = ca.list_notifications(self.conn, self.clerk_id)
        self.assertEqual(len(notifs), 1)
        self.assertEqual(notifs[0]["company"], self.company)

    def test_mark_read_scopes_to_the_right_user(self):
        ca.track(self.conn, self.clerk_id, self.company)
        fp = f"test-ca-fp-{self.clerk_id}"
        with self.conn.cursor() as cur:
            cur.execute("SELECT COALESCE(MAX(id), 0) + 1 FROM jobs;")
            new_id = cur.fetchone()[0]
            cur.execute(
                "INSERT INTO jobs (id, fingerprint, target_id, company, title, url, "
                "is_active, scraped_at, last_seen_at) "
                "VALUES (%s, %s, 'test-target', %s, 'Role', 'https://example.com/y', "
                "TRUE, NOW(), NOW());", (new_id, fp, self.company))
        self.conn.commit()
        ca.sync_notifications(self.conn, self.clerk_id)
        self.assertEqual(ca.unread_count(self.conn, self.clerk_id), 1)
        ca.mark_read(self.conn, self.clerk_id)
        self.assertEqual(ca.unread_count(self.conn, self.clerk_id), 0)

    def test_max_tracked_is_enforced(self):
        with self.conn.cursor() as cur:
            cur.execute("SELECT DISTINCT company FROM jobs WHERE is_active LIMIT %s;",
                       (ca.MAX_TRACKED + 1,))
            companies = [r[0] for r in cur.fetchall()]
        if len(companies) <= ca.MAX_TRACKED:
            self.skipTest("not enough distinct live companies to exercise the cap")
        for c in companies[:ca.MAX_TRACKED]:
            ca.track(self.conn, self.clerk_id, c)
        with self.assertRaises(ValueError):
            ca.track(self.conn, self.clerk_id, companies[ca.MAX_TRACKED])
        with self.conn.cursor() as cur:
            cur.execute("DELETE FROM tracked_companies WHERE clerk_id = %s;", (self.clerk_id,))
        self.conn.commit()

    def test_search_companies_only_returns_active_matches(self):
        results = ca.search_companies(self.conn, self.company[:4])
        self.assertIn(self.company, results)

    def test_company_variants_expansion_contains_aliases(self):
        jpm_variants = {v.lower() for v in ca.company_variants("JPMorgan Chase")}
        self.assertIn("jpmc", jpm_variants)
        self.assertIn("jpmorganchase", jpm_variants)
        self.assertIn("jpmorgan chase", jpm_variants)

        tcs_variants = {v.lower() for v in ca.company_variants("Tata Consultancy Services")}
        self.assertIn("tcs", tcs_variants)
        self.assertIn("tata consultancy services", tcs_variants)

    def test_search_companies_deduplication_and_canonicalization(self):
        from unittest.mock import MagicMock
        mock_idx = MagicMock()
        mock_idx.find.return_value = ["Jpmc", "JPMorganChase", "JPMorgan Chase", "Tata Consultancy Services", "TCS"]
        res = ca.search_companies(self.conn, "jp", index=mock_idx)
        # Should dedupe to canonical names without duplicate cards
        self.assertEqual(res.count("JPMorgan Chase"), 1)
        self.assertEqual(res.count("Tata Consultancy Services"), 1)
        self.assertNotIn("Jpmc", res)
        self.assertNotIn("TCS", res)

    def test_tracking_matches_company_variants_in_sync_notifications(self):
        # Tracking canonical name "JPMorgan Chase" should notify on variant "jpmc"
        ca.track(self.conn, self.clerk_id, "JPMorgan Chase")
        ca.sync_notifications(self.conn, self.clerk_id)
        fp = f"test-ca-fp-{self.clerk_id}-variant"
        with self.conn.cursor() as cur:
            cur.execute("SELECT COALESCE(MAX(id), 0) + 1 FROM jobs;")
            new_id = cur.fetchone()[0]
            cur.execute(
                "INSERT INTO jobs (id, fingerprint, target_id, company, title, url, "
                "is_active, scraped_at, last_seen_at) "
                "VALUES (%s, %s, 'test-target', 'jpmc', 'Software Engineer', "
                "'https://example.com/jpmc', TRUE, NOW(), NOW());",
                (new_id, fp))
        self.conn.commit()

        ca.sync_notifications(self.conn, self.clerk_id)
        notifs = ca.list_notifications(self.conn, self.clerk_id)
        self.assertEqual(len(notifs), 1)
        self.assertEqual(notifs[0]["company"], "JPMorgan Chase")


if __name__ == "__main__":
    unittest.main(verbosity=2)
