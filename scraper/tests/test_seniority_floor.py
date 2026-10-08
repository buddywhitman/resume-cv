"""A manager role is nobody's first job, whatever the description's year count says.

Reported as "I selected still studying and still saw senior staff engineer, manager
solutions architecture, partner, senior customer success manager". Traced on the live
index (2026-09-22) to one mechanism, not the seniority ladder people assume:

    exp_level is NEVER "unspecified" by the time scraper.py reads it. When the title
    carries no rank word the tagger falls back to `yoe_says or "mid"`, and
    `yoe_says` read `yoe_min == 0` as **new_grad**. So any title the rank patterns
    don't recognise — "Engineering Manager, International", "Production Assembly
    Supervisor", "Assistant Branch Manager" — became an entry-level opening the
    moment extract_yoe() found a zero anywhere in its description.

Measured on production before the fix: 3,271 active `junior` + 105 active `new_grad`
rows whose titles name direct reports, plus every "Campus Recruiter" whose text happened
to say "entry level". taxonomy.classify_seniority() had already labelled them `manager`;
the two classifiers disagreed and /api/jobs filters on the one that was wrong.

Three separate guards, three separate ways to regress, so each is pinned here:

  1. `new_grad` is a claim about WHO a posting is for. A bare "0 years" does not make
     it — but text that names the cohort still does, and that half is easy to delete by
     accident while fixing the first half.
  2. A recruiting role is not the cohort it recruits. This guard already existed and was
     silently undone by the YOE fallback re-deriving the level from scratch.
  3. A title naming direct reports is not entry level — but ONLY when the level was
     inferred. "Store Manager Trainee" says trainee in the title and must stay new_grad.

No network, no DB: the tagger is a pure function of (title, location, description).
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from hierarchical_tagger import tag_job_hierarchical  # noqa: E402
from taxonomy import names_people_management  # noqa: E402

# The shape that caused it: a description that mentions zero years, on a title whose
# rank the EXP_LEVELS patterns do not recognise.
ZERO_YOE = "Entry level role. 0 years of experience required."

ENTRY = ("internship", "new_grad", "junior")


def level(title, description=ZERO_YOE):
    return tag_job_hierarchical(title, "", description)["exp_level"]


class TestARoleWithDirectReportsIsNeverEntryLevel(unittest.TestCase):
    """Every title here was a real active row typed `junior` or `new_grad` in production."""

    def test_the_reported_row(self):
        # Fidelity, id 2325087: role_type=new_grad, seniority_label=manager, yoe_min=0.
        self.assertNotIn(level("Manager, Electronic Trading Consultant"), ENTRY)

    def test_supervisor_and_manager_titles_are_not_entry_level(self):
        for title in ("Engineering Manager, International",
                      "Production Assembly Supervisor",
                      "Assistant Branch Manager",
                      "Operations Supervisor",
                      "Maintenance Supervisor - Skylark",
                      "Supervisor - Night Shift",
                      "2nd Shift Press Production Team Leader"):
            with self.subTest(title=title):
                self.assertNotIn(level(title), ENTRY)

    def test_the_comma_form_is_a_manager_and_the_noun_form_may_not_be(self):
        """"Product Manager" is an IC and deliberately excluded from _TITLE_MANAGER;
        "Manager, Product" runs the team. The distinction is the whole reason the new
        pattern is anchored to the start of the title rather than matching any comma."""
        self.assertTrue(names_people_management("Manager, Product"))
        self.assertFalse(names_people_management("Product Manager"))
        self.assertFalse(names_people_management("Program Manager"))

    def test_the_floor_is_a_floor_and_not_a_ceiling(self):
        """It may only lift a level off the entry rungs. Written as an unconditional
        "managers are mid" it would DEMOTE every senior manager the YOE agreed with —
        the same class of damage in the other direction."""
        self.assertEqual(
            level("Manager, Strategic Partnerships", "Requires 10 years of experience."),
            "senior")

    def test_the_ic_manager_titles_the_pattern_deliberately_excludes(self):
        """Every one of these is a real active row. Product / Program / Account Manager
        are individual contributors, which is why _TITLE_MANAGER lists qualifiers rather
        than matching "manager" anywhere — and why the comma rule is anchored to the head
        noun. Unanchored, all of these match and every PM gets filed as a people manager."""
        for title in ("Staff Product Manager, Manufacturing",
                      "Principal Product Manager, SNPL",
                      "Senior Technical Account Manager, Microsegmentation",
                      "Remote Water Program Manager, Data Center Development",
                      "Product Manager, Software Premium Audio"):
            with self.subTest(title=title):
                self.assertFalse(names_people_management(title))

    def test_a_department_named_management_is_not_a_rank(self):
        """taxonomy's `seniority_label` says "manager" for these because the word appears;
        that is why this guard reads the narrower title test instead. Getting it wrong
        costs a genuine junior opening its whole audience."""
        for title in ("Quality Compliance Specialist (Quality Risk Management)",
                      "Utilization Management Rep I (US)",
                      "2027 Leadership and Technical Development Program - Supply Chain "
                      "Management"):
            with self.subTest(title=title):
                self.assertFalse(names_people_management(title))


class TestAnExplicitTitleStillOutranksTheGuard(unittest.TestCase):
    """The guard only fires on an INFERRED level. A title that states its rung keeps it."""

    def test_a_manager_trainee_programme_is_still_new_grad(self):
        self.assertEqual(level("Store Manager Trainee"), "new_grad")

    def test_graduate_and_trainee_programmes_survive(self):
        for title in ("Graduate Engineer Trainee", "Management Trainee",
                      "New Grad Software Engineer"):
            with self.subTest(title=title):
                self.assertEqual(level(title), "new_grad")

    def test_an_explicit_senior_or_exec_title_is_untouched(self):
        self.assertEqual(level("Senior Graduate Program Manager"), "senior")
        self.assertEqual(level("Head of Data"), "lead_exec")

    def test_an_internship_is_untouched(self):
        self.assertEqual(level("Software Engineer Intern"), "internship")


class TestTheFloorCountsAsTitleEvidenceNotAGuess(unittest.TestCase):
    """`exp_level_inferred` gates two things, and both get this wrong if the floor is
    left marked as a guess: retag_jobs.py will not overwrite a stored level with an
    inferred one (so the rows already wrong in Postgres never get repaired), and
    JobPosting.enrich() lists "seniority" in `inferred_signals`, which the card shows as
    a deduction. The rank here was read off the title — that is the posting's own word."""

    def test_the_floor_marks_the_level_as_stated_not_inferred(self):
        for title in ("Operations Supervisor", "Campus Recruiter",
                      "Manager, Electronic Trading Consultant"):
            with self.subTest(title=title):
                self.assertFalse(
                    tag_job_hierarchical(title, "", ZERO_YOE)["exp_level_inferred"])

    def test_an_ordinary_title_is_still_an_inferred_level(self):
        """The flag has to keep meaning something — if everything is "stated", the
        overwrite guard in retag_jobs.py stops protecting anything."""
        self.assertTrue(
            tag_job_hierarchical("Software Engineer", "", "")["exp_level_inferred"])
        # Years the posting states are its own evidence: the level they decide is not a guess.
        self.assertFalse(
            tag_job_hierarchical("Software Engineer", "", ZERO_YOE)["exp_level_inferred"])


class TestRecruitingIsNotTheCohortItRecruits(unittest.TestCase):
    """This guard existed already. The YOE fallback re-derived the level after it ran,
    so it only held for postings whose text happened not to mention a year."""

    def test_a_campus_recruiter_is_not_a_campus_opening(self):
        for title in ("Campus Recruiter", "University Recruiter",
                      "Early Careers Recruiting Coordinator"):
            with self.subTest(title=title):
                self.assertNotIn(level(title), ENTRY)


class TestZeroYearsStillMeansNewGradForRolesThatAreNotManagement(unittest.TestCase):
    """An earlier draft of this fix ALSO made a bare "0 years" mean `junior` rather than
    `new_grad`, on the reasoning that new_grad is a claim about who a posting is for.
    That was an overreach and CI caught it: tests/test_ingest_enrichment's
    TestNewGradDetection pins the opposite on purpose, because the platform's core
    audience is graduating students and the worst failure mode is a role they are
    eligible for never reaching them. "0-1 years experience" is aimed at them.

    The manager problem did not need it. The title guard above is narrower and leaves
    what this tier means alone — which is the whole reason these cases are pinned here
    too, next to the guard that could quietly re-break them."""

    def test_an_ordinary_role_asking_zero_years_is_still_new_grad(self):
        self.assertEqual(level("Software Engineer",
                               "Requires 0 years of formal experience in Rust."),
                         "new_grad")
        self.assertEqual(level("Software Engineer (0-1 years experience)", ""), "new_grad")

    def test_higher_year_counts_are_unchanged(self):
        for years, want in ((2, "junior"), (4, "mid"), (8, "senior")):
            with self.subTest(years=years):
                self.assertEqual(
                    level("Software Engineer", f"{years} years of experience required."),
                    want)


if __name__ == "__main__":
    unittest.main(verbosity=2)
