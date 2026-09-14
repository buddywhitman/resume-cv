"""The "What kind of engagement?" onboarding step dumped all 8 professional-track
employment types (Full time, Part time, Contract, Permanent, Fellowship, Postdoc,
Freelance, Volunteer) into one undifferentiated row — reported as "not user friendly
at all... forcing the user to think". The rare ones now sit behind a "More options"
<details> disclosure, shown immediately only when the option count is actually long
enough to warrant it (a 3-4 option student list must never get fragmented the same way).
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

TPL = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        "dashboard_template.html"), encoding="utf-8").read()


class TestEmploymentSecondaryList(unittest.TestCase):
    def test_secondary_list_exists(self):
        self.assertIn("var EMPLOYMENT_SECONDARY", TPL)

    def test_secondary_list_only_names_genuinely_rare_picks(self):
        i = TPL.index("var EMPLOYMENT_SECONDARY")
        line = TPL[i:TPL.index("\n", i)]
        for common in ("full_time", "part_time", "contract", "permanent", "internship"):
            self.assertNotIn(f'"{common}"', line, f"{common} should stay in the primary row")


class TestProgressiveDisclosureRendering(unittest.TestCase):
    def test_only_splits_when_the_list_is_actually_long(self):
        i = TPL.index('if (k === "employment")')
        block = TPL[i:i + 2400]
        self.assertIn("emp.length > 5", block)

    def test_secondary_chips_sit_in_a_details_disclosure(self):
        i = TPL.index('if (k === "employment")')
        block = TPL[i:i + 2400]
        self.assertIn('<details class="more-opts"', block)
        self.assertIn("<summary>More options</summary>", block)

    def test_details_opens_itself_if_a_secondary_option_is_already_picked(self):
        """A returning user editing this step must not lose sight of an answer that
        happens to live behind the toggle."""
        i = TPL.index('if (k === "employment")')
        block = TPL[i:i + 2400]
        self.assertIn("secondaryHasPick", block)
        self.assertIn("secondaryHasPick ? ' open'", block)


class TestDisclosureHasWorkingCss(unittest.TestCase):
    def test_more_opts_styling_exists(self):
        self.assertIn(".more-opts summary{", TPL)
        self.assertIn(".more-opts[open] summary::before{", TPL)


if __name__ == "__main__":
    unittest.main(verbosity=2)
