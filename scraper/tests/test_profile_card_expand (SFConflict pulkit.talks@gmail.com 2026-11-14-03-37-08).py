"""Profile cards stop at six items instead of printing the whole list.

Sprint item: "Redesign fields/locations/skills cards on profile (no full-list-before-
expand)". Skills, locations and fields are the three values on that screen with no upper
bound - a real profile with 30+ skills rendered as one unbroken comma run, taller than
the card beside it, which you had to read past to reach the Edit button.

Static assertions over the template, same reason as the other template suites: the app
script is wrapped in an IIFE, so `pfValue` is deliberately not reachable from
page.evaluate, and dashboard.py connects to Postgres at import time. The render itself is
covered by a browser check (profile page, 390 and 1280, ten rows, no page errors, no
horizontal overflow) - what static assertions add is the reasoning that is easy to
"simplify" away later.
"""
import os
import re
import unittest

TPL = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..",
                        "dashboard_template.html"), encoding="utf-8").read()


def fn_body(name):
    """Source of `function name(...)` up to the closing brace at column 0."""
    i = TPL.index("function %s(" % name)
    j = TPL.index("\n}", i)
    return TPL[i:j]


class TestOnlyLongValuesGetACollapse(unittest.TestCase):
    def test_the_cap_exists_and_is_a_named_constant(self):
        self.assertIn("var PF_VISIBLE", TPL)

    def test_short_lists_render_untouched(self):
        """A control that never does anything is worse than no control: every other row
        on this screen is a short fixed answer and must not grow a "+0 more"."""
        body = fn_body("pfValue")
        self.assertIn("parts.length <= PF_VISIBLE", body)

    def test_not_set_is_never_treated_as_a_list(self):
        """"Not set" contains no comma, but the guard is explicit because it is the one
        value that must never render as if it were data."""
        self.assertIn('value === "Not set"', fn_body("pfValue"))

    def test_the_hidden_remainder_ships_in_the_markup(self):
        """Expanding must not re-render the card. Re-rendering moves the Edit button out
        from under a cursor already travelling to it, and drops the scroll position."""
        body = fn_body("pfValue")
        self.assertIn("pf-rest", body)
        self.assertIn("hidden", body)


class TestTheControlIsWiredAndAnnounced(unittest.TestCase):
    def test_the_handler_toggles_the_element_named_in_the_data_attribute(self):
        handler = TPL[TPL.index("if (b.dataset.pfmore) {"):]
        handler = handler[:handler.index("return;")]
        self.assertIn("$(b.dataset.pfmore)", handler)
        self.assertIn("removeAttribute(\"hidden\")", handler)

    def test_it_reports_its_state_to_a_screen_reader(self):
        self.assertIn('aria-expanded="false"', fn_body("pfValue"))
        handler = TPL[TPL.index("if (b.dataset.pfmore) {"):]
        self.assertIn('setAttribute("aria-expanded"', handler[:handler.index("return;")])

    def test_it_is_a_real_button_not_a_clickable_span(self):
        """Keyboard reachability for free; a span with an onclick is not focusable."""
        self.assertIn('<button class="pf-more" type="button"', fn_body("pfValue"))


class TestItReadsAsTextNotAsASecondEditAction(unittest.TestCase):
    def test_it_does_not_borrow_the_button_chrome(self):
        """These cards already carry an Edit button. A second bordered, shadowed control
        inside the same card reads as a choice between two edits rather than as "there is
        more of this sentence"."""
        rule = re.search(r"\.pf-more\{([^}]*)\}", TPL).group(1)
        self.assertNotIn("box-shadow", rule)
        self.assertNotIn("border:", rule)
        self.assertIn("text-decoration:underline", rule)


if __name__ == "__main__":
    unittest.main(verbosity=2)
