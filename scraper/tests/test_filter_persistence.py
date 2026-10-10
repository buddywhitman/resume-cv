"""Filter-pane chips last for one visit (issue #129).

They used to be saved to localStorage and restored on every load, indefinitely, and shared by
every account on the browser. Combined with a feed where chips only re-ranked, chips picked
once kept "applying" weeks later while the pane showed nothing that explained the feed, and
one reporter's Oct 7 chips were still on in his Oct 8 and Oct 9 sessions. The profile is the
permanent answer (edited on the Profile tab); a reload starts from it.
"""
import os
import re
import unittest

TPL = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "dashboard_template.html"), encoding="utf-8").read()


class TestChipsAreNotPersisted(unittest.TestCase):
    def test_nothing_reads_saved_filters(self):
        self.assertNotIn('localStorage.getItem("guaq.filters")', TPL)

    def test_nothing_writes_saved_filters(self):
        self.assertNotIn('localStorage.setItem("guaq.filters"', TPL)

    def test_the_old_saved_blob_is_removed(self):
        self.assertIn('localStorage.removeItem("guaq.filters")', TPL)

    def test_save_filters_is_a_no_op(self):
        i = TPL.index("function saveFilters(){")
        self.assertEqual(TPL[i:i + len("function saveFilters(){}")], "function saveFilters(){}")

    def test_initial_filters_are_blank(self):
        """Empty chips mean "everything the profile asked for"; routes too (the server
        computes the profile's routes when none are sent)."""
        self.assertIn('f: blankFilters([], "match")', TPL)
        self.assertNotIn("state.f.routes = defaultRoutes()", TPL)

    def test_clear_all_resets_to_the_profile(self):
        i = TPL.index('case "clearF":')
        block = TPL[i:TPL.index("break;", i)]
        self.assertIn("blankFilters([], state.f.sort)", block)


if __name__ == "__main__":
    unittest.main(verbosity=2)
