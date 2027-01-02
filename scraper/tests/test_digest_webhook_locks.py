"""The morning digest and the Resend webhooks about it, against a real Postgres.

On 25 and 26 Dec 2026 the site answered 503 for 2.5 minutes at the digest hour: the run kept one
transaction open, and each webhook about an email it had sent waited on that row in a request slot."""
import os
import sys
import threading
import time
import unittest
import uuid
from datetime import datetime, timedelta, timezone

import psycopg2

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

import company_alerts  # noqa: E402
import dashboard  # noqa: E402
import digest  # noqa: E402
import webhook_handlers  # noqa: E402

DSN = os.environ.get("DATABASE_URL", "")


def one(conn, sql, args=()):
    with conn.cursor() as cur:
        cur.execute(sql, args)
        row = cur.fetchone()
    conn.commit()
    return row


@unittest.skipUnless(DSN, "needs a Postgres")
class DigestAndWebhooks(unittest.TestCase):
    def setUp(self):
        self.a, self.b, self.c = (psycopg2.connect(DSN) for _ in range(3))
        with self.a.cursor() as cur:
            cur.execute(company_alerts.SCHEMA_SQL)
        self.a.commit()
        self.run = uuid.uuid4().hex[:10]

    def tearDown(self):
        for c in (self.a, self.b, self.c):
            c.rollback()
        with self.a.cursor() as cur:
            cur.execute("DELETE FROM email_deliveries WHERE email_id LIKE %s", (self.run + "%",))
            cur.execute("DELETE FROM webhook_events WHERE event_id LIKE %s", (self.run + "%",))
            cur.execute("DELETE FROM digest_sends WHERE clerk_id LIKE %s", (self.run + "%",))
        self.a.commit()
        for c in (self.a, self.b, self.c):
            c.close()

    def event(self, email_id, etype="email.delivered"):
        return {"type": etype, "data": {"email_id": email_id}}

    def test_a_webhook_does_not_wait_for_the_rest_of_the_run(self):
        second, go_on, ids = threading.Event(), threading.Event(), []

        def send(*_a, **_k):
            ids.append(f"{self.run}-{len(ids)}")
            if len(ids) == 2:
                second.set()
                go_on.wait(20)
            return ids[-1]
        accts = [{"clerk_id": f"{self.run}-u{i}", "plan_tier": "pro", "email": f"p{i}@example.com"} for i in (1, 2)]
        t = threading.Thread(target=digest.run_due, args=(self.a, accts, lambda c, n: []), kwargs={"send_email": send})
        t.start()
        try:
            self.assertTrue(second.wait(20))
            t0 = time.time()
            webhook_handlers.handle_resend(self.b, self.run + "-evt", self.event(ids[0]))
            self.assertLess(time.time() - t0, 1.0)
            self.assertEqual(one(self.c, "SELECT COUNT(*) FROM digest_sends WHERE clerk_id = %s", (accts[0]["clerk_id"],))[0], 1,
                             "a run that dies now must not send this person a second digest")
        finally:
            go_on.set()
            t.join(20)

    def test_one_inbox_gets_one_digest_whichever_account_it_belongs_to(self):
        sent, now = [], datetime.now(timezone.utc)
        accts = [{"clerk_id": f"{self.run}-{n}", "plan_tier": plan, "email": mail}
                 for n, plan, mail in (("a", "ultimate", "Same@example.com"), ("b", "ultimate", "same@example.com"),
                                       ("c", "free", "same@example.com"), ("d", "ultimate", "other@example.com"))]

        def run(at):
            sent.clear()
            return digest.run_due(self.a, accts, lambda c, n: [], now=at, send_email=lambda to, *a: sent.append(to.lower()))
        rep = run(now)
        self.assertEqual(sorted(sent), ["other@example.com", "same@example.com"])
        self.assertEqual((rep["sent"], rep["skipped"]), (2, 2))
        run(now + timedelta(days=1))
        self.assertEqual(sent, [], "the second account does not take its turn the day after")
        run(now + timedelta(days=8))
        self.assertEqual(sorted(sent), ["other@example.com", "same@example.com"])

    def test_a_webhook_gives_up_on_a_locked_row_and_its_retry_is_processed(self):
        eid, evt = self.run + "-x", self.run + "-evt2"
        with self.a.cursor() as cur:
            cur.execute("INSERT INTO email_deliveries (email_id, kind, status) VALUES (%s, 'alert', 'queued')", (eid,))
        t0 = time.time()
        with self.assertRaises(psycopg2.errors.LockNotAvailable):
            webhook_handlers.handle_resend(self.b, evt, self.event(eid))
        self.assertLess(time.time() - t0, 4.0)
        self.a.commit()
        self.assertFalse(webhook_handlers.handle_resend(self.b, evt, self.event(eid))["duplicate"])
        self.assertEqual(one(self.c, "SELECT status FROM email_deliveries WHERE email_id = %s", (eid,))[0], "delivered")
        self.assertEqual(one(self.b, "SHOW lock_timeout")[0], "0", "the pooled connection keeps no short timeout")


class Redirects(unittest.TestCase):
    def test_a_location_in_another_script_is_encoded_and_an_encoded_one_is_left_alone(self):
        h = dashboard.DashboardHandler.__new__(dashboard.DashboardHandler)
        h.request_version, h._headers_buffer = "HTTP/1.1", []
        for given, sent in (("https://e.com/職位/1?a=b&c=%20d#x", "https://e.com/%E8%81%B7%E4%BD%8D/1?a=b&c=%20d#x"),
                            ("https://e.com/a,b;c(d)!*'$@~", "https://e.com/a,b;c(d)!*'$@~"),
                            ("/x\r\nSet-Cookie: a", "/x%0D%0ASet-Cookie:%20a")):
            h._headers_buffer = []
            h.send_header("Location", given)
            self.assertEqual(h._headers_buffer[0].decode("latin-1"), f"Location: {sent}\r\n")


if __name__ == "__main__":
    unittest.main()
