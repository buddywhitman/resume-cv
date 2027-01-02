"""The search box: every term must match, in any field, under any of its spellings."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import feed_search as fs  # noqa: E402


class CompanyNames(unittest.TestCase):
    def setUp(self):
        self.idx = fs.CompanyIndex(["JPMorgan Chase & Co.", "Jpmc", "JPMorganChase",
                                    "Tata Consultancy Services", "Bank of America",
                                    "Bank of Ireland", "Google", "Infosys"])

    def test_every_way_of_naming_one_employer_finds_all_its_names(self):
        want = ["JPMorgan Chase & Co.", "JPMorganChase", "Jpmc"]
        for q in ("jpmc", "jp morgan", "JPMorgan", "jpmorgan chase", "JPMorganChase"):
            self.assertEqual(self.idx.find(q), want, q)

    def test_acronyms_and_known_aliases(self):
        self.assertEqual(self.idx.find("tcs"), ["Tata Consultancy Services"])
        self.assertEqual(self.idx.find("bofa"), ["Bank of America"])
        self.assertNotIn("Bank of Ireland", self.idx.find("bank of america"))


class Terms(unittest.TestCase):
    def setUp(self):
        self.idx = fs.CompanyIndex(["JPMorgan Chase & Co."])

    def test_longest_known_phrase_first_and_stop_words_dropped(self):
        self.assertEqual(fs.terms("swe jobs in bangalore", self.idx), ["swe", "bangalore"])
        self.assertEqual(fs.terms("jp morgan software engineer", self.idx), ["jp morgan", "software engineer"])
        self.assertEqual(fs.terms("new grad remote", self.idx), ["new grad", "remote"])
        self.assertEqual(fs.terms("Zürich", self.idx), ["zurich"])

    def test_spellings_reach_title_city_category_and_columns(self):
        sql, ps = fs.search_sql("swe bangalore", self.idx, {"bangalore": ["bangalore", "bengaluru"]})
        self.assertEqual(sql.count("%s"), len(ps))
        self.assertIn("%software engineer%", ps)
        self.assertIn("%bengaluru%", ps)
        self.assertTrue(any(isinstance(p, list) and "engineering/software" in p for p in ps))
        sql, ps = fs.search_sql("part time remote", self.idx)
        self.assertIn("employment_type", sql)
        self.assertIn("work_arrangement", sql)

    def test_short_words_match_whole_words_only(self):
        _, ps = fs.search_sql("swe", self.idx)
        self.assertTrue(any(isinstance(p, str) and p.startswith("(^|[^a-z0-9])swe") for p in ps))

    def test_an_employer_name_typed_with_spaces_is_one_phrase(self):
        ix = fs.CompanyIndex(["JPMorganChase", "Goldman Sachs", "Zebra"])
        self.assertTrue(ix.starts("goldmansachs") and ix.starts("zeb"))
        self.assertFalse(ix.starts("goldmansachsx") or ix.starts("zz") or fs.CompanyIndex([]).starts("a"))
        self.assertEqual(fs.terms("goldman sachs teller", ix), ["goldman sachs", "teller"])

    def test_nothing_to_search(self):
        self.assertEqual(fs.search_sql("   ", self.idx), ("", []))
        self.assertEqual(fs.search_sql("jobs in the", self.idx), ("", []))


if __name__ == "__main__":
    unittest.main()
