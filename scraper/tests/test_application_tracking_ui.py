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

_SCRAPER = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TPL = open(os.path.join(_SCRAPER, "dashboard_template.html"), encoding="utf-8").read()
# Read as source, not imported: importing dashboard.py connects to Postgres and
# initializes the schema, and this file is one of the suites that must run without a DB.
SRV = open(os.path.join(_SCRAPER, "dashboard.py"), encoding="utf-8").read()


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

    def test_app_card_has_visit_report_group_and_report_button(self):
        i = TPL.index("function appCard(a){")
        block = TPL[i:TPL.index("\nfunction renderSaved", i)]
        self.assertIn('class="visit-report-grp"', block)
        self.assertIn('report-btn', block)
        self.assertIn('data-report-job="', block)
        self.assertIn("Visit ↗</a>' + repBtn", block)


class TestNotificationsAndModalUI(unittest.TestCase):
    def test_notification_card_structure_and_expand_controls(self):
        i = TPL.index("function renderNotifications(d){")
        block = TPL[i:TPL.index("\nfunction notifAction", i)]
        self.assertIn('notif-card', block)
        self.assertIn('notif-head', block)
        self.assertIn('notif-meta', block)
        self.assertIn('notif-actions', block)
        self.assertIn('notif-expand-btn', block)
        self.assertIn('data-toggle-notif="', block)
        self.assertIn('data-modal-notif="', block)
        self.assertIn('data-markread="', block)

    def test_notification_modal_dialog_markup_and_handlers(self):
        self.assertIn('id="shNotifDetail"', TPL)
        self.assertIn('id="shNotifDetailH"', TPL)
        self.assertIn('id="shNotifDetailDate"', TPL)
        self.assertIn('id="shNotifDetailBody"', TPL)
        self.assertIn('id="shNotifDetailMarkRead"', TPL)
        self.assertIn('function openNotifModal(', TPL)
        self.assertIn('function toggleNotif(', TPL)
        self.assertIn('"shNotifDetail"', TPL)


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
    def test_apply_click_records_visited_not_applied(self):
        """An Apply click opens a career page in a new tab; that is the whole of what
        the app can observe. It used to record "applied", so the Saved tab filled up
        with applications nobody had sent - and there is no way back from a claim the
        user never made. The click records "visited" and the card asks about it."""
        i = TPL.index("function doApply(id){")
        block = TPL[i:TPL.index("\nfunction ", i + 10)]
        self.assertIn('trackApplication(id, "visited", "", "apply_click")', block)
        self.assertNotIn('trackApplication(id, "applied")', block)


class TestVisitedRowAsksInsteadOfClaiming(unittest.TestCase):
    """A row at "visited" gets a yes/no question, not the interview-stage ladder: the
    stages are meaningless until the answer is yes, and a dropdown pre-set to "Applied"
    is exactly how the wrong claim used to get recorded."""

    def _app_card(self):
        i = TPL.index("function appCard(a){")
        return TPL[i:TPL.index("\nfunction renderSaved", i)]

    def test_visited_branches_to_the_question(self):
        block = self._app_card()
        self.assertIn('a.status === "visited"', block)
        self.assertIn("Did you actually apply?", block)
        self.assertIn('data-app-applied="', block)
        self.assertIn('data-app-notapplied="', block)

    def test_yes_records_applied_and_no_opens_the_why_sheet(self):
        i = TPL.index("if (b.dataset.appApplied) {")
        block = TPL[i:TPL.index("if (b.dataset.appRemove) {", i)]
        self.assertIn('trackApplication(yid, "applied"', block)
        self.assertIn("openWhy(+b.dataset.appNotapplied)", block)

    def test_the_reason_is_written_as_the_status_remarks(self):
        """The reason has to land somewhere the person can see again - history rows
        already render remarks, so it rides along as the status change's remarks
        rather than becoming a second, invisible store."""
        i = TPL.index("function saveWhy(){")
        block = TPL[i:TPL.index("\n}", i)]
        self.assertIn('trackApplication(id, "not_applied"', block)
        self.assertIn('reason + " - " + note', block)
        self.assertIn('state.whyPick || "Not given"', block)  # answering is optional

    def test_visited_and_saved_still_have_labels_the_badge_can_render(self):
        """Both are left out of the server's offered-status list (neither is chosen -
        one is a bookmark, the other an Apply click), so the lookup has to carry them
        itself or a badge reads "visited"."""
        i = TPL.index("function appStatusLabel(statusValue){")
        block = TPL[i:TPL.index("\n}", i)]
        self.assertIn('value:"saved"', block)
        self.assertIn('value:"visited"', block)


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


class TestOfferedStatusLadder(unittest.TestCase):
    def test_both_recorded_statuses_are_accepted_by_the_write_path(self):
        """POST /api/user/applications rejects anything not in APPLICATION_STATUSES,
        so an Apply click writing "visited" only works if it's listed."""
        i = SRV.index("APPLICATION_STATUSES = (")
        block = SRV[i:SRV.index(")\n", i)]
        self.assertIn('"visited"', block)
        self.assertIn('"not_applied"', block)

    def test_neither_saved_nor_visited_is_offered_as_a_manual_change(self):
        """Both are recorded by an action (a bookmark, an Apply click), not chosen.
        Offering "Opened, not applied" in a dropdown of interview stages would let
        someone set a status that only the app is in a position to observe."""
        i = SRV.index('"statuses": [{"value": s')
        block = SRV[i:SRV.index("})", i)]
        self.assertIn('s not in ("saved", "visited")', block)


class TestSavedTabFetchesOnOpen(unittest.TestCase):
    def test_go_saved_fetches_applications(self):
        i = TPL.index('if (s === "saved")')
        line = TPL[i:TPL.index("\n", i)]
        self.assertIn("fetchApplications()", line)


if __name__ == "__main__":
    unittest.main(verbosity=2)
