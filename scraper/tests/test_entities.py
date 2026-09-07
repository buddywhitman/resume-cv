"""Entity resolution: the merges that must happen, and the ones that must never.

For an investment product a wrong merge is worse than no merge: it silently attributes
another company's hiring to your position, and nobody can audit it after the fact. So
this module is curated mappings plus mechanical, meaning-preserving normalisation — no
fuzzy matching, no shared-prefix rollup, no edit distance — and these tests exist to keep
it that way.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import entities as E

ROOT = Path(__file__).parent.parent


class TestVariantsCollapse(unittest.TestCase):
    def test_case_legal_form_and_region_variants_are_one_issuer(self):
        for variants, ticker in [
            (["NVIDIA", "NVIDIA Corporation", "NVIDIA AI"], "NVDA"),
            (["Micron", "Micron Technology", "Micron Technology India"], "MU"),
            (["Accenture", "Accenture services Pvt Ltd", "Accenture in India"], "ACN"),
            (["Cisco", "Cisco (Silicon One)"], "CSCO"),
            (["Applied Materials", "Applied Materials India"], "AMAT"),
        ]:
            resolved = {E.resolve(v)["ticker"] for v in variants}
            self.assertEqual(resolved, {ticker}, variants)

    def test_business_unit_is_kept_not_discarded(self):
        """'Cisco (Silicon One)' says which part of Cisco is hiring — that is exactly the
        granularity a sector analyst wants, so it is preserved rather than thrown away."""
        r = E.resolve("Cisco (Silicon One)")
        self.assertEqual(r["ticker"], "CSCO")
        self.assertEqual(r["business_unit"], "Silicon One")

    def test_rollup_key_groups_by_issuer_not_by_string(self):
        self.assertEqual(E.rollup_key("NVIDIA AI"), E.rollup_key("NVIDIA Corporation"))


class TestNeverMerge(unittest.TestCase):
    """Every pair here is one that similarity matching gets wrong."""

    def test_separately_listed_spinoffs_stay_separate(self):
        """THE most important case. GE Aerospace, GE HealthCare and GE Vernova share a
        name, a history and a stem, and are three different issuers. Folding GEHC into GE
        would attribute another company's hiring to a GE position."""
        tickers = {E.resolve(n)["ticker"]
                   for n in ("GE Aerospace", "GE HealthCare", "GE Vernova")}
        self.assertEqual(tickers, {"GE", "GEHC", "GEV"})

    def test_companies_sharing_a_prefix_are_not_merged(self):
        self.assertNotEqual(E.resolve("Bank of America")["canonical"],
                            E.resolve("Bank of Ireland")["canonical"])
        self.assertNotEqual(E.resolve("Applied Materials")["canonical"],
                            E.resolve("Applied Intuition")["canonical"])

    def test_a_country_inside_a_name_is_not_stripped_as_a_region(self):
        """Regression, and it shipped: the region rule turned 'Bank of Ireland' into
        'bank of'. A grammatical connector before the country means the country is the
        subject, not a suffix."""
        self.assertEqual(E.normalize("Bank of Ireland"), "bank of ireland")
        self.assertEqual(E.normalize("University of Texas at Austin"),
                         "university of texas at austin")
        # ...while a genuine regional arm still collapses.
        self.assertEqual(E.normalize("Broadcom India"), "broadcom")

    def test_unknown_companies_are_left_unresolved_rather_than_guessed(self):
        r = E.resolve("Some Startup Nobody Has Heard Of")
        self.assertIsNone(r["ticker"])
        self.assertEqual(r["method"], "normalized_only")

    def test_method_distinguishes_curated_from_merely_tidied(self):
        """A consumer must be able to tell an identification it can trade on from a string
        we only cleaned up."""
        self.assertIn(E.resolve("NVIDIA Corporation")["method"], ("registry", "alias"))
        self.assertEqual(E.resolve("Wibble Widgets")["method"], "normalized_only")


class TestNoFuzzyMatching(unittest.TestCase):
    def test_the_module_does_not_import_a_similarity_library(self):
        """rapidfuzz is already a dependency and is correct for skills; using it here
        would merge Bank of America into Bank of Ireland."""
        src = (ROOT / "entities.py").read_text(encoding="utf-8")
        for banned in ("rapidfuzz", "difflib", "levenshtein", "SequenceMatcher"):
            self.assertNotIn(banned, src, f"entity resolution must not use {banned}")

    def test_source_has_no_control_characters(self):
        """A \\b written through a shell heredoc becomes a literal 0x08: the file parses,
        the regex compiles, and the lookbehind silently never fires. That is exactly how
        the region rule broke here — and CLAUDE.md records the same trap in scraper.py and
        hierarchical_tagger.py. tests/test_source_integrity.py enforces this repo-wide;
        this is a local guard on the file it actually bit."""
        raw = (ROOT / "entities.py").read_bytes()
        for bad in (b"\x08", b"\x0b", b"\x0c", b"\x00"):
            self.assertNotIn(bad, raw, f"control byte {bad!r} in entities.py")


class TestCuratedDataShape(unittest.TestCase):
    def test_aliases_point_at_real_registry_entries(self):
        """An alias to a canonical name that does not exist resolves to no ticker and
        looks like a coverage gap rather than the typo it is."""
        for alias, canonical in E.ALIASES.items():
            self.assertIn(canonical, E.ENTITIES,
                          f"alias {alias!r} -> {canonical!r} which is not in ENTITIES")

    def test_registry_keys_are_already_normalised(self):
        """Lookup happens on normalize(name); a key that is not itself normalised can
        never be hit."""
        for name in E.ENTITIES:
            self.assertEqual(name, name.lower().strip(), name)

    def test_parents_exist_and_are_not_self_referential(self):
        for name, (_t, _e, _c, parent) in E.ENTITIES.items():
            if parent:
                self.assertIn(parent, E.ENTITIES, f"{name} -> unknown parent {parent}")
                self.assertNotEqual(parent, name)

    def test_private_companies_are_recorded_without_a_ticker(self):
        """Databricks, SpaceX and Anduril are major employers in this corpus. Recording
        them with ticker=None is a real answer — it says 'identified, not listed' rather
        than leaving them indistinguishable from an unresolved string."""
        for private in ("databricks", "spacex", "anduril"):
            self.assertIn(private, E.ENTITIES)
            self.assertIsNone(E.ENTITIES[private][0])
            self.assertEqual(E.ENTITIES[private][1], "PRIVATE")


if __name__ == "__main__":
    unittest.main()
