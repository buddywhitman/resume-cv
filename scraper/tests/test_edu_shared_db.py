"""An organisation's shared programmes over HTTP and Postgres: each kind of seat against each write, another
organisation, two people editing at once, proposals, departments, and a person's data rights."""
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

import edu_shared

try:
    import psycopg2
    _DSN = os.environ.get("DATABASE_URL", "postgresql://postgres@localhost/job_alerts")
    psycopg2.connect(_DSN, connect_timeout=3).close()
    _HAVE_DB = True
except Exception:
    _HAVE_DB = False


class Rights(unittest.TestCase):
    """`may` for every kind of seat. A programme is in department 1, in department 2, or the institution's own (None)."""

    def test_table(self):
        def who(role, desk="academic", unit=None):
            return {"role": role, "desk": desk, "unit_id": unit}
        everywhere, nowhere = {None, 1, 2}, set()
        for seat, publishes, proposes, manages in (
                (who("org_admin"), everywhere, True, True), (who("org_admin", "faculty", 1), everywhere, True, True),
                (who("analyst"), everywhere, True, False), (who("analyst", unit=1), {1}, True, False),
                (who("analyst", "faculty", 1), nowhere, True, False), (who("analyst", "leadership"), nowhere, True, False),
                (who("analyst", "placement"), nowhere, True, False), (who("viewer"), nowhere, False, False),
                (who("viewer", unit=1), nowhere, False, False), (who("something_new"), nowhere, False, False)):
            with self.subTest(seat):
                self.assertEqual({u for u in (None, 1, 2) if edu_shared.may(seat, "publish", u)}, publishes)
                self.assertEqual((edu_shared.may(seat, "propose", 1), edu_shared.may(seat, "manage")), (proposes, manages))
        self.assertFalse(edu_shared.may(who("analyst"), "delete_everything"))


def prog(pid="cse", *skills, name="B.Tech CSE"):
    return {"id": pid, "name": name, "source": "document", "level": "ug", "skills": list(skills or ("python",))}


@unittest.skipUnless(_HAVE_DB, "needs a reachable Postgres (DATABASE_URL)")
class SharedProgrammes(unittest.TestCase):
    SEATS = {"a": ("university", {"admin": "org_admin", "hod": "analyst", "other": "analyst", "prof": "analyst", "dean": "analyst", "guest": "viewer"}),
             "b": ("university", {"rival": "org_admin"}), "c": ("government", {"gov": "org_admin"})}

    @classmethod
    def setUpClass(cls):
        import campus_seats
        import dashboard
        import intel
        import organizations as orgs
        cls.conn = psycopg2.connect(_DSN)
        with cls.conn.cursor() as cur:
            for sql in (orgs.SCHEMA_SQL, campus_seats.SCHEMA_SQL, edu_shared.SCHEMA_SQL, intel.SETTINGS_SCHEMA_SQL):
                cur.execute(sql)
        cls.conn.commit()
        cls.patches = [mock.patch.object(dashboard.DashboardHandler, "resolve_clerk_id", lambda self, _c=None: self.headers.get("X-Test-User", "")),
                       mock.patch.object(dashboard, "verified_email_for", lambda cur, clerk_id: ""),
                       mock.patch.object(dashboard, "ENABLE_DEV_BYPASS", False)]
        for p in cls.patches:
            p.start()
        cls.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), dashboard.DashboardHandler)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        for p in cls.patches:
            p.stop()
        cls.conn.close()

    def setUp(self):
        self.tag = uuid.uuid4().hex[:8]
        self.org = {}
        with self.conn.cursor() as cur:
            for org, (aud, seats) in self.SEATS.items():
                cur.execute("INSERT INTO organizations (org_key, name, tier, audience, seats_limit) VALUES (%s, %s, 'team', %s, 9) RETURNING id",
                            (f"org_s_{org}_{self.tag}", f"Test {org}", aud))
                self.org[org] = cur.fetchone()[0]
                for who, role in seats.items():
                    cur.execute("INSERT INTO organization_members (org_id, email, clerk_id, role) VALUES (%s, %s, %s, %s)",
                                (self.org[org], self.mail(who), self.clerk(who), role))
                    cur.execute("INSERT INTO users (clerk_id, email, name) VALUES (%s, %s, 'T')", (self.clerk(who), self.mail(who)))
        self.conn.commit()
        for name in ("Computing", "Nursing"):
            self.ok("admin", unit={"name": name})
        self.unit = {u["name"]: u["id"] for u in self.state("admin")["units"]}
        for who, desk, unit in (("hod", "academic", "Computing"), ("other", "academic", "Nursing"), ("prof", "faculty", "Computing"), ("dean", "leadership", None)):
            self.ok("admin", seat={"email": self.mail(who), "desk": desk, "unit_id": self.unit.get(unit)})

    def tearDown(self):
        self.conn.rollback()
        with self.conn.cursor() as cur:
            cur.execute("DELETE FROM campus_cohorts WHERE created_by = %s", (self.tag,))
            cur.execute("DELETE FROM organizations WHERE id = ANY(%s)", (list(self.org.values()),))
            cur.execute("DELETE FROM intel_user_settings WHERE clerk_id LIKE %s", (f"%{self.tag}",))
            cur.execute("DELETE FROM users WHERE clerk_id LIKE %s", (f"%{self.tag}",))
        self.conn.commit()

    def clerk(self, who):
        return f"user_s_{who}_{self.tag}"

    def mail(self, who):
        return f"{who}.{self.tag}@x.test"

    def http(self, who, path, body=None):
        req = urllib.request.Request(f"http://127.0.0.1:{self.srv.server_port}{path}", method="GET" if body is None else "POST",
                                     data=None if body is None else json.dumps(body).encode(),
                                     headers={"X-Test-User": self.clerk(who), "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def post(self, who, **body):
        return self.http(who, "/api/edu/programmes", body)

    def ok(self, who, **body):
        st, d = self.post(who, **body)
        self.assertEqual(st, 200, d)
        return d

    def state(self, who):
        return self.http(who, "/api/intel/settings")[1]["edu"]

    def progs(self, who):
        return {p["id"]: p for p in self.state(who)["programmes"]}

    def save(self, who, p, base=None, **kw):
        return self.post(who, save=[{"programme": p, "base_version": base, **kw}])

    def test_a_programme_reaches_every_seat_with_who_and_when(self):
        self.assertEqual(self.ok("hod", save=[{"programme": prog(), "base_version": None}])["published"], ["cse"])
        for who in ("admin", "hod", "other", "prof", "dean", "guest"):
            p = self.progs(who)["cse"]
            self.assertEqual((p["skills"], p["version"], p["changed_by"], p["unit_id"]), (["python"], 1, self.mail("hod"), self.unit["Computing"]))
            self.assertRegex(p["changed_at"], r"^\d{4}-\d\d-\d\dT")
            self.assertEqual(p["can_edit"], who in ("admin", "hod"), who)

    def test_each_seat_against_each_write(self):
        self.save("hod", prog())
        for who, want in (("admin", "published"), ("hod", "published"), ("other", "proposed"), ("prof", "proposed"), ("dean", "proposed"), ("guest", None)):
            with self.subTest(who):
                live = self.progs("admin")["cse"]["version"]
                st, d = self.save(who, prog("cse", "python", who), live)
                self.assertEqual((st, bool(want) and d.get(want)), (200, ["cse"]) if want else (403, False), d)
                self.assertEqual(who in self.progs("admin")["cse"]["skills"], want == "published")
                if want != "published":
                    live = self.progs("admin")["cse"]["version"]
                    self.assertEqual(self.post(who, remove=[{"id": "cse", "base_version": live}])[0], 403)
                if who != "admin":
                    self.assertEqual(self.post(who, unit={"name": "Mine"})[0], 403)
                    self.assertEqual(self.post(who, seat={"email": self.mail(who), "desk": "academic", "unit_id": None})[0], 403)
                    self.assertNotIn("seats", self.state(who))

    def test_a_head_cannot_move_a_programme_out_of_reach_or_into_reach(self):
        self.save("other", prog("nur", name="B.Sc Nursing"))
        d = self.save("hod", prog("nur", "python"), 1, unit_id=self.unit["Computing"])[1]
        self.assertEqual(d["proposed"], ["nur"])
        self.assertEqual(self.progs("admin")["nur"]["unit_id"], self.unit["Nursing"])
        self.assertEqual(self.save("admin", prog("nur"), 1, unit_id=None)[1]["published"], ["nur"])      # now the institution's own
        self.assertEqual(self.save("other", prog("nur", "x"), 3)[1]["proposed"], ["nur"])

    def test_the_second_of_two_saves_is_refused_with_the_newer_one(self):
        self.save("hod", prog())
        self.assertEqual(self.save("admin", prog("cse", "go"), 1)[0], 200)
        st, d = self.save("hod", prog("cse", "rust"), 1)
        self.assertEqual((st, d["error"], d["current"]["cse"]["skills"], d["current"]["cse"]["changed_by"]), (409, "conflict", ["go"], self.mail("admin")))
        # Nothing in a refused batch is saved, and a first save of an id that exists is a conflict too.
        st, d = self.post("hod", save=[{"programme": prog("new"), "base_version": None}, {"programme": prog("cse"), "base_version": None}])
        self.assertEqual((st, list(self.progs("hod"))), (409, ["cse"]))
        self.assertEqual(self.post("admin", remove=[{"id": "cse", "base_version": 1}])[0], 409)
        with self.conn.cursor() as cur:
            cur.execute("SELECT version, body->'skills' FROM edu_programme_versions WHERE org_id = %s ORDER BY version", (self.org["a"],))
            self.assertEqual(cur.fetchall(), [(1, ["python"]), (2, ["go"])])         # the first is still there

    def test_simultaneous_first_saves_leave_one(self):
        got = []
        ts = [threading.Thread(target=lambda w=w: got.append(self.save(w, prog("cse", w))[0])) for w in ("admin", "hod") * 3]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        self.assertEqual(sorted(got), [200] + [409] * 5)

    def test_a_proposal_is_accepted_declined_withdrawn_or_overtaken(self):
        self.save("hod", prog("cse", "python", "cobol"))
        self.save("prof", prog("cse", "python", "go"), 1)
        self.save("prof", prog("cse", "python", "rust"), 1)                              # replaces their first
        p, = self.state("hod")["proposals"]
        self.assertEqual((p["added"], p["dropped"], p["by"], p["can_decide"], p["mine"], p["stale"]), (["rust"], ["cobol"], self.mail("prof"), True, False, False))
        mine, = self.state("prof")["proposals"]
        self.assertEqual((mine["mine"], mine["can_decide"]), (True, False))
        yes = {"id": "cse", "version": p["version"], "accept": True}
        for who in ("prof", "dean", "other", "guest"):
            self.assertEqual(self.post(who, decide=yes)[0], 403, who)
        self.assertEqual(self.post("rival", decide=yes)[0], 400)
        self.assertEqual(self.post("other", decide={**yes, "accept": False})[0], 403)
        self.ok("hod", decide=yes)
        live = self.progs("guest")["cse"]
        self.assertEqual((live["skills"], live["changed_by"], self.state("hod")["proposals"]), (["python", "rust"], self.mail("prof"), []))
        self.assertEqual(self.post("hod", decide=yes)[0], 400)                          # decided once
        # Overtaken: the syllabus moved on after it was written.
        self.save("prof", prog("cse", "zig"), live["version"])
        self.save("hod", prog("cse", "java"), live["version"])
        p, = self.state("hod")["proposals"]
        self.assertTrue(p["stale"])
        self.assertEqual(self.post("hod", decide={"id": "cse", "version": p["version"], "accept": True})[0], 409)
        self.ok("prof", decide={"id": "cse", "version": p["version"], "accept": False})      # its author takes it back
        self.assertEqual(self.progs("hod")["cse"]["skills"], ["java"])
        # A programme that exists only as a proposal is in nobody's list until it is accepted.
        self.save("prof", prog("ai", name="M.Tech AI"))
        self.assertNotIn("ai", self.progs("prof"))
        p, = self.state("hod")["proposals"]
        self.assertTrue(p["new"])
        self.ok("hod", decide={"id": "ai", "version": p["version"], "accept": True})
        self.assertIn("ai", self.progs("dean"))

    def test_another_organisation_sees_and_changes_nothing(self):
        self.save("hod", prog())
        self.assertEqual(self.state("rival")["programmes"], [])
        self.assertEqual(self.post("rival", remove=[{"id": "cse", "base_version": 1}])[0], 409)
        self.assertEqual(self.save("rival", prog("cse", "theirs"))[0], 200)                  # a list of its own
        self.assertEqual(self.progs("hod")["cse"]["skills"], ["python"])
        self.assertEqual(self.post("rival", unit={"id": self.unit["Computing"], "remove": True})[0], 400)
        self.assertEqual(self.save("rival", prog("x"), unit_id=self.unit["Computing"])[0], 400)
        self.assertEqual(self.post("rival", seat={"email": self.mail("guest"), "desk": "academic"})[0], 400)
        self.assertIsNone(self.state("gov"))
        self.assertEqual((self.save("gov", prog())[0], self.http("nobody", "/api/edu/programmes", {"save": []})[0]), (403, 403))

    def test_removing_keeps_the_versions_and_can_be_undone(self):
        self.save("hod", prog())
        self.ok("hod", remove=[{"id": "cse", "base_version": 1}])
        self.assertEqual(self.progs("admin"), {})
        self.assertEqual(self.save("hod", prog())[0], 200)
        self.assertEqual(self.progs("admin")["cse"]["version"], 2)

    def test_deleting_a_department_widens_nobody(self):
        self.save("hod", prog())
        gone = {"id": self.unit["Computing"], "remove": True}
        self.assertEqual(self.post("admin", unit=gone)[0], 400)
        with self.conn.cursor() as cur:         # both leave the organisation; one comes back later
            cur.execute("UPDATE organization_members SET is_active = FALSE WHERE unit_id = %s", (self.unit["Computing"],))
            self.conn.commit()
            self.ok("admin", unit=gone)
            cur.execute("UPDATE organization_members SET is_active = TRUE WHERE clerk_id = %s", (self.clerk("hod"),))
            self.conn.commit()
        self.assertFalse(self.progs("hod")["cse"]["can_edit"])
        self.assertTrue(self.progs("admin")["cse"]["can_edit"])

    def test_personal_programmes_stay_until_shared_and_after(self):
        mine = {"persona": "edu", "edu_programmes": [prog("mine", name="Mine")]}
        self.assertEqual(self.http("hod", "/api/intel/settings", {"settings": mine})[0], 200)
        self.assertEqual(self.progs("admin"), {})
        self.save("hod", prog("mine", name="Mine"))
        self.assertIn("mine", self.progs("admin"))
        self.assertEqual([p["id"] for p in self.http("hod", "/api/intel/settings")[1]["settings"]["edu_programmes"]], ["mine"])

    def cohort(self, org=None, students=0):
        import campus_seats
        with self.conn.cursor() as cur:
            c = campus_seats.create_cohort(cur, "Batch of 2027", branches=["cse"], org_id=org and self.org[org], created_by=self.tag)
            c["officer_token"] = campus_seats.set_report(cur, c["id"])
            for i in range(students):
                cur.execute("INSERT INTO campus_seats (cohort_id, clerk_id, branch) VALUES (%s, %s, 'cse')", (c["id"], f"student_{i}_{self.tag}"))
        self.conn.commit()
        return c

    def report(self, c):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{self.srv.server_port}/campus/report/{c['officer_token']}", timeout=20) as r:
                return r.status, r.read().decode()
        except urllib.error.HTTPError as e:
            return e.code, ""

    def test_a_cohort_is_totals_for_its_own_organisation_only(self):
        self.assertEqual((self.state("dean")["cohorts"], self.http("dean", "/api/edu/cohorts")[1]), (0, {"cohorts": []}))
        c = self.cohort("a", students=3)
        for who in ("admin", "hod", "prof", "dean", "guest"):
            st, d = self.http(who, "/api/edu/cohorts")
            got, = d["cohorts"]
            self.assertEqual((st, got["id"], got["joined"], got["active"], got["link_on"], self.state(who)["cohorts"]), (200, c["id"], 3, None, True, 1))
            text = json.dumps(d)
            for secret in ("student_", c["token"], c["officer_token"], "report_email"):
                self.assertNotIn(secret, text)
        self.assertEqual(self.http("rival", "/api/edu/cohorts")[1], {"cohorts": []})
        self.assertEqual((self.http("gov", "/api/edu/cohorts")[0], self.http("nobody", "/api/edu/cohorts")[0]), (403, 403))
        self.save("rival", prog())
        for body in ({"link": False}, {"programmes": ["cse"]}):
            self.assertEqual(self.post("rival", cohort={"id": c["id"], **body})[0], 400)

    def test_the_report_link_can_be_closed_by_an_admin(self):
        c = self.cohort("a")
        self.assertEqual(self.report(c)[0], 200)
        for who in ("hod", "prof", "dean", "guest"):
            self.assertEqual(self.post(who, cohort={"id": c["id"], "link": False})[0], 403, who)
        self.ok("admin", cohort={"id": c["id"], "link": False})
        self.assertEqual(self.report(c)[0], 404)
        self.assertEqual(self.http("x", "/api/campus/syllabus", {"token": c["officer_token"], "text": "python"})[0], 404)
        self.assertFalse(self.http("dean", "/api/edu/cohorts")[1]["cohorts"][0]["link_on"])
        import campus_report
        self.assertNotIn(c["officer_token"], campus_report.report_url("https://x", {**c, "link_off": True}))
        self.ok("admin", cohort={"id": c["id"], "link": True})
        self.assertEqual(self.report(c)[0], 200)

    def test_the_link_adds_a_first_syllabus_and_never_replaces_one(self):
        def by_link(c, text):
            return self.http("x", "/api/campus/syllabus", {"token": c["officer_token"], "text": text})[0]

        def taught(c):
            self.conn.commit()
            with self.conn.cursor() as cur:
                cur.execute("SELECT syllabus_skills FROM campus_cohorts WHERE id = %s", (c["id"],))
                return cur.fetchone()[0]
        free, owned = self.cohort(), self.cohort("a")
        self.assertIn("Add your syllabus", self.report(free)[1])
        self.assertEqual((by_link(free, "Python programming"), taught(free)), (200, ["python"]))
        self.assertEqual((by_link(free, "Java"), taught(free)), (403, ["python"]))
        self.assertEqual((by_link(owned, "Java"), taught(owned)), (403, None))
        self.assertNotIn("<textarea", self.report(free)[1] + self.report(owned)[1])
        # In the workspace it follows a published programme, set by someone who answers for the whole institution.
        self.save("admin", prog("cse", "python", "go"))
        want = {"id": owned["id"], "programmes": ["cse"]}
        for who in ("hod", "prof", "dean", "guest"):
            self.assertEqual(self.post(who, cohort=want)[0], 403, who)
        self.ok("admin", cohort=want)
        self.assertEqual(taught(owned), ["go", "python"])
        self.assertEqual(self.post("admin", cohort={"id": owned["id"], "programmes": ["nope"]})[0], 400)

    def test_limits_and_bad_input(self):
        with mock.patch.object(edu_shared, "MAX_PROGRAMMES", 2):
            self.assertEqual([self.save("admin", prog(f"p{i}"))[0] for i in range(3)], [200, 200, 400])
            self.assertEqual(self.save("admin", prog("p1", "go"), 1)[0], 200)            # changing one is not adding one
        for body in ({"save": []}, {"save": "x"}, {"save": [{"programme": {}}]}, {"save": [{"programme": None}]}, {"remove": ["p0"]}, {"unit": {"name": " "}},
                     {"unit": {"id": "x", "remove": True}}, {"seat": {"email": self.mail("hod"), "desk": "king"}}, {"decide": {"id": "p0", "version": "1", "accept": True}}):
            self.assertEqual(self.post("admin", **body)[0], 400, body)

    def test_export_and_deletion(self):
        import account_deletion
        import data_export
        self.save("hod", prog())
        clerk = self.clerk("hod")
        with self.conn.cursor() as cur:
            cur.execute("SELECT id FROM users WHERE clerk_id = %s", (clerk,))
            uid = cur.fetchone()[0]
            self.assertEqual([r["programme"] for r in data_export.collect(cur, uid, clerk)["edu_programme_versions"]], ["cse"])
            account_deletion.delete_data(cur, uid, clerk)
        self.conn.commit()
        p = self.progs("admin")["cse"]
        self.assertEqual((p["skills"], p["changed_by"]), (["python"], None))


if __name__ == "__main__":
    unittest.main()
