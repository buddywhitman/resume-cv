"""Feed card: "Apply on career page" was its own full-width row below a separate
full-width "verified live on X" row — reported as "taking full viewport width and
looking awkwardly ugly". Renamed to "Apply" and moved into the same row as the
verified badge; "Details" (already hidden on wide screens, since the side detail pane
covers that case) is the only thing left in its own row now.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

TPL = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "dashboard_template.html"), encoding="utf-8").read()


class TestApplySitsBesideVerifiedOnTheFeedCard(unittest.TestCase):
    def test_feed_card_apply_button_says_just_apply(self):
        i = TPL.index('function card(j)') if 'function card(j)' in TPL else TPL.index('"verified-row"')
        # Anchored on the feed card's own verified-row block, not the detail pane's
        # separate "Apply on career page" (which keeps its fuller label — the detail
        # pane already isn't cramped for space the way the compact feed card is).
        block = TPL[TPL.index('"verified-row"'):TPL.index('"verified-row"') + 400]
        # Translated since the i18n pass: the label is t("apply") ("Apply" in English).
        self.assertIn("esc(t(\"apply\")) + '<span class=\"out\">", block)
        self.assertIn('apply: "Apply"', TPL)
        self.assertNotIn("Apply on career page", block)

    def test_apply_and_verified_share_one_row(self):
        i = TPL.index('class="verified-row"')
        block = TPL[i:i + 400]
        # The badge is built by verifiedLine(j) ("verified live" only within 48h).
        self.assertIn('verifiedLine(j)', block)
        self.assertIn('class="verified', TPL[TPL.index("function verifiedLine(j)"):])
        self.assertIn('data-apply=', block)

    def test_details_is_the_only_thing_left_in_actions(self):
        i = TPL.index('class="verified-row"')
        j = TPL.index('class="actions"', i)
        actions_block = TPL[j:j + 300]
        self.assertIn("card-details", actions_block)
        self.assertNotIn("data-apply=", actions_block)

    def test_detail_pane_keeps_its_own_fuller_apply_label(self):
        """The side detail pane (a different, roomier layout) is untouched — only the
        compact feed card's button was shortened."""
        self.assertIn("Apply on career page", TPL)


if __name__ == "__main__":
    unittest.main(verbosity=2)
