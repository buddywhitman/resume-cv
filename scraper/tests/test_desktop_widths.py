"""Text columns must use the desktop's width.

The owner's complaint (2026-12-16): legal, docs and blog pages read as a phone-width column on
a 1440px screen. Legal pages were capped at 720px and blog prose at 740px. These caps are the
layout's outer widths; a cap that narrow brings the complaint back, so it fails here.
"""
import os
import re
import unittest

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(name):
    with open(os.path.join(HERE, name), encoding="utf-8") as f:
        return f.read()


def _px(css, selector):
    m = re.search(re.escape(selector) + r"\{[^}]*?max-width:\s*(\d+)px", css)
    return int(m.group(1)) if m else None


class DesktopWidthTests(unittest.TestCase):
    def test_legal_pages_are_not_a_phone_column(self):
        # 1180px is the site header's own width, so the text lines up under the logo.
        self.assertGreaterEqual(_px(_read("dashboard.py"), ".legal-doc"), 1180)

    def test_blog_prose_fills_its_grid_cell(self):
        src = _read("dashboard.py")
        m = re.search(r"--blog-max-w:(\d+)px;--prose-max-w:([^;]+);", src)
        self.assertIsNotNone(m)
        self.assertGreaterEqual(int(m.group(1)), 1180)
        self.assertEqual(m.group(2).strip(), "none")

    def test_index_and_hub_text_is_not_capped_at_reading_measure(self):
        for name, sel in (("hiring_index.py", ".mk-faq p"), ("job_hubs.py", ".hub-lede")):
            m = re.search(re.escape(sel) + r"\{[^}]*?max-width:\s*(\d+)ch", _read(name))
            self.assertTrue(m is None or int(m.group(1)) >= 100, f"{name} {sel}")


if __name__ == "__main__":
    unittest.main()
