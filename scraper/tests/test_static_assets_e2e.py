"""GET /assets/<file> - the static route serving the landing page's real product
screenshots/demo clips. Not a general file server: send_asset() only serves a fixed
content-type allowlist from scraper/assets/, keyed off Path(filename).name so a
directory component in the URL can never escape that folder.
"""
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

PORT = 8101
BASE = f"http://localhost:{PORT}"
SCRAPER_DIR = Path(__file__).parent.parent
ASSETS_DIR = SCRAPER_DIR / "assets"
DASHBOARD_PY = SCRAPER_DIR / "dashboard.py"


def get(path):
    try:
        with urllib.request.urlopen(BASE + path, timeout=10) as resp:
            return resp.status, resp.headers, resp.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read()


class TestStaticAssetsE2E(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        ASSETS_DIR.mkdir(exist_ok=True)
        cls.fixture = ASSETS_DIR / "__test_fixture__.png"
        cls.fixture.write_bytes(b"\x89PNG\r\n\x1a\nnot a real png but has the right bytes")
        cls.proc = subprocess.Popen([sys.executable, str(DASHBOARD_PY), "--port", str(PORT)])
        wait_listening(PORT, cls.proc)

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        cls.proc.wait(timeout=10)
        cls.fixture.unlink(missing_ok=True)

    def test_a_real_asset_is_served_with_the_right_content_type(self):
        status, headers, body = get("/assets/__test_fixture__.png")
        self.assertEqual(status, 200)
        self.assertEqual(headers.get("Content-Type"), "image/png")
        self.assertIn(b"PNG", body)

    def test_long_cache_header_is_set(self):
        _status, headers, _body = get("/assets/__test_fixture__.png")
        self.assertIn("immutable", headers.get("Cache-Control", ""))

    def test_missing_asset_is_404_not_a_crash(self):
        status, _headers, _body = get("/assets/does-not-exist.png")
        self.assertEqual(status, 404)

    def test_directory_traversal_cannot_escape_the_assets_folder(self):
        """Path(filename).name strips any directory component, so a request for
        "../dashboard.py" resolves to a file named "dashboard.py" INSIDE assets/ (which
        doesn't exist -> 404), never the real dashboard.py one level up."""
        for attempt in ("../dashboard.py", "..%2Fdashboard.py", "....//dashboard.py"):
            status, _headers, body = get("/assets/" + attempt)
            self.assertEqual(status, 404, f"traversal attempt {attempt!r} was not blocked")
            self.assertNotIn(b"do_GET", body)  # dashboard.py's own source would contain this

    def test_disallowed_extension_is_refused_even_if_the_file_exists(self):
        evil = ASSETS_DIR / "__test_fixture__.py"
        evil.write_text("print('should never be served')")
        try:
            status, _headers, _body = get("/assets/__test_fixture__.py")
            self.assertEqual(status, 404)
        finally:
            evil.unlink(missing_ok=True)

    def test_brand_subfolder_wordmarks_are_served(self):
        status, headers, body = get("/assets/brand/wordmark-light.png")
        self.assertEqual(status, 200)
        self.assertEqual(headers.get("Content-Type"), "image/png")
        self.assertGreater(len(body), 1000)

        status_dark, headers_dark, body_dark = get("/assets/brand/wordmark-dark.png")
        self.assertEqual(status_dark, 200)
        self.assertEqual(headers_dark.get("Content-Type"), "image/png")
        self.assertGreater(len(body_dark), 1000)


if __name__ == "__main__":
    unittest.main(verbosity=2)
