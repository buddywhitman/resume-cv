"""Paid filter gating and the resizable filter pane. Source-level checks: each guard has to exist
where it matters. The browser behaviour is checked separately on the live site."""
import pathlib
import unittest

SCRAPER = pathlib.Path(__file__).resolve().parent.parent
DASH = (SCRAPER / "dashboard.py").read_text(encoding="utf-8")
TPL = (SCRAPER / "dashboard_template.html").read_text(encoding="utf-8")


class ServerEnforcesPaidFilters(unittest.TestCase):
    def test_free_accounts_lose_field_source_and_company_filters_before_scoring(self):
        guard = "if not is_pro_access:\n                            sel_categories, sel_org_types, sources_excluded = [], [], []"
        self.assertEqual(DASH.count(guard), 1)
        # It must come before the scoring call that consumes these lists.
        self.assertLess(DASH.index(guard), DASH.index("scored_jobs = build_feed_relaxed("))


class ClientGatesPaidGroups(unittest.TestCase):
    def test_company_source_field_and_posted_within_are_gated(self):
        for group in ('gatedGroup("org"', 'gatedGroup("sourcesExcl"', 'gatedGroup("cats"',
                      'gatedGroup("fresh"'):
            with self.subTest(group=group):
                self.assertIn(group, TPL)

    def test_each_gated_group_has_its_own_upgrade_button(self):
        # One shared id made every overlay share an id, which is invalid HTML and broke the click route.
        self.assertIn("id=\"fgateUpgrade-' + id + '\"", TPL)
        for g in ("org", "sourcesExcl", "cats", "fresh"):
            self.assertIn(f'case "fgateUpgrade-{g}":', TPL)


class FilterPaneResizes(unittest.TestCase):
    def test_width_is_a_css_variable_with_a_default(self):
        self.assertIn("grid-template-columns:var(--fpane-w,290px)", TPL)

    def test_handle_is_reattached_after_each_render(self):
        self.assertIn("ensureFilterResizer();", TPL)
        self.assertIn('"fpane-resizer"', TPL)

    def test_width_is_clamped_and_remembered(self):
        self.assertIn("Math.max(220, Math.min(520,", TPL)
        self.assertIn('FPANE_KEY = "guaq.fpaneW"', TPL)


if __name__ == "__main__":
    unittest.main()
