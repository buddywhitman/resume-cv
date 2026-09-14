"""Client-side pinning tests for the application-tracking feature in
dashboard_template.html. The server side (POST/GET /api/user/applications) is
covered by test_application_tracking_e2e.py; this file pins the template-level
pieces: appCard()'s structure, live status-label lookup, doApply()'s automatic
tracking call, the data-app-update/data-app-remove click dispatch, and
renderSaved()'s two-section (Applications vs Saved) split that avoids showing
a tracked job twice.
"""
import os
import unittest

TPL = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "dashboard_template.html"), encoding="utf-8").read()


class TestAppCardStructure(unittest.TestCase):
    def test_app_card_has_status_select_remarks_and_actions(self):
        i = TPL.index("function appCard(a){")
        block = TPL[i:TPL.index("\nfunction renderSaved", i)]
        self.assertIn('class="app-status-select"', block)
        self.assertIn('class="app-remarks"', block)
        self.assertIn('data-app-update="', block)
        self.assertIn('data-app-remove="', block)
        self.assertIn('class="more-opts"', block)  # collapsible history

    def test_badge_and_history_use_live_status_label_lookup_not_a_stored_field(self):
        """Regression: a.status_label was set once by trackApplication()'s local merge
        and never refreshed, so the badge showed the stale label after a status change.
        Fixed by resolving labels live via appStatusLabel() everywhere they're rendered."""
        i = TPL.index("function appCard(a){")
        block = TPL[i:TPL.index("\nfunction renderSaved", i)]
        self.assertNotIn("status_label", block)
        self.assertGreaterEqual(block.count("appStatusLabel("), 2)  # badge + history rows

    def test_status_label_helper_looks_up_live_from_state(self):
        i = TPL.index("function appStatusLabel(statusValue){")
        block = TPL[i:i + 300]
        self.assertIn("state.applicationStatuses", block)


class TestRenderSavedDualSections(unittest.TestCase):
    def test_tracked_applications_excluded_from_bookmark_only_list(self):
        """A job already in state.applications must not also render as a plain
        bookmark card, or it would show up twice in the Saved tab."""
        i = TPL.index("function renderSaved(){")
        block = TPL[i:i + 1200]
        self.assertIn("appIds.indexOf(id) === -1", block)

    def test_renders_two_labeled_sections(self):
        i = TPL.index("function renderSaved(){")
        block = TPL[i:i + 1500]
        self.assertIn("Applications</div>", block)
        self.assertIn(">Saved</div>", block)


class TestDoApplyAutoTracks(unittest.TestCase):
    def test_apply_click_calls_trackApplication_as_applied(self):
        i = TPL.index("function doApply(id){")
        block = TPL[i:TPL.index("\nfunction ", i + 10)]
        self.assertIn('trackApplication(id, "applied")', block)


class TestClickDelegation(unittest.TestCase):
    def test_app_update_reads_select_and_remarks_then_saves(self):
        i = TPL.index("if (b.dataset.appUpdate) {")
        block = TPL[i:i + 400]
        self.assertIn("appStatus", block)
        self.assertIn("appRemarks", block)
        self.assertIn("trackApplication(aid,", block)

    def test_app_remove_untracks(self):
        i = TPL.index("if (b.dataset.appRemove) {")
        block = TPL[i:i + 300]
        self.assertIn("untrackApplication(rid)", block)


class TestSavedTabFetchesOnOpen(unittest.TestCase):
    def test_go_saved_fetches_applications(self):
        i = TPL.index('if (s === "saved")')
        line = TPL[i:TPL.index("\n", i)]
        self.assertIn("fetchApplications()", line)


if __name__ == "__main__":
    unittest.main(verbosity=2)
