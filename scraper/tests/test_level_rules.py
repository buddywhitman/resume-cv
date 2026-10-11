"""Seniority ladder on real-world titles and JD snippets (feed-eligibility accuracy audit).

The table lives in tests/level_cases.py so scripts/audits/level_audit.py reports on the same rows.
"""
import unittest

import hierarchical_tagger as ht

try:
    from tests.level_cases import CASES, ok
except ImportError:      # run from scraper/tests
    from level_cases import CASES, ok


def level_of(title, desc=""):
    return ht.tag_job_hierarchical(title, "", desc).get("exp_level")


class TestLevelRules(unittest.TestCase):
    def test_table(self):
        bad = [f"{t!r} [{d[:40]}] -> {level_of(t, d)} (want {w})"
               for t, d, w in CASES if not ok(w, level_of(t, d))]
        self.assertFalse(bad, f"{len(bad)}/{len(CASES)} wrong:\n" + "\n".join(bad))


if __name__ == "__main__":
    unittest.main()
