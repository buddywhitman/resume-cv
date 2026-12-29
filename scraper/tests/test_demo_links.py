"""Demo links (demo_links.py) against a real server with production's sign-in rules: the link opens a
read-only workspace, and nothing it can do reaches a customer's data, session or capacity."""
import http.client
import json
import os
import re
import subprocess
import sys
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
from server_wait import wait_listening  # noqa: E402

import demo_links  # noqa: E402

DB = os.getenv("DATABASE_URL", "")
PORT = 8177
LABELS = ("Team preview", "Example Authority")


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
    def test_off_until_its_database_role_is_checked(self):
        self.assertIsNone(demo_links.pool())
        self.assertFalse(demo_links.enabled())
        self.assertIsNone(demo_links.lookup(None, "x" * 30))

    def test_a_link_must_say_who_it_is_for_and_stay_in_the_workspace(self):
        for kwargs in ({"label": " "}, {"label": "x", "audience": "admins"}, {"label": "x", "start_hash": "https://evil.example"}):
            with self.assertRaises(ValueError):
                demo_links.create(None, **kwargs)

    def test_a_visitor_is_a_viewer(self):
        e = demo_links.entitlements({"audience": None})
        self.assertEqual((e["seat_role"], e["all_audiences"], e["intel_history_days"]), ("viewer", True, None))
        self.assertFalse(demo_links.entitlements({"audience": "government"})["all_audiences"])

    def test_no_readable_table_is_private(self):
        self.assertEqual(set(demo_links.READABLE) & set(demo_links.NEVER), set())

    def test_a_link_has_a_daily_limit(self):
        got = [demo_links.spend("limit-test") for _ in range(demo_links.DAILY_REQUESTS + 1)]
        self.assertEqual((got[0], got[-2], got[-1]), (True, True, False))

    def test_the_live_gate_knows_nothing_about_demos(self):
        src = (HERE.parent / "dashboard.py").read_text(encoding="utf-8")
        gate = src[src.index("    def intel_gate("):src.index("    def intel_batch_reply(")]
        self.assertNotIn("demo", gate)
        demo = src[src.index("    def serve_demo("):src.index("    def may_manage_org_keys(")]
        for live in ("resolve_clerk_id", "intel_gate", "org_membership", "INTEL_SLOTS", "Authorization"):
            self.assertNotIn(live, demo)

    def test_the_page_is_cut_off_before_its_first_script(self):
        html = demo_links.page('<html><head><script>first()</script>'
                               '<script defer src="https://x/npm/@clerk/clerk-js@6/dist/clerk.browser.js"></script></head>')
        self.assertNotIn("@clerk", html)
        self.assertLess(html.index("GUAQ_DEMO"), html.index("first()"))
        self.assertIn("noindex", html)


@unittest.skipUnless(DB, "needs DATABASE_URL")
class Server(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import psycopg2
        env = dict(os.environ, ENABLE_DEV_BYPASS="false", FEED_INDEX_SNAPSHOT="")
        env.pop("APP_CHANNEL", None)                    # production, not beta
        cls.proc = subprocess.Popen([sys.executable, str(HERE.parent / "dashboard.py"), "--port", str(PORT)], env=env,
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        wait_listening(PORT, cls.proc, timeout=120)
        cls.conn = psycopg2.connect(DB)
        cls.all = demo_links.create(cls.conn, "Team preview")
        cls.gov = demo_links.create(cls.conn, "Example Authority", "government", "#intel/gov_home",
                                    {"persona_prefs": {"gov": {"note": 1}}})
        for _ in range(60):                      # the live index builds after the port opens
            if req("GET", "/demo/api/intel/lm_meta", "demo_key=" + cls.all)[0] != 503:
                break
            time.sleep(1)

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        cls.proc.wait(timeout=20)
        with cls.conn.cursor() as cur:
            cur.execute("DELETE FROM demo_links WHERE label = ANY(%s)", (list(LABELS),))
        cls.conn.commit()
        cls.conn.close()

    def cookie(self, token):
        st, headers, _ = req("GET", f"/demo/{token}")
        self.assertEqual(st, 302)
        self.assertIn("HttpOnly", headers["Set-Cookie"])
        self.assertIn("Path=/demo;", headers["Set-Cookie"])
        self.assertTrue(headers["Location"].startswith("/demo/workspace?"), headers["Location"])
        return headers["Set-Cookie"].split(";")[0]

    def test_nobody_gets_in_without_a_link(self):
        self.assertEqual(req("GET", "/demo/api/intel/settings")[0], 403)
        self.assertEqual(req("GET", "/demo/api/intel/lm_meta", "demo_key=" + "z" * 32)[0], 403)
        self.assertEqual(req("GET", "/demo/workspace")[0], 404)
        self.assertEqual(req("GET", "/demo/" + "z" * 32)[0], 404)

    def test_the_demo_cookie_opens_nothing_on_the_live_side(self):
        ck = self.cookie(self.all)
        for path in ("/api/intel/settings", "/api/intel/lm_meta", "/api/intel/batch?r=lm_meta", "/api/edu/employers",
                     "/api/edu/cohorts", "/api/help"):
            self.assertEqual(req("GET", path, ck)[0], 403, path)

    def test_only_the_listed_routes_exist(self):
        ck = self.cookie(self.all)
        for path in ("user/profile", "jobs", "admin/observability", "org/hiring-intel", "edu/programmes", "edu/cohorts",
                     "workspaces", "intel/nothing", "intel/../user/profile", "intel"):
            self.assertIn(req("GET", "/demo/api/" + path, ck)[0], (400, 404), path)

    def test_the_all_workspaces_link_reads_everything_and_exports_nothing(self):
        ck = self.cookie(self.all)
        st, _, data = req("GET", "/demo/api/intel/settings", ck)
        body = json.loads(data)
        self.assertEqual(st, 200, data[:200])
        self.assertEqual((body["locked"], body["can"]["export"], body["can"]["manage_keys"], body["demo"]["label"]),
                         (False, False, False, "Team preview"))
        for sub in ("lm_meta", "lm_region?country=us", "lm_screener", "lm_programmes"):
            self.assertEqual(req("GET", "/demo/api/intel/" + sub, ck)[0], 200, sub)
        items = json.loads(req("GET", "/demo/api/intel/batch?r=lm_meta&r=lm_region%3Fcountry%3Dus&r=settings", ck)[2])["items"]
        self.assertEqual({k: v["status"] for k, v in items.items()}, {"lm_meta": 200, "lm_region?country=us": 200})
        rows = json.loads(req("GET", "/demo/api/edu/employers", ck)[2])
        self.assertEqual((rows["rows"], rows["can_write"]), ([], False))
        # What it asked for is remembered, so that the daily pass has it ready.
        with self.conn.cursor() as cur:
            cur.execute("SELECT views FROM demo_links WHERE label = 'Team preview'")
            self.assertIn("lm_region?country=us", cur.fetchone()[0])
        self.conn.commit()

    def test_a_single_audience_link_is_locked_to_it(self):
        ck = self.cookie(self.gov)
        body = json.loads(req("GET", "/demo/api/intel/settings", ck)[2])
        self.assertEqual((body["locked"], body["persona"]), (True, "gov"))
        self.assertEqual(body["settings"]["persona_prefs"]["gov"], {"note": 1})
        self.assertEqual(req("GET", "/demo/api/intel/lm_region?country=us", ck)[0], 200)
        self.assertEqual(req("GET", "/demo/api/intel/lm_screener", ck)[0], 403)
        self.assertEqual(req("GET", "/demo/api/edu/employers", ck)[0], 404)

    def test_the_page_carries_no_sign_in(self):
        st, _, data = req("GET", "/demo/workspace?view=intel", self.cookie(self.all))
        self.assertEqual(st, 200)
        self.assertNotIn(b"@clerk/clerk-js", data)
        self.assertIn(b"window.GUAQ_DEMO=true", data)

    def test_the_pages_under_demo_are_not_taken_for_links(self):
        self.assertEqual(req("GET", "/demo/assistant")[0], 200)
        self.assertEqual(req("GET", "/demo/" + "x" * 32)[0], 404)

    def test_a_visitor_cannot_change_anything(self):
        ck = self.cookie(self.all)
        for path in ("intel/settings", "intel/memo", "intel/coverage-request", "intel/brief", "edu/programmes", "user/onboarding"):
            self.assertEqual(req("POST", "/demo/api/" + path, ck, {"action": "create"})[0], 403, path)
            self.assertIn(req("POST", "/api/" + path, ck, {"action": "create"})[0], (400, 401, 403), path)


@unittest.skipUnless(DB, "needs DATABASE_URL")
class DatabaseRole(unittest.TestCase):
    """The wall that holds when code is wrong: the demo's connections cannot read an account."""

    @classmethod
    def setUpClass(cls):
        import psycopg2
        cls.admin = psycopg2.connect(DB)
        cls.pool = demo_links.start(cls.admin, DB)
        if cls.pool is None:
            raise AssertionError("demo links did not start")

    @classmethod
    def tearDownClass(cls):
        demo_links._pool = None
        cls.admin.close()

    def run_as_demo(self, sql):
        conn = self.pool.getconn()
        try:
            with conn.cursor() as cur:
                cur.execute(sql)
                return cur.fetchall() if cur.description else None
        finally:
            self.pool.putconn(conn)

    def test_it_reads_the_index_and_no_account_table(self):
        import psycopg2
        self.run_as_demo("SELECT COUNT(*) FROM jobs")
        with self.admin.cursor() as cur:
            cur.execute("SELECT relname FROM pg_class c JOIN pg_namespace n ON n.oid = relnamespace WHERE nspname = 'public' "
                        "AND relkind = 'r'")
            tables = {r[0] for r in cur.fetchall()} - set(demo_links.READABLE)
        self.admin.commit()
        self.assertTrue({"users", "organizations", "user_preferences", "demo_links"} <= tables)
        for t in sorted(tables):
            with self.assertRaises(psycopg2.errors.InsufficientPrivilege, msg=t):
                self.run_as_demo(f'SELECT 1 FROM "{t}" LIMIT 1')

    def test_it_writes_nothing(self):
        import psycopg2
        for sql in ("DELETE FROM jobs", "CREATE TABLE demo_x (a int)", "UPDATE jobs SET title = 'x'"):
            with self.assertRaises((psycopg2.errors.InsufficientPrivilege, psycopg2.errors.ReadOnlySqlTransaction)):
                self.run_as_demo(sql)

    def test_it_is_off_when_the_role_can_reach_more(self):
        with self.admin.cursor() as cur:
            cur.execute(f"GRANT SELECT ON users TO {demo_links.ROLE}")
        self.admin.commit()
        kept = demo_links._pool
        try:
            with self.assertLogs("job_scraper.demo", level="ERROR"):
                self.assertIsNone(demo_links.start(self.admin, DB))
            self.assertFalse(demo_links.enabled())
        finally:
            with self.admin.cursor() as cur:
                cur.execute(f"REVOKE SELECT ON users FROM {demo_links.ROLE}")
            self.admin.commit()
            demo_links._pool = kept

    def test_the_answers_are_the_ones_customers_get(self):
        import dashboard as d
        if not d.db_pool:
            self.skipTest("the module has no pool here")
        demo, live = self.pool.getconn(), d.db_pool.getconn()
        asked = [("lm_meta", {}), ("lm_region", {"country": ["us"]}), ("lm_programmes", {}), ("lm_employers", {"country": ["us"]}),
                 ("lm_skills", {"country": ["us"]}), ("lm_flow", {"country": ["us"]}), ("lm_screener", {})] + d.INTEL_WARM_QUERIES
        try:
            for sub, q in asked:
                out = []
                for conn in (live, demo):
                    try:
                        out.append(json.dumps(d._intel_compute(conn, sub, d._canon_query(q)), sort_keys=True, default=str))
                    except Exception as e:
                        conn.rollback()
                        out.append(type(e).__name__)
                clean = [re.sub(r'"(generated_at|as_of|computed_at|took_ms|ms)": [^,}]+', "", x) for x in out]
                self.assertEqual(clean[0], clean[1], f"{sub} {q}")
        finally:
            d.db_pool.putconn(live)
            self.pool.putconn(demo)


if __name__ == "__main__":
    unittest.main()
