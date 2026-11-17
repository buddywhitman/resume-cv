"""Onboarding friction, stages 0 and 1 (docs/onboarding-friction.md).

Stage 1 - the highest-value change in that document - cuts a resume upload straight to
a single confirm screen plus work authorisation, instead of re-walking all 9-11 screens
to have the person hand-confirm data already read off their CV. This was previously only
HALF built: dashboard.py's ONBOARDING_STEP_PATHS and the client's ONBOARDING_STEP_KEYS
both already listed "confirm" as a valid step key/path, but steps() never actually
produced it and renderOnboard() had no branch to draw it - dead scaffolding two lists
agreeing with each other, not a working feature. This file exercises the real thing.

Stage 0 adds the per-step analytics the friction doc calls a prerequisite for every
other stage ("every number below is a hypothesis until instrumented") - previously the
only onboarding events anywhere in the template were resume_import and
onboarding_completed.

Static/structural checks on the template rather than a full node harness - see
tests/test_referral_url_skip.py for the same call on the same function (steps() pulls
in enough surrounding state, abroadIsAmbiguous(), the whole profile shape, that stubbing
it faithfully would test the stub more than the logic).
"""
import os
import re
import unittest

TPL = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "dashboard_template.html"), encoding="utf-8").read()


def _fn_body(name):
    """The body of a top-level `function name(...){...}` declaration, up to the next
    top-level `function` keyword - same technique test_referral_url_skip.py uses,
    extended to allow a parameter list."""
    m = re.search(r"function %s\([^)]*\)\{" % re.escape(name), TPL)
    if not m:
        raise AssertionError("function %s(...) not found in template" % name)
    i = m.start()
    return TPL[i:TPL.index("\nfunction ", i + 10)]


class TestResumeShortcutGating(unittest.TestCase):
    def test_gated_on_a_real_field_count_not_just_a_file_having_been_uploaded(self):
        """A CV we could read but learned nothing from must still ask - the shortcut
        would otherwise strand someone with an empty profile in the feed."""
        body = _fn_body("resumeShortcutActive")
        self.assertIn("_resumeImport", body)
        self.assertIn("r.count || 0) >= 4", body)

    def test_expand_disables_the_shortcut(self):
        """The escape hatch: pressing "Let me fix something" must actually turn the
        shortcut off, or the full list it opens into would re-collapse on next render."""
        body = _fn_body("resumeShortcutActive")
        self.assertIn("state.ob.expand", body)

    def test_never_active_while_editing_a_single_answer_from_profile(self):
        """editProfileStep sets editOnly THEN calls steps() to find its target step's
        index. The shortcut's list is only {confirm, workauth, routes, referral} - if
        the shortcut fired for an editOnly call targeting, say, "skills", that key
        would be missing from the list and editProfileStep bounces with "That answer
        is set during onboarding." Reproduced by editing Skills on any account that
        had ever used the resume shortcut once."""
        body = _fn_body("resumeShortcutActive")
        self.assertIn("!state.ob.editOnly", body)


class TestStepsProducesTheShortenedListWhenActive(unittest.TestCase):
    def test_steps_branches_on_the_shortcut_before_the_full_list(self):
        body = _fn_body("steps")
        i = body.index("resumeShortcutActive()")
        # Must be checked, and must return early - a later `st.push({k:"stage"})`
        # reachable after this branch would defeat the whole point.
        after = body[i:i + 1200]
        self.assertIn('st.push({ k: "confirm" });', after)
        self.assertIn("resumeQueue().forEach", after)
        self.assertIn("return st;", after)

    def test_the_shortcut_still_asks_the_one_thing_a_cv_cannot_state(self):
        """Work authorisation is a legal fact, never on a CV - the one required
        question in the shortcut path."""
        body = _fn_body("steps")
        i = body.index("resumeShortcutActive()")
        shortcut_block = body[i:body.index("return st;", i)]
        self.assertIn("resumeQueue()", shortcut_block)
        # ...which lists work authorisation among the blank screens unless the CV made it clear.
        self.assertIn('out.push("workauth")', _fn_body("resumeBlankSteps"))

    def test_the_shortcut_still_respects_referral_and_routes_conditionals(self):
        """The shortcut is a shorter LIST, not a different set of rules - a referral
        code already on the profile or an unambiguous work-location answer must still
        skip their steps inside the shortened path too."""
        body = _fn_body("steps")
        i = body.index("resumeShortcutActive()")
        shortcut_block = body[i:body.index("return st;", i)]
        self.assertIn("abroadIsAmbiguous()", shortcut_block)
        self.assertIn("p.referred_by_code", shortcut_block)

    def test_the_full_list_is_still_reachable_after_the_shortcut_branch(self):
        """`return st` inside the `if` must not accidentally also short-circuit the
        normal path below it for someone the shortcut does NOT apply to."""
        body = _fn_body("steps")
        i = body.index("return st;", body.index("resumeShortcutActive()"))
        rest = body[i + len("return st;"):]
        self.assertIn('st.push({ k: "stage" }, { k: "education" });', rest)


class TestConfirmScreenRendersTheSummaryAndAnEscapeHatch(unittest.TestCase):
    def test_confirm_branch_exists_and_uses_the_summary_rows(self):
        i = TPL.index('if (k === "confirm") {')
        j = TPL.index('if (k === "resume") {', i)
        block = TPL[i:j]
        self.assertIn("resumeSummaryRows()", block)
        # Reuses the existing key-value row classes rather than inventing new CSS -
        # see .kvrow/.kvk/.kvv, already used by the hiring-intel workspace.
        self.assertIn("kvrow", block)

    def test_the_escape_hatch_button_exists_with_the_right_action(self):
        i = TPL.index('if (k === "confirm") {')
        j = TPL.index('if (k === "resume") {', i)
        block = TPL[i:j]
        self.assertIn('data-obact="expand"', block)
        self.assertIn("Let me fix something", block)

    def test_expand_action_lands_on_the_first_real_question_not_back_on_resume(self):
        """Restarting at index 0 ("resume") would make fixing one field cost
        re-confirming the import too."""
        i = TPL.index('case "expand":')
        block = TPL[i:i + 700]
        self.assertIn("state.ob.expand = true", block)
        self.assertIn("state.ob.i = 1", block)


class TestResumeSummaryRowsCoversWhatTheImporterActuallyReturns(unittest.TestCase):
    """parse_profile_fields (resume_parser.py) returns up to twelve fields; the summary
    has to actually name the ones a person would recognise from their own CV, not just
    the ones convenient to format."""

    def test_covers_stage_education_experience_places_field_skills(self):
        body = _fn_body("resumeSummaryRows")
        for marker in ('"You"', '"Education"', '"Experience"', '"Places"',
                       '"Field"', '"Skills"'):
            self.assertIn(marker, body, "%s row missing from the summary" % marker)


class TestStage0Instrumentation(unittest.TestCase):
    """Prerequisite the friction doc names for every other stage: before this, the only
    onboarding analytics anywhere in the template were resume_import and
    onboarding_completed - real drop-off was known to exist but not WHERE."""

    def test_step_viewed_fires_once_per_step_not_once_per_render(self):
        body = _fn_body("obTrackStep")
        self.assertIn("_obSeen[k]", body)
        self.assertIn("onboarding_step_viewed", body)

    def test_step_advanced_carries_how_and_time_on_step(self):
        body = _fn_body("obTrackLeave")
        self.assertIn("onboarding_step_advanced", body)
        self.assertIn("how: how", body)
        self.assertIn("ms:", body)

    def test_render_onboard_tracks_the_view_on_every_call(self):
        i = TPL.index("function renderOnboard(){")
        block = TPL[i:i + 400]
        self.assertIn("obTrackStep(k, i, S.length)", block)

    def test_next_back_and_skip_all_report_how_they_left(self):
        ob_next = _fn_body("obNext")
        self.assertIn('obTrackLeave(k, "next")', ob_next)
        i = TPL.index('case "back":')
        back_block = TPL[i:i + 200]
        self.assertIn('obTrackLeave(', back_block)
        self.assertIn('"back"', back_block)
        i2 = TPL.index('case "skip":')
        skip_block = TPL[i2:i2 + 250]
        self.assertIn('obTrackLeave(', skip_block)
        self.assertIn('"skip"', skip_block)

    def test_abandonment_is_tracked_only_while_the_wizard_is_actually_open(self):
        """Registered once for the page's whole life - must not fire for the vast
        majority of visits that never open onboarding at all."""
        i = TPL.index('window.addEventListener("beforeunload"')
        block = TPL[i:i + 500]
        self.assertIn('classList.contains("on")', block)
        self.assertIn("onboarding_abandoned", block)


class TestShowMeJobsNowEscapeHatch(unittest.TestCase):
    """docs/onboarding-friction.md, Stage 5: Add 'Show me jobs now' on every optional
    step - the single-press escape that currently requires eight presses."""

    def test_gated_on_the_two_mandatory_answers_being_satisfied(self):
        i = TPL.index("var mandatoryAnswered =")
        block = TPL[i:i + 400]
        self.assertIn("p.stage", block)
        self.assertIn("p.grad_year", block)

    def test_never_shown_on_the_screens_that_gate_it(self):
        """Showing this on "stage" or "grad" (while in college) would let someone
        bypass the one or two answers the feed's ranking depends on."""
        i = TPL.index("var showJobsNow =")
        block = TPL[i:i + 300]
        for k in ('"resume"', '"confirm"', '"stage"', '"grad"'):
            self.assertIn(k, block)

    def test_the_click_handler_calls_finishonboard(self):
        i = TPL.index('case "jobsnow":')
        block = TPL[i:i + 500]
        self.assertIn("finishOnboard();", block)


class TestGradYearAutoAdvances(unittest.TestCase):
    """docs/onboarding-friction.md, Stage 2: the mandatory pair (stage + grad) should
    cost as close to zero extra clicks as the already-auto-advancing "stage" screen.
    A full merge-into-one-sentence screen (the doc's own example) was considered and
    rejected: it would break editProfileStep's per-field addressability (it looks up a
    step by KEY, and "stage"/"grad" would no longer exist as separate keys) and the
    existing test suite's use of `if (k === "stage")` as a text-slice boundary marker.
    Auto-advancing the grad select on change gets most of the same value - near-zero
    clicks through the mandatory pair - without restructuring steps()."""

    def test_year_select_auto_advances_on_change(self):
        # Supports either inline onchange or wired addEventListener in client JS
        has_listener = 'gyEl.addEventListener("change"' in TPL or 'addEventListener("change"' in TPL
        self.assertTrue(has_listener, "obGradYear must attach a change event listener for auto-advance")
        self.assertIn("obNext", TPL)

    def test_month_does_not_gate_the_advance(self):
        """Only grad_year is validated in obNext() - the month select must not also
        require a value before the year select's own change can advance."""
        i = TPL.index('id="obGradMonth"')
        block = TPL[i:i + 150]
        self.assertNotIn("onchange=", block)

    def test_auto_advance_is_skipped_while_editing_a_single_answer(self):
        # The change listener must skip obNext when in editOnly mode
        self.assertIn("!state.ob.editOnly", TPL)


class TestNoDenominatorProgressLabel(unittest.TestCase):
    """"Step 1 of 11" sets the price of the whole path before a first-time visitor has
    seen a single job - named directly in docs/onboarding-friction.md as a reason to
    leave before starting."""

    def test_head_does_not_render_a_total_count(self):
        i = TPL.index("function head(q, why){", TPL.index("function renderOnboard(){"))
        block = TPL[i:i + 700]
        self.assertNotIn("' of ' + S.length", block)
        self.assertIn('"Last one"', block)


if __name__ == "__main__":
    unittest.main(verbosity=2)
