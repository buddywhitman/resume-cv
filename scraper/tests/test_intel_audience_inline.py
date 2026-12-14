"""Design brief I1: "Who is this workspace for?" was a modal on every tab until answered.
It is now an inline row of four cards above the data, pre-selected from the audience page
the visitor came from, with the selection drawn as a filled card.
"""
import os
import re
import unittest

TPL = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "dashboard_template.html"), encoding="utf-8").read()


class TestAudienceInline(unittest.TestCase):
    def test_first_visit_draws_the_inline_row_not_the_modal(self):
        i = TPL.index("function iaInit(){")
        body = TPL[i:TPL.index("\n}\n", i)]
        self.assertIn("if (!pers && !skipped) iaAudienceStrip();", body)
        self.assertNotIn("if (!pers && !skipped) iaWizard();", body)

    def test_preselects_from_the_audience_page(self):
        i = TPL.index("var IA_AUD_FROM_SLUG = ")
        m = TPL[i:TPL.index("};", i)]
        for slug, key in (("universities", "edu"), ("government", "gov"), ("investors", "vc"), ("markets", "quant")):
            self.assertIn('%s: "%s"' % (slug, key), m)
        self.assertIn("document.referrer", TPL[i:i + 900])

    def test_selection_is_a_filled_card(self):
        self.assertRegex(TPL, r'\.ia-aud-inline \.ia-audc\[aria-checked="true"\]\{background:var\(--lime\)')

    def test_four_across_beats_the_base_grid(self):
        # .ia-aud (auto-fit, 300px min) comes later in the file, so a single-class
        # .ia-aud-inline rule lost and the row wrapped to 3 + 1.
        self.assertIn(".ia-aud.ia-aud-inline{grid-template-columns:repeat(4,minmax(0,1fr))", TPL)

    def test_cards_carry_one_line_each(self):
        i = TPL.index("var IA_AUD_SHORT = {")
        block = TPL[i:TPL.index("};", i)]
        for line in block.splitlines()[1:]:
            self.assertLessEqual(len(line), 80, line)

    def test_questions_open_the_wizard_at_step_two(self):
        self.assertIn("iaWizard({ persona: chosen, step: 1 })", TPL)
        self.assertIn("step: opt.step && opt.persona ? opt.step : 0", TPL)

    def test_referrer_regex(self):
        i = TPL.index("function iaAudienceFromReferrer(){")
        js = re.search(r"var m = /(.+?)/\.exec", TPL[i:i + 400]).group(1).replace("\\\\", "\\")
        self.assertTrue(re.search(js, "/intel/universities"))
        self.assertTrue(re.search(js, "/hiring-intelligence/markets"))
        self.assertFalse(re.search(js, "/intel"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
