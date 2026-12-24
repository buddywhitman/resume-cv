import unittest

import taxonomy
from evidence import confidence


class Confidence(unittest.TestCase):
    def test_candidates_start_with_the_stored_tag(self):
        for title in ("Senior Backend Engineer, Payments", "Registered Nurse", "Marketing Manager"):
            top = taxonomy.category_candidates(title, "", k=3)
            self.assertTrue(top)
            self.assertEqual(top[0][0], taxonomy._classify_category(title, ""))

    def test_scores_descend(self):
        top = taxonomy.category_candidates("Data Engineer, ML Platform", "", k=5)
        scores = [s for _, s in top]
        self.assertEqual(scores, sorted(scores, reverse=True))

    def test_title_basis_and_margin(self):
        c = confidence.category_confidence("Senior Backend Engineer", "partner with marketing and sales teams")
        self.assertEqual(c["basis"], "title")
        self.assertGreaterEqual(c["margin"], 0)
        self.assertEqual(c["top"][0][0], taxonomy._classify_category("Senior Backend Engineer", "partner with marketing and sales teams"))

    def test_nothing_matched(self):
        self.assertEqual(confidence.category_confidence("zzqx", "")["top"], [])

    def test_a_parent_is_not_a_rival(self):
        c = confidence.category_confidence("Backend Engineer", "")
        best = c["top"][0][0]
        self.assertGreater(c["margin"], 0)
        self.assertTrue(best)


if __name__ == "__main__":
    unittest.main()
