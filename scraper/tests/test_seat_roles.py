"""Seat roles are enforced by the server: a viewer reads, an analyst also exports, and only an
organisation admin creates or revokes the organisation's API keys. Needs Postgres; spawns its own
dashboard.py with the dev bypass on, so a claimed clerk_id stands in for a Clerk session."""
import json
import os
import subprocess
import sys
import unittest
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))

import psycopg2

import api_keys
import organizations as orgs
from server_wait import wait_listening

PORT = 8186
SEATS = {"org_admin": "seatrole_admin", "analyst": "seatrole_analyst", "viewer": "seatrole_viewer"}
STAFF = "seatrole_staff"


def wipe(conn):
    with conn.cursor() as cur:
        cur.execute("DELETE FROM api_keys WHERE clerk_id LIKE 'seatrole_%' OR org_key IN "
                    "(SELECT org_key FROM organizations WHERE name = 'Seat Role Fund');")
        cur.execute("DELETE FROM organization_members WHERE clerk_id LIKE 'seatrole_%';")
        cur.execute("DELETE FROM organizations WHERE name = 'Seat Role Fund';")
        cur.execute("DELETE FROM users WHERE clerk_id LIKE 'seatrole_%';")
    conn.commit()


class SeatRoleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        env = {**os.environ, "ENABLE_DEV_BYPASS": "true", "ADMIN_EMAIL": "seatrole@test.local",
               "ADMIN_PASSWORD": "seatrole-test-password"}
        cls.proc = subprocess.Popen([sys.executable, os.path.join(HERE, "..", "dashboard.py"), "--port", str(PORT)],
                                    env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        cls.addClassCleanup(cls._stop)
        wait_listening(PORT, cls.proc)
        cls.conn = psycopg2.connect(os.environ["DATABASE_URL"])
        cls.addClassCleanup(cls.conn.close)
        wipe(cls.conn)
        cls.addClassCleanup(wipe, cls.conn)
        with cls.conn.cursor() as cur:
            cur.execute("INSERT INTO organizations (org_key, name, tier, seats_limit, audience) "
                        "VALUES ('org_seatrole', 'Seat Role Fund', 'team', 9, 'public_markets') RETURNING id;")
            org = cur.fetchone()[0]
            for role, cid in SEATS.items():
                cur.execute("INSERT INTO users (clerk_id, email, name) VALUES (%s, %s, 'T');", (cid, cid + "@t.local"))
                cur.execute("INSERT INTO organization_members (org_id, email, clerk_id, role, accepted_at) "
                            "VALUES (%s, %s, %s, %s, NOW());", (org, cid + "@t.local", cid, role))
            cur.execute("INSERT INTO users (clerk_id, email, name, platform_role) VALUES (%s, %s, 'S', 'analyst');",
                        (STAFF, STAFF + "@t.local"))
        cls.conn.commit()

    @classmethod
    def _stop(cls):
        cls.proc.terminate()
        cls.proc.wait(timeout=15)

    def call(self, path, body=None):
        req = urllib.request.Request(f"http://127.0.0.1:{PORT}{path}",
                                     data=None if body is None else json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def test_only_an_org_admin_creates_and_revokes_keys(self):
        st, made = self.call("/api/user/api-keys", {"clerk_id": SEATS["org_admin"], "name": "fund"})
        self.assertEqual(st, 200)
        key = made["created"]["key"]
        listed = self.call(f"/api/user/api-keys?clerk_id={SEATS['org_admin']}")[1]
        kid = next(k["id"] for k in listed["keys"] if key.startswith(k["key_prefix"]))
        self.assertTrue(listed["can_manage"])
        for role in ("viewer", "analyst"):
            with self.subTest(role):
                st, d = self.call("/api/user/api-keys", {"clerk_id": SEATS[role], "name": "x"})
                self.assertEqual((st, d["code"]), (403, "role_forbidden"))
                self.assertEqual(self.call("/api/user/api-keys", {"clerk_id": SEATS[role], "revoke": kid})[0], 403)
                st, d = self.call(f"/api/user/api-keys?clerk_id={SEATS[role]}")   # reading stays
                self.assertEqual((st, d["can_manage"]), (200, False))
                self.assertIn(kid, [k["id"] for k in d["keys"]])
        self.assertTrue(api_keys.verify(self.conn, key)["entitlements"])          # refused revokes changed nothing
        self.conn.commit()
        st, d = self.call("/api/user/api-keys", {"clerk_id": SEATS["org_admin"], "revoke": kid})
        self.assertEqual((st, d["revoked"]), (200, True))

    def test_a_key_an_analyst_made_before_this_rule_keeps_working(self):
        key = api_keys.issue(self.conn, SEATS["analyst"], "org_seatrole", "old")["key"]
        self.assertTrue(api_keys.verify(self.conn, key)["entitlements"]["datasets"])
        self.conn.commit()

    def test_a_personal_key_can_be_stopped_by_its_owner(self):
        api_keys.issue(self.conn, SEATS["viewer"], "", "mine")
        with self.conn.cursor() as cur:
            cur.execute("SELECT id FROM api_keys WHERE clerk_id = %s AND name = 'mine';", (SEATS["viewer"],))
            kid = cur.fetchone()[0]
        self.conn.commit()
        self.assertEqual(self.call("/api/user/api-keys", {"clerk_id": SEATS["viewer"], "revoke": kid})[1]["revoked"], True)

    def test_settings_say_what_a_seat_may_do_and_staff_are_unchanged(self):
        want = {"org_admin": (True, True), "analyst": (True, False), "viewer": (False, False)}
        for role, (export, keys) in want.items():
            st, d = self.call(f"/api/intel/settings?clerk_id={SEATS[role]}")
            self.assertEqual((st, d["seat_role"], d["can"]), (200, role, {"export": export, "manage_keys": keys}))
        st, d = self.call(f"/api/intel/settings?clerk_id={STAFF}")
        self.assertEqual((d["locked"], d["can"]), (False, {"export": True, "manage_keys": True}))

    def test_unknown_role_only_reads(self):
        self.assertFalse(orgs.role_can("owner", "manage_keys"))
        self.assertFalse(orgs.role_can(None, "export"))


if __name__ == "__main__":
    unittest.main()
