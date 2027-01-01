import unittest

import taxonomy


class ClaimsCollectionsTest(unittest.TestCase):
    def test_titles_land_in_finance_even_with_data_words_in_the_description(self):
        desc = "Work with data, dashboards and reports."
        for title, want in (("Claims Management Associate", "finance/insurance/claims"),
                            ("Insurance Claims Processor", "finance/insurance/claims"),
                            ("Credit & Collections Manager", "finance/credit_risk/collections"),
                            ("Collections Specialist", "finance/credit_risk/collections")):
            self.assertEqual(taxonomy.classify_category(title, desc), want, title)


if __name__ == "__main__":
    unittest.main()
