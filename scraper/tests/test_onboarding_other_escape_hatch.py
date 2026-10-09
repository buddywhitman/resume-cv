"""Every picker whose list cannot be complete carries an "Other, type it" escape hatch.

A taxonomy of fields of study, skills, role categories or cities is a list someone wrote
down; the person answering knows their own answer. Asking them to pick the nearest wrong
option is worse data than letting them type theirs. The two lists that ARE complete - the
197 UN member states behind work authorisation and location countries - deliberately have
no hatch, because an "other country" is an answer nothing on any posting can match.

Static/structural checks on the template, the same reason as tests/test_referral_url_skip.py:
renderOnboard pulls in the whole profile shape and the cascading pickers, so stubbing it
faithfully would test the stub. The browser run that this pins covered the rest - typing
into both a single-value key and a list key and seeing the chip come back pressed.
"""
import os
import unittest

_SCRAPER = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TPL = open(os.path.join(_SCRAPER, "dashboard_template.html"), encoding="utf-8").read()


def _step_body(key):
    """The renderOnboard branch for one step key, up to the start of the next one."""
    start = TPL.index('if (k === "%s") {' % key)
    nxt = TPL.find('\n  if (k === "', start + 10)
    return TPL[start:nxt if nxt > -1 else start + 4000]


class TestHatchWhereTheListCannotBeComplete(unittest.TestCase):
    def test_open_ended_pickers_all_offer_other(self):
        for key in ("field_of_study", "fields", "cities", "skills"):
            self.assertIn('otherChips("%s")' % key, TPL,
                          "%s has no escape hatch" % key)

    def test_education_and_location_steps_render_their_hatch(self):
        # The two added last: the cascade alone used to be the only way to answer.
        # Education's markup lives in eduPickerBody() - reused by both the solo
        # "education" step and the Stage 2 merged sentence screen (docs/onboarding-
        # friction.md) - rather than inline in the "education" branch itself.
        edu_body = TPL[TPL.index("function eduPickerBody(){"):]
        edu_body = edu_body[:edu_body.index("\n  }")]
        self.assertIn('otherChips("field_of_study")', edu_body)
        self.assertIn('otherChips("cities")', _step_body("location"))

    def test_complete_lists_have_no_hatch(self):
        # Work authorisation is countries-only; so is the country half of location.
        # Neither may grow an "other" - see the module docstring.
        self.assertNotIn("otherChips", _step_body("workauth"))
        self.assertNotIn('otherChips("location_countries")', TPL)
        self.assertNotIn('otherChips("work_auth")', TPL)


class TestTypedValueGoesToTheRightHandler(unittest.TestCase):
    """data-multi splices and pushes; on field_of_study, a string, that is corruption."""

    def test_single_valued_keys_are_detected_as_not_an_array(self):
        self.assertIn("function otherIsSingle(key){ return !Array.isArray(state.profile[key]); }", TPL)

    def test_chip_is_wired_to_pick_or_multi_by_that_test(self):
        body = TPL[TPL.index("function otherChips(key){"):]
        body = body[:body.index("\n}")]
        self.assertIn("var single = otherIsSingle(key);", body)
        self.assertIn('data-\' + (single ? "pick" : "multi") + \'="', body)

    def test_enter_assigns_for_single_and_pushes_for_a_list(self):
        self.assertIn("if (otherIsSingle(ok)) state.profile[ok] = v; else state.profile[ok].push(v);", TPL)


class TestEditOpensTheQuestionItNames(unittest.TestCase):
    """steps() drops the resume step while editOnly is set, so an index measured before
    editOnly was assigned was one too high: "Education" opened "When do you graduate?",
    "Fields" opened work authorisation, and so on down the profile."""

    def test_editonly_is_set_before_the_index_is_measured(self):
        fn = TPL[TPL.index("window.editProfileStep = function(stepKey) {"):]
        fn = fn[:fn.index("\n};")]
        self.assertLess(fn.index("state.ob.editOnly = stepKey;"), fn.index("var S = steps();"))

    def test_steps_omits_resume_only_while_editing_one_answer(self):
        self.assertIn('if (!state.ob.editOnly) st.push({ k: "resume" });', TPL)

    def test_an_unknown_step_key_clears_the_flag_it_just_set(self):
        # Otherwise the bail-out leaves editOnly pointing at a step that does not exist,
        # and the next wizard open is stuck in single-question mode.
        self.assertIn('if (i < 0) { state.ob.editOnly = null;', TPL)


if __name__ == "__main__":
    unittest.main()
