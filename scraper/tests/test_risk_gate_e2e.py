"""End-to-end check that the risk gate is actually wired into the running server.

The class of bug this guards is the one the risk engine itself replaced: a fully-written
security capability that nothing ever calls. `enforce_device_session_limit` was imported
by dashboard.py and invoked from nowhere for months, so the max-device rule it enforced
had never run once. These tests fail if the same thing happens to /api/security/device,
the deny registry, or the per-tier rate limits.

Spawns its own dashboard.py on a scratch port. Needs a reachable Postgres.
"""
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
SCRAPER_DIR = os.path.dirname(HERE)
sys.path.insert(0, SCRAPER_DIR)


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def call(url, payload=None, headers=None, method=None):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, method=method or ("POST" if data else "GET"))
    req.add_header("Content-Type", "application/json")
    for k, v in (headers or {}).items():
        req.add_header(k, v)
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status, json.loads(r.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        body = e.read().decode()
        try:
            return e.code, json.loads(body or "{}")
        except ValueError:
            return e.code, {"raw": body}


COMPONENTS = {
    "platform": "Linux x86_64", "gpu_renderer": "Mesa Intel UHD 620",
    "cpu_cores": 8, "device_memory": 8, "screen_width": 1920,
    "screen_height": 1080, "color_depth": 24,
    "user_agent": "Mozilla/5.0 test", "timezone": "Asia/Kolkata",
    "language": "en-IN", "canvas_hash": "12345",
}


class TestRiskGateWired(unittest.TestCase):
    proc = None

    @classmethod
    def setUpClass(cls):
        cls.port = free_port()
        cls.base = f"http://127.0.0.1:{cls.port}"
        env = dict(os.environ, ENABLE_DEV_BYPASS="true")
        # A file, not a PIPE: nobody reads a pipe while the server runs, and once its
        # ~64KB buffer fills with access-log lines every request thread blocks on write.
        cls.log = tempfile.TemporaryFile()
        cls.addClassCleanup(cls.log.close)
        cls.proc = subprocess.Popen(
            [sys.executable, "dashboard.py", "--port", str(cls.port)],
            cwd=SCRAPER_DIR, env=env,
            stdout=cls.log, stderr=subprocess.STDOUT)
        for _ in range(60):
            try:
                urllib.request.urlopen(cls.base + "/api/domains", timeout=2).read()
                return
            except Exception:
                if cls.proc.poll() is not None:
                    raise RuntimeError("dashboard exited:\n" +
                                       (cls.log.seek(0) or cls.log.read()).decode(errors="replace")[-3000:])
                time.sleep(0.5)
        raise RuntimeError("dashboard did not come up")

    @classmethod
    def tearDownClass(cls):
        if cls.proc:
            cls.proc.terminate()
            try:
                cls.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                cls.proc.kill()

    def test_ordinary_request_is_not_blocked(self):
        """The gate must be invisible to normal traffic — the whole product runs through it."""
        status, _ = call(self.base + "/api/domains")
        self.assertEqual(status, 200)

    def test_device_endpoint_returns_a_stable_id(self):
        import risk_engine
        status, body = call(self.base + "/api/security/device",
                            {"clerk_id": "risk_e2e_user", "components": COMPONENTS})
        self.assertEqual(status, 200)
        self.assertEqual(body["device_id"], risk_engine.stable_device_id(COMPONENTS))

        # ...and the same machine after a browser update is still the same device.
        updated = dict(COMPONENTS, user_agent="Mozilla/5.0 test NEWER")
        _, body2 = call(self.base + "/api/security/device",
                        {"clerk_id": "risk_e2e_user", "components": updated})
        self.assertEqual(body["device_id"], body2["device_id"])

    def test_device_endpoint_rejects_empty_components(self):
        status, _ = call(self.base + "/api/security/device",
                         {"clerk_id": "risk_e2e_user", "components": {}})
        self.assertEqual(status, 400)

    def test_signup_check_allows_a_clean_signup(self):
        status, body = call(self.base + "/api/security/signup-check",
                            {"components": COMPONENTS, "email": "clean@gmail.com",
                             "timezone": "Asia/Kolkata"})
        self.assertEqual(status, 200)
        self.assertTrue(body["allowed"])

    def test_signup_check_refuses_a_disposable_address_on_shared_hardware(self):
        """Neither signal blocks alone; together they clear the signup threshold."""
        import risk_engine
        ctx = risk_engine.RiskContext(email="throwaway@mailinator.com",
                                      device_components=COMPONENTS,
                                      account_age_days=0,
                                      accounts_on_device=7, accounts_on_ip_subnet=12)
        a = risk_engine.assess_signup(ctx, {})
        self.assertEqual(a.tier, risk_engine.BLOCK)

    def test_denylisted_identifier_refuses_signup_through_the_http_api(self):
        import risk_engine
        import dashboard  # reuses the same DATABASE_URL the server is on
        if not dashboard.db_pool:
            self.skipTest("no database configured")
        email = "e2e-denied@example.com"
        hashes = risk_engine.identifier_hashes(risk_engine.RiskContext(email=email))
        conn = dashboard.db_pool.getconn()
        try:
            risk_engine.add_denylist(conn, {"email": hashes["email"]}, "e2e test", 100, 1)
            status, body = call(self.base + "/api/security/signup-check",
                                {"components": COMPONENTS, "email": email})
            self.assertEqual(status, 200)
            self.assertFalse(body["allowed"], "deny registry did not stop the signup")
            self.assertEqual(body["tier"], "block")
        finally:
            risk_engine.clear_denylist(conn, "email", hashes["email"])
            dashboard.db_pool.putconn(conn)

        # ...and clearing it lets the same person back in. A ban has to be reversible.
        _, after = call(self.base + "/api/security/signup-check",
                        {"components": COMPONENTS, "email": email})
        self.assertTrue(after["allowed"])

    def test_gate_runs_on_non_exempt_addresses(self):
        """The wiring test. Localhost is exempt so the suites don't throttle themselves,
        so this presents a routable client address via X-Forwarded-For — the header
        get_client_ip() already reads in production behind Cloudflare. The echoed tier
        comes from the assessment the gate stored, so receiving one proves the gate ran.
        """
        hdr = {"X-Forwarded-For": "203.0.113.99"}
        status, body = call(self.base + "/api/security/device",
                            {"clerk_id": "dev_admin", "components": COMPONENTS},
                            headers=hdr)
        self.assertEqual(status, 200)
        self.assertEqual(body["tier"], "allow",
                         "an ordinary request should not be flagged")

    @unittest.skipIf(sys.platform == "win32",
                     "this dev box's http.server stops accepting after ~50 rapid "
                     "connections; the Linux container serves 120 in 4.6s, so the burst "
                     "runs in CI and in the container, just not here")
    def test_gate_enforces_the_tier_budget(self):
        """The ALLOW tier's 120/min has to be real, not merely computed."""
        import risk_engine
        hdr = {"X-Forwarded-For": "203.0.113.98"}
        risk_engine._BEHAVIOUR.pop("ip:203.0.113.98", None)
        codes = [call(self.base + "/api/domains", headers=hdr)[0] for _ in range(130)]
        self.assertEqual(codes[0], 200, "gate refused an ordinary first request")
        self.assertIn(429, codes, "gate never enforced the tier's request budget")
        self.assertGreaterEqual(codes.index(429), 100,
                                "gate throttled well below the ALLOW tier's 120/min")

    def test_admin_risk_view_requires_auth(self):
        status, _ = call(self.base + "/api/admin/risk")
        self.assertEqual(status, 401)
        status, _ = call(self.base + "/api/admin/risk-action",
                         {"action": "deny", "kind": "device", "identifier": "x"})
        self.assertEqual(status, 401)


if __name__ == "__main__":
    unittest.main(verbosity=2)
