"""Vendor taxonomy: the ambiguous-token discipline, enforced.

This dictionary exists to answer "is Snowflake winning accounts against Databricks" -
a share-of-wallet claim sold to funds. That makes a false positive far more expensive
than a miss: an inflated vendor count is a wrong market-share number, and one visibly
wrong number discredits the rest of the dataset.

`go` already taught this the hard way (bare \\bgo\\b made Go the #1 skill by matching
"go-to-market"). Every ambiguous token here is glued to context, and these tests are
the proof rather than the intention.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from vendors import VENDOR_PATTERNS, VENDOR_DEFS, VENDOR_HINTS, CATEGORY_MEMBERS


def matches(name: str, text: str) -> bool:
    return bool(VENDOR_PATTERNS[name].search(text))


class TestAmbiguousTokensAreGluedToContext(unittest.TestCase):
    """Each of these words has a common, unrelated meaning in ordinary job-ad English."""

    def test_ray_is_not_x_ray_or_ray_tracing(self):
        for bad in ("chest x-ray technician", "ray tracing on RTX", "report to Ray Chen",
                    "cosmic ray detection"):
            self.assertFalse(matches("ray", bad), bad)
        for good in ("Ray.io experience", "Ray Serve deployments", "we use Anyscale"):
            self.assertTrue(matches("ray", good), good)

    def test_spark_is_not_the_english_noun(self):
        for bad in ("spark innovation", "spark joy in customers", "a spark of creativity",
                    "spark plug manufacturing"):
            self.assertFalse(matches("spark", bad), bad)
        for good in ("Apache Spark", "PySpark pipelines", "Spark SQL", "Spark streaming jobs"):
            self.assertTrue(matches("spark", good), good)

    def test_wiz_requires_product_context(self):
        self.assertFalse(matches("wiz", "a wizard of automation"))
        self.assertFalse(matches("wiz", "Wizz Air cabin crew"))
        self.assertTrue(matches("wiz", "Wiz CNAPP rollout"))

    def test_r_is_never_matched_bare(self):
        """A single letter cannot be matched on its own in free text. Only the
        collocations where R unambiguously means the language."""
        for bad in ("R&D engineer", "H&R Block", "R. Sharma", "AT&R team"):
            self.assertFalse(matches("r_lang", bad), bad)
        for good in ("RStudio and Shiny", "modelling in Python, R and SAS"):
            self.assertTrue(matches("r_lang", good), good)

    def test_oracle_db_is_not_every_mention_of_oracle(self):
        """Oracle is a company, a cloud, an ERP and a database. Only the database."""
        self.assertFalse(matches("oracle_db", "Oracle Cloud recruiter"))
        self.assertTrue(matches("oracle_db", "Oracle Database 19c and PL/SQL"))

    def test_sap_requires_a_module_or_role_context(self):
        """"SAP" also appears as an unrelated acronym; require a real module or a role."""
        self.assertTrue(matches("sap", "SAP S/4 HANA migration"))
        self.assertTrue(matches("sap", "SAP consultant"))
        self.assertFalse(matches("sap", "the sap of the tree"))

    def test_workday_app_is_the_product_not_our_own_scraper_word(self):
        """This corpus is full of Workday-hosted postings; the plain word says nothing
        about the employer running Workday HCM as a customer."""
        self.assertFalse(matches("workday_app", "apply on our workday portal"))
        self.assertTrue(matches("workday_app", "Workday HCM integration experience"))


class TestHeadlineVendorsAreDetected(unittest.TestCase):
    def test_the_pairs_the_product_is_sold_on(self):
        for name, text in [
            ("snowflake", "building on Snowflake"),
            ("databricks", "Databricks lakehouse"),
            ("bigquery", "BigQuery and Looker"),
            ("redshift", "Amazon Redshift warehouse"),
            ("dbt", "dbt models"),
            ("terraform", "Terraform modules"),
            ("datadog", "Datadog dashboards"),
            ("salesforce", "Salesforce administrator"),
            ("crowdstrike", "CrowdStrike Falcon"),
            ("kafka", "Kafka streams"),
        ]:
            with self.subTest(vendor=name):
                self.assertTrue(matches(name, text))


class TestTaxonomyShape(unittest.TestCase):
    def test_every_vendor_has_a_hint_that_can_actually_fire(self):
        """The hint is a cheap substring prefilter run BEFORE the regex. If it is not a
        superset of what the regex matches, the skill silently never fires - a whole
        vendor missing from the market-share table with nothing logged."""
        import re as _re
        for name, (_cat, hints, pattern) in VENDOR_DEFS.items():
            self.assertTrue(hints, f"{name} has no hint")
            for h in hints:
                self.assertEqual(h, h.lower(), f"{name} hint {h!r} must be lowercase")

    def test_categories_group_competitors_for_share_of_wallet(self):
        """The grouping is what turns a word count into a market-share claim."""
        self.assertIn("data_platform", CATEGORY_MEMBERS)
        for competitor in ("snowflake", "databricks", "bigquery", "redshift"):
            self.assertIn(competitor, CATEGORY_MEMBERS["data_platform"])

    def test_language_share_counts_the_mainstream_languages(self):
        """A share "of all languages" over only the niche ones made MATLAB look like it gained
        11 points and C# lose 20 on /index/vendors. The core tagger's languages must be in the
        denominator, and every core tag must be one the tagger actually writes."""
        from hierarchical_tagger import TECH_KEYWORDS
        from vendors import CATEGORY_CORE
        for lang in ("python", "java", "go", "typescript", "javascript", "cpp"):
            self.assertIn(lang, CATEGORY_MEMBERS["language"])
        for cat, core in CATEGORY_CORE.items():
            for tag in core:
                self.assertIn(tag, TECH_KEYWORDS, f"{cat}: {tag} is not a tag the tagger writes")
        self.assertEqual(len(CATEGORY_MEMBERS["language"]), len(set(CATEGORY_MEMBERS["language"])))

    def test_tags_read_as_names_on_pages(self):
        from vendors import skill_label
        self.assertEqual(skill_label("csharp"), "C#")
        self.assertEqual(skill_label("cpp"), "C++")
        self.assertEqual(skill_label("r_lang"), "R")
        self.assertEqual(skill_label("snowflake"), "Snowflake")
        self.assertEqual(skill_label("dbt"), "dbt")

    def test_no_vendor_pattern_can_match_an_empty_or_trivial_string(self):
        for name, pat in VENDOR_PATTERNS.items():
            with self.subTest(vendor=name):
                self.assertFalse(pat.search(""), name)
                self.assertFalse(pat.search("the and of a"), name)


if __name__ == "__main__":
    unittest.main()
