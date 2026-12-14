"""Design brief O3: on a laptop the onboarding category tree (and the region, field and
skill trees) was one 236px column with two thirds of the question's width empty. Columns
now share the width, and until an area is opened a quiet second pane says what it is for.
Phones keep one column at a time, so the placeholder is hidden there.
"""
import os
import unittest

TPL = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "dashboard_template.html"), encoding="utf-8").read()


def _rule(sel, start=0):
    i = TPL.index(sel + "{", start)
    return TPL[i:TPL.index("}", i)]


class TestCascadeFillsTheColumn(unittest.TestCase):
    def test_columns_grow_to_share_the_width(self):
        self.assertIn("flex:1 1 220px", _rule(".casc-col"))

    def test_placeholder_pane_is_rendered_before_anything_is_opened(self):
        i = TPL.index("Cascade.prototype.render = function(){")
        body = TPL[i:TPL.index("Cascade.prototype.", i + 40)]
        self.assertIn("if (!this.open.length", body)
        self.assertIn('<div class="casc-ph" aria-hidden="true">', body)
        # Not a .casc-col: keyboard navigation and the scroll restore only walk real columns.
        self.assertNotIn('class="casc-col casc-ph', body)

    def test_placeholder_does_not_promise_a_tick_on_nav_rows(self):
        i = TPL.index("var tickable = ")
        self.assertIn("n.nav && !n.group", TPL[i:i + 200])
        self.assertIn("(tickable ? ' Ticking it on its own already counts.' : '')", TPL[i:i + 700])

    def test_placeholder_is_hidden_on_a_phone(self):
        i = TPL.index(".casc-col{flex:0 0 82vw")
        self.assertIn(".casc-ph{display:none}", TPL[i:i + 120])

    def test_placeholder_is_not_dashed(self):
        # A dashed border means "estimate" in this app.
        self.assertNotIn("dashed", _rule(".casc-ph"))


class TestNothingBelowTwelvePixels(unittest.TestCase):
    def test_hint_is_at_least_12px(self):
        self.assertIn("font-size:var(--fs-12)", _rule("\n.hint"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
