"""Design brief P1: Docs wears the shared public header, not a header of its own."""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("SKIP_DB_POOL", "1")
sys.path.insert(0, str(Path(__file__).parent.parent))
import dashboard as d  # noqa: E402


class DocsHeader(unittest.TestCase):
    def test_the_own_header_is_gone_and_the_shared_one_is_in(self):
        h = d.DOCS_HTML
        self.assertNotIn('<header class="top">', h)
        self.assertIn('<header class="site-header">', h)
        self.assertIn('id="bBurger"', h)
        self.assertIn(">For organisations<", h)

    def test_the_page_script_hooks_survive(self):
        for i in ("themeBtn", "copymd", "dlmd"):
            self.assertEqual(d.DOCS_HTML.count('id="%s"' % i), 1, i)

    def test_the_sidebar_sticks_under_the_shared_header(self):
        self.assertIn("nav.side{top:var(--top-h)", d.DOCS_HTML)

    def test_menu_button_is_desktop_hidden_and_primary_button_text_is_ink(self):
        self.assertIn("header.site-header .nav:not(.collapsed) .hamburger-btn{display:none}", d.DOCS_HTML)
        self.assertIn("box-shadow:3px 3px 0 var(--ink);color:var(--ink)}", d.DOCS_HTML)

    def test_the_markdown_copy_does_not_carry_the_page_buttons_or_the_header(self):
        d._DOCS_MD_CACHE = None
        md = d.docs_markdown()
        self.assertNotIn("Copy as Markdown", md)
        self.assertNotIn("For job seekers", md)
        self.assertIn("# Docs", md)


if __name__ == "__main__":
    unittest.main()
