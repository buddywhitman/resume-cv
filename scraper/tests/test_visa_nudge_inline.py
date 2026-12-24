"""Design brief F6: the sponsorship nudge sits inside the Visa & route filter group, not over the list."""
import pathlib
import unittest

TPL = (pathlib.Path(__file__).resolve().parent.parent / "dashboard_template.html").read_text(encoding="utf-8")


class VisaNudgeInline(unittest.TestCase):
    def test_visa_nudge_is_drawn_in_the_routes_group(self):
        self.assertIn('var INLINE_NUDGES = { visa_routes: "routes" };', TPL)
        self.assertIn('routeInner += inlineNudgeHTML("routes");', TPL)

    def test_banner_skips_inline_nudges(self):
        fn = TPL[TPL.index("function renderNudgeBanner(){"):]
        fn = fn[:fn.index("\n}\n")]
        self.assertIn("if (inlineId) n = null;", fn)
        self.assertIn("renderFilters()", fn)


if __name__ == "__main__":
    unittest.main()
