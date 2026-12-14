"""Design brief O5: Profile opened with an upsell, then a grid of "Not set" boxes each
with a small Edit link. Now: a completeness line first, the grid ordered by impact on the
feed, each unset answer one button that names what it adds, and the upsell after.
"""
import os
import unittest

TPL = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "dashboard_template.html"), encoding="utf-8").read()


def _render_profile():
    i = TPL.index("function renderProfile(){")
    return TPL[i:TPL.index("\nfunction ", i + 20)]


class TestProfileCompleteness(unittest.TestCase):
    def test_meter_comes_before_the_grid(self):
        self.assertLess(TPL.index('id="pfMeter"'), TPL.index('id="pfRows"'))
        self.assertIn("Your feed uses <b>' + used + ' of ' + answerable.length", _render_profile())

    def test_upsell_comes_after_the_profile(self):
        screen = TPL[TPL.index('<div class="screen" id="s-profile">'):]
        self.assertLess(screen.index('id="pfRows"'), screen.index('<div class="premiumband"'))
        self.assertLess(screen.index('id="pfReset"'), screen.index('<div class="premiumband"'))

    def test_hard_filters_lead_the_grid(self):
        body = _render_profile()
        i = body.index("var PF_IMPACT = [")
        order = body[i:body.index("]", i)]
        self.assertLess(order.index('"categories"'), order.index('"skills"'))
        self.assertLess(order.index('"workauth"'), order.index('"education"'))
        self.assertLess(order.index('"location"'), order.index('"stage"'))

    def test_unset_answer_is_one_button_that_opens_the_question(self):
        body = _render_profile()
        self.assertIn('<button class="pf pf-add" data-editstep="', body)
        self.assertIn('workauth: "Add where you can work"', body)

    def test_resume_card_is_never_turned_into_an_add_button(self):
        self.assertIn('r[0] !== "resume" && unsetVal(r[2])', _render_profile())


if __name__ == "__main__":
    unittest.main(verbosity=2)
