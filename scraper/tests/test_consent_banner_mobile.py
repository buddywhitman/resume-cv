"""The analytics-consent banner must not clip or overflow its Accept/Decline buttons on narrow screens."""
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent


class ConsentBannerMobile(unittest.TestCase):
    def test_both_copies_wrap_text_and_size_buttons(self):
        for name in ("dashboard_template.html", "dashboard.py"):
            s = (HERE / name).read_text(encoding="utf-8")
            self.assertNotIn("max-height:120px;overflow:auto", s, name)
            self.assertIn("max-height:calc(100vh - 24px)", s, name)
            self.assertIn("flex:1 1 100%;min-width:0", s, name)
            self.assertIn("flex:1 1 120px;padding:9px 14px", s, name)


if __name__ == "__main__":
    unittest.main()
