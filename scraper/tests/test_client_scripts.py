"""Unified runner for client-side JavaScript tests executed via Node.js.

Consolidates the standalone subprocess runner tests:
- test_cascade_advance.py
- test_city_scopes.py
- test_fresh_stops.py
- test_landing_nav_fit.py
- test_logo_nav.py
and runs all test files in scraper/tests/js/ (*.test.js).
"""
import glob
import io
import os
import re
import shutil
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
JS_DIR = os.path.join(HERE, "js")


def ensure_i18n_core():
    core_path = os.path.join(JS_DIR, "i18n_core.js")
    if not os.path.exists(core_path):
        template_path = os.path.join(os.path.dirname(HERE), "dashboard_template.html")
        if os.path.exists(template_path):
            with io.open(template_path, "r", encoding="utf-8") as f:
                template = f.read()
            scripts = re.findall(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", template, re.S)
            if scripts:
                body = max(scripts, key=len)
                if "var COUNTRY_LANG" in body:
                    core = body[body.index("var COUNTRY_LANG"):body.index("function currentLang()")]
                    for fn in ("function currentLang()", "function t(", "function fmt(", "function detectLang()"):
                        i = body.index(fn)
                        core += "\n" + body[i:body.index("\n}\n", i) + 3]
                    with io.open(core_path, "w", encoding="utf-8") as f:
                        f.write(core)


class TestClientScripts(unittest.TestCase):
    """Executes client JavaScript test suites under Node.js."""

    @classmethod
    def setUpClass(cls):
        cls.node = shutil.which("node")
        ensure_i18n_core()

    def _run_js_test(self, test_file):
        if not self.node:
            self.skipTest("node is not installed on this runner")
        test_path = os.path.join(JS_DIR, test_file)
        self.assertTrue(os.path.exists(test_path), f"JS test file missing: {test_path}")
        r = subprocess.run(
            [self.node, test_path],
            capture_output=True,
            text=True,
            cwd=JS_DIR,
            timeout=120,
        )
        if r.returncode != 0:
            sys.stdout.write(r.stdout[-3000:])
            sys.stderr.write(r.stderr[-1500:])
        self.assertEqual(
            r.returncode,
            0,
            f"JS test {test_file} failed:\n{r.stdout[-2000:]}\n{r.stderr[-1000:]}",
        )

    def test_cascade_advance(self):
        self._run_js_test("cascade_advance.test.js")

    def test_cascade_selection(self):
        self._run_js_test("cascade_selection.test.js")

    def test_signout_to(self):
        self._run_js_test("signout_to.test.js")

    def test_clerk_auth_wait(self):
        self._run_js_test("clerk_auth_wait.test.js")

    def test_city_scopes(self):
        self._run_js_test("city_scopes.test.js")

    def test_fresh_stops(self):
        self._run_js_test("fresh_stops.test.js")

    def test_i18n_detection(self):
        self._run_js_test("i18n_detection.test.js")

    def test_landing_nav_fit(self):
        self._run_js_test("landing_nav_fit.test.js")

    def test_logo_nav(self):
        self._run_js_test("logo_nav.test.js")


if __name__ == "__main__":
    unittest.main(verbosity=2)
