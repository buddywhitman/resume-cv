"""The filters pane has to be closable wherever it is open, and reopenable after.

Reported as "can't see the hide filters pane toggle on viewports where the filter pane is
still visible and the hamburger menu hasn't been triggered yet". Two separate defects sat
behind it, and each is a different kind of invisible:

  * `.btn.sm.filters-collapse` was shown only at `min-width:1301px`, but `.filters`
    becomes the sidebar at 901px. Between the two the pane was permanently on screen with
    no control anywhere that closed it.
  * `.shell.no-filters{...}` and `.shell.no-filters .filters{display:none}` were declared
    INSIDE the same 1301px block. So even a control that had been visible in that band
    would have toggled a class no rule read - the class went on, the pane did not move.

The fix splits one relabelling button into two fixed-label ones, which is the part most
likely to be "tidied" back into a single toggle later. It cannot be: the Hide control
lives on the pane, and a button inside a `display:none` pane cannot bring that pane back.
That asymmetry is the design, so it is asserted here rather than left as a comment.

Static assertions over the template, same reasoning as the other template suites:
dashboard.py connects to Postgres at import time. Layout itself belongs to
tests/test_mobile_layout_e2e.py.
"""
import os
import re
import unittest

TPL = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..",
                        "dashboard_template.html"), encoding="utf-8").read()

LANGS = len(re.findall(r"^\s+nav_what: ", TPL, re.M))


def css_rule(selector):
    """The declaration block for `selector`, or "" - enough to assert what it sets."""
    m = re.search(re.escape(selector) + r"\s*\{([^}]*)\}", TPL)
    return m.group(1) if m else ""


def enclosing_media_query(needle):
    """The @media condition the LAST occurrence of `needle` sits inside, or "" at top
    level. Written by scanning braces because the bug this guards is precisely a rule
    being in the wrong block, which no substring check can see."""
    idx = TPL.rfind(needle)
    if idx < 0:
        return None
    depth, media = 0, ""
    for m in re.finditer(r"@media\s*([^{]+)\{|\{|\}", TPL[:idx]):
        tok = m.group(0)
        if tok.startswith("@media"):
            if depth == 0:
                media = m.group(1).strip()
            depth += 1
        elif tok == "{":
            if depth:
                depth += 1
        elif tok == "}":
            if depth:
                depth -= 1
                if depth == 0:
                    media = ""
    return media


class TestBothHalvesOfTheToggleExist(unittest.TestCase):
    def test_the_pane_carries_its_own_hide_control(self):
        """Rendered into #appFilters by renderFilters, not parked in the results header."""
        self.assertIn('id="filtersHide"', TPL)
        self.assertIn('class="fpanel-head"', TPL)

    def test_the_results_header_keeps_the_way_back_in(self):
        self.assertIn('id="filtersCollapse"', TPL)

    def test_neither_button_relabels_itself(self):
        """A single control that rewrites its own text is what made this state so easy to
        get wrong - and .textContent assignment also silently overwrites the data-i18n
        translation, leaving one English word in a page offered in sixteen languages."""
        handler = TPL[TPL.index('if (b.id === "filtersCollapse"'):]
        handler = handler[:handler.index("return;")]
        self.assertNotIn(".textContent", handler)

    def test_both_labels_are_translated_into_every_language(self):
        for key in ("hide_filters", "show_filters"):
            with self.subTest(key=key):
                self.assertEqual(
                    len(re.findall(r"^\s+%s: " % key, TPL, re.M)), LANGS,
                    "%s is not translated into every language" % key)


class TestTheControlAppearsWhereverTheSidebarDoes(unittest.TestCase):
    def test_the_way_back_in_starts_at_the_sidebar_breakpoint_not_1301(self):
        """901px is where .filters becomes a sidebar. 1301 left a 400px-wide band of
        viewports with an un-closable pane."""
        q = enclosing_media_query(".btn.sm.filters-collapse{display:inline-flex")
        self.assertIsNotNone(q, "the show-filters rule is gone entirely")
        self.assertIn("901px", q)

    def test_collapsing_actually_hides_the_pane_at_that_same_breakpoint(self):
        """The half that made the first half pointless: the class had no reader here."""
        q = enclosing_media_query(".shell.no-filters .filters{display:none}")
        self.assertIsNotNone(q)
        self.assertIn("901px", q)
        self.assertNotIn("1301px", q)

    def test_the_way_back_in_only_shows_while_the_pane_is_collapsed(self):
        """Otherwise both controls are on screen at once saying opposite things."""
        self.assertIn(".shell.no-filters .btn.sm.filters-collapse{display:inline-flex", TPL)

    def test_the_pane_control_is_hidden_below_the_sidebar_breakpoint(self):
        """Under 900px #filtersToggleBtn both opens and closes the block - a second
        control for the same action in the same place is how a panel gets two states."""
        self.assertIn("@media (max-width:900px){ .fpanel-head #filtersHide{display:none} }",
                      TPL)


class TestRefreshSitsBesideFiltersOnMobile(unittest.TestCase):
    """"Move refresh button next to Filters button, shrink Filters button on mobile" -
    it was a full-width tab inside the hamburger menu."""

    def test_the_two_controls_share_one_row(self):
        bar = TPL[TPL.index('<div class="filters-bar">'):]
        bar = bar[:bar.index("</div>")]
        self.assertIn('id="filtersToggleBtn"', bar)
        self.assertIn('id="refreshFeedBtn"', bar)

    def test_refresh_is_icon_only_and_still_has_an_accessible_name(self):
        btn = re.search(r'<button[^>]*id="refreshFeedBtn"[^>]*>', TPL).group(0)
        self.assertIn("aria-label=", btn, "an icon-only button with no name is unusable")

    def test_filters_no_longer_needs_the_margin_aware_width_hack(self):
        """width:calc(100% - 44px) existed because width:100% does not subtract margins.
        The row owns the margins now, so the button can just flex."""
        self.assertIn(".btn.wide.filters-toggle-btn{display:block;flex:1", TPL)

    def test_the_row_is_mobile_only(self):
        self.assertEqual(css_rule(".filters-bar").strip(), "display:none")

    def test_refresh_is_wired_to_the_same_fetch_as_the_others(self):
        self.assertIn('case "refreshFeedBtn":', TPL)
        block = TPL[TPL.index('case "refreshBtn":'):]
        block = block[:block.index("break;")]
        # force: Refresh skips the per-visit answer cache and asks the server again.
        self.assertIn("fetchBackendJobs({ force: true })", block)


if __name__ == "__main__":
    unittest.main(verbosity=2)
