"""Self-check for suitability_scorer.py's honesty fixes.

The scorer used to floor every match at 45% (and 40% inside the raw TF-IDF calc) and
hand new/empty profiles a flat 80% on every job. That made every listing look like a
plausible match regardless of actual fit - these tests pin the fix: real mismatches
score low, real matches score meaningfully higher, and an empty profile reads as
neutral (50) rather than falsely confident (80).
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import suitability_scorer
from suitability_scorer import score_job_match


class TestSuitabilityScoring(unittest.TestCase):
    def test_empty_profile_is_neutral_not_falsely_confident(self):
        # No résumé, no prefs at all. The old code hard-coded 80 here; it should now sit
        # near the neutral 50 baseline (small secondary heuristics like the default
        # student/entry-level assumption may nudge it a little, but nowhere near 80).
        score = score_job_match("", "Software Engineer", "", [], {}, {})
        self.assertLess(score, 65)

    def test_wildly_mismatched_domain_scores_low(self):
        # A senior corporate-law role against a fresh-grad ML/CV résumé should not
        # read as a plausible match.
        resume = "Machine learning engineer. PyTorch, computer vision, CUDA, deep learning research."
        score = score_job_match(
            resume, "Senior Corporate Lawyer - Mergers & Acquisitions", "",
            [], {"industry_domain": "law_policy", "yoe_min": 8},
            {"status": "Student", "fields": ["Software"]},
        )
        self.assertLess(score, 30)

    def test_strong_skill_overlap_scores_meaningfully_higher_than_mismatch(self):
        resume = "Python developer. PyTorch, machine learning, deep learning, computer vision."
        good = score_job_match(
            resume, "Machine Learning Engineer Intern", "",
            [], {"industry_domain": "tech", "tech_stack": ["python", "pytorch"]},
            {"status": "Student", "fields": ["Software"]},
        )
        bad = score_job_match(
            resume, "Senior Corporate Lawyer - Mergers & Acquisitions", "",
            [], {"industry_domain": "law_policy", "yoe_min": 8},
            {"status": "Student", "fields": ["Software"]},
        )
        self.assertGreater(good, bad + 20)

    def test_score_never_exceeds_bounds(self):
        score = score_job_match("x", "Software Engineer", "", [], {}, {})
        self.assertGreaterEqual(score, 5)
        self.assertLessEqual(score, 98)


class SoftCap(unittest.TestCase):
    def test_strong_matches_do_not_tie_at_the_ceiling(self):
        cap = suitability_scorer._soft_cap
        vals = [cap(x) for x in (80, 100, 120, 150, 200)]
        self.assertEqual(vals, sorted(vals))
        self.assertEqual(len({int(v) for v in vals}), len(vals))
        self.assertEqual(cap(60), 60)      # untouched below 80
        self.assertLess(cap(10_000), 98.01)


class ReleaseWritable(unittest.TestCase):
    def test_failed_reset_closes_instead_of_pooling_a_readonly_connection(self):
        import feed_index

        class Conn:
            def rollback(self): pass
            def set_session(self, **k): raise RuntimeError("cannot change session in a transaction")

        class Pool:
            closed = None
            def putconn(self, c, close=False): Pool.closed = close

        feed_index._release_writable(Pool(), Conn())
        self.assertTrue(Pool.closed)


if __name__ == "__main__":
    unittest.main()
