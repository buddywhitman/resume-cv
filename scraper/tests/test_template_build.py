"""dashboard_template.html is generated from src/; the two must never drift.

Editing the generated file directly loses the edit the next time someone rebuilds, so this
fails with the one command that fixes it.
"""
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class TemplateBuild(unittest.TestCase):
    def test_template_matches_its_sources(self):
        r = subprocess.run([sys.executable, str(ROOT / "scripts" / "build_template.py"), "--check"],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr or r.stdout)

    def test_sources_are_real_files(self):
        for name in ("shell.html", "app.css", "app.js"):
            self.assertGreater((ROOT / "src" / name).stat().st_size, 1000, name)
        shell = (ROOT / "src" / "shell.html").read_text(encoding="utf-8")
        self.assertNotIn("function wireSwipe", shell)   # JS lives in app.js, not the shell
        self.assertNotIn("--ink:#14110F", shell)        # CSS lives in app.css, not the shell

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_app_js_parses(self):
        r = subprocess.run(["node", "--check", str(ROOT / "src" / "app.js")], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr[:600])


if __name__ == "__main__":
    unittest.main()
