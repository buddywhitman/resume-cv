"""/intel: enterprise header, live day counts, and the root page's links to it."""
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

    def test_intel_header_is_the_global_header_plus_a_section_subnav(self):
        # Design brief P1: one header across the public site; hiring-intel pages mark
        # "For organisations" current and add their own section row.
        h = b.header_html('<a class="logo" href="/">E</a>', active="orgs", subnav=b.subnav_html("/intel"))
        self.assertIn('data-entry="seekers"', h)
        self.assertIn('data-entry="orgs" aria-current="page"', h)
        sub = h[h.index('<nav class="b-sub"'):]
        for slug in b.AUDIENCES:
            self.assertIn(f'href="/intel/{slug}"', sub)
        self.assertIn('<a href="/intel" aria-current="page">Overview</a>', sub)
        self.assertIn('id="bBurger"', h)

    def test_site_header_has_both_entry_points_and_no_subnav(self):
        h = b.header_html('<a class="logo" href="/">E</a>')
        self.assertIn(">For job seekers<", h)
        self.assertIn(">For organisations<", h)
        self.assertNotIn('class="b-sub"', h)
        self.assertNotIn('aria-current', h)

    def test_skill_categories_cover_more_than_data_platforms(self):
        body = b.page("https://x")[2]
        for title, _, tools in b.VENDOR_CATEGORIES:
            self.assertTrue(tools)
            self.assertIn(title, body)
        self.assertGreaterEqual(len(b.VENDOR_CATEGORIES), 8)


class RootLinks(unittest.TestCase):
    def test_hiring_intel_entry_points_go_to_the_b2b_page(self):
        self.assertNotIn('href="#enterprise"', TPL)
        self.assertIn('<a href="/intel" class="n n-entry" data-entry="orgs" data-i18n="nav_orgs">For organisations</a>', TPL)
        # The phone menu no longer repeats it as a button beside sign-up (owner, 2026-12-15);
        # the footer still links it.
        self.assertNotIn('<a href="/intel" class="btn" data-i18n="nav_orgs">For organisations</a>', TPL)
        self.assertIn('<a href="/intel" data-i18n="nav_orgs">For organisations</a>', TPL)


if __name__ == "__main__":
    unittest.main()
