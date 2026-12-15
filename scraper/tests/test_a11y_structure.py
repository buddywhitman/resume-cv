"""Structural accessibility fixes from the design brief, checked in the source.

axe-core on beta (2026-12-14) found: no <main> on the landing page (landmark-one-main,
19 region nodes), footer column titles as <h4> straight after the page's h1/h2
(heading-order), an h3 under the h1 while the landing's h2 waited for its count, the
account popover marked role=menu around buttons that are not menu items
(aria-required-children), the search shortcut hint at .55 opacity (color-contrast), and
on /docs turquoise tier-pill text on white, plan cards as <h4> and table scrollers a
keyboard cannot reach. After these changes axe reports no violations on /, the app's
feed, tracker and profile, /jobs, /docs, /blogs and /pricing.
"""
import os
import re
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
TPL = open(os.path.join(ROOT, "dashboard_template.html"), encoding="utf-8").read()
PY = open(os.path.join(ROOT, "dashboard.py"), encoding="utf-8").read()


def _docs_html():
    i = PY.index("DOCS_HTML = '")
    return PY[i:PY.index("\n", i)]


class LandingStructure(unittest.TestCase):
    def test_landing_has_its_own_main(self):
        land = TPL[TPL.index('<div id="view-landing"'):TPL.index('<div id="view-app"')]
        self.assertIn('<main id="landingMain" class="app-main">', land)
        self.assertLess(land.index('<main id="landingMain"'), land.index('<section class="hero">'))
        self.assertLess(land.index("</main>"), land.index("<footer>"))

    def test_outline_has_an_h2_before_the_cards(self):
        self.assertIn('<h2 class="sr-only" id="whatSr" data-i18n="nav_what">What we do</h2>', TPL)
        self.assertIn('var whatSr = $("whatSr"); if (whatSr) whatSr.remove();', TPL)

    def test_footer_titles_are_h2(self):
        self.assertNotRegex(TPL, r'<h4 data-i18n="footer_col_')
        self.assertEqual(len(re.findall(r'<h2 class="f-h" data-i18n="footer_col_', TPL)), 3)
        self.assertIn(".f-col .f-h{", TPL)


class AppShell(unittest.TestCase):
    def test_account_popover_is_not_a_menu(self):
        self.assertIn('<div class="acct-pop" id="acctPop" hidden>', TPL)
        self.assertNotIn('class="acct-item" data-go="profile" role="menuitem"', TPL)

    def test_shortcut_hint_uses_muted_colour_not_opacity(self):
        m = re.search(r"\.kbd-hint\{position:absolute;[^}]*\}", TPL)
        self.assertIn("color:var(--muted)", m.group(0))
        self.assertNotIn("opacity:.55", m.group(0))


class Docs(unittest.TestCase):
    def test_org_pill_text_is_dark_on_light(self):
        d = _docs_html()
        self.assertIn(".tier-pill{font-size:12px;", d)
        self.assertIn(".tier-pill.org{color:#0B6E58;border-color:var(--turq)}", d)

    def test_plan_cards_are_h3(self):
        d = _docs_html()
        self.assertNotIn('<div class="plancard"><h4>', d)
        self.assertIn('<div class="plancard"><h3>', d)

    def test_table_scrollers_take_focus(self):
        self.assertNotRegex(PY, r'class="tblwrap">')
        self.assertIn('class="tblwrap" tabindex="0"', PY)


if __name__ == "__main__":
    unittest.main()
