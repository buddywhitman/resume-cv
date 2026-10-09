"""POST/GET /api/user/applications and /api/user/applications/remove - the
application-tracking pipeline requested live: "track each apply button click to
automatically save in saved tab as 'applied' with ui ux to remove from 'applied' under
saved tab (and remove other saved roles as well) with options to update status (eg.
technical interview, behavioural interview, offer etc.) and at each stage provide
remarks/feedback".
"""
import json
import os
import subprocess
import sys
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

PORT = 8130
BASE = f"http://localhost:{PORT}"
DASHBOARD_PY = Path(__file__).parent.parent / "dashboard.py"


def call(path, body=None, method="GET"):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, json.loads(resp.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


class TestApplicationTrackingE2E(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.proc = subprocess.Popen(
            [sys.executable, str(DASHBOARD_PY), "--port", str(PORT)],
            env={**os.environ, "ENABLE_DEV_BYPASS": "true"})
        time.sleep(2.5)
        # /api/user/applications requires an existing `users` row for the clerk_id -
        # true by accident on any long-lived local Postgres (stray rows from months of
        # prior manual testing), false on CI's always-fresh database, where this whole
        # class 400'd on every test with "Profile not found". Same seed call every
        # other dev_admin-identity test here already makes.
        status, resp = call("/api/dev/bypass-pro", {"clerk_id": "dev_admin", "enable": True}, method="POST")
        assert status == 200, resp
        # A real job row to attach tracked applications to.
        status, resp = call("/api/jobs?clerk_id=dev_admin")
        assert status == 200, resp
        jobs = resp.get("jobs") or []
        cls.job_id = jobs[0]["id"] if jobs else 1

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        cls.proc.wait(timeout=10)

    _next_offset = 0

    def setUp(self):
        # dev_admin is a shared identity against a real, persistent database - tests
        # run in the same process against the same row set, so each test tracks its
        # OWN job_id (removed afterward) rather than asserting an exact history length
        # on a row other tests in this class also touch. A plain incrementing offset
        # off the real seeded job_id, not a random one - it only has to be distinct
        # per test in this run, not globally unique.
        TestApplicationTrackingE2E._next_offset += 1
        self.job_id = self.__class__.job_id + TestApplicationTrackingE2E._next_offset
        self.addCleanup(lambda: call("/api/user/applications/remove",
                                     {"clerk_id": "dev_admin", "job_id": self.job_id}, method="POST"))

    def test_marking_applied_creates_a_tracked_row(self):
        status, resp = call("/api/user/applications",
                            {"clerk_id": "dev_admin", "job_id": self.job_id, "status": "applied"},
                            method="POST")
        self.assertEqual(status, 200, resp)
        self.assertEqual(resp["status"], "applied")
        self.assertEqual(len(resp["history"]), 1)
        self.assertEqual(resp["history"][0]["status"], "applied")

    def test_listing_applications_shows_the_tracked_row_with_job_details(self):
        call("/api/user/applications", {"clerk_id": "dev_admin", "job_id": self.job_id, "status": "applied"}, method="POST")
        status, resp = call("/api/user/applications?clerk_id=dev_admin")
        self.assertEqual(status, 200)
        rows = [a for a in resp["applications"] if a["job_id"] == self.job_id]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["status"], "applied")
        self.assertIn("title", rows[0])
        self.assertIn("company", rows[0])

    def test_updating_status_appends_to_history_not_overwrites_it(self):
        call("/api/user/applications", {"clerk_id": "dev_admin", "job_id": self.job_id, "status": "applied"}, method="POST")
        status, resp = call("/api/user/applications", {
            "clerk_id": "dev_admin", "job_id": self.job_id, "status": "technical_interview",
            "remarks": "Two rounds, DSA + system design. Panel was friendly.",
        }, method="POST")
        self.assertEqual(status, 200, resp)
        self.assertEqual(resp["status"], "technical_interview")
        self.assertGreaterEqual(len(resp["history"]), 2)
        self.assertEqual(resp["history"][-1]["status"], "technical_interview")
        self.assertIn("DSA", resp["history"][-1]["remarks"])
        # The earlier "applied" entry must still be there.
        self.assertTrue(any(h["status"] == "applied" for h in resp["history"]))

    def test_unknown_status_is_rejected(self):
        status, resp = call("/api/user/applications",
                            {"clerk_id": "dev_admin", "job_id": self.job_id, "status": "made_up_status"},
                            method="POST")
        self.assertEqual(status, 400)
        self.assertIn("error", resp)

    def test_missing_job_id_is_rejected(self):
        status, resp = call("/api/user/applications", {"clerk_id": "dev_admin", "status": "applied"}, method="POST")
        self.assertEqual(status, 400)

    def test_removing_untracks_the_role_entirely(self):
        call("/api/user/applications", {"clerk_id": "dev_admin", "job_id": self.job_id, "status": "offer"}, method="POST")
        status, resp = call("/api/user/applications/remove",
                            {"clerk_id": "dev_admin", "job_id": self.job_id}, method="POST")
        self.assertEqual(status, 200)
        self.assertTrue(resp["removed"])
        _status, listing = call("/api/user/applications?clerk_id=dev_admin")
        self.assertFalse(any(a["job_id"] == self.job_id for a in listing["applications"]))

    def test_removing_a_never_tracked_job_is_not_an_error(self):
        status, resp = call("/api/user/applications/remove",
                            {"clerk_id": "dev_admin", "job_id": 999999999}, method="POST")
        self.assertEqual(status, 200)
        self.assertFalse(resp["removed"])

    def test_response_includes_the_status_vocabulary_for_the_ui_to_render(self):
        _status, resp = call("/api/user/applications?clerk_id=dev_admin")
        values = [s["value"] for s in resp["statuses"]]
        for expected in ("applied", "technical_interview", "offer", "rejected"):
            self.assertIn(expected, values)
        self.assertNotIn("saved", values)  # never a manual pick - see APPLICATION_STATUSES comment


if __name__ == "__main__":
    unittest.main(verbosity=2)
