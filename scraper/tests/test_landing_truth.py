"""Design brief T2: the landing page makes no claim the system does not back.

Each phrase below was on the page and was false or unbacked: the scrape runs on a schedule
(not "the second they are posted" / "in real time"), coverage is a verified catalogue of ATS
boards (docs/mission.md: never sold as a crawler), job boards are labelled extras (not "every
job board"), and robots/terms compliance is not yet implemented (docs/compliance)."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILES = [ROOT / "dashboard_template.html", ROOT / "tests" / "js" / "i18n_core.js"]
BANNED = ["the second they are posted", "crawled on a loop", "on the crawl list", "in real time",
          "Every job board", "aren't posting there bro", "within their published terms",
          "Plus listings from the major job boards"]


class TestLandingTruth(unittest.TestCase):
    def test_banned_claims_are_gone(self):
        for f in FILES:
            text = f.read_text()
            for phrase in BANNED:
                self.assertNotIn(phrase, text, f"{f.name}: {phrase}")

    def test_every_language_got_the_rewrite(self):
        text = FILES[0].read_text()
        self.assertEqual(len(re.findall(r"^\s*card2_title: ", text, re.M)), 16)
        self.assertEqual(text.count('card2_title: "Every job board"'), 0)


if __name__ == "__main__":
    unittest.main()
