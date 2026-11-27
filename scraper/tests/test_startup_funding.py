"""Funding stage for private employers: data file shape and entities wiring."""
import json
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import entities as E  # noqa: E402

FILE = HERE.parent / "data" / "startup_funding.json"
BUILD = HERE.parent / "scripts" / "audits" / "ticker_registry" / "build_funding.py"


class StartupFunding(unittest.TestCase):
    def test_file_rows_are_verified_private_employers(self):
        doc = json.loads(FILE.read_text(encoding="utf-8"))
        self.assertTrue(doc["source"] and doc["as_of"])
        for key, row in doc["companies"].items():
            self.assertEqual(key, row["name"].strip().lower())       # raw name, not normalize()
            self.assertIn(row["funding_stage"], E.FUNDING_STAGES)
            self.assertIsNone(E.resolve(row["name"])["ticker"], row["name"])
            self.assertNotIn("/", row["domain"])

    def test_entities_loads_it(self):
        self.assertEqual(len(E.FUNDING), len(json.loads(FILE.read_text(encoding="utf-8"))["companies"]))

    def test_matcher_selfcheck(self):
        r = subprocess.run([sys.executable, str(BUILD), "--selfcheck"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)


if __name__ == "__main__":
    unittest.main()
