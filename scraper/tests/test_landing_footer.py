"""The landing footer is a place to go next, not a dead end.

`.f-links` had CSS from the first commit and was never rendered, so the bottom of a long
marketing page offered two buttons and nothing to read. The footer now carries a nav and
the same live counts the hero shows.

Two things are easy to get wrong here and neither shows up in a screenshot: a link that
points at an anchor or a route nobody serves, and a label written in English on a page
that is translated into sixteen languages. Both are pinned below. The rule the footer
follows is "reuse a key the page already has" — a footer nav is not worth 48 new
translated strings, and one untranslated line reads as a page half-finished.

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


# The landing <footer>, which is the only one — the app shell and the org shell have none.
_FOOTER = _between(TPL, "\n  <footer>", "</footer>")
_NAV = _between(_FOOTER, '<nav class="f-links">', "</nav>")

# Every language block assigns the same keys, so a key present in all of them appears
# once per language. Counted rather than parsed: the blocks are JS object literals.
LANGS = len(re.findall(r"^\s+nav_what: ", TPL, re.M))


class TestTheFooterIsRenderedNotJustStyled(unittest.TestCase):
    def test_the_styled_class_actually_appears_in_markup(self):
        self.assertIn('class="f-links"', TPL,
                      ".f-links has CSS but nothing renders it — the original bug")

    def test_the_nav_is_inside_the_landing_footer_and_has_links(self):
        self.assertIn('<nav class="f-links">', _FOOTER)
        # Counted, because every per-link check below passes vacuously on an empty nav.
        self.assertGreaterEqual(len(re.findall(r"<a href=", _NAV)), 5)

    def test_the_live_counts_are_in_the_footer_base(self):
        # Filled by document.querySelectorAll on the class, so adding the spans is
        # enough — there is no second place to register them.
        base = _FOOTER[_FOOTER.index('class="f-base"'):]
        self.assertIn('class="live-jobcount"', base)
        self.assertIn('class="live-targetcount"', base)
        for cls in ("live-jobcount", "live-targetcount"):
            self.assertIn('querySelectorAll(".%s")' % cls, TPL,
                          "%s is rendered but never populated" % cls)


class TestEveryFooterLabelIsAlreadyTranslated(unittest.TestCase):
    """Sixteen languages: a new label is sixteen new strings, so the footer reuses keys
    the header nav and the hero caption already have."""

    def test_the_page_really_is_translated_sixteen_ways(self):
        self.assertEqual(LANGS, 16)

    def test_every_footer_key_exists_in_every_language(self):
        keys = set(re.findall(r'data-i18n="([^"]+)"', _FOOTER))
        self.assertTrue(keys, "the footer lost its data-i18n labels entirely")
        for key in sorted(keys):
            self.assertEqual(len(re.findall(r"^\s+%s: " % re.escape(key), TPL, re.M)),
                             LANGS, "%s is not translated into every language" % key)

    def test_the_nav_carries_no_bare_english_except_the_address(self):
        """An email address is the same word in every language; everything else in the
        nav must be a key. This is the check that catches a link added later."""
        for href, label in re.findall(r'<a href="([^"]+)"([^>]*)>', _NAV):
            if href.startswith("mailto:"):
                continue
            self.assertIn("data-i18n=", label, "%s has an untranslated label" % href)


class TestEveryFooterLinkGoesSomewhereThatExists(unittest.TestCase):
    def test_in_page_anchors_have_a_target_on_the_page(self):
        for href, _ in re.findall(r'<a href="(#[^"]+)"([^>]*)>', _NAV):
            self.assertIn('id="%s"' % href[1:], TPL,
                          "%s scrolls to nothing" % href)

    def test_path_links_are_routes_the_server_answers(self):
        for href, _ in re.findall(r'<a href="(/[^"]+)"([^>]*)>', _NAV):
            self.assertIn('path == "%s"' % href, DASH,
                          "%s is a link to a 404" % href)

    def test_no_link_is_left_as_a_placeholder(self):
        self.assertNotIn('href="#"', _NAV)


if __name__ == "__main__":
    unittest.main()
