"""Typeform-style auto-advance for onboarding screens where a single click IS the
complete answer - reported live: "eg. currently working or currently studying - the
first onboarding screen should automatically move to the next onboarding screen
without having to click the next button like make the ui ux supersmooth like
typeform". Deliberately NOT applied to every single-pick screen: "education" shares
the same generic data-pick handler as leadership_track, but a level pick there still
leaves the field-of-study text input to answer on the same screen - auto-advancing
would skip past it unanswered.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

TPL = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "dashboard_template.html"), encoding="utf-8").read()


class TestStageAutoAdvances(unittest.TestCase):
    def test_stage_click_schedules_obnext(self):
        i = TPL.index("if (b.dataset.stage) {")
        block = TPL[i:TPL.index("\n  }", i)]
        self.assertIn("setTimeout(obNext, 350)", block)

    def test_stage_autoadvance_is_skipped_while_editing_a_single_question(self):
        i = TPL.index("if (b.dataset.stage) {")
        block = TPL[i:TPL.index("\n  }", i)]
        self.assertIn("!state.ob.editOnly", block)


class TestGenericPickAutoAdvanceIsAllowlisted(unittest.TestCase):
    def test_leadership_track_is_on_the_autoadvance_allowlist(self):
        i = TPL.index("if (b.dataset.pick) {")
        block = TPL[i:TPL.index("\n  }", i)]
        self.assertIn('["leadership_track", "job_deadline"].indexOf(b.dataset.pick)', block)

    def test_education_is_not_on_the_allowlist(self):
        """A level pick alone is not the complete answer for the education screen -
        field_of_study is a text input on the SAME screen that must still get filled
        in, so this one must never auto-advance."""
        i = TPL.index("if (b.dataset.pick) {")
        block = TPL[i:TPL.index("\n  }", i)]
        allowlist_line = [ln for ln in block.splitlines() if "indexOf(b.dataset.pick)" in ln][0]
        self.assertNotIn('"education"', allowlist_line)


if __name__ == "__main__":
    unittest.main(verbosity=2)
