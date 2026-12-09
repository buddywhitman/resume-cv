"""Four real, measured layout bugs, fixed together because they were found together.

1. NO BOTTOM PADDING ON THE MOBILE HEADER. Two header instances (the app shell, the org
   hiring-intel shell) carried an inline `style="padding:0 22px;"` - the highest-
   specificity override short of `!important` - which silently discarded the
   `.nav{padding-top:8px;padding-bottom:8px}` rule the CSS already had for the wrapped
   mobile layout. Reported: "no bottom padding... just the header bottom border without
   padding". The class-based rule was correct the whole time; a hardcoded inline value
   on the element was overriding it. Same class of bug this file already documents once
   for `.logo-by` (four duplicated inline styles instead of one class).

2. THE HAMBURGER SAT LEFT OF THE ROW, NOT ABOVE THE THEME TOGGLE. `.tabs` contributes
   nothing to the first row's flex layout while closed (display:none, and
   position:absolute even when open), so the row was just [logo, hamburger] with no
   third element to push the hamburger to the far edge. `margin-left:auto` on the
   button fixes it - confirmed pixel-identical to the theme toggle's right edge with a
   real headless-browser measurement, not by eye.

3. THE SORT TOGGLE SAT LEFT, NEXT TO THE COUNT. `.list-head` had no rule at all pushing
   it to the opposite end of the row from the job count and the filters-collapse button.

4. THE SORT LABELS SHOWED THEIR OWN TRANSLATION KEYS. `I18N.en` was `{ _name: "English" }`
   on the theory that English text already lived in the DOM - true for strings marked
   with `data-i18n`, false for every string this file GENERATES in JS. `t("sort_fresh")`
   with no fallback argument fell through to returning the bare key "sort_fresh", which
   is exactly what rendered, visibly, on the feed's own sort control. Fixed at the root:
   I18N.en is now a complete dictionary, so no future JS-generated string can hit this
   the way eight of them already had (sort_fresh, sort_match, routes_head,
   nothing_matches, loosen_filter, show_more, show_all, showing_x_of_y all lacked a
   fallback when this was found).
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

TPL = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "dashboard_template.html"), encoding="utf-8").read()


class TestNoHardcodedHeaderPadding(unittest.TestCase):
    def test_no_inline_padding_override_on_any_nav(self):
        """The exact regression: an inline style beats every class rule regardless of
        viewport width, so the class's own responsive padding could never apply."""
        self.assertNotIn('class="nav" style="padding', TPL)

    def test_the_responsive_padding_rule_still_exists_to_take_over(self):
        # The whole media block, not a fixed 1400-char window: explanatory comments
        # added inside the block pushed the rule past the old window while the rule
        # itself never changed.
        i = TPL.index("@media (max-width:1100px)")
        block = TPL[i:TPL.index("\n}\n", i)]
        self.assertIn("padding-top:8px", block)
        self.assertIn("padding-bottom:8px", block)


class TestHamburgerAlignsWithThemeToggle(unittest.TestCase):
    def test_hamburger_sits_after_the_search_bar_in_dom_order(self):
        # Moved off margin-left:auto (which pinned it to .nav's row) into .searchwrap,
        # after the search input and theme toggle - DOM order now does the alignment,
        # so this is a structural check, not a CSS-property one.
        i = TPL.index('class="searchwrap"')
        block = TPL[i:i + 3200]   # the search input now sits in .qwrap with its suggestions list
        self.assertLess(block.index('id="q"'), block.index('id="navHamburger"'),
                         "hamburger must come after the search input in .searchwrap")


class TestSortControlIsRightAligned(unittest.TestCase):
    def test_sort_pushes_to_the_opposite_end_of_the_row(self):
        i = TPL.index(".list-head{display:flex")
        block = TPL[i:i + 400]
        self.assertIn(".sort{margin-left:auto", block)


class TestEnglishDictionaryIsComplete(unittest.TestCase):
    """Every key that exists in another language's dictionary must exist in English
    too, or a JS-generated string with no explicit fallback silently prints its own
    key - which is precisely how "sort_fresh" ended up on screen instead of a real
    word. Checked against `fr`, which is comprehensive."""

    def test_every_fr_key_has_an_english_counterpart(self):
        """Anchored on `_name: "..."`, not the bare `xx: {` opener - "en: {" and "fr: {"
        are common enough substrings to collide with unrelated object literals
        elsewhere in a file this size (e.g. a `state` object with its own `en:` key)."""
        import re
        # `_name: "English"` alone also matches this fix's own explanatory comment
        # ("It used to be just { _name: \"English\" }") - anchored on the trailing
        # comma that only the real object-literal entry has.
        en_start = TPL.index('_name: "English",')
        en_open = TPL.rindex("en: {", 0, en_start)
        en_end = TPL.index("\n  },", en_open)
        en_keys = set(re.findall(r"(\w+):\s*[\"']", TPL[en_open:en_end]))

        fr_start = TPL.index('_name: "Fran')
        fr_open = TPL.rindex("fr: {", 0, fr_start)
        fr_end = TPL.index("\n  },", fr_open)
        fr_keys = set(re.findall(r"(\w+):\s*[\"']", TPL[fr_open:fr_end]))

        missing = fr_keys - en_keys
        self.assertFalse(missing, f"English dictionary is missing keys: {missing}")

    def test_sort_labels_are_real_words_not_their_own_key_names(self):
        self.assertIn('sort_fresh: "Newest"', TPL)
        self.assertIn('sort_match: "Best match"', TPL)

    def test_every_generated_string_ts_call_now_resolves_in_english(self):
        """Belt and braces on the specific call sites that were actually broken -
        this is what a user with the default language would see, and it must never
        again print a snake_case key.

        The regex requires a non-identifier character (or start-of-string) right
        before `t(`, or it matches the tail of any unrelated identifier ending in "t" -
        `getContext("webgl")` matched a bare `t\\("...")` the first time this was
        written, which is the same one-letter-function-name trap `t()` was always
        going to be exposed to."""
        import re
        keys_used_bare = set(re.findall(r'(?<![\w.])t\("([a-z_]+)"\)', TPL))
        self.assertIn("sort_fresh", keys_used_bare,
                      "sanity check: the regex should find the very call site that broke")

        en_start = TPL.index('_name: "English",')
        en_open = TPL.rindex("en: {", 0, en_start)
        en_end = TPL.index("\n  },", en_open)
        en_dict_src = TPL[en_open:en_end]
        for key in keys_used_bare:
            self.assertIn(f"{key}:", en_dict_src,
                          f"t(\"{key}\") is called with no fallback and no English entry")


if __name__ == "__main__":
    unittest.main(verbosity=2)
