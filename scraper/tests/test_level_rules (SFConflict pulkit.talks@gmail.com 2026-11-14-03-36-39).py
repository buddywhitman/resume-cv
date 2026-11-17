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


class TestTitleYearsWin(unittest.TestCase):
    """Issue #158: a Cisco "| 2 to 4 years |" title was stored new_grad / 0 yrs because the
    description's minimum (boilerplate covering several roles) beat the title."""

    BOILERPLATE = ("We hire associate engineers with 0-2 years of experience and senior "
                   "engineers with 5+ years of experience.")

    def test_title_range_beats_a_description_zero(self):
        r = ht.tag_job_hierarchical(
            "Software Engineer | Java/Golang/Python/ C/C++ | 2 to 4 years | Bangalore",
            "Bangalore, India", self.BOILERPLATE)
        self.assertEqual(r["yoe_min"], 2)
        self.assertNotIn(r["exp_level"], ("new_grad", "internship"))

    def test_description_still_counts_when_the_title_is_silent(self):
        r = ht.tag_job_hierarchical("Software Engineer", "", "Requires 0-1 years of experience.")
        self.assertEqual(r["yoe_min"], 0)

    def test_title_shapes(self):
        cases = {
            "Data Analyst (5+ yrs)": 5,
            "Engineer 3-5 Years Exp": 3,
            "Senior Dev 8 years experience": 8,
            "Backend Engineer | 0-1 years": 0,
            "2 Year Fixed Term Contract - Analyst": None,
            "Graduate Programme 2-year": None,
            "Software Engineer": None,
        }
        for title, want in cases.items():
            self.assertEqual(ht.extract_title_yoe(title), want, title)


if __name__ == "__main__":
    unittest.main()
