"""Design brief F1/F4: Apply lives once, pinned in the detail pane; the visa estimate reads as words."""
import pathlib
import unittest

TPL = (pathlib.Path(__file__).resolve().parent.parent / "dashboard_template.html").read_text(encoding="utf-8")


class DetailActions(unittest.TestCase):
    def test_actions_row_is_pinned(self):
        self.assertIn("'<div class=\"detail-actions\">' + saveBtn(j)", TPL)
        rule = TPL[TPL.index(".detail-actions{"):]
        rule = rule[:rule.index("}")]
        self.assertIn("position:sticky", rule)
        self.assertIn("bottom:0", rule)

    def test_card_apply_hidden_only_on_the_open_card(self):
        # Only the card whose pane is open drops its Apply. Hiding it on every card at
        # 1301px+ left free users with no Apply anywhere until they opened a role.
        self.assertIn('@media (min-width:1301px){.shell.has-sel article.card[aria-current="true"]:not(.jrow) '
                      '.verified-row .btn.primary[data-apply]{display:none}}', TPL)
        self.assertNotIn("@media (min-width:1301px){article.card:not(.jrow) .verified-row .btn.primary[data-apply]{display:none}}", TPL)

    def test_visa_estimate_has_no_internal_basis_key(self):
        i = TPL.index('else if (j.visa_odds != null && j.visa_odds >= 0.5)')
        block = TPL[i:i + 600]
        self.assertNotIn('" \\u2014 " + j.visa_basis', block)
        self.assertIn("VISA_BASIS[j.visa_basis]", block)
        # One short line on a phone; the reason is the tooltip, not three lines of prose.
        self.assertIn('"Likely \\u00b7 " + Math.round(j.visa_odds * 100) + "%", true,', block)
        self.assertNotIn("Likely, not stated (estimate", TPL)

    def test_sentence_facts_wrap(self):
        self.assertIn(".kvrow .kvv{white-space:normal}", TPL)


if __name__ == "__main__":
    unittest.main()
