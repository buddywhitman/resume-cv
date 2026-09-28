"""Onboarding cards sorted by how often real users actually pick them.

Verified end to end once, by hand, outside this suite: a real click through the browser
(Profile -> Edit "Where you are" -> click "I am working") landed a row in
onboarding_option_clicks, and a fresh page load after that rendered "I am working" first.
This file pins the pieces that made that work, so a later refactor can't quietly break one
of them without a browser to notice.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def dashboard_src():
    with open(os.path.join(HERE, "dashboard.py"), encoding="utf-8") as fh:
        return fh.read()


def template_src():
    with open(os.path.join(HERE, "dashboard_template.html"), encoding="utf-8") as fh:
        return fh.read()


class TestBackend(unittest.TestCase):
    def setUp(self):
        self.src = dashboard_src()

    def test_click_endpoint_upserts_rather_than_replaces(self):
        i = self.src.index('elif path == "/api/onboarding/click"')
        block = self.src[i:i + 1400]
        self.assertIn("ON CONFLICT (step, option_key) DO UPDATE SET", block)
        self.assertIn("clicks = onboarding_option_clicks.clicks + 1", block)

    def test_click_endpoint_never_lets_a_tracking_failure_surface(self):
        """This is instrumentation, not a feature — a DB hiccup here must not be visible
        to the onboarding flow it is watching."""
        i = self.src.index('elif path == "/api/onboarding/click"')
        block = self.src[i:self.src.index("\n        elif path", i + 10)]
        self.assertIn("except Exception as e:", block)
        self.assertIn('self.send_json({"ok": True})', block)

    def test_popularity_endpoint_nests_by_step(self):
        i = self.src.index('elif path == "/api/onboarding/popularity"')
        block = self.src[i:i + 900]
        self.assertIn("cached.setdefault(step, {})[option_key] = clicks", block)

    def test_popularity_read_failure_yields_empty_not_an_error(self):
        """An empty {} is a valid, common answer (cold start) — sortByPopularity's own
        tie-break already handles it by leaving order alone. A 500 here would not."""
        i = self.src.index('elif path == "/api/onboarding/popularity"')
        block = self.src[i:i + 900]
        self.assertIn("except Exception as e:", block)
        self.assertIn("cached = {}", block)

    def test_the_table_exists_in_schema_init(self):
        self.assertIn("CREATE TABLE IF NOT EXISTS onboarding_option_clicks", self.src)
        self.assertIn("PRIMARY KEY (step, option_key)", self.src)


class TestFrontend(unittest.TestCase):
    def setUp(self):
        self.tpl = template_src()

    def test_sort_by_popularity_ties_keep_original_order(self):
        """The cold-start property: every count defaults to 0, so with nothing clicked
        yet every comparison is a tie and the stable sort must not reshuffle anything."""
        i = self.tpl.index("function sortByPopularity")
        block = self.tpl[i:i + 700]
        self.assertIn("a.i - b.i", block, "must fall back to original index on a tie")

    def test_tracking_is_gated_on_the_wizard_being_open(self):
        """Filter-panel clicks reuse the same data-multi/data-pick delegation with
        different key names, but the gate must be on visibility, not on `state.ob`
        existing — state.ob is always a plain object, wizard open or not."""
        i = self.tpl.index("function trackOnboardingClick")
        block = self.tpl[i:i + 400]
        self.assertIn('classList.contains("on")', block)
        self.assertNotIn("if (!state.ob) return", block)

    def test_a_tracking_failure_cannot_throw(self):
        i = self.tpl.index("function trackOnboardingClick")
        block = self.tpl[i:i + 500]
        self.assertIn("catch", block)

    def test_deselecting_is_not_tracked_as_a_pick(self):
        """Popularity means "chosen". Counting a removal the same way as a selection
        would understate exactly the options people keep."""
        i = self.tpl.index('if (b.dataset.multi) {')
        block = self.tpl[i:i + 500]
        self.assertIn("if (inOb && ix === -1) trackOnboardingClick", block)

    def test_every_cascade_declares_a_popularity_step(self):
        for step in ('"categories"', '"workauth"', '"location"', '"field_of_study"'):
            self.assertIn("popStep: " + step, self.tpl)

    def test_cascade_sorts_nodes_at_every_level_not_just_the_top(self):
        i = self.tpl.index("Cascade.prototype.render = function")
        block = self.tpl[i:i + 500]
        self.assertIn("sortByPopularity(nodes, this.popStep", block)

    def test_narrow_down_children_are_also_sorted(self):
        i = self.tpl.index("var kids = sortByPopularity(hit.node.children")
        block = self.tpl[i:i + 400]
        self.assertIn("kids.map(function(c){", block)

    def test_flat_onboarding_lists_are_sorted(self):
        """Stage, leadership, education, employment type and work mode are all plain
        button lists, not cascades — each needs its own sortByPopularity call rather than
        inheriting the cascade's. Employment type is sorted twice (primary and secondary
        halves separately) since the progressive-disclosure split divides `emp` in two."""
        for needle in ('sortByPopularity([\n      ["in_college"',
                       'sortByPopularity([\n      ["ic"',
                       'sortByPopularity(eduList, "education"',
                       'sortByPopularity(empPrimary, "employment_types"',
                       'sortByPopularity(empSecondary, "employment_types"',
                       'sortByPopularity(TAX.work_arrangements'):
            self.assertIn(needle, self.tpl, needle)

    def test_skills_step_is_a_cascade_not_a_chip_wall(self):
        """Skills moved from four (then thirteen) flat chip-row groups to a two-level
        Area -> Skill cascade, the same drill-down component categories/work-auth/
        location already use — a flat wall does not scale to covering all fifteen
        top-level categories in one screen."""
        i = self.tpl.index('if (stepKey === "skills" && $("skillCascade"))')
        block = self.tpl[i:i + 1100]
        self.assertIn('popStep: "skills"', block)
        self.assertIn("selected: p.skills", block)

    def test_skills_cascade_opens_on_the_users_chosen_category(self):
        i = self.tpl.index('if (stepKey === "skills" && $("skillCascade"))')
        block = self.tpl[i:i + 1100]
        self.assertIn("skillAreaForCategories(p.categories)", block)

    def test_skill_areas_are_navigation_not_selectable_skills(self):
        """Caught by screenshotting the rendered step: without `nav: true` an area root
        ("Programming languages") rendered with its own checkbox, and clicking it wrote
        the area's own name into the user's skill list as if it were a skill."""
        i = self.tpl.index('if (stepKey === "skills" && $("skillCascade"))')
        block = self.tpl[i:i + 1100]
        self.assertIn("nav: true", block)


if __name__ == "__main__":
    unittest.main()
