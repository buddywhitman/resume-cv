"""The shared employer list over HTTP and Postgres: two seats of one organisation see one list, another
organisation sees none of it, a viewer cannot write, and export and deletion cover it."""
import http.server
import json
import os
import sys
import threading
import unittest
import urllib.error
import urllib.request
import uuid
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

try:
    import psycopg2
    _DSN = os.environ.get("DATABASE_URL", "postgresql://postgres@localhost/job_alerts")
    psycopg2.connect(_DSN, connect_timeout=3).close()
    _HAVE_DB = True
except Exception:
    _HAVE_DB = False


@unittest.skipUnless(_HAVE_DB, "needs a reachable Postgres (DATABASE_URL)")
class SharedList(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import dashboard
        import organizations as orgs
        cls.d, cls.tag = dashboard, uuid.uuid4().hex[:8]
        cls.conn = psycopg2.connect(_DSN)
        cls.people = {}
        with cls.conn.cursor() as cur:
            cur.execute(orgs.SCHEMA_SQL)
            cur.execute(dashboard.edu_employers.SCHEMA_SQL)
            for org, aud, seats in (("a", "university", ("head:analyst", "officer:analyst", "guest:viewer")),
                                    ("b", "university", ("rival:org_admin",)), ("c", "government", ("gov:analyst",))):
                cur.execute("""INSERT INTO organizations (org_key, name, tier, audience, seats_limit) VALUES (%s, %s, 'team', %s, 9) RETURNING id""",
                            (f"org_t_{org}_{cls.tag}", f"Test {org}", aud))
                oid = cur.fetchone()[0]
                for s in seats:
                    who, role = s.split(":")
                    clerk = f"user_t_{who}_{cls.tag}"
                    cls.people[who] = clerk
                    cur.execute("INSERT INTO organization_members (org_id, email, clerk_id, role) VALUES (%s, %s, %s, %s)",
                                (oid, f"{who}.{cls.tag}@x.test", clerk, role))
                    cur.execute("INSERT INTO users (clerk_id, email, name) VALUES (%s, %s, 'T')", (clerk, f"{who}.{cls.tag}@x.test"))
        cls.conn.commit()
        # The caller is a header here; everything after sign-in (the gate, the seat, the scope) is the real code.
        cls.patch = mock.patch.object(dashboard.DashboardHandler, "resolve_clerk_id", lambda self, _c=None: self.headers.get("X-Test-User", ""))
        cls.patch.start()
        cls.mail = mock.patch.object(dashboard, "verified_email_for", lambda cur, clerk_id: "")      # no call to Clerk from a test
        cls.mail.start()
        cls.bypass = mock.patch.object(dashboard, "ENABLE_DEV_BYPASS", False)      # production's rule, also where CI sets it
        cls.bypass.start()
        cls.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), dashboard.DashboardHandler)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        cls.patch.stop()
        cls.mail.stop()
        cls.bypass.stop()
        with cls.conn.cursor() as cur:
            cur.execute("DELETE FROM edu_employers WHERE scope IN (SELECT 'org:' || id FROM organizations WHERE org_key LIKE %s)", (f"org_t_%_{cls.tag}",))
            cur.execute("DELETE FROM edu_employers WHERE scope LIKE %s", (f"user:%{cls.tag}",))
            cur.execute("DELETE FROM organizations WHERE org_key LIKE %s", (f"org_t_%_{cls.tag}",))
            cur.execute("DELETE FROM users WHERE clerk_id LIKE %s", (f"user_t_%_{cls.tag}",))
        cls.conn.commit()
        cls.conn.close()

    def ask(self, who, body=None):
        req = urllib.request.Request(f"http://127.0.0.1:{self.srv.server_port}/api/edu/employers", method="POST" if body is not None else "GET",
                                     data=json.dumps(body).encode() if body is not None else None,
                                     headers={"X-Test-User": self.people.get(who, who), "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def rows(self, who):
        return {r["company"]: r for r in self.ask(who)[1]["rows"]}

    def test_1_two_seats_one_list(self):
        officer = f"officer.{self.tag}@x.test"
        st, d = self.ask("head", {"company": "Acme, Inc", "stage": "Contacted", "owner": officer, "next_step_on": "2027-01-10"})
        self.assertEqual((st, d["row"]["stage"], d["row"]["owner"]), (200, "Contacted", officer))
        st, d = self.ask("officer")
        self.assertEqual((st, d["shared"], d["can_write"], d["me"]), (200, True, True, officer))
        r = d["rows"][0]
        self.assertEqual((r["company"], r["stage"], r["owner"], r["next_step_on"]), ("Acme, Inc", "Contacted", officer, "2027-01-10"))
        # A colleague's note leaves the stage and the owner alone.
        self.ask("officer", {"company": "Acme, Inc", "note": "Call after exams"})
        r = self.rows("head")["Acme, Inc"]
        self.assertEqual((r["stage"], r["owner"], r["note"]), ("Contacted", officer, "Call after exams"))

    def test_2_another_organisation_sees_and_changes_nothing(self):
        self.ask("head", {"company": "Acme, Inc", "stage": "Contacted"})
        self.assertEqual(self.rows("rival"), {})
        self.assertEqual(self.ask("rival", {"company": "Acme, Inc", "stage": "Recruited"})[0], 200)     # its own list
        self.assertEqual(self.rows("head")["Acme, Inc"]["stage"], "Contacted")
        self.ask("rival", {"company": "Acme, Inc", "remove": True})
        self.assertIn("Acme, Inc", self.rows("head"))
        self.assertEqual(self.ask("rival", {"company": "Zed", "owner": f"head.{self.tag}@x.test"})[0], 400)
        self.assertEqual((self.ask("gov")[0], self.ask("gov", {"company": "X"})[0]), (403, 403))
        self.assertEqual(self.ask("user_t_nobody", {"company": "X"})[0], 403)

    def test_3_a_viewer_reads_and_cannot_write(self):
        st, d = self.ask("guest")
        self.assertEqual((st, d["can_write"]), (200, False))
        for body in ({"company": "Acme, Inc", "stage": "Recruited"}, {"company": "Acme, Inc", "remove": True}, {"move": ["Q"]}):
            self.assertEqual(self.ask("guest", body)[0], 403)

    def test_4_a_saved_list_moves_in_one_step_past_thirty_names(self):
        names = [f"Employer {i:03d}" for i in range(120)] + ["Acme, Inc"]
        self.ask("head", {"company": "Acme, Inc", "stage": "Contacted"})
        self.assertEqual(self.ask("officer", {"move": names})[1]["moved"], 120)
        got = self.rows("head")
        self.assertEqual((len(got), got["Acme, Inc"]["stage"], got["Employer 000"]["stage"]), (121, "Contacted", "To contact"))
        self.assertEqual(self.ask("officer", {"move": names})[1]["moved"], 0)

    def test_5_export_and_deletion(self):
        import account_deletion
        import data_export
        officer = f"officer.{self.tag}@x.test"
        self.ask("head", {"company": "Acme, Inc", "stage": "Contacted", "owner": officer})
        with self.conn.cursor() as cur:
            clerk = self.people["officer"]
            cur.execute("INSERT INTO edu_employers (scope, company, contact) VALUES (%s, 'Mine', 'A person')", (f"user:{clerk}",))
            cur.execute("SELECT id FROM users WHERE clerk_id = %s", (clerk,))
            uid = cur.fetchone()[0]
            self.assertLessEqual({"Mine", "Acme, Inc"}, {r["company"] for r in data_export.collect(cur, uid, clerk)["edu_employers"]})
            account_deletion.delete_data(cur, uid, clerk)
            cur.execute("SELECT COUNT(*) FROM edu_employers WHERE scope = %s OR updated_by = %s OR owner = %s", (f"user:{clerk}", clerk, officer))
            self.assertEqual(cur.fetchone()[0], 0)
            cur.execute("SELECT COUNT(*) FROM edu_employers WHERE company = 'Acme, Inc' AND stage = 'Contacted'")
            self.assertGreaterEqual(cur.fetchone()[0], 1)         # the organisation keeps its list
        self.conn.rollback()


if __name__ == "__main__":
    unittest.main()
