"""Design brief I4 (first half): the time window and saved views repeated on most tabs in
different orders and widths. They now live once in the bar under the workspace header and
persist across tabs; each tab keeps only its own controls.
"""
import os
import unittest

TPL = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "dashboard_template.html"), encoding="utf-8").read()


def _fn(name):
    i = TPL.index("function %s(" % name)
    return TPL[i:TPL.index("\n}\n", i) + 2]


class TestSharedBar(unittest.TestCase):
    def test_bar_is_built_after_every_tab_render(self):
        show = _fn("iaShow")
        self.assertLess(show.index("if (fn) fn();"), show.index("iaBarExtras();"))

    def test_window_is_one_control_for_every_windowed_tab(self):
        i = TPL.index("var IA_WIN_SEL = ")
        m = TPL[i:TPL.index("};", i)]
        for tab, sel in (("compare", "iaCmpDays"), ("sectors", "iaSeDays"), ("skills", "iaSkDays"), ("geography", "iaGeoDays")):
            self.assertIn('%s: "%s"' % (tab, sel), m)
            self.assertIn("id='%s'" % sel, TPL, "the tab's select stays as the value holder its loader reads")
        bx = _fn("iaBarExtras")
        self.assertIn("lab.hidden = true", bx)
        self.assertIn('sel.dispatchEvent(new Event("change"))', bx)
        self.assertIn("iaWinPut(Number(bw.value))", bx, "the window persists across tabs")
        self.assertIn("#intelScreen .ia-f[hidden]{display:none}", TPL)

    def test_window_is_clamped_to_what_the_tab_offers(self):
        self.assertIn("allowed.filter(function(x){ return x <= want; }).pop() || allowed[0]", _fn("iaBarExtras"))

    def test_saved_views_move_into_the_bar(self):
        vb = _fn("iaViewBar")
        self.assertIn("IA.views[tab] = bar;", vb)
        self.assertIn("return document.createDocumentFragment();", vb, "nothing is drawn inside the tab any more")
        self.assertIn("<details class='ia-dd ia-vdd'><summary>Saved views", _fn("iaBarExtras"))

    def test_tabs_without_filters_still_get_a_sheet_on_phones(self):
        bf = _fn("iaBuildFilters")
        self.assertIn("<b>View settings</b>", bf)
        self.assertIn("ia-sheet-foot", bf)


if __name__ == "__main__":
    unittest.main(verbosity=2)
