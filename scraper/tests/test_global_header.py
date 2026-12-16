"""One public header (design brief P1).

Job pages, blog, docs links, legal and connectors used one header; hiring-intel pages used
another with ten different links. Every public page outside the app now wears the same
header: two entry points ("For job seekers", "For organisations"), the job-seeker
sections, Sign in, and a menu button on narrow screens. Before this the site pages had no
navigation at all on a phone (their links were hidden and they had no menu button).
Hiring-intel pages mark "For organisations" current and add a section sub-nav.
"""
import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("SKIP_DB_POOL", "1")
sys.path.insert(0, str(Path(__file__).parent.parent))
import b2b_pages  # noqa: E402
import dashboard as d  # noqa: E402


class GlobalHeader(unittest.TestCase):
    def test_site_pages_use_the_shared_header_with_a_menu_button(self):
        h = d._SITE_HEADER
        self.assertIn('id="bHdr"', h)
        self.assertIn('id="bBurger"', h)
        self.assertIn(">For job seekers<", h)
        self.assertIn(">For organisations<", h)
        self.assertIn('id="legalThemeBtn"', h)
        self.assertNotIn('class="b-sub"', h)

    def test_header_css_ships_with_every_site_page(self):
        self.assertIn(b2b_pages.HEADER_CSS, d._SITE_CSS)
        self.assertNotIn(".b-hdr .hamburger-btn{display:none}", b2b_pages.PAGE_CSS.replace(b2b_pages.HEADER_CSS, ""))

    def test_intel_pages_add_the_section_subnav_and_mark_their_entry(self):
        h = d._b2b_header("/intel/investors")
        self.assertIn('data-entry="orgs" aria-current="page"', h)
        self.assertIn('<a href="/intel/investors" aria-current="page">Investors</a>', h)
        self.assertIn('href="/employers"', h)

    def test_menu_offset_does_not_feed_back_into_the_row_height(self):
        js = b2b_pages.HEADER_JS
        self.assertNotIn("h.parentNode.getBoundingClientRect", js)
        self.assertIn('if(open) root.setProperty("--top-h",h.getBoundingClientRect().bottom+"px"); else root.removeProperty("--top-h");', js)

    def test_landing_header_has_the_same_entry_points(self):
        tpl = (Path(d.__file__).parent / "dashboard_template.html").read_text(encoding="utf-8")
        nav = tpl[tpl.index('<nav class="links" id="landingLinks">'):]
        nav = nav[:nav.index("</nav>")]
        self.assertIn('data-entry="seekers" data-i18n="nav_seekers">For job seekers</a>', nav)
        self.assertIn('data-entry="orgs" data-i18n="nav_orgs">For organisations</a>', nav)
        for lang in ("en", "fr", "de", "es", "ja", "ar", "pl"):
            self.assertIn("nav_orgs:", tpl[tpl.index("  %s: {" % lang):])


if __name__ == "__main__":
    unittest.main()


class SiteCssIsOneCachedFile(unittest.TestCase):
    """Every marketing page used to inline ~200 KB of the same CSS before its <h1>; crawlers
    read the first bytes of a page, so it now ships once as a content-hashed stylesheet."""

    def test_pages_link_the_hashed_stylesheet(self):
        import dashboard as d
        self.assertRegex(d._SITE_CSS_HREF, r"^/assets/site-[0-9a-f]{12}\.css$")
        page = d._hub_shell({"title": "t", "canonical": "https://x/t", "description": "d",
                             "jsonld": [], "body": "<h1>t</h1>"})
        self.assertIn(d.SITE_CSS_TAG, page)
        self.assertNotIn(d._SITE_CSS[:2000], page)
        self.assertLess(page.index("<h1>"), 20000)

    def test_stylesheet_is_served_gzipped(self):
        import gzip
        import dashboard as d
        self.assertEqual(gzip.decompress(d._SITE_CSS_GZ), d._SITE_CSS_BYTES)
        self.assertLess(len(d._SITE_CSS_GZ), len(d._SITE_CSS_BYTES) // 3)
        src = open(d.__file__, encoding="utf-8").read()
        i = src.index('path.startswith("/assets/site-")')
        self.assertIn('"Content-Encoding", "gzip"', src[i:i + 1200])
