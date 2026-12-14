"""Ratchet for the design tokens (src/tokens.css): raw colours and sizes in app.css may only shrink.

Lower the ceilings when you tokenise more; a failure means a new literal was added where a token
exists. Custom-property definitions (`--x: #hex`) are the one place a hex belongs and are not counted.
"""
import re
import unittest
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "src"
MAX_RAW_HEX = 33
MAX_RAW_FONT_PX = 0
MAX_INLINE_STYLES = 127   # shell.html + app.js; was 321, target < 40, tracked in docs/plan/2026-12-task-ledger.md

_DEF = re.compile(r"(?<![\w-])--[\w-]+\s*:[^;{}]*", re.S)


def _outside_definitions(css):
    return _DEF.sub(lambda m: " " * len(m.group(0)), css)


class DesignTokens(unittest.TestCase):
    def setUp(self):
        self.css = (SRC / "app.css").read_text(encoding="utf-8")
        self.tokens = (SRC / "tokens.css").read_text(encoding="utf-8")

    def test_raw_hex_does_not_grow(self):
        n = len(re.findall(r"(?<=[:\s,(])#[0-9a-fA-F]{3,8}(?=[\s;,)!}])", _outside_definitions(self.css)))
        self.assertLessEqual(n, MAX_RAW_HEX, "%d raw hex colours in app.css; add a token in tokens.css" % n)

    def test_font_sizes_come_from_the_scale(self):
        n = len(re.findall(r"font-size:\s*[0-9.]+px", _outside_definitions(self.css)))
        self.assertLessEqual(n, MAX_RAW_FONT_PX, "use var(--fs-*) from tokens.css")

    def test_the_scale_is_small(self):
        sizes = set(re.findall(r"--fs-[\w]+:\s*([0-9.]+px)", self.tokens))
        self.assertLessEqual(len(sizes), 14)

    def test_constants_are_not_redefined_by_a_theme(self):
        for name in re.findall(r"(--c-[\w-]+)\s*:", self.tokens):
            self.assertEqual(len(re.findall(re.escape(name) + r"\s*:", self.css + self.tokens)), 1, name)

    def test_inline_styles_do_not_grow(self):
        n = sum(len(re.findall(r'style="', (SRC / f).read_text(encoding="utf-8"))) for f in ("shell.html", "app.js"))
        self.assertLessEqual(n, MAX_INLINE_STYLES, "%d inline styles; use a class" % n)


if __name__ == "__main__":
    unittest.main()
