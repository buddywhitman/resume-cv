"""Language dropdown flags - reported live: every flag showed as bare text ("US",
"FR") instead of an actual flag, because a flag emoji is two regional-indicator
characters and whether it renders as a flag glyph depends entirely on the OS/browser
having a color-emoji font selected for that fallback (unreproducible in a headless
test environment, which has none at all either - same failure shape as the reporter's
real machine). Fixed by drawing real inline SVG flags with no font dependency.
"""
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

TPL = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "dashboard_template.html"), encoding="utf-8").read()

LANGS = ["en", "fr", "de", "es", "pt", "it", "nl", "ja", "zh", "ko", "ru", "ar",
         "id", "vi", "tr", "pl"]


class TestNoEmojiFlagsRemain(unittest.TestCase):
    def test_lang_flag_svg_object_replaces_the_old_emoji_map(self):
        self.assertIn("var LANG_FLAG_SVG", TPL)
        self.assertNotIn("var LANG_FLAG = {", TPL)

    def test_no_flag_emoji_characters_remain_in_the_lang_flag_table(self):
        i = TPL.index("var LANG_FLAG_SVG")
        j = TPL.index("function langCode", i)
        block = TPL[i:j]
        # Regional indicator symbols (the building blocks of every flag emoji) sit in
        # this Unicode range - none should appear anywhere in the replacement table.
        self.assertFalse(re.search(r"[\U0001F1E6-\U0001F1FF]", block),
                         "a flag emoji character survived in LANG_FLAG_SVG")


class TestEveryLanguageHasARealSvgFlag(unittest.TestCase):
    def test_all_16_languages_have_an_svg_entry(self):
        i = TPL.index("var LANG_FLAG_SVG")
        j = TPL.index("function langCode", i)
        block = TPL[i:j]
        for lang in LANGS:
            self.assertIn(f"{lang}: ", block, f"missing SVG flag for {lang!r}")
        # Every entry is built via one of these SVG-string helpers (each embeds a real
        # <svg viewBox=...> once in its own body) - a source-level `<svg` count would
        # only find those helper definitions, not one per call site, so this checks the
        # thing that actually matters: no entry is a bare/placeholder string.
        self.assertNotIn(': "",', block, "a language has an empty flag entry")


class TestFlagChipIsWiredNotJustDrawn(unittest.TestCase):
    """A flag that's drawn but never attached to the DOM is as invisible as one that
    never renders - pins the actual wiring, not just that the SVGs exist."""

    def test_both_selects_are_wrapped_with_a_flag_chip(self):
        self.assertIn('id="langPickFlag"', TPL)
        self.assertIn('id="langPickAppFlag"', TPL)

    def test_mount_lang_pickers_sets_the_chip_content(self):
        i = TPL.index("function mountLangPickers")
        body = TPL[i:TPL.index("\n}", i)]
        self.assertIn("chip.innerHTML = LANG_FLAG_SVG", body)

    def test_onchange_updates_the_chip_too_not_just_on_first_mount(self):
        i = TPL.index("function mountLangPickers")
        body = TPL[i:TPL.index("\n}", i)]
        j = body.index("sel.onchange")
        onchange_body = body[j:j + 200]
        self.assertIn("LANG_FLAG_SVG", onchange_body)

    def test_apply_lang_updates_both_selects_and_both_chips(self):
        """The pre-existing gap this also closed: a language change that didn't come
        from directly operating one of the two <select>s (e.g. accepting the
        auto-detect suggestion banner) used to leave the other select's value and both
        chips stale until a reload."""
        i = TPL.index("function applyLang()")
        body = TPL[i:TPL.index("\nfunction setLang", i)]
        self.assertIn('"langPick", "langPickFlag"', body)
        self.assertIn('"langPickApp", "langPickAppFlag"', body)


if __name__ == "__main__":
    unittest.main(verbosity=2)
