"""Demo links (demo_links.py) against a real server with production's sign-in rules: the cookie opens
the workspace read-only, on beta only, and nowhere else."""
import http.client
import json
import os
import subprocess
import sys
import time
import unittest
import urllib.parse
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
from server_wait import wait_listening  # noqa: E402

import demo_links  # noqa: E402

DB = os.getenv("DATABASE_URL", "")
PORT = 8177


def req(method, path, cookie="", body=None):
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=60)
    headers = {"Cookie": cookie} if cookie else {}
    if body is not None:
        headers["Content-Type"] = "application/json"
    c.request(method, path, body=json.dumps(body) if body is not None else None, headers=headers)
    r = c.getresponse()
    data = r.read()
    return r.status, dict(r.getheaders()), data


class Rules(unittest.TestCase):
    def test_off_outside_beta(self):
        old = os.environ.pop("APP_CHANNEL", None)
        try:
            self.assertFalse(demo_links.enabled())
            self.assertIsNone(demo_links.lookup(None, "x" * 30))
        finally:
            if old is not None:
                os.environ["APP_CHANNEL"] = old

    def test_a_link_must_say_who_it_is_for_and_stay_in_the_workspace(self):
        for kwargs in ({"label": " "}, {"label": "x", "audience": "admins"}, {"label": "x", "start_hash": "https://evil.example"}):
            with self.assertRaises(ValueError):
                demo_links.create(None, **kwargs)

    def test_a_visitor_is_a_viewer(self):
        e = demo_links.entitlements({"audience": None})
        self.assertEqual((e["seat_role"], e["all_audiences"], e["intel_history_days"]), ("viewer", True, None))
        self.assertFalse(demo_links.entitlements({"audience": "government"})["all_audiences"])


@unittest.skipUnless(DB, "needs DATABASE_URL")
class Server(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import psycopg2
        env = dict(os.environ, APP_CHANNEL="beta", ENABLE_DEV_BYPASS="false", FEED_INDEX_SNAPSHOT="")
        cls.proc = subprocess.Popen([sys.executable, str(HERE.parent / "dashboard.py"), "--port", str(PORT)], env=env,
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        wait_listening(PORT, cls.proc, timeout=120)
        cls.conn = psycopg2.connect(DB)
        cls.all = demo_links.create(cls.conn, "Team preview")
        cls.gov = demo_links.create(cls.conn, "Example Authority", "government", "#intel/gov_home",
                                    {"persona_prefs": {"gov": {"note": 1}}})
        for _ in range(60):                      # the live index builds after the port opens
            if req("GET", "/api/intel/lm_meta", "demo_key=" + cls.all)[0] != 503:
                break
            time.sleep(1)

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        cls.proc.wait(timeout=20)
        with cls.conn.cursor() as cur:
            cur.execute("DELETE FROM demo_links WHERE label IN ('Team preview', 'Example Authority')")
        cls.conn.commit()
        cls.conn.close()

    def cookie(self, token):
        st, headers, _ = req("GET", f"/demo/{token}")
        self.assertEqual(st, 302)
        self.assertIn("HttpOnly", headers["Set-Cookie"])
        self.assertTrue(headers["Location"].startswith("/?view=intel&demo=1"), headers["Location"])
        return headers["Set-Cookie"].split(";")[0]

    def test_nobody_gets_in_without_a_link(self):
        self.assertEqual(req("GET", "/api/intel/settings")[0], 403)
        self.assertEqual(req("GET", "/api/intel/lm_meta", "demo_key=" + "z" * 32)[0], 403)
        self.assertEqual(req("GET", "/demo/" + "z" * 32)[0], 404)

    def test_the_all_workspaces_link_reads_everything_and_exports_nothing(self):
        ck = self.cookie(self.all)
        st, _, data = req("GET", "/api/intel/settings", ck)
        body = json.loads(data)
        self.assertEqual(st, 200, data[:200])
        self.assertEqual((body["locked"], body["can"]["export"], body["can"]["manage_keys"], body["demo"]["label"]),
                         (False, False, False, "Team preview"))
        for sub in ("lm_meta", "lm_region?country=us", "lm_screener", "lm_programmes"):
            self.assertEqual(req("GET", "/api/intel/" + sub, ck)[0], 200, sub)

    def test_a_single_audience_link_is_locked_to_it(self):
        ck = self.cookie(self.gov)
        body = json.loads(req("GET", "/api/intel/settings", ck)[2])
        self.assertEqual((body["locked"], body["persona"]), (True, "gov"))
        self.assertEqual(body["settings"]["persona_prefs"]["gov"], {"note": 1})
        self.assertEqual(req("GET", "/api/intel/lm_region?country=us", ck)[0], 200)
        self.assertEqual(req("GET", "/api/intel/lm_screener", ck)[0], 403)

    def test_the_pages_under_demo_are_not_taken_for_links(self):
        self.assertEqual(req("GET", "/demo/assistant")[0], 200)
        self.assertEqual(req("GET", "/demo/" + "x" * 32)[0], 404)

    def test_a_visitor_cannot_change_anything(self):
        ck = self.cookie(self.all)
        for path, body in (("/api/intel/settings", {"settings": {}}), ("/api/intel/memo", {"action": "create"}),
                           ("/api/intel/coverage-request", {"names": ["x"]}), ("/api/intel/brief", {"action": "create"})):
            st = req("POST", path, ck, body)[0]
            self.assertIn(st, (401, 403), path)


if __name__ == "__main__":
    unittest.main()
