"""Static / node checks for the onboarding + filter-pane picker work. The browser
behaviour is covered end to end by tests/test_onboarding_filter_ui_e2e.py; this file is
the no-server, no-DB half that runs in CI's fast line.

  * Region checkboxes + Select all: the real Cascade methods under node
    (tests/js/cascade_selection.test.js).
  * Resume-review Edit buttons and the one-shot fast-forward to work authorisation.
  * Leaf rows toggling from anywhere on the row.
  * The filter pane offering countries once an abroad / remote route card is on.
"""
import os
import re
import shutil
import subprocess
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
TPL = open(os.path.join(HERE, "..", "dashboard_template.html"), encoding="utf-8").read()


def _fn_body(name):
    m = re.search(r"function %s\([^)]*\)\{" % re.escape(name), TPL)
    if not m:
        raise AssertionError("function %s(...) not found in template" % name)
    return TPL[m.start():TPL.index("\nfunction ", m.start() + 10)]


class TestCascadeSelectionUnderNode(unittest.TestCase):
    def test_node_cases_pass(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node is not installed on this runner")
        r = subprocess.run([node, os.path.join(HERE, "js", "cascade_selection.test.js")],
                           capture_output=True, text=True, cwd=os.path.join(HERE, "js"), timeout=120)
        sys.stdout.write(r.stdout[-3000:])
        self.assertEqual(r.returncode, 0, r.stdout[-3000:] + r.stderr[-1500:])


class TestRegionsAndSelectAllWiring(unittest.TestCase):
    def test_location_regions_are_groups_but_work_auth_regions_are_not(self):
        place = _fn_body("placeNodes")
        auth = _fn_body("authNodes")
        self.assertIn("group: true", place)
        self.assertNotIn("group:", auth, "work-authorisation regions stay plain navigation")

    def test_group_attribute_does_not_collide_with_the_filter_group_toggle(self):
        """`data-group` already means "toggle this filter-pane group" in the click
        handler; a cascade row must use its own attribute."""
        self.assertIn("data-cgroup", TPL)
        self.assertNotIn("data-group=\"1\"", TPL)

    def test_only_the_categories_cascade_offers_select_all(self):
        self.assertEqual(TPL.count("selectAll: true"), 1)
        i = TPL.index("selectAll: true")
        self.assertIn('popStep: "categories"', TPL[i - 80:i])
        self.assertIn('id="catCascadeAll"', TPL)

    def test_click_handler_routes_tick_group_leaf_and_parent_separately(self):
        i = TPL.index("if (b.dataset.casc) {")
        block = TPL[i:TPL.index("if (b.dataset.casccrumb)", i)]
        self.assertIn("cs.toggleGroup(", block)
        # One if / else-if chain: a tick on a leaf row is a single toggle, never two.
        self.assertEqual(block.count("cs.toggle(b.dataset.key)"), 1)
        self.assertIn("b.dataset.leaf", block)
        self.assertIn("cs.navigate(", block)

    def test_leaf_marker_is_only_on_rows_with_nothing_to_open(self):
        self.assertIn("(!kids && !n.nav ? ' data-leaf=\"1\"' : '')", TPL)


class TestResumeReviewEditButtons(unittest.TestCase):
    def test_every_summary_row_names_its_step_and_each_is_a_real_step_key(self):
        body = _fn_body("resumeSummaryRows")
        steps = re.search(r"var ONBOARDING_STEP_KEYS = \[([^\]]*)\]", TPL).group(1)
        for k in ("stage", "education", "grad", "exp", "location", "categories", "skills"):
            self.assertIn('"%s"' % k, body, "no row jumps to %s" % k)
            self.assertIn('"%s"' % k, steps)

    def test_experience_row_has_no_edit_for_students(self):
        """steps() has no "exp" screen on the student track - a button that cannot
        land anywhere is worse than none."""
        self.assertIn('inCollege ? "" : "exp"', _fn_body("resumeSummaryRows"))
        self.assertIn("(r[2] ? '<button", TPL)

    def test_edit_expands_the_list_and_arms_the_fast_forward_for_that_step_only(self):
        i = TPL.index("if (b.dataset.obedit) {")
        block = TPL[i:TPL.index("if (b.dataset.obact) {", i)]
        self.assertIn("state.ob.expand = true", block)
        self.assertIn("state.ob.fastFwd = editAt > -1 ? b.dataset.obedit", block)
        self.assertIn("pushOnboardingStepUrl()", block)

    def test_next_consumes_the_fast_forward_once_and_goes_to_workauth(self):
        body = _fn_body("obNext")
        i = body.index("state.ob.fastFwd === k")
        block = body[i:i + 600]
        self.assertIn('state.ob.fastFwd = ""', block)
        self.assertIn('S[ff].k === "workauth"', block)
        self.assertIn("saveOnboardingDraft()", block)   # autosave kept
        self.assertIn("pushOnboardingStepUrl()", block)  # history kept

    def test_every_other_wizard_button_popstate_and_finish_drop_the_fast_forward(self):
        i = TPL.index('if (b.dataset.obact && b.dataset.obact !== "next")')
        self.assertIn('state.ob.fastFwd = ""', TPL[i:i + 120])
        self.assertIn('state.ob.fastFwd = ""; renderOnboard(); return;', TPL)
        self.assertIn('state.ob.fastFwd = "";', _fn_body("finishOnboard"))

    def test_let_me_fix_something_is_untouched(self):
        i = TPL.index('case "expand":')
        block = TPL[i:i + 700]
        self.assertIn("state.ob.i = 1", block)
        self.assertNotIn("fastFwd", block)


class TestFilterPaneOffersCountriesWithAbroadRoutes(unittest.TestCase):
    def test_route_cards_are_only_the_profiles_routes(self):
        """The pane offers the routes the profile chose (narrowing only); with fewer than
        two there is nothing to narrow, and the group invites them to choose abroad instead."""
        body = _fn_body("renderFilters")
        self.assertIn("profileRouteList()", body)
        self.assertIn('data-abroadflow="1"', body)
        self.assertIn('data-editstep="workauth"', body)
        self.assertNotIn("routesAreAbroadOnly", TPL)

    def test_location_is_countries_with_nested_cities(self):
        body = _fn_body("renderFilters")
        self.assertIn("placeTreeHTML(places)", body)

    def test_countries_are_not_sent_until_one_is_ticked(self):
        """Remote roles from anywhere stay in the feed: the server ANDs location_scopes,
        so the param must only exist while f.places is non-empty."""
        self.assertIn('if (f.places.length)   p.push("location_scopes="', TPL)

    def test_home_countries_lead_the_list(self):
        self.assertIn("authCountries().map(countryCodeToScope)", _fn_body("placeOptionList"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
