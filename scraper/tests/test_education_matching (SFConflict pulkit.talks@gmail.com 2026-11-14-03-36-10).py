"""Education level: detection across languages, and eligibility as an ordinal ladder.

Education is the one profile fact that doesn't change between sessions, so it belongs in
onboarding rather than the filter panel - and it is ordinal: a Master's holder qualifies
for roles asking for a Bachelor's, not just for Master's roles.

The load-bearing rule is that `unspecified` is always shown. Most postings state no
education requirement at all, and a role that never asked for a degree is open to
everyone; filtering those out would hide the majority of the index behind a bar no
employer actually set.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from hierarchical_tagger import tag_job_hierarchical
from dashboard import education_reqs_allowed, EDUCATION_LADDER, UI_EDUCATION_LEVELS


def edu(desc):
    return tag_job_hierarchical("Engineer", "", desc)["education_req"]


class TestEducationDetection(unittest.TestCase):
    def test_english_forms(self):
        for desc, want in [("Bachelor's degree in CS required", "bachelors"),
                           ("Requires a Master's degree", "masters"),
                           ("PhD preferred", "unspecified"),
                           ("MBA required", "masters"),
                           ("B.Tech in ECE", "bachelors"),
                           ("Diploma in Mechanical Engineering", "diploma"),
                           ("A-Levels required", "high_school"),
                           ("Juris Doctor required", "jd"),
                           ("Doctor of Medicine required", "md")]:
            with self.subTest(desc=desc):
                self.assertEqual(edu(desc), want)

    def test_non_english_forms(self):
        """A Spanish or Korean posting states its degree requirement too."""
        for desc, want in [("Licenciatura en Informatica", "bachelors"),
                           ("Maestria en Ingenieria", "masters"),
                           ("Maitrise en droit", "masters"),
                           ("Laurea triennale", "bachelors"),
                           ("Abitur erforderlich", "high_school"),
                           ("\u5b66\u58eb\u5b66\u4f4d", "bachelors"),
                           ("\uc11d\uc0ac \ud559\uc704", "masters")]:
            with self.subTest(desc=desc):
                self.assertEqual(edu(desc), want)

    def test_silence_is_unspecified(self):
        self.assertEqual(edu("Great team, competitive salary."), "unspecified")


class TestEducationLadder(unittest.TestCase):
    def test_a_higher_degree_qualifies_for_lower_requirements(self):
        allowed = education_reqs_allowed("masters")
        for lower in ("high_school", "diploma", "bachelors", "masters"):
            self.assertIn(lower, allowed)
        self.assertNotIn("phd", allowed)

    def test_unspecified_is_always_allowed(self):
        """The rule the user asked for explicitly, and the one that keeps most of the
        index reachable."""
        for level in EDUCATION_LADDER:
            with self.subTest(level=level):
                self.assertIn("unspecified", education_reqs_allowed(level))

    def test_doctorate_covers_the_professional_degrees(self):
        """md/jd are terminal professional degrees sitting alongside phd, not above it -
        without the aliases a doctorate holder misses every MD and JD role."""
        allowed = education_reqs_allowed("phd")
        self.assertIn("md", allowed)
        self.assertIn("jd", allowed)

    def test_unknown_level_widens_rather_than_narrows(self):
        """An unrecognised value must not silently filter the feed to nothing."""
        for level in ("", None, "nonsense", "Bachelors Degree"):
            with self.subTest(level=level):
                self.assertEqual(education_reqs_allowed(level), [])

    def test_every_offered_level_is_usable(self):
        """A level offered at onboarding that maps to nothing would produce an empty feed
        for whoever picked it."""
        for value, label in UI_EDUCATION_LEVELS:
            with self.subTest(level=value):
                self.assertTrue(education_reqs_allowed(value), f"{label} maps to nothing")

    def test_every_detectable_requirement_is_reachable(self):
        """Any education_req the tagger can emit must be allowed by at least one level,
        or those rows are invisible to every user."""
        emitted = {"high_school", "diploma", "bachelors", "masters", "phd", "md", "jd"}
        reachable = set()
        for value, _ in UI_EDUCATION_LEVELS:
            reachable.update(education_reqs_allowed(value))
        self.assertTrue(emitted <= reachable, f"unreachable: {emitted - reachable}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
