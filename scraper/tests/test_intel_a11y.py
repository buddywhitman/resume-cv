"""Intel workspace accessibility fixes found by the 2026-12-07 B2B audit (axe-core, 28 tabs x 2 viewports)."""
import unittest
from pathlib import Path

TPL = (Path(__file__).resolve().parent.parent / "dashboard_template.html").read_text()


class TestIntelA11y(unittest.TestCase):
    def test_kv_labels_do_not_stack_opacity_on_muted(self):
        # opacity .75 over --muted measured 4.2:1 on white, under AA's 4.5:1
        self.assertNotIn(".kvk { opacity: .75", TPL)

    def test_unlabelled_columns_get_a_screen_reader_name(self):
        self.assertIn("<span class='sr-only'>\" + esc(iaNice(c.key)) + \"</span>", TPL)

    def test_scrolling_regions_are_keyboard_reachable(self):
        self.assertIn("<div class='ia-tablewrap' tabindex='0'>", TPL)
        self.assertIn("<pre class='ia-code' tabindex='0'>", TPL)
        self.assertNotIn("ia-tablewrap' tabindex='0' role='region'", TPL)   # duplicate landmarks


if __name__ == "__main__":
    unittest.main()
