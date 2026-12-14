"""Design brief F2: an unfilled profile section is one quiet inline row, not a blurred lime gate."""
import pathlib
import unittest

TPL = (pathlib.Path(__file__).resolve().parent.parent / "dashboard_template.html").read_text(encoding="utf-8")


class UnsetRow(unittest.TestCase):
    def test_overlay_group_is_inline(self):
        fn = TPL[TPL.index("function overlayGroup("):]
        fn = fn[:fn.index("\n}\n")]
        self.assertIn('class="fset"', fn)
        self.assertIn('class="linkish"', fn)
        self.assertNotIn("btn primary", fn)   # lime is for Apply
        self.assertNotIn("fgate", fn)

    def test_single_route_keeps_its_chip_usable(self):
        i = TPL.index("} else if (myRoutes.length < 2) {")
        block = TPL[i:i + 400]
        self.assertIn('html += group("routes"', block)
        self.assertIn('data-abroadflow="1"', block)


if __name__ == "__main__":
    unittest.main()
