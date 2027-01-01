"""Fonts are our own files: no page asks another host for one, and every file a rule names is there and gets deployed."""
import hashlib
import re
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRAPER = HERE.parent
sys.path.insert(0, str(SCRAPER))

import dashboard  # noqa: E402

FILES = sorted((SCRAPER / "assets" / "fonts").glob("*.woff2"))


class TestFonts(unittest.TestCase):
    def test_no_page_loads_a_font_from_another_host(self):
        for name in ("dashboard.py", "dashboard_template.html", "src/app.css", "b2b_pages.py", "legal_pages.py", "consent.js"):
            text = (SCRAPER / name).read_text(encoding="utf-8")
            self.assertNotRegex(text, r"fonts\.(googleapis|gstatic)\.com|use\.typekit|fonts\.bunny", name)

    def test_every_rule_has_its_file_and_every_file_its_rule(self):
        css = dashboard.DASHBOARD_HTML_FILE.read_text(encoding="utf-8") + dashboard._CODE_FONT
        self.assertEqual(sorted(set(re.findall(r"/assets/fonts/([\w.-]+\.woff2)", css))), [f.name for f in FILES])

    def test_a_name_is_its_content_because_it_is_cached_for_a_year(self):
        for f in FILES:
            self.assertEqual(f.name.split(".")[1], hashlib.sha1(f.read_bytes()).hexdigest()[:8], f.name)

    def test_deployed_both_ways(self):
        for p in ("deploy.ps1", ".github/workflows/scraper-ci.yml"):
            text = (SCRAPER.parent / p).read_text(encoding="utf-8")
            self.assertEqual([f.name for f in FILES if f"assets/fonts/{f.name}" not in text], [], p)

    def test_pages_without_the_shared_stylesheet_carry_the_rules(self):
        for html in (dashboard.DOCS_HTML, dashboard.NOT_FOUND_HTML, dashboard.SERVER_ERROR_HTML):
            self.assertGreaterEqual(html.count("@font-face"), 7)
            self.assertNotIn("{{", html[:9000])


if __name__ == "__main__":
    unittest.main()
