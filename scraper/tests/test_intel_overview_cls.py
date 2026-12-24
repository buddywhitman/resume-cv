"""Design brief I4 (second half): Overview's layout shift (CLS 0.31 in the brief, 0.42 measured
with a delayed realistic stub) came from panels resizing as they loaded. Each panel now holds its
loaded height from the first paint, and the coverage banner holds its place instead of appearing.
"""
import os
import re
import unittest

TPL = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "dashboard_template.html"), encoding="utf-8").read()


class TestOverviewReservedHeights(unittest.TestCase):
    def test_panels_reserve_their_height(self):
        for sel, px in (("#iaOvIndex", 277), ("#iaOvMovers", 445), ("#intelCoverage", 47), ("#iaOvIndexNote", 20)):
            self.assertRegex(TPL, r"\n%s\{min-height:%dpx\}" % (re.escape(sel), px), sel)
        self.assertIn(".intel-flow > .intel-wait{display:block;aspect-ratio:640/150}", TPL)

    def test_coverage_banner_is_never_display_none(self):
        i = TPL.index('<div id="intelCoverage"')
        tag = TPL[i:TPL.index(">", i)]
        self.assertNotIn("display:none", tag)
        self.assertNotIn("min-height", tag, "an inline min-height would beat the phone media query")
        self.assertIn("checking…", TPL[i:i + 300])

    def test_coverage_failure_is_said(self):
        i = TPL.index("function loadIntelOverview(")
        self.assertIn("could not be read just now", TPL[i:i + 3000])

    def test_phone_reserves_wrapped_heights(self):
        self.assertIn("@media (max-width:640px){#iaOvMovers{min-height:0}#intelCoverage{min-height:112px}#intelSubtitle{min-height:50px}}", TPL)
        self.assertIn("@media (max-width:900px){#iaPersonas{order:9;flex:1 1 100%;min-height:40px}}", TPL)


if __name__ == "__main__":
    unittest.main(verbosity=2)
