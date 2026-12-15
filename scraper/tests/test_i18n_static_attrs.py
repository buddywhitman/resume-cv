"""Static title/aria-label strings marked data-tl-attr must have a UI_PHRASES row."""
import re
import unittest
from pathlib import Path

T = (Path(__file__).resolve().parent.parent / "dashboard_template.html").read_text(encoding="utf-8")


class StaticAttrTranslation(unittest.TestCase):
    def test_every_marked_attribute_has_translations(self):
        found = 0
        for m in re.finditer(r"<[^>]*data-tl-attr=\"([^\"]+)\"[^>]*>", T):
            tag = m.group(0)
            for at in m.group(1).split():
                v = re.search(r'\b' + re.escape(at) + r'="([^"]+)"', tag)
                self.assertTrue(v, "%s missing on %s" % (at, tag[:80]))
                found += 1
                self.assertIn('"%s":[' % v.group(1), T, "no UI_PHRASES row for %r" % v.group(1))
        self.assertGreaterEqual(found, 6)

    def test_applylang_handles_the_attribute(self):
        self.assertIn('querySelectorAll("[data-tl-attr]")', T)


if __name__ == "__main__":
    unittest.main()
