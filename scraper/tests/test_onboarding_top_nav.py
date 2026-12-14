"""Back/Next/Skip visible without scrolling - reported live: for the cascade-based
onboarding steps (categories/location/skills) and education, the footer sat below the
fold at a common 1280x800 viewport. First fixed with a duplicate row at the top of tall
steps; since design brief O2 the one action bar is sticky at the bottom of every step,
which is never below the fold, so the duplicate is gone.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

TPL = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "dashboard_template.html"), encoding="utf-8").read()


class TestOneStickyActionBar(unittest.TestCase):
    def test_footer_is_sticky_at_the_bottom(self):
        i = TPL.index(".ob .foot{display:flex")
        rule = TPL[i:TPL.index("}", i)]
        self.assertIn("position:sticky", rule)
        self.assertIn("bottom:0", rule)
        self.assertIn("background:", rule)   # content scrolls under it, not through it

    def test_no_duplicate_top_row(self):
        self.assertNotIn("foot-top", TPL)
        self.assertNotIn("refreshFootTopVisibility", TPL)
        self.assertIn('$("obBody").innerHTML = body;', TPL)

    def test_live_count_sits_in_the_footer(self):
        i = TPL.index("var countHTML = ")
        bar = TPL[TPL.index("body += '<div class=\"foot\">'", i):]
        bar = bar[:bar.index("</div>';")]
        self.assertLess(bar.index("countHTML"), bar.index('id="obNext"'))

    def test_bar_stays_one_short_row(self):
        # Reported live: a wrapping bar with Skip and "Show me jobs now" in it took a large
        # share of a phone's height. Only Back, the count and Next are sticky.
        i = TPL.index(".ob .foot{display:flex")
        rule = TPL[i:TPL.index("}", i)]
        self.assertNotIn("flex-wrap:wrap", rule)
        self.assertNotIn(".ob .foot{flex-wrap:wrap}", TPL)
        i = TPL.index("var countHTML = ")
        bar = TPL[TPL.index("body += '<div class=\"foot\">'", i):]
        bar = bar[:bar.index("</div>';")]
        self.assertNotIn("obSkip", bar)
        self.assertNotIn("obJobsNow", bar)
        two = TPL[TPL.index("'<div class=\"foot2\">'"):]
        self.assertIn('id="obSkip"', two[:600])

    def test_meter_counts_the_current_step(self):
        self.assertIn("Math.round((i + 1) / S.length * 100)", TPL)


class TestSingleDispatchPoint(unittest.TestCase):
    def test_buttons_share_one_click_handler_via_data_obact(self):
        i = TPL.index("if (b.dataset.obact) {")
        block = TPL[i:i + 1500]
        self.assertIn('case "next": obNext()', block)
        self.assertIn('case "back":', block)
        self.assertIn('case "skip":', block)

    def test_old_id_based_switch_cases_are_gone(self):
        i = TPL.index("switch(b.id){")
        block = TPL[i:i + 400]
        self.assertNotIn('case "obNext":', block)
        self.assertNotIn('case "obBack":', block)


if __name__ == "__main__":
    unittest.main(verbosity=2)
