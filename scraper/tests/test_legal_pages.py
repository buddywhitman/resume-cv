"""Legal pages: every file under scraper/legal/ is live at its slug, the committed text matches
the source, and the old footer routes redirect.

Pure functions only: no server, no database. The freshness check re-runs the generator's
extraction on the source files, so editing legal/*.html without re-running
scripts/maintenance/build_legal_pages.py fails here, not in front of a user.
"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRAPER_DIR = os.path.dirname(HERE)
sys.path.insert(0, SCRAPER_DIR)
sys.path.insert(0, os.path.join(SCRAPER_DIR, "scripts", "maintenance"))

import legal_pages  # noqa: E402
from build_legal_pages import extract  # noqa: E402

LEGAL_DIR = os.path.join(SCRAPER_DIR, "legal")
SOURCES = sorted(f[:-5] for f in os.listdir(LEGAL_DIR) if f.endswith(".html"))


class SlugsAndFreshness(unittest.TestCase):
    def test_every_source_file_has_a_page(self):
        self.assertEqual(sorted(legal_pages.LEGAL_PAGES), SOURCES)

    def test_committed_text_matches_source(self):
        # A failure here means legal/*.html changed but legal_pages.py was not regenerated.
        for slug in SOURCES:
            with self.subTest(slug=slug):
                fresh = extract(os.path.join(LEGAL_DIR, slug + ".html"))
                self.assertEqual(legal_pages.LEGAL_PAGES[slug]["blocks"], fresh)

    def test_no_markup_or_css_leaks_into_text(self):
        for slug, page in legal_pages.LEGAL_PAGES.items():
            for kind, text in page["blocks"]:
                with self.subTest(slug=slug):
                    self.assertNotIn("data-custom-class", text)
                    self.assertNotIn("font-family", text)
                    self.assertNotIn("<", text)


class Rendering(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import dashboard  # noqa: E402  (imports the app, which needs no database to render)
        cls.dashboard = dashboard

    def test_each_page_renders_in_the_site_shell(self):
        for slug in legal_pages.LEGAL_PAGES:
            with self.subTest(slug=slug):
                html = self.dashboard.render_legal_page(slug)
                self.assertIn('lang="en"', html)
                self.assertIn('class="legal-skip"', html)    # keyboard: skip link first
                self.assertIn('class="site-header"', html)   # the landing page's own header
                self.assertIn("<footer>", html)              # and footer
                self.assertIn('href="/eula"', html)          # every legal slug is in the footer
                self.assertIn('href="/#what"', html)         # landing anchors point home from here
                self.assertIn("guaq.theme", html)            # dark mode shares the docs key
                self.assertNotIn("noindex", html)            # legal pages are indexable
                self.assertNotIn("<style>\n[data-custom", html)  # source CSS never copied

    def test_rendered_text_is_the_source_text(self):
        for slug, page in legal_pages.LEGAL_PAGES.items():
            with self.subTest(slug=slug):
                html = self.dashboard.render_legal_page(slug)
                body_text = next(t for k, t in page["blocks"] if k in ("p", "li", "h2", "h3"))
                self.assertIn(self.dashboard._esc(body_text)[:60], html)

    def test_text_is_escaped(self):
        page = legal_pages.LEGAL_PAGES[SOURCES[0]]
        original = page["blocks"]
        try:
            page["blocks"] = original + [("p", "<script>alert(1)</script>")]
            html = self.dashboard.render_legal_page(SOURCES[0])
            self.assertNotIn("<script>alert(1)</script>", html)
            self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", html)
        finally:
            page["blocks"] = original

    def test_old_footer_routes_redirect_to_new_slugs(self):
        mapping = self.dashboard.LEGAL_REDIRECTS
        self.assertEqual(mapping, {"/tos": "/terms-of-service", "/privacy": "/privacy-policy",
                                   "/refund": "/refund-policy"})
        for target in mapping.values():
            self.assertIn(target.lstrip("/"), legal_pages.LEGAL_PAGES)

    def test_footer_links_point_at_live_slugs(self):
        with open(os.path.join(SCRAPER_DIR, "dashboard_template.html"), encoding="utf-8") as f:
            src = f.read()
        for href in ("/terms-of-service", "/privacy-policy", "/refund-policy"):
            self.assertIn(f'href="{href}"', src)
        self.assertNotIn('href="/tos"', src)


if __name__ == "__main__":
    unittest.main()


class CrawlerFiles(unittest.TestCase):
    """robots.txt, sitemap and llms.txt must name the same legal pages the site serves."""

    @classmethod
    def setUpClass(cls):
        import dashboard
        cls.dashboard = dashboard

    def test_llms_txt_links_every_legal_slug(self):
        for slug in legal_pages.LEGAL_PAGES:
            self.assertIn(f"/{slug}", self.dashboard.LLMS_TXT, f"llms.txt misses /{slug}")

    def test_sitemap_lists_every_legal_slug(self):
        for slug in legal_pages.LEGAL_PAGES:
            self.assertIn(f"/{slug}</loc>", self.dashboard.SITEMAP_XML)

    def test_robots_keeps_webhooks_and_apis_out_of_crawls(self):
        for path in ("/api/", "/v1/", "/webhook/", "/api/webhooks/"):
            self.assertIn(f"Disallow: {path}", self.dashboard.ROBOTS_TXT)
        self.assertIn("Sitemap:", self.dashboard.ROBOTS_TXT)
