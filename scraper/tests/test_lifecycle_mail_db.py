"""Reminders and come-back letters against a real database, run day after day as cron runs them."""
import os
import sys
import unittest
import uuid
from datetime import datetime, timedelta, timezone
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import psycopg2

import activation_email as A
import email_alerts
import mail_budget as M
import reminder_email as R

DSN = os.getenv("DATABASE_URL", "")
DAY = timedelta(days=1)


class Pool:
    left = 500

    def __init__(self):
        self.to = []

    def send(self, to, subject, text, body, headers=None):
        self.to.append((to, subject))
        return "brevo", "id"


@unittest.skipUnless(DSN, "needs a database")
class Days(unittest.TestCase):
    def setUp(self):
        self.conn = psycopg2.connect(DSN)
        self.tag = "lm" + uuid.uuid4().hex[:10]
        self.now = datetime.now(timezone.utc)
        with self.conn.cursor() as cur:
            cur.execute(M.SCHEMA_SQL)
            cur.execute("INSERT INTO jobs (title, company, url, fingerprint, target_id, is_active) VALUES "
                        "('Analyst','Acme',%s,%s,'t',TRUE) RETURNING id;", (f"https://x.test/{self.tag}", self.tag))
            self.job = cur.fetchone()[0]
        self.conn.commit()

    def tearDown(self):
        self.conn.rollback()
        with self.conn.cursor() as cur:
            like = (self.tag + "%",)
            for t in ("activation_sends", "reminder_sends", "apply_events", "feed_daily", "notification_events"):
                cur.execute("SELECT to_regclass(%s);", (t,))
                if cur.fetchone()[0]:
                    cur.execute(f"DELETE FROM {t} WHERE clerk_id LIKE %s;", like)
            cur.execute("DELETE FROM user_job_applications WHERE job_id = %s;", (self.job,))
            cur.execute("DELETE FROM users WHERE clerk_id LIKE %s;", like)
            cur.execute("DELETE FROM jobs WHERE id = %s;", (self.job,))
            cur.execute("DELETE FROM email_suppressions WHERE address_hash = ANY(%s);",
                        ([email_alerts.address_hash(f"{self.tag}-{n}@example.com") for n in ("dead", "off")],))
        self.conn.commit()
        self.conn.close()

    def _user(self, name, days_old=60, plan="free", onboarded=True, role="member", tracker=None):
        clerk, then = f"{self.tag}-{name}", self.now - days_old * DAY
        with self.conn.cursor() as cur:
            cur.execute("INSERT INTO users (clerk_id, email, plan_tier, platform_role, created_at) VALUES (%s,%s,%s,%s,%s) "
                        "RETURNING id;", (clerk, f"{clerk}@example.com", plan, role, then))
            uid = cur.fetchone()[0]
            cur.execute("INSERT INTO user_preferences (user_id, onboarding_completed) VALUES (%s,%s);", (uid, onboarded))
            if tracker:
                cur.execute("INSERT INTO user_job_applications (user_id, job_id, status, updated_at) VALUES (%s,%s,%s,%s);",
                            (uid, self.job, tracker, then))
        self.conn.commit()
        return clerk

    def _mine(self, pool):
        return [(to.split("@")[0].removeprefix(self.tag + "-"), s) for to, s in pool.to if to.startswith(self.tag)]

    def _due(self, now=None):
        with self.conn.cursor() as cur:
            return {a.clerk.removeprefix(self.tag + "-"): kind for kind, a, _, _ in A.due_letters(cur, now or self.now)
                    if a.clerk.startswith(self.tag)}

    def test_each_kind_of_person_gets_their_own_letter(self):
        self._user("blank", onboarded=False)
        self._user("looker", days_old=10)
        self._user("keeper", tracker="saved")
        self._user("gone", days_old=90, plan="pro", tracker="applied")
        self._user("staff", role="admin")
        keen = self._user("keen", days_old=40)
        with self.conn.cursor() as cur:
            cur.execute("INSERT INTO apply_events (clerk_id, job_id, surface, created_at) "
                        "SELECT %s, g, 'feed_exact', %s FROM generate_series(1,10) g;", (keen, self.now - DAY))
            cur.execute("INSERT INTO feed_daily (clerk_id, day, views, max_exact, last_at) VALUES (%s, %s, 1, 321, %s);",
                        (keen, self.now.date(), self.now))
        self.conn.commit()
        self.assertEqual(self._due(), {"blank": "profile", "looker": "first_apply", "keeper": "tracker",
                                       "gone": "dormant", "keen": "limit"})

    def test_six_months_of_silence(self):
        """Someone who never answers hears less and less, and never two letters in four days."""
        self._user("quiet", days_old=10, tracker="saved")
        sent = []
        for d in range(180):
            now, pool = self.now + d * DAY, Pool()
            with mock.patch.object(A.analytics, "capture"):
                R.run(self.conn, now, pool=pool, sleep=lambda s: None)
                A.run(self.conn, lambda c, n, since=None: [], now=now, pool=pool, sleep=lambda s: None)
            mine = self._mine(pool)
            self.assertLessEqual(len(mine), 1)
            sent += [(d, s) for _, s in mine]
        days = [d for d, _ in sent]
        self.assertEqual(len(days), M.STOP_AFTER, sent)
        self.assertGreaterEqual(min(b - a for a, b in zip(days, days[1:])), 7)
        self.assertTrue(any("tracker" in s for _, s in sent) and any("still open" in s and "Analyst" in s for _, s in sent), sent)

    def test_a_switch_turned_off_is_respected(self):
        clerk = self._user("off", tracker="saved")
        M.sync_blocked(self.conn, lambda path: {"contacts": [
            {"email": f"{clerk}@example.com", "reason": {"code": "unsubscribedViaEmail"}},
            {"email": f"{self.tag}-dead@example.com", "reason": {"code": "hardBounce"}}]})
        self._user("dead", tracker="saved")
        pool = Pool()
        R.run(self.conn, self.now, pool=pool, sleep=lambda s: None)
        A.run(self.conn, lambda c, n, since=None: [], now=self.now, pool=pool, sleep=lambda s: None)
        self.assertEqual(self._mine(pool), [])

    def test_volume_grows_by_half_a_day_at_most(self):
        with self.conn.cursor() as cur:
            before = M.ramp(cur, self.now + 400 * DAY)
            self.assertEqual(before, M.START)
            cur.execute("INSERT INTO activation_sends (clerk_id, sent_at, roles) SELECT %s || g, %s, 1 "
                        "FROM generate_series(1,60) g;", (self.tag, self.now + 399 * DAY))
            self.assertEqual(M.ramp(cur, self.now + 400 * DAY), 90)
            cur.execute("INSERT INTO reminder_sends (clerk_id, sent_at, items) SELECT %s || g, %s, 1 "
                        "FROM generate_series(1,30) g;", (self.tag, self.now + 400 * DAY))
            self.assertEqual(M.ramp(cur, self.now + 400 * DAY), 60)

    def test_a_plan_on_hold_is_noticed_written_about_twice_and_forgotten_once_it_runs(self):
        import dodo_payments
        import reconcile_subscriptions as RS
        clerk, cust = self._user("held", days_old=90), "cus_" + self.tag
        with self.conn.cursor() as cur:
            cur.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS paused_tier TEXT;"
                        "ALTER TABLE users ADD COLUMN IF NOT EXISTS paused_at TIMESTAMPTZ;"
                        "ALTER TABLE users ADD COLUMN IF NOT EXISTS dodo_customer_id TEXT;")
            cur.execute("UPDATE users SET dodo_customer_id = %s WHERE clerk_id = %s;", (cust, clerk))
        self.conn.commit()
        held = [{"status": "on_hold", "product_id": "", "metadata": {"tier": "pro"}, "subscription_id": "s"}]
        runs = [{**held[0], "status": "active"}]
        self.assertEqual([dodo_payments.paused_tier(x) for x in (held, runs, held + runs, [], [{**held[0], "status": "cancelled"}])],
                         ["pro", "", "", "", ""])
        with mock.patch.object(RS, "past_customers", lambda conn: [cust]):
            self.assertEqual(RS.sweep_paused(self.conn, lambda c: held, False)["updated"], 0)
            self.assertEqual(RS.sweep_paused(self.conn, lambda c: held, True)["updated"], 1)
            self.assertEqual(RS.sweep_paused(self.conn, lambda c: held, True)["updated"], 0)    # keeps its date

            def down(c):
                raise OSError
            self.assertEqual(RS.sweep_paused(self.conn, down, True)["errors"], 1)
        pool, got = Pool(), []
        for d in range(1, 60):
            n = len(pool.to)
            A.run(self.conn, lambda *a: [], self.now + d * DAY, pool=pool, sleep=lambda s: None)
            got += [(d, subj) for to, subj in pool.to[n:] if to == f"{clerk}@example.com"]
        paused = [d for d, subj in got if "paused" in subj]
        self.assertEqual(len(paused), 2, got)
        self.assertGreaterEqual(paused[0], 3)
        self.assertGreaterEqual(paused[1] - paused[0], 14)
        with mock.patch.object(RS, "past_customers", lambda conn: [cust]):
            RS.sweep_paused(self.conn, lambda c: runs, True)
        with self.conn.cursor() as cur:
            cur.execute("SELECT paused_tier, paused_at FROM users WHERE clerk_id = %s;", (clerk,))
            self.assertEqual(cur.fetchone(), (None, None))


if __name__ == "__main__":
    unittest.main()
