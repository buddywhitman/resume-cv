"""Weekly emails from a public /jobs page: asked, confirmed, sent once a week, stopped. Real database."""
import os
import re
import sys
import unittest
import urllib.parse
import uuid
from datetime import datetime, timedelta, timezone
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import psycopg2

import dashboard
import email_unsubscribe as eu
import hub_alerts as H
import job_hubs
import mail_budget

DSN = os.getenv("DATABASE_URL", "")
DAY = timedelta(days=1)
BASE = "https://jobs.guaqai.me"


@unittest.skipUnless(DSN, "needs a database")
class Weekly(unittest.TestCase):
    def setUp(self):
        self.conn = psycopg2.connect(DSN)
        self.tag = "ha" + uuid.uuid4().hex[:10]
        self.email = f"{self.tag}@example.com"
        scope = next(iter(job_hubs.PLACES))
        self.spec = {"kind": "visa", "scope": scope}
        self.path = job_hubs.url_for(self.spec)
        self.scope, self.mails = scope, []
        p = mock.patch.object(H.job_hubs, "resolve", lambda path, index: self.spec if path == self.path else None)
        p.start()
        self.addCleanup(p.stop)
        with self.conn.cursor() as cur:
            cur.execute(H.SCHEMA_SQL + mail_budget.SCHEMA_SQL + eu.SCHEMA_SQL)
            cur.execute("DELETE FROM hub_alerts WHERE email LIKE '%@example.com';")
        self.conn.commit()

    def tearDown(self):
        self.conn.rollback()
        with self.conn.cursor() as cur:
            cur.execute("DELETE FROM hub_alert_sends WHERE alert_id IN (SELECT id FROM hub_alerts WHERE email LIKE %s);", (self.tag + "%",))
            cur.execute("DELETE FROM hub_alerts WHERE email LIKE %s;", (self.tag + "%",))
            cur.execute("DELETE FROM email_unsubscribes WHERE email LIKE %s;", (self.tag + "%",))
            cur.execute("DELETE FROM jobs WHERE target_id = %s;", (self.tag,))
        self.conn.commit()
        self.conn.close()

    def _ask(self, email=None, now=None):
        return H.ask(self.conn, self.email if email is None else email, self.spec, BASE, now, send=lambda *a, **k: self.mails.append(a))

    def _confirm(self, url):
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(url).query))
        return H.confirm(self.conn, q["email"], q["path"], q["token"])

    def _job(self, title, visa=True):
        with self.conn.cursor() as cur:
            cur.execute("INSERT INTO jobs (title, company, url, fingerprint, target_id, is_active, location_scope, visa_supported) "
                        "VALUES (%s,'Acme',%s,%s,%s,TRUE,%s,%s);",
                        (title, "https://x.test/" + uuid.uuid4().hex, uuid.uuid4().hex, self.tag, self.scope, visa))
        self.conn.commit()

    def _run(self, now):
        pool = mock.Mock(left=9, **{"send.return_value": ("brevo", "id")})
        with mock.patch.object(H.analytics, "capture"):
            return H.run(self.conn, {}, BASE, now, pool=pool, sleep=lambda s: None), pool.send.call_args_list

    def test_from_the_form_to_the_last_email(self):
        now = datetime.now(timezone.utc)
        self._job("Already there")
        self.assertEqual(self._ask(), "sent")
        self.assertEqual(self._ask(), "just_asked")                     # pressed twice: one email
        url = re.search(r"Start: (\S+)", self.mails[0][2]).group(1)
        self.assertEqual(self._run(now + 8 * DAY)[0]["due"], 0)         # nothing before they confirm
        self.assertEqual(self._ask(), "sent")                           # the unconfirmed row was cleared
        self.assertFalse(self._confirm(url.replace("token=", "token=x")))
        self.assertTrue(self._confirm(url))
        self.assertEqual(self._ask(now=now + 2 * DAY), "already")
        self.assertEqual(self._run(now + 8 * DAY)[0]["nothing_new"], 1)
        self._job("Nurse")
        self._job("Nurse")
        self._job("No sponsorship stated", visa=None)
        report, sent = self._run(now + 8 * DAY)
        self.assertEqual(report["sent"], 1)
        to, subject, text, _ = sent[0][0]
        self.assertEqual(to, self.email)
        self.assertIn("2 new", subject)
        self.assertEqual(text.count("Nurse - Acme"), 1)
        self.assertNotIn("Already there", text)
        self.assertNotIn("No sponsorship", text)
        self._job("Later")
        self.assertEqual(self._run(now + 9 * DAY)[0]["due"], 0)         # once a week
        self.assertEqual(self._run(now + 16 * DAY)[0]["sent"], 1)
        h = mock.Mock()
        h._send_plain_page = lambda *a: None
        conn = psycopg2.connect(DSN)
        with mock.patch.object(dashboard, "db_pool", mock.Mock(getconn=lambda: conn)):
            dashboard.DashboardHandler._handle_unsubscribe(h, self.email, H.SCOPE, eu.token(self.email, H.SCOPE))
        conn.close()
        with self.conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM hub_alerts WHERE email = %s;", (self.email,))
            self.assertEqual(cur.fetchone()[0], 0)
        self.assertEqual(self._ask(), "sent")                           # they may ask again

    def test_someone_elses_address(self):
        """They can say never, and the form cannot be used to write to many people."""
        with self.conn.cursor() as cur:
            eu.unsubscribe(cur, self.email, H.NEVER)
        self.conn.commit()
        self.assertEqual(self._ask(), "suppressed")
        for bad in ("", "a@b", "a b@example.com", "a@example.com,b@example.com", "a@example.com\nBcc: b@example.com"):
            with self.assertRaises(ValueError):
                self._ask(bad)
        with mock.patch.object(H, "CONFIRM_DAILY_CAP", 2):
            self.assertEqual([self._ask(f"{self.tag}{i}@example.com") for i in range(3)], ["sent", "sent", "day_full"])
        boom = mock.Mock(side_effect=OSError("down"))
        for _ in range(2):                                              # a failed send is never "check your inbox"
            with self.assertRaises(OSError):
                H.ask(self.conn, f"{self.tag}z@example.com", self.spec, BASE, send=boom)
        ip = self.tag
        self.assertEqual([H.ip_ok(ip) for _ in range(6)], [True] * 5 + [False])


class Page(unittest.TestCase):
    def test_only_pages_that_are_not_one_employer(self):
        self.assertTrue(H.offered({"kind": "place"}))
        for spec in (None, {"kind": "company"}, {"kind": "redirect", "to": "/jobs"}, {"kind": "root"}):
            self.assertFalse(H.offered(spec))
        for s in (H.SCOPE, H.NEVER):
            self.assertIn(s, eu.SCOPES)


if __name__ == "__main__":
    unittest.main()
