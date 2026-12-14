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

    def test_card_apply_hidden_where_pane_is_beside_list(self):
        self.assertIn("@media (min-width:1301px){article.card:not(.jrow) .verified-row .btn.primary[data-apply]{display:none}}", TPL)

    def test_visa_estimate_has_no_internal_basis_key(self):
        i = TPL.index('rows.push(factRow("Visa sponsorship",\n')
        block = TPL[i:i + 600]
        self.assertNotIn('" \\u2014 " + j.visa_basis', block)
        self.assertIn("VISA_BASIS[j.visa_basis]", block)

    def test_sentence_facts_wrap(self):
        self.assertIn(".kvrow .kvv{white-space:normal}", TPL)


if __name__ == "__main__":
    unittest.main()
