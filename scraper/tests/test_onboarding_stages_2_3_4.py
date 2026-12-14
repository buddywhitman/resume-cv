"""Onboarding friction, stages 2-4 (docs/onboarding-friction.md).

Stage 2 merges stage/education/grad into one visual screen for a FRESH wizard run,
while keeping "stage"/"grad"/"education" as separate step KEYS - steps() is untouched,
editProfileStep still jumps to each one individually, and ONBOARDING_STEP_KEYS/the
existing test_onboarding_ux_fixes.py text-slice boundary (`if (k === "stage") {`) both
still work exactly as before. mergedStageActive() is the single gate that decides
whether "stage" renders as the merged sentence (a fresh run) or the original
one-question-at-a-time screen (editing, or reached via Back).

Stage 3 adds a live "N roles match you so far" line under the question, fed by
/api/jobs's own total_count via a debounced, cancel-in-flight fetch - obMatchQuery()
maps the in-progress profile onto the same filter params the feed's own filterQuery()
sends (the ones that actually reach SQL), not user_prefs (scoring only).

Stage 4 adds three progressive-profiling nudges in the feed: saved-N-in-one-category,
scrolled-past-cities-never-picked, and clicked-a-visa-sponsored-role. Each is a single
banner (never a modal), each sets a real preference through the same
/api/user/onboarding path onboarding itself uses, and each dismissal is persisted to
localStorage so a declined nudge never reappears.

Static/structural checks on the template, matching tests/test_resume_shortcut_and_instrumentation.py's
approach - the template is one JS IIFE, so a real function call needs a browser; a
Playwright render of the merged screen and the feed backs this up separately.
"""
import os
import re
import unittest

TPL = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "dashboard_template.html"), encoding="utf-8").read()


def _fn_body(name):
    m = re.search(r"function %s\([^)]*\)\{" % re.escape(name), TPL)
    if not m:
        raise AssertionError("function %s(...) not found in template" % name)
    i = m.start()
    return TPL[i:TPL.index("\nfunction ", i + 10)]


# ───────────────────────────── Stage 2 - merged sentence screen ─────────────────────

class TestMergedStepKeysStayAddressable(unittest.TestCase):
    def test_steps_still_lists_stage_education_grad_as_three_separate_keys(self):
        """The merge is a RENDER decision, not a step-list change - steps() itself
        must be untouched, or editProfileStep's per-field jump and
        ONBOARDING_STEP_KEYS both break."""
        body = _fn_body("steps")
        self.assertIn('{ k: "stage" }, { k: "education" }', body)
        self.assertIn('{ k: "grad" }', body)
        self.assertIn('{ k: "exp" }', body)

    def test_onboarding_step_keys_unchanged(self):
        self.assertIn(
            '["resume", "confirm", "stage", "education", "grad", "college", "exp",',
            TPL)

    def test_edit_profile_step_still_reaches_stage_education_grad_individually(self):
        """editProfileStep sets editOnly before calling steps() - mergedStageActive()
        must refuse to merge whenever editOnly is set, or editing one field alone
        would show the whole sentence instead of just that field's editor."""
        body = _fn_body("mergedStageActive")
        self.assertIn("state.ob.editOnly", body)

    def test_existing_ux_fixes_boundary_marker_still_present_verbatim(self):
        """tests/test_onboarding_ux_fixes.py slices TPL between
        `if (k === "resume") {` and `if (k === "stage") {` - that exact string must
        still exist immediately as the render branch for "stage", unmodified."""
        self.assertIn('if (k === "stage") {', TPL)


class TestMergedRenderReusesTheSameBodies(unittest.TestCase):
    """DRY, not duplicated markup: the merged sentence and the three solo screens
    (education/grad/exp, reached via Back or an edit) must render from the SAME
    helper functions, so the two can never describe an answer two different ways."""

    def test_edu_picker_body_used_by_both_merged_and_solo_education_screen(self):
        self.assertGreaterEqual(TPL.count("eduPickerBody()"), 2)

    def test_grad_picker_body_used_by_both_merged_and_solo_grad_screen(self):
        self.assertGreaterEqual(TPL.count("gradPickerBody()"), 2)

    def test_exp_picker_body_used_by_both_merged_and_solo_exp_screen(self):
        self.assertGreaterEqual(TPL.count("expPickerBody()"), 2)


class TestMergedStageActiveGating(unittest.TestCase):
    def test_never_active_while_editing_a_single_answer(self):
        body = _fn_body("mergedStageActive")
        self.assertIn("state.ob.editOnly || state.ob.detour || state.ob._stageSeparated || isMobileWizard()", body)

    def test_back_navigation_lands_on_the_separated_solo_screen(self):
        """Reaching "stage" via Back (from "education"/"grad"/"exp") must show it
        separated - the merge only shortens the FORWARD path, per
        docs/onboarding-friction.md's resolution of the Stage 2 tension."""
        i = TPL.index('case "back":')
        block = TPL[i:TPL.index('case "skip":', i)]
        self.assertIn("_stageSeparated = true", block)

    def test_stage_click_autoadvance_is_suppressed_on_the_merged_screen(self):
        """Without this, picking a stage on the sentence screen would auto-advance
        straight past education/grad before they're ever shown."""
        i = TPL.index("if (b.dataset.stage) {")
        block = TPL[i:TPL.index("\n  }", i)]
        self.assertIn("!mergedStageActive()", block)


class TestObNextMergedJump(unittest.TestCase):
    def test_merge_branch_validates_grad_year_same_as_the_solo_grad_step(self):
        body = _fn_body("obNext")
        self.assertIn('if (k === "stage" && mergedStageActive())', body)
        self.assertIn("Pick your graduation year", body)

    def test_merge_branch_covers_exactly_stage_education_and_grad_or_exp(self):
        """leadership must NOT be swallowed by the jump - it stays its own screen
        even when merge is active for a 3+ year professional."""
        body = _fn_body("obNext")
        i = body.index('if (k === "stage" && mergedStageActive())')
        j = body.index('if (k === "grad") {', i)
        block = body[i:j]
        self.assertIn('["stage", "education", p.stage === "in_college" ? "grad" : "exp"]', block)
        # The comment explaining the design is allowed to name "leadership"; the actual
        # `covered` array (what obNext logically treats as merged) must not.
        covered_line = [ln for ln in block.splitlines() if "var covered = " in ln][0]
        self.assertNotIn("leadership", covered_line)

    def test_merge_branch_autosaves_and_pushes_a_url_like_a_normal_advance(self):
        body = _fn_body("obNext")
        i = body.index('if (k === "stage" && mergedStageActive())')
        j = body.index('if (k === "grad") {', i)
        block = body[i:j]
        self.assertIn("saveOnboardingDraft();", block)
        self.assertIn("pushOnboardingStepUrl();", block)


# ───────────────────────────── Stage 3 - live match count ───────────────────────────

class TestLiveMatchCount(unittest.TestCase):
    def test_count_is_shown_on_real_questions_but_not_resume_confirm_referral(self):
        # In the sticky footer beside Next since design brief O1, not under the question.
        i = TPL.index("var countHTML = ")
        body = TPL[i:TPL.index(";\n", i)]
        self.assertIn('["resume", "referral", "confirm"].indexOf(k) === -1', body)
        self.assertIn('id="obMatchCount"', body)

    def test_query_maps_categories_cities_modes_and_routes_to_real_filter_params(self):
        """These are the params that reach SQL in build_scored_jobs (same as the
        feed's own filterQuery()) - NOT user_prefs, which only affects ranking, never
        the row count."""
        body = _fn_body("obMatchQuery")
        self.assertIn('"categories=" + encodeURIComponent(p.categories.join(","))', body)
        self.assertIn('"cities=" + encodeURIComponent(p.cities.join(","))', body)
        self.assertIn('"work_modes=" + encodeURIComponent(p.modes.join(","))', body)
        self.assertIn("defaultRoutes()", body)

    def test_schedule_aborts_the_in_flight_request_before_debouncing_a_new_one(self):
        """A debounce alone still lets an older, slower response land after a newer
        one and paint a stale count - only aborting the in-flight request closes
        that gap, which is the exact risk docs/onboarding-friction.md calls out."""
        body = _fn_body("scheduleObMatchCount")
        abort_at = body.index("_obCountCtl.abort()")
        timeout_at = body.index("setTimeout(fetchObMatchCount, 400)")
        self.assertLess(abort_at, timeout_at)

    def test_fetch_drops_a_response_that_arrives_after_a_newer_request_fired(self):
        body = _fn_body("fetchObMatchCount")
        self.assertIn("if (seq !== _obCountSeq) return;", body)

    def test_render_onboard_schedules_or_cancels_the_count_every_render(self):
        i = TPL.index("function renderOnboard(){")
        j = TPL.index("\nfunction ", i + 10)
        # There can be a nested nudge-unrelated nested fn (head, stagePickerBody, ...),
        # so walk forward past those to the real end via the same helper used above -
        # renderOnboard has several inner `function` keywords, none of them at column 0.
        block = TPL[i:j]
        self.assertIn('if ($("obMatchCount")) scheduleObMatchCount();', block)


# ───────────────────────────── Stage 4 - progressive nudges ─────────────────────────

class TestNudgeInfrastructure(unittest.TestCase):
    def test_dismissal_persists_to_localstorage_keyed_per_nudge(self):
        body = _fn_body("markNudgeDone")
        self.assertIn('localStorage.setItem(NUDGES_KEY, JSON.stringify(d))', body)

    def test_show_nudge_refuses_to_override_an_active_or_dismissed_one(self):
        body = _fn_body("showNudge")
        self.assertIn("if (state.nudge || nudgesDismissed()[id]) return;", body)

    def test_banner_is_not_a_modal(self):
        """A banner the feed pane sits under, never something that blocks it - no
        overlay/backdrop class anywhere near the markup."""
        self.assertIn('id="feedNudge"', TPL)
        self.assertNotIn('id="feedNudge" class="modal', TPL)
        css = TPL[TPL.index(".feed-nudge{"):TPL.index(".feed-nudge{") + 400]
        self.assertNotIn("position:fixed", css)

    def test_accept_calls_the_real_preference_setter_not_a_ui_only_toggle(self):
        body = _fn_body("acceptActiveNudge")
        self.assertIn("onAccept();", body)
        apply_body = _fn_body("applyNudgePreference")
        self.assertIn('"/api/user/onboarding"', apply_body)
        self.assertIn("payload.completed = true;", apply_body)

    def test_accept_marks_the_nudge_done_so_it_never_reasks_either_way(self):
        body = _fn_body("acceptActiveNudge")
        self.assertIn("markNudgeDone(id);", body)


class TestNudgeOne_SavedCategory(unittest.TestCase):
    def test_triggered_only_on_the_add_branch_of_the_save_toggle_not_the_remove(self):
        i = TPL.index("if (b.dataset.save) {")
        block = TPL[i:TPL.index("\n  }", i)]
        add_branch = block[block.index("} else {"):]
        remove_branch = block[:block.index("} else {")]
        self.assertIn("checkNudges();", add_branch)
        self.assertNotIn("checkNudges();", remove_branch)

    def test_threshold_and_category_grouping(self):
        body = _fn_body("checkNudges")
        self.assertIn("bestN >= NUDGE_SAVE_THRESHOLD", body)
        self.assertIn("topCategory(j.category)", body)

    def test_skipped_once_categories_are_already_set(self):
        """Nothing to nudge once the person already answered this - the mandatory-set
        philosophy (absent preference widens, an existing one should not be silently
        overwritten by a nudge)."""
        body = _fn_body("checkNudges")
        self.assertIn("!(state.profile.categories || []).length", body)


class TestNudgeTwo_NarrowCities(unittest.TestCase):
    def test_impressions_exclude_cities_already_picked(self):
        """"Scrolled past cities NEVER picked" - a city already in state.profile.cities
        scrolling past is not evidence of anything."""
        body = _fn_body("recordCityImpressions")
        self.assertIn("already.indexOf(city.toLowerCase()) > -1", body)

    def test_only_counted_for_cards_that_actually_scrolled_into_view(self):
        """extendFeed only records impressions for the slice it just appended
        (from..state.shown), not the whole visible list on every unrelated render -
        recounting on every render would inflate the count for nothing the user did."""
        body = _fn_body("extendFeed")
        self.assertIn("recordCityImpressions(list.slice(from, state.shown));", body)
        self.assertIn("checkNudges();", body)

    def test_threshold(self):
        body = _fn_body("checkNudges")
        self.assertIn("worstN >= NUDGE_CITY_THRESHOLD", body)


class TestNudgeThree_VisaSponsored(unittest.TestCase):
    def test_requires_an_explicit_employer_statement_not_an_inferred_odds(self):
        """visa_odds is a deduction; only visa === true (the employer's own words)
        may trigger this - mixing the two would be exactly the kind of wrong the
        codebase already refuses to do for a visa (see the card badge comment)."""
        body = _fn_body("checkVisaNudge")
        self.assertIn("j.visa !== true", body)
        self.assertNotIn("visa_odds", body)

    def test_skipped_once_sponsored_route_already_set(self):
        body = _fn_body("checkVisaNudge")
        self.assertIn('(state.profile.routes || []).indexOf("sponsored") > -1', body)

    def test_wired_from_opening_the_detail_pane(self):
        body = _fn_body("openJob")
        self.assertIn("checkVisaNudge(RAW_JOBS.filter(function(d){ return d.id === id; })[0]);", body)


if __name__ == "__main__":
    unittest.main(verbosity=2)
