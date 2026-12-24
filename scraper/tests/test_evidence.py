"""EvidenceRank layers 1-2 (evidence/): zones, negation/modality, atoms, reconcile, typos.

The first cases are the probes from docs/evidencerank.md: inputs the regex tagger got wrong
in the direction that hides a role from someone who may apply to it.
"""
import os
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from evidence import boilerplate, cues, extract, reconcile, variants, zones  # noqa: E402
from evidence.reconcile import boilerplate_pass  # noqa: E402


def job(title, description, **kw):
    base = dict(title=title, description=description, education_req="bachelors", role_type="mid",
                yoe_min=2, inferred_signals=[], level_inferred=True)
    base.update(kw)
    return SimpleNamespace(**base)


class TestProbes(unittest.TestCase):
    def test_degree_not_required_is_not_a_requirement(self):
        j = job("Data Analyst", "A bachelor's degree is not required; equivalent experience welcome.")
        reconcile(j)
        self.assertEqual(j.education_req, "high_school")
        self.assertNotIn("education_field", j.inferred_signals)

    def test_years_preferred_but_new_grads_invited_opens_the_role(self):
        j = job("Payments Engineer", "Build payment rails. 3-5 yrs exp preferred but new grads with "
                "strong internships are encouraged to apply.", yoe_min=3)
        reconcile(j)
        self.assertEqual((j.role_type, j.yoe_min), ("junior", 0))
        self.assertNotIn("experience", j.inferred_signals)

    def test_or_equivalent_experience_softens_the_degree(self):
        j = job("Backend Engineer", "Requirements: Bachelor's degree in Computer Science or equivalent "
                "experience. 5+ years building distributed systems.", yoe_min=5)
        ev = reconcile(j)
        self.assertEqual(ev.education_policy, "soft")
        self.assertIn("education", j.inferred_signals)
        self.assertEqual(j.education_req, "bachelors")  # still ranks; no longer gates

    def test_typo_title_is_rescued(self):
        self.assertEqual(variants.rescue_category("Sofware Enginer Intern"), "engineering/software")
        self.assertEqual(variants.rescue_category("Mechancial Engineer"), "engineering/core_eng/mechanical")


class TestNeverTightens(unittest.TestCase):
    """reconcile may only loosen; it never adds a requirement or closes a role."""

    def test_hard_requirement_stays(self):
        j = job("Engineer", "Must have a bachelor's degree. A master's degree is not required.")
        ev = reconcile(j)
        self.assertEqual(ev.education_policy, "hard")
        self.assertEqual(j.education_req, "bachelors")
        self.assertNotIn("education", j.inferred_signals)

    def test_entry_closed_does_not_change_level(self):
        j = job("Nurse", "Recent graduates are not eligible for this position.", role_type="mid", yoe_min=2)
        ev = reconcile(j)
        self.assertIs(ev.entry_open, False)
        self.assertEqual((j.role_type, j.yoe_min), ("mid", 2))

    def test_title_level_is_never_overridden(self):
        j = job("Senior Payments Engineer", "New grads are encouraged to apply.", role_type="senior",
                yoe_min=5, level_inferred=False)
        reconcile(j)
        self.assertEqual((j.role_type, j.yoe_min), ("senior", 5))

    def test_unspecified_education_is_left_alone(self):
        j = job("Barista", "Degree not required.", education_req="unspecified")
        reconcile(j)
        self.assertEqual(j.education_req, "high_school")

    def test_hard_years_stay(self):
        ev = extract("Analyst", "Requirements\nBachelor's degree required.\n3+ years of experience in SQL.")
        self.assertEqual((ev.years_policy, ev.years_min), ("hard", 3))
        self.assertEqual((ev.education_policy, ev.education_level), ("hard", "bachelors"))


class TestZones(unittest.TestCase):
    def test_line_and_inline_headings(self):
        text = "We build rails.\nRequirements\n5 years of Go.\nNice to have: Kafka.\nBenefits\nDental."
        names = [z.name for z in zones.segment(text)]
        self.assertEqual(names, ["general", "requirements", "preferred", "benefits"])

    def test_benefit_zone_mentions_are_ignored(self):
        ev = extract("Analyst", "Requirements: SQL.\nBenefits\nTuition reimbursement toward a master's degree.")
        self.assertEqual(ev.education_policy, "none")

    def test_eeo_sentence_is_legal_anywhere(self):
        text = "Requirements: SQL. We are an equal opportunity employer and consider applicants without regard to age."
        zs = zones.segment(text)
        self.assertEqual(zones.zone_at(zs, text.index("equal"), text), zones.LEGAL)

    def test_preferred_zone_makes_plain_mentions_soft(self):
        ev = extract("Engineer", "Preferred qualifications\nMaster's degree in CS.")
        self.assertEqual(ev.education_policy, "soft")


class TestCues(unittest.TestCase):
    def m(self, text, word):
        i = text.index(word)
        return cues.modality(text, i, i + len(word))

    def test_negation_before_and_after(self):
        self.assertEqual(self.m("No degree required.", "degree"), cues.NEGATED)
        self.assertEqual(self.m("A degree is not required.", "degree"), cues.NEGATED)

    def test_soft_cues(self):
        self.assertEqual(self.m("Kubernetes is a plus.", "Kubernetes"), cues.SOFT)
        self.assertEqual(self.m("Master's degree preferred.", "degree"), cues.SOFT)

    def test_contrast_ends_scope(self):
        text = "3 years preferred but a degree is required"
        self.assertEqual(self.m(text, "degree"), cues.HARD)

    def test_distant_negation_does_not_bind(self):
        text = "We do not offer remote work for this team which builds tooling and requires a bachelor's degree"
        self.assertNotEqual(self.m(text, "degree"), cues.NEGATED)


class TestBoilerplate(unittest.TestCase):
    def test_batch_finds_repeated_sentences_and_strip_removes_them(self):
        blurb = "Acme Pay is building the financial rails for the next billion users worldwide."
        roles = ["payments", "ledger", "fraud", "search", "billing", "identity"]
        texts = [f"{blurb} The {r} team needs years of Go and some distributed systems work." for r in roles]
        hashes = boilerplate.batch(texts)
        self.assertIn(boilerplate.sentence_hash(blurb), hashes)
        self.assertNotIn("financial rails", boilerplate.strip(texts[0], hashes))
        self.assertIn("years of Go", boilerplate.strip(texts[0], hashes))

    def test_small_batches_find_nothing(self):
        self.assertEqual(boilerplate.batch(["a " * 30] * 3), set())

    def test_strip_keeps_line_breaks_for_zone_headings(self):
        blurb = "Acme Pay is building the financial rails for the next billion users worldwide."
        text = f"{blurb}\nNice to have:\nA master's degree in statistics or a close field, ideally."
        out = boilerplate.strip(text, {boilerplate.sentence_hash(blurb)})
        self.assertTrue(out.startswith("Nice to have:\n"), out)


class TestBoilerplatePass(unittest.TestCase):
    """reconcile.boilerplate_pass: a gate stated only in the employer's boilerplate."""
    LADDER = "Experience: 0-2 years of experience for associate roles, 5+ years of experience for senior roles."
    DEGREE = "All of our engineering roles require a bachelor's degree in a relevant field of study."

    class Job:
        def __init__(self, title, description, education_req="unspecified", yoe_min=None,
                     yoe_stated=False, signals=None):
            self.title, self.description = title, description
            self.education_req, self.yoe_min, self.yoe_stated = education_req, yoe_min, yoe_stated
            self.inferred_signals, self.level_inferred = list(signals or []), False

    def hashes(self, *sentences):
        return {boilerplate.sentence_hash(s) for s in sentences}

    def test_years_only_in_boilerplate_would_soften_but_shadow_changes_nothing(self):
        j = self.Job("Software Engineer", f"You will build services for the payments team every week.\n{self.LADDER}",
                     yoe_min=0, yoe_stated=True)
        out = boilerplate_pass(j, self.hashes(self.LADDER))
        self.assertTrue(any(w.startswith("years") for w in out["would"]), out)
        self.assertEqual(j.inferred_signals, [])
        self.assertGreater(out["share"], 0.3)

    def test_apply_adds_markers_and_never_touches_the_values(self):
        j = self.Job("Data Analyst", f"You will build dashboards for the finance team every week.\n{self.DEGREE}",
                     education_req="bachelors")
        out = boilerplate_pass(j, self.hashes(self.DEGREE), apply=True)
        self.assertTrue(out["applied"])
        self.assertIn("education", j.inferred_signals)
        self.assertEqual(j.education_req, "bachelors")

    def test_a_gate_the_job_itself_states_stays(self):
        own = "This role requires a bachelor's degree and 3+ years of experience in SQL."
        j = self.Job("Software Engineer", f"{own}\n{self.DEGREE}\n{self.LADDER}",
                     education_req="bachelors", yoe_min=3, yoe_stated=True)
        out = boilerplate_pass(j, self.hashes(self.DEGREE, self.LADDER), apply=True)
        self.assertEqual(out["applied"], [])
        self.assertEqual(j.inferred_signals, [])

    def test_a_title_that_names_the_gate_stays(self):
        j = self.Job("Senior Data Analyst", f"You will build dashboards for the finance team.\n{self.LADDER}",
                     yoe_min=5, yoe_stated=True)
        self.assertEqual(boilerplate_pass(j, self.hashes(self.LADDER))["would"], [])
        j = self.Job("PhD Research Scientist", f"You will run experiments on our models.\n{self.DEGREE}",
                     education_req="phd")
        self.assertEqual(boilerplate_pass(j, self.hashes(self.DEGREE))["would"], [])

    def test_nothing_to_say_without_boilerplate(self):
        j = self.Job("Data Analyst", "You will build dashboards for the finance team every week.")
        self.assertIsNone(boilerplate_pass(j, set()))
        self.assertIsNone(boilerplate_pass(j, self.hashes(self.LADDER)))

    def test_scraper_runs_it_per_board_in_shadow_by_default(self):
        src = open(os.path.join(os.path.dirname(__file__), "..", "scraper.py"), encoding="utf-8").read()
        self.assertIn('os.environ.get("EVIDENCE_BOILERPLATE", "shadow")', src)
        self.assertIn('evidence_boilerplate_pass(job, _bp, apply=_bp_mode == "on")', src)


class TestJobPostingIntegration(unittest.TestCase):
    """The evidence pass runs inside JobPosting.enrich and writes a trace."""

    def test_enrich_applies_and_traces(self):
        try:
            import scraper as S
        except Exception as e:  # pragma: no cover - heavy optional deps (playwright)
            self.skipTest(f"scraper not importable here: {e}")
        p = S.JobPosting(target_id="t", company="Acme", title="Data Analyst",
                         url="https://boards.greenhouse.io/acme/jobs/1",
                         description="A bachelor's degree is not required; equivalent experience welcome.")
        self.assertEqual(p.education_req, "high_school")
        self.assertEqual(p.evidence_trace.get("education_policy"), "negated")
        self.assertTrue(p.evidence_trace.get("changes"))


if __name__ == "__main__":
    unittest.main()
