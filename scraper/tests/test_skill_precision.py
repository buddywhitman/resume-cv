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


class GeospatialTitles(unittest.TestCase):
    TITLES = ["Agricultural GIS Analyst", "Precision Agriculture Specialist", "Remote Sensing Analyst",
              "Urban GIS Analyst", "Spatial Planner", "Infrastructure Mapping Specialist",
              "Environmental GIS Analyst", "Conservation Mapping Specialist", "Natural Resource Analyst",
              "Earth Observation Analyst", "Remote Sensing Specialist", "Geospatial Data Analyst",
              "Utility GIS Analyst", "Asset Mapping Specialist", "Network GIS Analyst",
              "Geospatial Python Developer", "Spatial Data Engineer", "GIS Application Developer",
              "Hydrological GIS Analyst", "Watershed Analyst", "Flood Risk Mapping Specialist"]

    def test_every_listed_title_is_geospatial(self):
        for t in self.TITLES:
            self.assertEqual(taxonomy.classify_category(t, ""), "engineering/core_eng/geospatial", t)

    def test_neighbours_stay_out(self):
        self.assertNotEqual(taxonomy.classify_category("Urban Planner", ""), "engineering/core_eng/geospatial")
        self.assertNotEqual(taxonomy.classify_category("Cardiac Mapping Specialist", ""),
                            "engineering/core_eng/geospatial")


class TitleCountry(unittest.TestCase):
    def test_named_country_in_title(self):
        import scraper
        self.assertEqual(scraper.title_country_scope("Business Development Manager (USA)"), "us")
        self.assertEqual(scraper.title_country_scope("Sales Consultant - (Australia, home based)"), "au")
        for t in ("Data Engineer (Python)", "SDR (Senior)", "Sales Rep (Remote)", "Manager (UK) / (Ireland)"):
            self.assertEqual(scraper.title_country_scope(t), "", t)


class AiServingTools(unittest.TestCase):
    """The tools an AI infrastructure team names (issue #78), and the English and company words that look like them."""

    def got(self, text):
        return set(hierarchical_tagger.extract_skills(text.lower()))

    def test_named_tools_are_read(self):
        self.assertLessEqual({"vllm", "sglang", "tensorrt", "deepspeed", "megatron", "flashattention", "rocm", "slurm", "xla", "mlx", "jax"}, self.got(
            "Serve models with vLLM, SGLang or TensorRT-LLM; train with DeepSpeed and Megatron-LM on Slurm; FlashAttention, "
            "ROCm, JAX and XLA/MLIR; Apple MLX."))

    def test_look_alikes_are_not(self):
        self.assertFalse(self.got("Order part MLX-4021 from the XLA terminal; a flash of attention to detail.") & {"mlx", "xla", "flashattention"})

    def test_they_are_spelled_as_their_makers_do(self):
        import vendors
        self.assertEqual([vendors.skill_label(k) for k in ("vllm", "sglang", "rocm", "xla")], ["vLLM", "SGLang", "ROCm", "XLA"])


if __name__ == "__main__":
    unittest.main()
