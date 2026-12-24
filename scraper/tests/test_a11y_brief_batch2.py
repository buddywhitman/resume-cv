"""Design brief accessibility batch: card selection state, scrollable code blocks, empty table headers."""
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
TPL = (ROOT / "dashboard_template.html").read_text(encoding="utf-8")


class CardSelectionUsesAllowedAttribute(unittest.TestCase):
    def test_no_aria_selected_on_articles(self):
        # aria-selected is not allowed on <article> (axe aria-allowed-attr); aria-current is.
        self.assertNotRegex(TPL, r"<article[^>]*aria-selected")
        self.assertNotIn('.card[aria-selected', TPL)
        self.assertEqual(TPL.count("' aria-current=\"true\"'"), 2)

    def test_faded_gate_body_is_inert(self):
        for m in re.finditer(r'<div class="fgate-body"[^>]*>', TPL):
            self.assertIn("inert", m.group(0))


class ScrollingCodeIsFocusable(unittest.TestCase):
    def test_every_pre_has_tabindex(self):
        dash = (ROOT / "dashboard.py").read_text(encoding="utf-8")
        docs = dash[dash.index("DOCS_HTML = '"):]
        docs = docs[:docs.index("\n")]
        self.assertNotIn("<pre>", docs)
        src = (ROOT / "b2b_pages.py").read_text(encoding="utf-8")
        self.assertNotIn("<pre>", src)
        gen = (ROOT / "scripts" / "maintenance" / "build_blogs.py").read_text(encoding="utf-8")
        self.assertIn('<pre tabindex="0">', gen)

    def test_no_empty_table_headers(self):
        src = (ROOT / "b2b_pages.py").read_text(encoding="utf-8")
        self.assertNotRegex(src, r"<th[^>]*></th>")


if __name__ == "__main__":
    unittest.main()
