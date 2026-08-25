"""The onboarding "kind" preference (Internship / New grad / Full time) has to actually
reach the score.

Reported from production: a user whose only stated preference was Internship got a feed
sorted by Best match whose top result was "Machine Learning Engineer, Perception" at 98%,
with a real internship below it at 90% and a "Senior AI Research Scientist" on the same
page. The tagging was correct (mid/yoe 3, internship/yoe 0, senior/yoe 5) — nothing read
it. `kinds` was consulted by neither the scorer nor the SQL row budget, and the seniority
signal ran off a yoe_min proxy whose bands left mid-level roles completely unscored.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from suitability_scorer import (score_job_match, KIND_ROLE_MAP, ROLE_LADDER, _ladder_gap)

# The three real rows from the reported feed, with their real tagged values.
ML_ENGINEER = ("Machine Learning Engineer, Perception",
               {"role_type": "mid", "yoe_min": 3, "employment_type": "full-time"})
INTERNSHIP = ("Intern, AI Engineering",
              {"role_type": "internship", "yoe_min": 0, "employment_type": "full-time"})
SENIOR = ("Senior AI Research Scientist",
          {"role_type": "senior", "yoe_min": 5, "employment_type": "full-time"})

WANTS_INTERNSHIP = {"status": "Student", "kinds": ["Internship"],
                    "skills": ["python", "machine learning"], "fields": ["Software"]}


def score(job, prefs):
    title, meta = job
    return score_job_match("python machine learning pytorch", title, "", [], meta, prefs)


class TestReportedRegression(unittest.TestCase):
    def test_internship_outranks_a_mid_role_for_an_internship_seeker(self):
        """The headline bug: 98% for the ML engineer vs 90% for the actual internship."""
        self.assertGreater(score(INTERNSHIP, WANTS_INTERNSHIP),
                           score(ML_ENGINEER, WANTS_INTERNSHIP))

    def test_internship_outranks_a_senior_role_for_an_internship_seeker(self):
        self.assertGreater(score(INTERNSHIP, WANTS_INTERNSHIP),
                           score(SENIOR, WANTS_INTERNSHIP))

    def test_a_senior_role_reads_as_a_bad_match_not_a_plausible_one(self):
        """Not merely ranked lower — it has to *look* wrong, or users stop trusting the
        number. Same reasoning as removing the old 45-point score floor."""
        self.assertLess(score(SENIOR, WANTS_INTERNSHIP), 40)

    def test_seniority_penalty_scales_with_distance(self):
        """'Wanted internship, got senior' must hurt more than 'wanted internship, got
        new grad' — otherwise every non-match is equally bad and ranking is arbitrary."""
        new_grad = ("Graduate Software Engineer",
                    {"role_type": "new_grad", "yoe_min": 0, "employment_type": "full-time"})
        self.assertGreater(score(new_grad, WANTS_INTERNSHIP), score(SENIOR, WANTS_INTERNSHIP))
        self.assertGreater(score(new_grad, WANTS_INTERNSHIP), score(ML_ENGINEER, WANTS_INTERNSHIP))

    def test_no_kind_preference_applies_no_kind_penalty(self):
        """The preference is opt-in; a user who stated no kind must not be silently
        penalised on seniority they never expressed an opinion about."""
        no_kinds = dict(WANTS_INTERNSHIP, kinds=[])
        self.assertGreater(score(ML_ENGINEER, no_kinds), score(ML_ENGINEER, WANTS_INTERNSHIP))
        self.assertGreater(score(INTERNSHIP, WANTS_INTERNSHIP), score(INTERNSHIP, no_kinds))

    def test_full_time_seeker_is_not_penalised_for_a_mid_role(self):
        """The inverse of the bug — the fix must not just invert the bias."""
        wants_ft = dict(WANTS_INTERNSHIP, status="Working professional",
                        kinds=["Full time"], exp=[2, 6])
        self.assertGreater(score(ML_ENGINEER, wants_ft), score(INTERNSHIP, wants_ft))


class TestKindRoleMap(unittest.TestCase):
    def test_internship_maps_only_to_internship(self):
        self.assertEqual(KIND_ROLE_MAP["internship"], ["internship"])

    def test_full_time_includes_new_grad(self):
        """A new-grad posting is a full-time job; ticking 'Full time' must not hide it."""
        self.assertIn("new_grad", KIND_ROLE_MAP["full time"])

    def test_every_mapped_role_is_a_real_role_type(self):
        """Guards a typo silently mapping a chip to zero rows — the filter would look
        like it worked and return an empty feed."""
        from dashboard import ROLE_TYPE_LABEL
        for chip, roles in KIND_ROLE_MAP.items():
            for r in roles:
                self.assertIn(r, ROLE_TYPE_LABEL, f"{chip} -> unknown role_type {r}")

    def test_every_ui_chip_has_a_mapping(self):
        from dashboard import UI_KIND_LABELS
        for chip in UI_KIND_LABELS:
            self.assertIn(chip.strip().lower(), KIND_ROLE_MAP,
                          f"UI offers '{chip}' but nothing maps it to role_types")

    def test_the_chips_together_cover_the_whole_ladder(self):
        """Otherwise some role_type is unreachable by any combination of preferences."""
        covered = set()
        for roles in KIND_ROLE_MAP.values():
            covered.update(roles)
        for rung in ROLE_LADDER:
            self.assertIn(rung, covered, f"no chip covers role_type '{rung}'")


class TestLadderGap(unittest.TestCase):
    def test_distance_along_the_ladder(self):
        self.assertEqual(_ladder_gap("internship", {"internship"}), 0)
        self.assertEqual(_ladder_gap("new_grad", {"internship"}), 1)
        self.assertEqual(_ladder_gap("senior", {"internship"}), 4)

    def test_nearest_wanted_rung_wins(self):
        self.assertEqual(_ladder_gap("mid", {"internship", "senior"}), 1)

    def test_unknown_role_is_a_mild_mismatch_not_a_maximal_one(self):
        """We can't place it, so we must not punish it as if we could."""
        self.assertEqual(_ladder_gap("founding_engineer", {"internship"}), 1)
        self.assertEqual(_ladder_gap("", {"internship"}), 1)



class TestKindIsDerivedFromRoleTypeOnly(unittest.TestCase):
    """The card's `kind` must come from the classified role_type, never from a substring
    test on the title.

    dashboard.py carried `if "intern" in title.lower(): kind = "Internship"`, which
    relabelled 969 live rows — 233 senior and 151 lead/exec among them ("Internal Audit
    Manager", "Staff Product Manager, Tax International", "Search International Jobs").
    The card then said Internship while the level said Senior, and the client-side kind
    filter believed the card. Same substring bug as the scorer's old `is_internship`.
    """

    def test_internal_and_international_are_not_internships(self):
        from hierarchical_tagger import tag_job_hierarchical
        for title in ["Internal Audit Manager", "Internal Audit Analyst",
                      "Staff Product Manager, Tax International",
                      "Search International Jobs", "Head of International Product",
                      "Internet Infrastructure Engineer"]:
            with self.subTest(title=title):
                self.assertNotEqual(tag_job_hierarchical(title)["exp_level"], "internship")

    def test_real_internships_still_classify(self):
        from hierarchical_tagger import tag_job_hierarchical
        for title in ["Internship", "Internships", "Software Engineer Intern",
                      "Summer Analyst", "Apprenticeships", "Co-op Engineer"]:
            with self.subTest(title=title):
                self.assertEqual(tag_job_hierarchical(title)["exp_level"], "internship")

    def test_dashboard_does_not_override_kind_from_the_title(self):
        """Asserted on the source: the override is easy to reintroduce as a 'safety net'
        and it is strictly harmful — role_type already matches intern forms on word
        boundaries."""
        import inspect
        import dashboard
        src = inspect.getsource(dashboard.build_scored_jobs)
        self.assertNotIn('"intern" in (title', src)
        self.assertIn("ROLE_TYPE_KIND.get(r_level", src)

if __name__ == "__main__":
    unittest.main(verbosity=2)
