"""Design brief A1: Referrals imported the landing page into the app (violet panel, giant
number, turquoise/lilac/lime step cards). Now: quiet system, link with a copy button
first, then the two counts, then three plain-text steps.
"""
import os
import unittest

TPL = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "dashboard_template.html"), encoding="utf-8").read()
SCREEN = TPL[TPL.index('<div class="screen" id="s-refer">'):TPL.index("<!-- Screen: Feedback -->")]


class TestReferralsScreen(unittest.TestCase):
    def test_no_landing_page_furniture(self):
        for cls in ("coinbox", "coinnum", "stepcard", "step3"):
            self.assertNotIn(cls, SCREEN)

    def test_link_comes_before_the_counts_and_the_steps(self):
        self.assertLess(SCREEN.index('id="linkArea"'), SCREEN.index('id="refRate"'))
        self.assertLess(SCREEN.index('id="refJoined"'), SCREEN.index('class="ref-steps"'))

    def test_link_row_has_a_copy_button_beside_it(self):
        i = TPL.index("function renderRefer(){")
        body = TPL[i:TPL.index("\nfunction ", i + 10)]
        self.assertIn('<input class="ref-input" readonly', body)
        self.assertIn('id="copyLink"', body)

    def test_ids_the_renderer_fills_are_kept(self):
        for id_ in ("refRate", "refRateDesc", "linkArea", "refJoined", "refStep3"):
            self.assertIn('id="%s"' % id_, SCREEN)


if __name__ == "__main__":
    unittest.main(verbosity=2)
