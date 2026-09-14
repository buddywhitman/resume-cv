"""Signed-in app shell header reorg, requested together:
1. Profile button moved to sit before (left of, in DOM/tab order) the language
   control — both were previously separated by the language picker itself.
2. The language control is right-aligned to the far right of the header, after the
   dark-mode toggle, on wide viewports — but ONLY there. It must stay inside the
   hamburger-collapsible #tabs on mobile/tablet, because that is the fix for a real,
   already-documented regression (test_mobile_layout_e2e.py): the same element in
   .searchwrap once pushed the header to scrollWidth 409 at 360px.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

TPL = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "dashboard_template.html"), encoding="utf-8").read()


class TestProfileSitsBeforeLanguageControl(unittest.TestCase):
    def test_markup_order_has_profile_before_lang_wrap(self):
        i = TPL.index('id="tabs"')
        j = TPL.index("</nav>", i)
        tabs_block = TPL[i:j]
        self.assertLess(tabs_block.index('id="profileBtn"'),
                        tabs_block.index('id="langPickAppWrap"'),
                        "profileBtn must appear before langPickAppWrap in #tabs")


class TestLanguageControlRepositionsResponsively(unittest.TestCase):
    def test_repositioning_function_exists(self):
        self.assertIn("function positionLangPickApp()", TPL)

    def test_breakpoint_matches_the_actual_hamburger_cutoff(self):
        """1100px (`@media (max-width:1100px)`) is what actually hides #tabs behind
        the hamburger — the filters sidebar has its OWN, different 900px breakpoint,
        and conflating the two (an earlier version of this fix used 901px) left
        profileBtn invisible for any viewport in the 901-1100px band, where #tabs was
        still hamburger-collapsed but this thought it was already in "wide" mode."""
        j = TPL.index("LANG_PICK_APP_WIDE = ")
        line = TPL[j:TPL.index("\n", j)]
        self.assertIn("1101px", line)
        self.assertNotIn("901px", line)

    def test_wide_path_places_it_right_after_the_theme_toggle(self):
        i = TPL.index("function positionLangPickApp()")
        body = TPL[i:TPL.index("\n}", i)]
        self.assertIn('insertAdjacentElement("afterend", wrap)', body)

    def test_narrow_path_returns_it_to_tabs(self):
        i = TPL.index("function positionLangPickApp()")
        body = TPL[i:TPL.index("\n}", i)]
        self.assertIn('$("tabs").appendChild(wrap)', body)

    def test_called_on_initial_load_and_on_breakpoint_change(self):
        self.assertIn("positionLangPickApp();", TPL)
        self.assertIn('LANG_PICK_APP_WIDE.addEventListener("change", positionLangPickApp)', TPL)


if __name__ == "__main__":
    unittest.main(verbosity=2)
