"""POST /api/onboarding/import-resume - end to end against a real dashboard.py process.
The endpoint is a thin wrapper: resume_parser.py already has the unit-level coverage
for extraction/parsing correctness, so this only pins the HTTP contract (accepts a
base64 file, rejects a missing one, surfaces a parse error as 400 not a 500).
"""
import base64
import json
import os
import subprocess
import sys
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from server_wait import wait_listening

PORT = 8099
BASE = f"http://localhost:{PORT}"
DASHBOARD_PY = Path(__file__).parent.parent / "dashboard.py"


def call(path, body):
    req = urllib.request.Request(
        BASE + path, data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, json.loads(resp.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read())


class TestResumeImportE2E(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.proc = subprocess.Popen([sys.executable, str(DASHBOARD_PY), "--port", str(PORT)])
        wait_listening(PORT, cls.proc)

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        cls.proc.wait(timeout=10)

    def test_txt_upload_pre_fills_skills(self):
        text = b"Python, Docker, React developer. B.Tech Computer Science, Expected 2026."
        status, resp = call("/api/onboarding/import-resume", {
            "filename": "resume.txt",
            "data_base64": base64.b64encode(text).decode("ascii"),
        })
        self.assertEqual(status, 200)
        self.assertIn("Python", resp["fields"]["skills"])
        self.assertEqual(resp["fields"]["education"], "bachelors")

    def test_missing_file_is_a_client_error_not_a_crash(self):
        status, resp = call("/api/onboarding/import-resume", {})
        self.assertEqual(status, 400)
        self.assertIn("error", resp)

    def test_unsupported_extension_is_a_client_error(self):
        status, resp = call("/api/onboarding/import-resume", {
            "filename": "resume.exe",
            "data_base64": base64.b64encode(b"whatever").decode("ascii"),
        })
        self.assertEqual(status, 400)
        self.assertIn("error", resp)

    def test_bad_google_doc_url_is_a_client_error(self):
        status, resp = call("/api/onboarding/import-resume",
                            {"google_doc_url": "https://example.com/nope"})
        self.assertEqual(status, 400)
        self.assertIn("error", resp)


if __name__ == "__main__":
    unittest.main(verbosity=2)
