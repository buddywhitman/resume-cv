"""Nothing readable in the app is set below 12px.

Design brief: 10.5px was the most-rendered type size on the app screens, below any
readable minimum. Readable text now starts at 12px. The only declarations still under
12px are glyphs sized to fit a fixed box (a tick, a logo initial, a chevron, the
notification dot), SVG chart axis text, and the print stylesheets, listed below so a new
one cannot slip in unnoticed.
"""
import os
import re
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
TPL = open(os.path.join(HERE, "..", "dashboard_template.html"), encoding="utf-8").read()

ALLOWED = (
    ".more-opts summary::before", ".verified .tick", ".jr-co .co-tile", "casc-tick",
    ".plan li .m", ".elig .m", "#profileBtn::after", ".notif-n", ".intel-flow",
    ".ia-sc text", ".ia-ax{", ".ia-lbl{", "place-items:center;font-size:10px;line-height:1;background:var(--bg)",
    "var IA_PRINT_X", "var EDU_PRINT_CSS",
)
SMALL = re.compile(r"font-size:\s*(?:[0-9]|1[01])(?:\.[0-9]+)?px")


class TypeFloor(unittest.TestCase):
    def test_no_new_sub_12px_text(self):
        offenders = [
            (n, line.strip()[:100]) for n, line in enumerate(TPL.split("\n"), 1)
            if SMALL.search(line) and not any(a in line for a in ALLOWED)
        ]
        self.assertEqual(offenders, [])

    def test_job_badges_are_12px(self):
        self.assertRegex(TPL, r"\n\.b\{font-size:var\(--fs-12\);")
        self.assertRegex(TPL, r"\n\.fact\{font-size:var\(--fs-12\);")

    def test_programmatic_heading_focus_draws_no_ring(self):
        self.assertIn('h1[tabindex="-1"]:focus,h2[tabindex="-1"]:focus,h3[tabindex="-1"]:focus{outline:none;box-shadow:none}', TPL)


if __name__ == "__main__":
    unittest.main()
