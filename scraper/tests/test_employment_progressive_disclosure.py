"""The "What kind of engagement?" onboarding step dumped all 8 professional-track
employment types (Full time, Part time, Contract, Permanent, Fellowship, Postdoc,
Freelance, Volunteer) into one undifferentiated row - reported as "not user friendly
at all... forcing the user to think". The rare ones now sit behind a "More options"
<details> disclosure, shown immediately only when the option count is actually long
enough to warrant it (a 3-4 option student list must never get fragmented the same way).
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import taxonomy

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


# Sliced to the next step's branch rather than a fixed byte count - a 2400-char window
# silently fell short of the disclosure the moment the step's copy grew.
EMPLOYMENT_BLOCK = TPL[TPL.index('if (k === "employment")'):TPL.index('if (k === "skills")')]


class TestProgressiveDisclosureRendering(unittest.TestCase):
    def test_only_splits_when_the_list_is_actually_long(self):
        self.assertIn("empTerms.length > 5", EMPLOYMENT_BLOCK)

    def test_level_and_hours_sit_in_separate_labelled_sections(self):
        """"Full time" beside "Internship" read as alternatives, and as "permanent job"."""
        self.assertIn("<b>Level</b>", EMPLOYMENT_BLOCK)
        self.assertIn("<b>Hours</b>", EMPLOYMENT_BLOCK)
        self.assertIn("<b>Contract</b>", EMPLOYMENT_BLOCK)
        self.assertIn("EMP_GLOSSARY", EMPLOYMENT_BLOCK)

    def test_secondary_chips_sit_in_a_details_disclosure(self):
        self.assertIn('<details class="more-opts"', EMPLOYMENT_BLOCK)
        self.assertIn("<summary>More options</summary>", EMPLOYMENT_BLOCK)

    def test_details_opens_itself_if_a_secondary_option_is_already_picked(self):
        """A returning user editing this step must not lose sight of an answer that
        happens to live behind the toggle."""
        self.assertIn("secondaryHasPick", EMPLOYMENT_BLOCK)
        self.assertIn("secondaryHasPick ? ' open'", EMPLOYMENT_BLOCK)

    def test_every_chip_says_what_it_does_to_the_feed(self):
        """The labels read as interchangeable synonyms on their own - "Full time" vs
        "Permanent" vs "New grad" - so each chip carries a second line explaining what it
        means GIVEN the earlier answers (see empMeaning, which mirrors
        suitability_scorer.EMPLOYMENT_TYPE_ROLE_MAP)."""
        self.assertIn("empMeaning(t[0])", EMPLOYMENT_BLOCK)
        self.assertIn('class="route-d"', EMPLOYMENT_BLOCK)
        for value, _label, _group in taxonomy.EMPLOYMENT_TYPES:
            with self.subTest(value=value):
                self.assertIn(f'case "{value}":', TPL,
                              f"employment type {value} has no empMeaning() copy")

    def test_full_time_copy_is_stage_aware(self):
        """The whole point: a still-studying user ticking Full time must be told it caps
        at 0-1 years, which is what the scorer now actually does."""
        i = TPL.index("function empMeaning(")
        fn = TPL[i:TPL.index("function monthsToGraduation(", i)]
        self.assertIn("isFresherProfile()", fn)
        self.assertIn("still studying", fn)


class TestDisclosureHasWorkingCss(unittest.TestCase):
    def test_more_opts_styling_exists(self):
        self.assertIn(".more-opts summary{", TPL)
        self.assertIn(".more-opts[open] summary::before{", TPL)


if __name__ == "__main__":
    unittest.main(verbosity=2)
