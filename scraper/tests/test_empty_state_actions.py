"""Design brief A2: every empty state in the app shell offers the next step as a button."""
import pathlib
import re
import unittest

TPL = (pathlib.Path(__file__).resolve().parent.parent / "dashboard_template.html").read_text(encoding="utf-8")


class EmptyStatesHaveActions(unittest.TestCase):
    def _block(self, marker):
        i = TPL.index(marker)
        return TPL[i:TPL.index("</div>';", i)]

    def test_each_empty_state_has_a_button(self):
        for marker, target in (('t("swipe_done")', 'data-go="saved"'),
                               ('t("nothing_matches")', 'id="clearF2"'),
                               ("Nothing tracked yet.", 'data-go="feed"'),
                               ("Nothing here yet", 'data-go="profile"')):
            self.assertIn(target, self._block(marker), marker)

    def test_no_duplicate_clear_filters_id(self):
        # The filter pane's #clearF is in the DOM while the feed is empty.
        self.assertEqual(len(re.findall(r'id="clearF"', TPL)), 1)
        self.assertIn('case "clearF2":', TPL)


if __name__ == "__main__":
    unittest.main()
