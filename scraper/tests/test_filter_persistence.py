"""Feed filters (routes/cities/kinds/mode/org/cats/fresh/sort) reset to blank on every
visit — pick "Remote" and "Full time" today, gone tomorrow. Persisted to localStorage,
restored merged over the blank defaults (so a filter type added later, absent from an
old saved blob, falls back to its own default rather than `undefined`), and saved from
the one place every filter mutation already routes through (renderFilters()) plus the
slider callback, which is the one mutation path that doesn't.

`routes` is the deliberate exception: it's recomputed from the profile's eligibility on
every load regardless of what's restored, because eligibility is a fact, not a taste —
see the profile-fetch handler's own `state.f.routes = defaultRoutes()`.
"""
import os
import unittest

TPL = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "dashboard_template.html"), encoding="utf-8").read()


class TestFiltersRestoredOnLoad(unittest.TestCase):
    def test_restore_runs_at_parse_time_not_inside_a_render_call(self):
        i = TPL.index('localStorage.getItem("guaq.filters")')
        render_filters_def = TPL.index("function renderFilters()")
        self.assertLess(i, render_filters_def,
                        "restore must happen before the first render, not from within it")

    def test_restore_merges_by_own_property_not_prototype_chain(self):
        """`k in saved` would resolve a key like "sort" through the prototype chain to
        Array.prototype.sort if `saved` were ever anything but a plain object — a
        function value that then silently vanishes on the next JSON.stringify."""
        i = TPL.index('localStorage.getItem("guaq.filters")')
        block = TPL[i:i + 700]
        self.assertIn("Object.prototype.hasOwnProperty.call(saved, k)", block)
        self.assertNotIn("if (k in saved)", block)

    def test_restore_merges_over_blank_rather_than_replacing_state_f(self):
        i = TPL.index('localStorage.getItem("guaq.filters")')
        block = TPL[i:i + 700]
        self.assertIn("Object.keys(state.f).forEach", block)


class TestFiltersSavedOnEveryChange(unittest.TestCase):
    def test_save_function_exists(self):
        self.assertIn("function saveFilters(){", TPL)
        i = TPL.index("function saveFilters(){")
        body = TPL[i:TPL.index("\n}", i)]
        self.assertIn('localStorage.setItem("guaq.filters", JSON.stringify(state.f))', body)

    def test_render_filters_calls_save_at_the_end(self):
        i = TPL.index("function renderFilters()")
        end = TPL.index("\n// See the restore IIFE", i)
        body = TPL[i:end]
        self.assertTrue(body.rstrip().endswith("saveFilters();\n}"),
                        "saveFilters() must be the last thing renderFilters() does")

    def test_slider_changes_save_only_once_committed(self):
        """wireRanges fires its callback on every live tick of a drag, not just the end
        of the gesture — saving to localStorage on every pixel would make a slider feel
        sluggish for a filter change that will be saved again seconds later anyway."""
        i = TPL.index("wireRanges(el, function(n, v, committed)")
        body = TPL[i:TPL.index("});", i)]
        self.assertIn("if (committed) saveFilters();", body)


if __name__ == "__main__":
    unittest.main(verbosity=2)
