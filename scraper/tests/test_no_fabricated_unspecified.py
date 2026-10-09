"""Job cards must never show "Not specified" / "Unspecified" as though it were data.

Two server-side fabrications, both now removed:
  * `city` defaulted to the literal string "Location not specified" when the source gave
    no location.
  * `mode` (work arrangement) defaulted to the literal string "Unspecified" when nothing
    in the posting said how the work happens.

Both are the same class of error this codebase has already fixed for pay, CGPA and a
made-up "closing soon" flag: a field with no real value must render as absence, not as
a labelled fact reading "we checked and there is nothing". Whitespace is honest; the
prior text was not.

"Unspecified" itself is still a legitimate value elsewhere - the work-mode FILTER keeps
it selectable (a user may deliberately want the roles nothing is known about), and that
must keep working. The fix only removes it from the display string a person reads on a
card.
"""
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

DASH = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                         "dashboard.py"), encoding="utf-8").read()
TPL = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "dashboard_template.html"), encoding="utf-8").read()


def _code_only(src: str, comment_prefixes=("#",)) -> str:
    return "\n".join(ln for ln in src.splitlines()
                     if not ln.lstrip().startswith(comment_prefixes))


class TestServerNeverFabricatesTheseStrings(unittest.TestCase):
    def test_location_not_specified_is_gone(self):
        self.assertNotIn('"Location not specified"', _code_only(DASH))

    def test_city_is_none_not_a_fabricated_string(self):
        self.assertIn('"city": location or None,', DASH)

    def test_mode_falls_back_to_none_not_the_word_unspecified(self):
        i = DASH.index('mode = {"remote": "Remote"')
        block = _code_only(DASH[i:i + 1200])
        self.assertNotIn('mode = "Unspecified"', block)
        self.assertIn("mode = None", block)

    def test_the_work_mode_FILTER_vocabulary_keeps_unspecified_selectable(self):
        """The fix must not remove "unspecified" as a filterable value - only from the
        card's own display text. A user may deliberately want the roles nothing is
        known about, and that option has to keep existing."""
        self.assertIn("unspecified", DASH.lower())


class TestClientOmitsMissingFieldsCleanly(unittest.TestCase):
    def test_the_co_line_is_built_by_a_single_shared_function(self):
        """One function, used by both the card and the detail pane, so the join logic
        (and any future fix to it) cannot drift between the two."""
        self.assertEqual(TPL.count("function coLine(j)"), 1)
        # card() and the detail-pane header both call it.
        self.assertGreaterEqual(TPL.count("coLine(j)"), 3)

    def test_a_missing_field_is_dropped_not_rendered_empty(self):
        """.filter(Boolean) is what turns a null city into "nothing here" rather than
        an empty string that still leaves a stray separator behind."""
        i = TPL.index("function coLine(j)")
        block = TPL[i:i + 200]
        self.assertIn(".filter(Boolean)", block)

    def test_no_leftover_literal_reference_to_the_old_fabricated_strings(self):
        """Comment lines stripped first: the fix's own explanatory comment necessarily
        names the string it removed, in order to say so."""
        code = "\n".join(ln for ln in TPL.splitlines()
                         if not ln.lstrip().startswith(("//", "*", "/*")))
        for phrase in ("Location not specified",):
            self.assertNotIn(phrase, code)


if __name__ == "__main__":
    unittest.main(verbosity=2)
