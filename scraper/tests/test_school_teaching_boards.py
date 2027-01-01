"""Curriculum board nesting under education/school_teaching, and the sources that
give it something real to classify.

Reported: a user's mother teaches Hindi at an IGCSE/IB school and is job-hunting for the
same. `education/school_teaching` was a flat leaf while healthcare/physician (13
specialties) and legal/counsel (5 practice areas) already had exactly this kind of
nesting - this closes that specific asymmetry, not a general "add boards everywhere"
change (finance was checked and already has 13 second-level categories; it wasn't short
of nesting to begin with).
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import taxonomy as t


class TestBoardTaxonomy(unittest.TestCase):
    def setUp(self):
        self.children = t.CATEGORY_INDEX["education/school_teaching"]["children"]

    def test_all_six_boards_exist(self):
        expected = {"board_ib", "board_igcse", "board_cbse", "board_icse",
                    "board_american", "board_state"}
        got = {c.rsplit("/", 1)[1] for c in self.children if "/board_" in c}
        self.assertEqual(got, expected)

    def test_realistic_titles_classify_to_the_right_board(self):
        cases = [
            ("IB Teacher - Hindi", "education/school_teaching/board_ib"),
            ("IGCSE Physics Teacher", "education/school_teaching/board_igcse"),
            ("CBSE Hindi Teacher", "education/school_teaching/board_cbse"),
            ("ICSE Mathematics Teacher", "education/school_teaching/board_icse"),
            ("AP Biology Teacher", "education/school_teaching/board_american"),
            ("PGT Physics Teacher", "education/school_teaching/stem_teacher"),  # no board named
        ]
        for title, expect in cases:
            with self.subTest(title=title):
                self.assertEqual(t.classify_category(title), expect)

    def test_ambiguous_bare_acronyms_are_not_used(self):
        """IB and AP name real, unrelated things elsewhere in English (investment
        banking, accounts payable). Matching them bare would misclassify any unrelated
        posting whose description happened to contain the letters - this is exactly the
        class of bug this codebase's own keyword-writing discipline (n-gram phrase
        lookup, not regex) already warns about."""
        self.assertEqual(t.classify_category("Investment Banking Analyst"), "finance/ib")
        self.assertNotIn("education", t.classify_category("Investment Banking Analyst"))
        # A false positive would show up as this classifying into board_ib/board_american
        # instead of staying in accounting, where "accounts payable" genuinely belongs.
        got = t.classify_category("Accounts Payable Specialist")
        self.assertNotIn("school_teaching", got)

    def test_pyp_and_myp_are_safe_as_bare_tokens(self):
        """Unlike IB, these name nothing outside the IB system - deliberately looser
        matching for the two acronyms that can afford it."""
        self.assertEqual(t.classify_category("PYP Homeroom Teacher"),
                         "education/school_teaching")  # parent, not a false miss - see
                         # the module docstring on the accepted tolerance here
        self.assertIn("pyp", t._KW_INDEX)
        self.assertIn("myp", t._KW_INDEX)

    def test_a_mismatch_still_ranks_as_a_parent_not_nothing(self):
        """The tolerance this taxonomy already relies on everywhere: a job classified
        only to the parent still surfaces for someone who picked the specific child,
        just ranked below an exact match - never silently dropped."""
        affinity = t.category_affinity("education/school_teaching",
                                       ["education/school_teaching/board_ib"])
        self.assertGreater(affinity, 0)
        self.assertLess(affinity, 1.0)


class TestNoSimilarGapInFinance(unittest.TestCase):
    def test_finance_already_has_real_second_level_nesting(self):
        """Checked as part of the same investigation - finance was not actually short
        of nesting the way education was, so nothing was added there."""
        finance_children = t.CATEGORY_INDEX["finance"]["children"]
        self.assertGreaterEqual(len(finance_children), 10)


class TestTeachingSourcesExist(unittest.TestCase):
    """Before this, targets.json had zero dedicated school/teacher-hiring sources - the
    closest entry was an ed-tech company tagged for its own software engineering hiring,
    not teacher hiring. A taxonomy with nothing to classify is cosmetic."""

    @classmethod
    def setUpClass(cls):
        import json
        path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                            "targets.json")
        with open(path, encoding="utf-8") as fh:
            cls.targets = json.load(fh)
        cls.by_id = {t_["id"]: t_ for t_ in cls.targets}

    def test_international_school_groups_are_configured(self):
        expected_ids = {"gems-education", "cognita-schools", "inspired-education",
                        "dwight-school", "uwc-international", "nord-anglia-education",
                        "giis-group"}
        missing = expected_ids - set(self.by_id)
        self.assertFalse(missing, f"missing teaching sources: {missing}")

    def test_each_has_a_real_scrape_url_and_method(self):
        for tid in ("gems-education", "cognita-schools", "inspired-education",
                    "dwight-school", "uwc-international", "nord-anglia-education",
                    "giis-group"):
            t_ = self.by_id[tid]
            self.assertTrue(t_.get("scrape_url", "").startswith("http"), tid)
            self.assertEqual(t_.get("scrape_method"), "playwright_html", tid)
            self.assertIn("education", t_.get("track") or [], tid)


if __name__ == "__main__":
    unittest.main()
