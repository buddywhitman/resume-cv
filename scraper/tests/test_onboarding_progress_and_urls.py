"""Onboarding progress persistence and per-step URLs - three requests bundled
together, all reported live:

1. "clicking the browser back button on any screen in onboarding leads to losing
   onboarding progress, which should be saved after every next button click" - fixed
   with saveOnboardingDraft(), called from obNext()'s advance branch (never for a
   single-question edit via editProfileStep, which already saves the full profile via
   finishOnboard() directly).
2. "ideally each onboarding screen should have its own url slug so clicking the
   browser back button doesnt redirect to first onboarding screen via homepage" -
   fixed with pushOnboardingStepUrl() (one history entry per step, mirroring how the
   app's own screens already do this) and a matching /onboarding/<key> route set
   server-side so a reload doesn't 404.

A real regression found and fixed while building this: /api/user/onboarding
unconditionally set onboarding_completed=TRUE on every write. Naively calling that
same endpoint after every step (needed so a partial save can't erase whole columns -
see the "editing one answer erased everything" bug this app already fixed once) would
have marked someone "done" after answering their first question. Fixed with an
explicit `completed` flag the client controls, defaulting True for any old caller.
"""
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

SCRAPER_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TPL = open(os.path.join(SCRAPER_DIR, "dashboard_template.html"), encoding="utf-8").read()
DASH = open(os.path.join(SCRAPER_DIR, "dashboard.py"), encoding="utf-8").read()


def _code_only(src):
    return "\n".join(ln for ln in src.splitlines() if not ln.lstrip().startswith("//"))


class TestServerCompletedFlagIsRespected(unittest.TestCase):
    def test_no_hardcoded_true_for_onboarding_completed_in_the_upsert(self):
        i = DASH.index("INSERT INTO user_preferences (")
        j = DASH.index("record_preference_write", i)
        block = DASH[i:j]
        self.assertNotIn("onboarding_completed = TRUE", block)
        self.assertIn("onboarding_completed = EXCLUDED.onboarding_completed", block)

    def test_completed_flag_is_read_from_the_body_defaulting_true(self):
        i = DASH.index('onboarding_completed = bool(body.get("completed"')
        self.assertGreaterEqual(i, 0)
        line = DASH[i:DASH.index("\n", i)]
        self.assertIn("True", line)  # default True - an old caller sending no flag keeps old behavior


class TestClientAutosavesAfterEveryStep(unittest.TestCase):
    def test_save_draft_function_exists_and_sends_completed_false(self):
        i = TPL.index("function saveOnboardingDraft()")
        block = TPL[i:TPL.index("\n}", i)]
        self.assertIn("payload.completed = !!state.onboarded", block)

    def test_draft_save_is_skipped_for_single_question_edits(self):
        """editProfileStep's flow already saves the FULL profile via finishOnboard()
        directly (obNext's `if (state.ob.editOnly) { finishOnboard(); return; }` runs
        before the advance branch) - the draft save must not also fire for that path,
        which would send a stray completed:false right after a completed:true."""
        i = TPL.index("function saveOnboardingDraft()")
        block = TPL[i:TPL.index("\n}", i)]
        self.assertIn("if (state.ob.editOnly) return;", block)

    def test_obnext_calls_save_draft_on_advance(self):
        i = TPL.index("function obNext()")
        block = TPL[i:TPL.index("\n}", i)]
        self.assertIn("saveOnboardingDraft();", block)

    def test_final_step_still_sends_completed_true(self):
        i = TPL.index("function finishOnboard()")
        j = TPL.index("function ", i + 10)  # start of the next top-level function
        block = TPL[i:j]
        self.assertIn("payload.completed = true;", block)


class TestPerStepUrls(unittest.TestCase):
    def test_push_url_function_exists(self):
        self.assertIn("function pushOnboardingStepUrl()", TPL)

    def test_obnext_pushes_a_url_on_advance(self):
        i = TPL.index("function obNext()")
        block = TPL[i:TPL.index("\n}", i)]
        self.assertIn("pushOnboardingStepUrl();", block)

    def test_skip_saves_and_moves_the_url_like_next(self):
        # Seen in production on 13 Dec 2026: six skips in a row left the address on
        # /onboarding/leadership, so a reload went back there and the draft was stale.
        i = TPL.index('case "skip":')
        block = TPL[i:TPL.index("break;", i)]
        self.assertIn("saveOnboardingDraft();", block)
        self.assertIn("pushOnboardingStepUrl();", block)

    def test_in_wizard_back_replaces_the_url(self):
        self.assertIn("function replaceOnboardingStepUrl()", TPL)
        i = TPL.index('case "back":')
        block = TPL[i:TPL.index("break;", i)]
        self.assertIn("replaceOnboardingStepUrl();", block)

    def test_step_keys_are_a_superset_match_between_client_and_server(self):
        i = TPL.index("var ONBOARDING_STEP_KEYS")
        line = TPL[i:TPL.index("];", i)]
        client_keys = set(re.findall(r'"(\w+)"', line))

        j = DASH.index("ONBOARDING_STEP_PATHS = frozenset({")
        k = DASH.index("})", j)
        block = DASH[j:k]
        server_keys = set(re.findall(r'"(\w+)"', block))

        self.assertEqual(client_keys, server_keys,
                         "client ONBOARDING_STEP_KEYS and server ONBOARDING_STEP_PATHS "
                         "must name exactly the same step keys")

    def test_server_route_accepts_onboarding_paths(self):
        i = DASH.index('if path == "/" or path in APP_SCREEN_PATHS')
        line = DASH[i:DASH.index("\n", i)]
        self.assertIn("ONBOARDING_STEP_PATHS", line)


class TestPopstateHandlesOnboardingSteps(unittest.TestCase):
    def test_popstate_checks_for_onboarding_step_before_falling_through_to_screens(self):
        i = TPL.index('window.addEventListener("popstate"')
        block = TPL[i:i + 900]
        self.assertIn("onboardingStep", block)
        self.assertIn('$("obWrap").classList.contains("on")', block)

    def test_onboarding_index_lookup_falls_back_to_zero_for_an_unknown_step(self):
        i = TPL.index("function onboardingStepIndexFromUrl()")
        block = TPL[i:TPL.index("\n}", i)]
        code = _code_only(block)
        self.assertIn("return 0", code)


if __name__ == "__main__":
    unittest.main(verbosity=2)
