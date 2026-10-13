"""Back/Next/Skip visible without scrolling - reported live: for the cascade-based
onboarding steps (categories/location/skills) and education, the real footer sits
below the fold at a common 1280x800 viewport, so a first-time visitor has no visible
sign they can skip or go back until they scroll. Fixed by adding the redundant top
row the request itself named as the alternative to reflowing those cascades: "add
redundant buttons in the top row (either... or ensure all content fits...)".
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

TPL = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "dashboard_template.html"), encoding="utf-8").read()


class TestTopBarIsRendered(unittest.TestCase):
    def test_top_bar_is_prepended_to_every_step(self):
        i = TPL.index("var topBar = footRow(")
        self.assertGreaterEqual(i, 0)
        j = TPL.index('$("obBody").innerHTML =', i)
        line = TPL[j:TPL.index("\n", j)]
        self.assertIn("topBar + body", line)

    def test_top_and_bottom_copies_use_distinct_ids(self):
        """Two elements sharing one id is invalid HTML, and getElementById would only
        ever find the first - the top copy must get its own "Top"-suffixed ids."""
        i = TPL.index("function footRow(")
        block = TPL[i:TPL.index("\n  }", i)]
        self.assertIn('"Top"', block)


class TestSingleDispatchPointForBothCopies(unittest.TestCase):
    def test_both_copies_share_one_click_handler_via_data_obact(self):
        i = TPL.index("if (b.dataset.obact) {")
        block = TPL[i:i + 1500]
        self.assertIn('case "next": obNext()', block)
        self.assertIn('case "back":', block)
        self.assertIn('case "skip":', block)

    def test_old_id_based_switch_cases_are_gone(self):
        """Guards against a second, drifting copy of this logic under the old
        `switch(b.id)` cases - there must be exactly one place obNext()/back/skip are
        wired for the wizard now."""
        i = TPL.index("switch(b.id){")
        block = TPL[i:i + 400]
        self.assertNotIn('case "obNext":', block)
        self.assertNotIn('case "obBack":', block)


class TestFootTopStyling(unittest.TestCase):
    def test_foot_top_css_exists(self):
        self.assertIn(".ob .foot-top{", TPL)


if __name__ == "__main__":
    unittest.main(verbosity=2)
