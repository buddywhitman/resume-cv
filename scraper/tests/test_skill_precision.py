"""Skill precision: boilerplate-prone skills only survive in the fields that own them."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import taxonomy  # noqa: E402
import hierarchical_tagger  # noqa: E402


class FilterSkills(unittest.TestCase):
    def test_gated_skill_dropped_outside_its_field(self):
        kept = taxonomy.filter_skills(["python", "audit", "risk management"], "engineering/software", "Backend Engineer")
        self.assertIn("python", kept)
        self.assertNotIn("audit", kept)

    def test_gated_skill_kept_inside_its_field(self):
        roots = taxonomy.SKILL_ROOTS
        skill = next(iter(roots))
        root = next(iter(roots[skill]))
        self.assertIn(skill, taxonomy.filter_skills([skill], root + "/x", "Analyst"))

    def test_ungated_skills_are_untouched(self):
        self.assertEqual(taxonomy.filter_skills(["python", "sql"], "finance/banking", ""), ["python", "sql"])


class Csharp(unittest.TestCase):
    def test_csharp_matches_real_spellings(self):
        for text in ("C# developer", "asp.net core", ".NET Core services", "VB.NET"):
            self.assertTrue(vendors_has_csharp(text), text)

    def test_csharp_ignores_noise(self):
        for text in ("see me @c#tag", "the .network team"):
            self.assertFalse(vendors_has_csharp(text), text)


def vendors_has_csharp(text):
    return "csharp" in hierarchical_tagger.extract_skills(text.lower())


class Catalogue(unittest.TestCase):
    def test_geospatial_area_knows_the_new_terms(self):
        geo = next(items for aid, _l, items in taxonomy.SKILL_AREAS if aid == "geospatial")
        for s in ("Google Earth Engine", "InSAR", "LAStools", "Trimble Business Center"):
            self.assertIn(s, geo)

    def test_catalogue_has_no_duplicate_names_inside_an_area(self):
        for aid, _l, items in taxonomy.SKILL_AREAS:
            keys = [taxonomy._skill_norm(s) for s in items]
            self.assertEqual(len(keys), len(set(keys)), aid)


if __name__ == "__main__":
    unittest.main()
