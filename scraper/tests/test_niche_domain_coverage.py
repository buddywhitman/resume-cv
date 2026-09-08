"""Mechanical/heavy-industrial, legal and healthcare employers reported as under-served.

Most of the large industrial names (Caterpillar, Cummins, Deere, Raytheon, Lockheed,
Parker Hannifin) were already configured — the actual complaint traces to two of them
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
    """Confirms the earlier finding that these were mostly already present — a future
    pass should check health/repair before assuming they need to be added again."""

    def test_major_industrial_employers_exist(self):
        for tid in ("caterpillar", "cummins", "deere", "honeywell", "raytheon",
                    "lockheed", "parker-hannifin"):
            self.assertIn(tid, TARGETS, tid)


if __name__ == "__main__":
    unittest.main()
