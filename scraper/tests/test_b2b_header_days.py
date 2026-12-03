"""/hiring-intelligence: enterprise header, live day counts, and the root page's links to it."""
import datetime
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
import b2b_pages as b

ROOT = Path(__file__).parent.parent
TPL = (ROOT / "dashboard_template.html").read_text(encoding="utf-8")


class Pages(unittest.TestCase):
    def pages(self):
        yield b.page("https://x")
        for s in b.AUDIENCES:
            yield b.audience_page(s, "https://x")

    def test_no_placeholder_survives_anywhere(self):
        for _, desc, body, ld in self.pages():
            for text in (desc, body, str(ld), b.llms_section("https://x")):
                self.assertNotIn("{DAYS}", text)
                self.assertNotIn("{TODAY}", text)

    def test_day_counts_are_updated_in_the_browser(self):
        for _, _, body, _ in self.pages():
            self.assertIn("data-pdays", body)
            self.assertIn(b.DAYS_JS, body)

    def test_day_count_grows_with_the_date(self):
        asof = datetime.date.fromisoformat(b.FACTS["as_of"])
        self.assertEqual(b.panel_days_today(asof), b.FACTS["panel_days"])
        self.assertEqual(b.panel_days_today(asof + datetime.timedelta(days=9)), b.FACTS["panel_days"] + 9)

    def test_header_has_only_enterprise_links(self):
        h = b.header_html('<a class="logo" href="/">E</a>')
        for slug in b.AUDIENCES:
            self.assertIn(f'href="/hiring-intelligence/{slug}"', h)
        for consumer in ("#what", "#boards", "#refer", "Get paid", "Job boards"):
            self.assertNotIn(consumer, h)
        self.assertIn('id="bBurger"', h)

    def test_skill_categories_cover_more_than_data_platforms(self):
        body = b.page("https://x")[2]
        for title, _, tools in b.VENDOR_CATEGORIES:
            self.assertTrue(tools)
            self.assertIn(title, body)
        self.assertGreaterEqual(len(b.VENDOR_CATEGORIES), 8)


class RootLinks(unittest.TestCase):
    def test_hiring_intel_entry_points_go_to_the_b2b_page(self):
        self.assertNotIn('href="#enterprise"', TPL)
        self.assertGreaterEqual(TPL.count('href="/hiring-intelligence" class="n" data-i18n="for_enterprise"'), 1)
        self.assertIn('<a href="/hiring-intelligence" class="btn" data-i18n="for_enterprise">', TPL)


if __name__ == "__main__":
    unittest.main()
