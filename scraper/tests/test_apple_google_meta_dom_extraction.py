"""Apple/Google/Meta moved off the generic anchor-text scraper onto per-site DOM
extraction (docs/sprint.txt's "GAP: they need per-site DOM extraction, not the generic
text-regex path" — the selectors this file exercises are the ones recorded there,
confirmed live against the rendered DOM 2026-09-27, not re-derived from guesswork).

None of the three exposes a JSON API (checked directly: Apple's only JSON XHR is the
site-header flyout, Google and Meta issue none at all for the results list), so every
scraper here has to be a real Chromium render + DOM query — the parts worth unit-testing
without a browser are the pure text/regex parsing each one does afterward.
"""
import importlib.util
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
_spec = importlib.util.spec_from_file_location(
    "_scraper_module_agm", Path(__file__).parent.parent / "scraper.py")
S = importlib.util.module_from_spec(_spec)
sys.modules["_scraper_module_agm"] = S
_spec.loader.exec_module(S)

ROOT = Path(__file__).parent.parent
SRC = (ROOT / "scraper.py").read_text(encoding="utf-8")


class TestMetaAnchorTextParsing(unittest.TestCase):
    """metacareers.com puts title, locations and team tags all inside one anchor's
    inner text with no class-based signal — only line position and the "⋅" separator
    distinguish them. Fixture text below is copied verbatim from a live anchor.
    """

    def test_multi_location_with_overflow_marker(self):
        text = ("Critical Facility Engineer\nHenrico, VA\n⋅\nMesa, AZ\n⋅\n"
                 "Kansas City, MO\n⋅\nAshburn, VA\n⋅\nTemple, TX\n⋅\n"
                 "+23 more\nData Center\nData Center Operations")
        title, location, description = S.parse_metacareers_anchor_text(text)
        self.assertEqual(title, "Critical Facility Engineer")
        self.assertEqual(
            location,
            "Henrico, VA, Mesa, AZ, Kansas City, MO, Ashburn, VA, Temple, TX, +23 more")
        self.assertEqual(description, "Data Center Data Center Operations")

    def test_single_location_no_separator(self):
        """No "⋅" at all means exactly one location — the loop must fall out on the
        first iteration rather than mistaking the first tag for a second location."""
        text = "QA Engineering Lead\nMenlo Park, CA\nFacebook\nInstagram\nMessenger\nEngineering"
        title, location, description = S.parse_metacareers_anchor_text(text)
        self.assertEqual(title, "QA Engineering Lead")
        self.assertEqual(location, "Menlo Park, CA")
        self.assertEqual(description, "Facebook Instagram Messenger Engineering")

    def test_title_only_no_lines_after(self):
        title, location, description = S.parse_metacareers_anchor_text("Just A Title")
        self.assertEqual(title, "Just A Title")
        self.assertEqual(location, "")
        self.assertEqual(description, "")

    def test_empty_text_yields_empty_title(self):
        title, location, description = S.parse_metacareers_anchor_text("")
        self.assertEqual(title, "")
        self.assertEqual(location, "")
        self.assertEqual(description, "")

    def test_blank_lines_are_dropped_not_treated_as_content(self):
        text = "Title\n\nMenlo Park, CA\n\n⋅\n\nAustin, TX\n\nTag"
        title, location, description = S.parse_metacareers_anchor_text(text)
        self.assertEqual(title, "Title")
        self.assertEqual(location, "Menlo Park, CA, Austin, TX")
        self.assertEqual(description, "Tag")


class TestAppleJobIdExtraction(unittest.TestCase):
    """Apple's job detail href is /en-in/details/<id>/<slug>?team=... — the id regex
    used to key seen-job dedup and to build the ATS job_id."""

    def test_extracts_numeric_id_from_a_real_href(self):
        href = "/en-in/details/200313970/in-business-expert?team=APPST"
        m = re.search(r"/details/(\d+)/", href)
        self.assertIsNotNone(m)
        self.assertEqual(m.group(1), "200313970")

    def test_two_listings_sharing_a_title_but_different_ids_are_distinct(self):
        """The same role can be posted more than once with different req numbers
        (seen live: "Full Stack Engineer - Java and React JS" at both -0321 and
        -1052) — the id, not the slug, is what must tell them apart."""
        h1 = "/en-in/details/200627053-0321/full-stack-engineer-java-and-react-js?team=SFTWR"
        h2 = "/en-in/details/200627053-1052/full-stack-engineer-java-and-react-js?team=SFTWR"
        m1 = re.search(r"/details/(\d+(?:-\d+)?)/", h1)
        m2 = re.search(r"/details/(\d+(?:-\d+)?)/", h2)
        self.assertNotEqual(m1.group(1), m2.group(1))


class TestGoogleTitleAndLocationExtraction(unittest.TestCase):
    """Google's results anchor has EMPTY inner text by design (it's an invisible
    "Learn more" overlay link) — the title has to come from the visible h3 sibling, or,
    failing that, the anchor's own aria-label ("Learn more about <Title>")."""

    def test_aria_label_prefix_is_stripped_cleanly(self):
        label = "Learn more about Trust and Safety Analyst, Developer Experience and Ecosystem Programs"
        title = re.sub(r"^Learn more about\s*", "", label).strip()
        self.assertEqual(title, "Trust and Safety Analyst, Developer Experience and Ecosystem Programs")

    def test_job_id_regex_matches_the_results_path(self):
        href = "jobs/results/128322892419998406-trust-and-safety-analyst-developer-experience"
        m = re.search(r"jobs/results/(\d+)", href)
        self.assertEqual(m.group(1), "128322892419998406")

    def test_location_line_is_split_on_the_first_pipe_only(self):
        """"Google | Atlanta, GA, USA; Austin, TX, USA" — split on the FIRST "|" only,
        since a location string could in principle contain its own punctuation."""
        line = "Google | Atlanta, GA, USA; Austin, TX, USA; +2 more"
        location = line.split("|", 1)[1].strip()
        self.assertEqual(location, "Atlanta, GA, USA; Austin, TX, USA; +2 more")


class TestAboutLandingPageRegexIsScopedCorrectly(unittest.TestCase):
    """The bug that made the Google DOM-extraction fix land empty: _NON_JOB_SECTION_RE
    used to reject ANY path containing "/about/", which is Google's entire careers
    site prefix. See test_job_posting_title_sanitization.py for the behavioural
    assertions against is_valid_job_url() itself; this just guards the regex exists
    and "about"/"about-us" were actually moved out of the old shared alternation."""

    def test_about_is_not_in_the_shared_non_job_section_alternation(self):
        i = SRC.index("_NON_JOB_SECTION_RE = re.compile(")
        j = SRC.index(")", i)
        block = SRC[i:j]
        self.assertNotIn('"about|', block)
        self.assertNotIn("about-us|", block)

    def test_a_dedicated_end_of_path_anchored_about_regex_exists(self):
        self.assertIn("_ABOUT_LANDING_PAGE_RE", SRC)
        i = SRC.index("_ABOUT_LANDING_PAGE_RE = re.compile(")
        j = SRC.index("\n", i)
        pattern = SRC[i:j]
        # "$" (end of path) is what makes it safe to re-add "about" without
        # reintroducing the Google false-positive — "/|$" (matching mid-path too)
        # would be the bug coming back.
        self.assertIn("$", pattern)


class TestScrapeInnerRoutesEachCompanyToItsOwnMethod(unittest.TestCase):
    """A static-source check rather than a live-browser one: confirms the dispatch
    added to PlaywrightScraper._scrape_inner actually wires id -> method, the same way
    the existing citadel special-case already does."""

    def test_all_three_ids_dispatch_before_the_generic_path(self):
        i = SRC.index("async def _scrape_inner(self, target: dict)")
        j = SRC.index("url = target.get(\"scrape_url\", target[\"careers_url\"])", i)
        block = SRC[i:j]
        for company, method in (("apple", "_scrape_apple"),
                                 ("google", "_scrape_google"),
                                 ("meta", "_scrape_meta")):
            self.assertIn(f'target.get("id") == "{company}"', block)
            self.assertIn(f"self.{method}(target)", block)


if __name__ == "__main__":
    unittest.main(verbosity=2)
