"""HCLTech / Wipro SuccessFactors reads: a full walk of 6-14k postings needs a longer limit, and HCLTech
is read through its own India facet so the capped read is not an unordered slice of the world."""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
import scraper  # noqa: E402

T = {t["id"]: t for t in json.loads((Path(__file__).parent.parent / "targets.json").read_text(encoding="utf-8"))}


class T1(unittest.TestCase):
    def test_timeouts_cover_a_full_walk(self):
        self.assertGreaterEqual(scraper.target_timeout(T["hcltech"]), 1800)
        self.assertGreaterEqual(scraper.target_timeout(T["wipro"]), 1800)

    def test_hcltech_posts_the_india_facet(self):
        self.assertEqual(T["hcltech"]["facet_filters"], {"custCountryRegion": ["India"]})
        src = Path(scraper.__file__).read_text(encoding="utf-8")
        self.assertIn('"facetFilters": target["facet_filters"]', src)


if __name__ == "__main__":
    unittest.main()
