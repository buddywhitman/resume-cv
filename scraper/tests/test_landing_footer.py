"""The landing footer is a place to go next, not a dead end - and not the header's own
"Hiring Intelligence" / "Go to the platform" buttons repeated at the bottom of the page,
which is what it was before this file's assertions were rewritten: two CTAs with nothing
underneath to read. It is a real three-column footer now (Platform / Company / Connect),
industry-standard shape, with the legal links going to real routes.

Two things are easy to get wrong here and neither shows up in a screenshot: a link that
points at an anchor or a route nobody serves, and a label written in English on a page
that is translated into sixteen languages. Both are pinned below. Legal PAGE CONTENT
(the ToS/privacy/refund bodies themselves) ships English-only on purpose - see
legal_page_html's docstring in dashboard.py - but the footer LINK LABELS are cheap UI
chrome and stay translated like everything else on the page.

Static checks on the template for the usual reason: the landing markup is served by
dashboard.py, which connects to Postgres at import time.
"""
import os
import re
import unittest

_SCRAPER = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TPL = open(os.path.join(_SCRAPER, "dashboard_template.html"), encoding="utf-8").read()
DASH = open(os.path.join(_SCRAPER, "dashboard.py"), encoding="utf-8").read()

def _between(text, start, end):
    """Empty string rather than ValueError when the opening marker is gone: a footer
    that stopped being rendered has to fail one readable assertion below, not crash
    every test in the file at import time."""
    i = text.find(start)
    if i < 0:
        return ""
    j = text.find(end, i)
    return text[i:j if j > -1 else len(text)]


# The landing <footer>, which is the only one - the app shell and the org shell have none.
_FOOTER = _between(TPL, "\n  <footer>", "</footer>")
_COLS = _between(_FOOTER, '<div class="f-cols">', '<div class="f-base">')

# Every language block assigns the same keys, so a key present in all of them appears
# once per language. Counted rather than parsed: the blocks are JS object literals.
LANGS = len(re.findall(r"^\s+nav_what: ", TPL, re.M))


class TestTheFooterIsThreeColumnsNotTwoRepeatedHeaderButtons(unittest.TestCase):
    def test_the_old_header_ctas_are_gone_from_the_footer(self):
        """cta_primary ("Go to the platform") is the header's own sign-up button; a
        footer that still carries it is the dead-end bug this replaces."""
        self.assertNotIn('data-i18n="cta_primary"', _FOOTER)

    def test_three_columns_render(self):
        cols = re.findall(r'<div class="f-col">', _COLS)
        self.assertEqual(len(cols), 3)

    def test_each_column_has_a_heading_and_at_least_two_links(self):
        for heading_key in ("footer_col_platform", "footer_col_company", "footer_col_connect"):
            self.assertIn('data-i18n="%s"' % heading_key, _COLS)
        self.assertGreaterEqual(len(re.findall(r"<a href=", _COLS)), 6)

    def test_the_company_column_carries_the_legal_links_and_the_parent_site(self):
        for href in ("/terms-of-service", "/privacy-policy", "/refund-policy"):
            self.assertIn('href="%s"' % href, _COLS)
        self.assertIn("guaqai.me", _COLS)

    def test_the_live_counts_are_in_the_footer_base(self):
        # Filled by document.querySelectorAll on the class, so adding the spans is
        # enough - there is no second place to register them.
        base = _FOOTER[_FOOTER.index('class="f-base"'):]
        self.assertIn('class="live-jobcount"', base)
        self.assertIn('class="live-targetcount"', base)
        for cls in ("live-jobcount", "live-targetcount"):
            self.assertIn('querySelectorAll(".%s")' % cls, TPL,
                          "%s is rendered but never populated" % cls)


class TestEveryFooterLabelIsAlreadyTranslated(unittest.TestCase):
    """Sixteen languages: a new label is sixteen new strings. Platform reuses keys the
    header nav already had; Company/Connect's new keys were added to every block."""

    def test_the_page_really_is_translated_sixteen_ways(self):
        self.assertEqual(LANGS, 16)

    def test_every_footer_key_exists_in_every_language(self):
        keys = set(re.findall(r'data-i18n="([^"]+)"', _FOOTER))
        self.assertTrue(keys, "the footer lost its data-i18n labels entirely")
        for key in sorted(keys):
            self.assertEqual(len(re.findall(r"^\s+%s: " % re.escape(key), TPL, re.M)),
                             LANGS, "%s is not translated into every language" % key)

    def test_the_footer_carries_no_bare_english_except_addresses(self):
        """An email address / bare domain is the same word in every language; every
        other link label must be a key. This is the check that catches a link added
        later without wiring its translation."""
        for href, label in re.findall(r'<a href="([^"]+)"([^>]*)>', _COLS):
            # Brand profile names (LinkedIn, Instagram) read the same in every language too.
            if href.startswith("mailto:") or "guaqai.me" in href or href.startswith(
                    ("https://www.linkedin.com/company/guaq-ai", "https://www.instagram.com/guaq.ai")):
                continue
            self.assertIn("data-i18n=", label, "%s has an untranslated label" % href)


LEGAL_SLUGS = {"privacy-policy", "terms-of-service", "eula", "refund-policy", "disclaimer",
               "cookie-policy", "acceptable-use-policy", "accessibility-statement"}


class TestEveryFooterLinkGoesSomewhereThatExists(unittest.TestCase):
    def test_in_page_anchors_have_a_target_on_the_page(self):
        for href, _ in re.findall(r'<a href="(#[^"]+)"([^>]*)>', _COLS):
            self.assertIn('id="%s"' % href[1:], TPL,
                          "%s scrolls to nothing" % href)

    def test_path_links_are_routes_the_server_answers(self):
        # Legal pages are served from the LEGAL_PAGES slug table (one route for all eight).
        # Every other footer path needs its own explicit route.
        for href, _ in re.findall(r'<a href="(/[^"]+)"([^>]*)>', _COLS):
            if href.lstrip("/") in LEGAL_SLUGS:
                self.assertIn('path.lstrip("/") in LEGAL_PAGES', DASH,
                              "%s is a legal page with no route" % href)
                continue
            self.assertRegex(DASH, r'path (==|in \()\s*"%s"' % re.escape(href),
                             "%s is a link to a 404" % href)

    def test_no_link_is_left_as_a_placeholder(self):
        self.assertNotIn('href="#"', _COLS)

    def test_the_legal_routes_serve_real_content(self):
        # The text is generated from scraper/legal/*.html into LEGAL_PAGES and rendered in the
        # site shell; see tests/test_legal_pages.py for the per-page checks.
        self.assertIn("render_legal_page(", DASH)
        self.assertIn("from legal_pages import LEGAL_PAGES", DASH)


if __name__ == "__main__":
    unittest.main()
