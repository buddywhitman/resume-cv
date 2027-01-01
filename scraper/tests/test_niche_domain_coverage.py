"""Mechanical/heavy-industrial, legal and healthcare employers reported as under-served.

Most of the large industrial names (Caterpillar, Cummins, Deere, Raytheon, Lockheed,
Parker Hannifin) were already configured - the actual complaint traces to two of them
being broken, not absent. Honeywell was pointed at a marketing homepage with
scrape_method=oracle_api (a URL shape the scraper cannot use at all); Baker McKenzie was
pointed at its own marketing page instead of its real Avature-hosted board.
"""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

ROOT = Path(__file__).parent.parent
TARGETS = {t["id"]: t for t in json.loads((ROOT / "targets.json").read_text(encoding="utf-8"))}


class TestHoneywellPointsAtARealOracleEndpoint(unittest.TestCase):
    def test_scrape_url_is_the_api_not_the_marketing_page(self):
        t = TARGETS["honeywell"]
        self.assertEqual(t["scrape_method"], "oracle_api")
        self.assertIn("oraclecloud.com", t["scrape_url"])
        self.assertIn("recruitingCEJobRequisitions", t["scrape_url"])
        self.assertIn("siteNumber=", t["scrape_url"])
        self.assertNotEqual(t["scrape_url"], "https://honeywell.com/careers")


class TestBakerMcKenzieUsesItsRealBoard(unittest.TestCase):
    def test_scrape_url_is_not_the_bare_marketing_page(self):
        t = TARGETS["bakermckenzie"]
        self.assertNotEqual(t["scrape_url"], "https://www.bakermckenzie.com/careers")
        self.assertIn("careers.bakermckenzie.com", t["scrape_url"])


class TestKnownMechLegalMedicalEmployersAreAllConfigured(unittest.TestCase):
    """Confirms the earlier finding that these were mostly already present - a future
    pass should check health/repair before assuming they need to be added again."""

    def test_major_industrial_employers_exist(self):
        for tid in ("caterpillar", "cummins", "deere", "honeywell", "raytheon",
                    "lockheed", "parker-hannifin"):
            self.assertIn(tid, TARGETS, tid)



class TestHospitalityDoesNotSwallowUnrelatedRoles(unittest.TestCase):
    """`retail`, `store` and `guest` sat as bare tokens on the hospitality root and pulled
    in roles with nothing to do with it. Measured on the live index before this fix:
    "RETAIL RISK ASSOCIATE I" at BBVA (a bank), "Senior Manager, Commerce & Retail Media"
    at Dentsu (advertising) and a "Windows Systems Administrator" at BAE were all filed
    under `hospitality`. Same rule this taxonomy already applies to short ambiguous
    acronyms: a token that is ordinary English elsewhere must stay glued to a word that
    only occurs in this context."""

    def _cat(self, title):
        import taxonomy
        return taxonomy.classify_category(title, "") or ""

    def test_bank_advertising_and_it_roles_are_not_hospitality(self):
        for title in ("RETAIL RISK ASSOCIATE I",
                      "Senior Manager, Commerce & Retail Media",
                      "Windows Systems Administrator"):
            self.assertFalse(self._cat(title).startswith("hospitality"),
                             f"{title!r} classified as {self._cat(title)!r}")

    def test_real_hospitality_roles_still_classify(self):
        """The fix must not cost the vertical its actual coverage."""
        for title, expected in (("Head Chef", "hospitality/fnb/chefs"),
                                ("F&B Service Attendant", "hospitality/fnb/servers"),
                                ("Store Manager", "hospitality/retail_ops/store_mgmt"),
                                ("Visual Merchandiser", "hospitality/retail_ops/merchandising"),
                                ("Guest Relations Executive", "hospitality/hotel_ops/guest_relations")):
            self.assertEqual(self._cat(title), expected, title)


class TestMechanicalEngineeringHasItsOwnCategory(unittest.TestCase):
    """Checked while investigating "barely any roles for mech": the node does exist at
    engineering/core_eng/mechanical and carries 1,838 live roles (9,031 across core_eng),
    so the complaint is not a missing category."""

    def test_the_path_exists(self):
        import taxonomy
        self.assertIn("engineering/core_eng/mechanical", taxonomy.CATEGORY_INDEX)

    def test_its_siblings_cover_the_other_core_disciplines(self):
        import taxonomy
        for path in ("engineering/core_eng/civil", "engineering/core_eng/chemical",
                     "engineering/core_eng/aerospace", "engineering/core_eng/automotive",
                     "engineering/core_eng/industrial", "engineering/core_eng/biomedical_eng"):
            self.assertIn(path, taxonomy.CATEGORY_INDEX, path)


class TestAnUnknownCategoryFilterIsVisible(unittest.TestCase):
    """A saved preference naming a category a later taxonomy edit renamed would silently
    widen the feed to the entire index while the user believes it is filtered - the
    inverse of the starvation bug, and just as dishonest. It stays wide (an empty feed
    with no explanation is worse) but now says so in the log."""

    def test_it_logs_rather_than_widening_in_silence(self):
        src = (ROOT / "dashboard.py").read_text(encoding="utf-8")
        i = src.index("def category_prefix_conditions")
        block = src[i:i + 2400]
        self.assertIn("log.warning", block)
        self.assertIn("NOT category-filtered", block)

if __name__ == "__main__":
    unittest.main()
