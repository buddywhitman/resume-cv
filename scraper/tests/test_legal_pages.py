"""Legal pages: every file under scraper/legal/ is live at its slug, the committed text matches
the source, and the old footer routes redirect.

Pure functions only: no server, no database. The freshness check re-runs the generator's
extraction on the source files, so editing legal/*.html without re-running
scripts/maintenance/build_legal_pages.py fails here, not in front of a user.
"""
import os
import re
import sys
import unittest

HERE =os.path.dirname(os.path.abspath(__file__))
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

    def test_every_robots_group_carries_the_full_rule_set(self):
        """A named User-agent group replaces `*` for that bot: a group that only says
        Allow would open /api/ and /admin to it."""
        groups = [g + "\n" for g in self.dashboard.ROBOTS_TXT.split("\n\n") if "User-agent" in g]
        self.assertGreaterEqual(len(groups), 2)
        for g in groups:
            for path in ("/api/", "/admin", "/go/", "/mcp", "/oauth/", "/profile"):
                self.assertIn(f"Disallow: {path}\n", g)
            for path in ("/blogs/", "/jobs/", "/connectors", "/support", "/llms.txt"):
                self.assertIn(f"Allow: {path}\n", g)

    def test_ai_search_crawlers_are_welcomed_by_name(self):
        for ua in ("GPTBot", "OAI-SearchBot", "ChatGPT-User", "ClaudeBot", "Claude-SearchBot",
                   "Claude-User", "PerplexityBot", "Google-Extended"):
            self.assertIn(f"User-agent: {ua}\n", self.dashboard.ROBOTS_TXT)

    def test_sitemap_and_llms_list_the_connector_pages_and_every_blog_post(self):
        llms = self.dashboard.llms_txt()
        for path in ("/connectors", "/support"):
            self.assertIn(f"{path}</loc>", self.dashboard.SITEMAP_XML)
            self.assertIn(path, llms)
        for slug in self.dashboard.BLOG_SLUGS:
            self.assertIn(f"/blogs/{slug}.md", llms)
            self.assertIn(f"/blogs/{slug}</loc>", self.dashboard.SITEMAP_XML)
        self.assertNotIn("{BLOG_LINES}", llms)
        self.assertNotIn("{TRIAL_LINE}", llms)

    def test_connector_pages_carry_structured_data(self):
        import json
        import re
        for which, kind in (("connectors", "SoftwareApplication"), ("support", "FAQPage")):
            page = self.dashboard.render_connector_page(which)
            blocks = [json.loads(b) for b in re.findall(
                r'<script type="application/ld\+json">(.*?)</script>', page, re.S)]
            self.assertIn(kind, [b["@type"] for b in blocks])
            self.assertIn('property="og:title"', page)
        faq = next(b for b in blocks if b["@type"] == "FAQPage")
        self.assertGreaterEqual(len(faq["mainEntity"]), 4)
        for q in faq["mainEntity"]:
            self.assertTrue(q["name"] and q["acceptedAnswer"]["text"])


class TestLegalLanguagePicker(unittest.TestCase):
    """The legal header's picker used to render empty and do nothing. It now lists the
    same languages as the home page and sends the visitor there in the chosen language.
    The names are copied from the template, so this fails if the two drift apart."""

    @classmethod
    def setUpClass(cls):
        import ast
        import re
        with open(os.path.join(SCRAPER_DIR, "dashboard.py"), encoding="utf-8") as f:
            cls.src = f.read()
        block = re.search(r"_LEGAL_LANGS = (\[.*?\])\n", cls.src, re.S).group(1)
        cls.langs = ast.literal_eval(block)
        with open(os.path.join(SCRAPER_DIR, "dashboard_template.html"), encoding="utf-8") as f:
            cls.template = f.read()

    def test_every_listed_language_is_in_the_home_page_dictionary(self):
        for code, name in self.langs:
            with self.subTest(code=code):
                self.assertIn(f'_name: "{name}"', self.template)

    def test_the_list_covers_every_home_page_language(self):
        names = set(re.findall(r'_name: "([^"]+)"', self.template))
        self.assertEqual(names, {name for _, name in self.langs})

    def test_the_legal_shell_loads_the_picker_script(self):
        self.assertIn("<script>{_LEGAL_LANG_JS}</script>", self.src)

    def test_choosing_a_language_saves_it_and_opens_the_home_page(self):
        self.assertIn('location.href="/"', self.src)
        self.assertIn('localStorage.setItem("guaq_lang"', self.src)
