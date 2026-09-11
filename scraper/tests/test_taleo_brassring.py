"""Taleo and BrassRing: two ATSs named in CLAUDE.md as measured gaps with no reader.

Both looked unscrapeable, and both were unscrapeable in the same specific way — the
career page is a JS shell that server-renders no job rows, and the endpoint behind it
answers a cold client with something that looks like an honest empty result:

  * Taleo returns `500 An Error Occurred in TEE` without a session cookie, a `Referer`
    and a `tz` header, and `{"careerSectionUnAvailable": true}` with a wrong portal id.
  * BrassRing returns a perfectly well-formed `{"Jobs":{"Job":[]},"JobsCount":0}` unless
    the request carries `encryptedSessionValue`, read from a hidden `#CookieValue` input
    on the search page. That is why endpoint sniffing kept "working" and finding nothing.

Neither was guessed. The Taleo contract came from watching what a browser session sends;
the BrassRing one from reading the vendor's own `search.min.js`, which contains the line
`r.encryptedSessionValue=$("#CookieValue").val()`.

Verified live before shipping: ieee 43 roles, textron 718, tas-daimler 482, Home Depot
23,981 (4,950 read at the configured page cap).

These tests are offline — they pin the request contract and the parsing, because the part
that breaks is always a header or a field name, and a network test in CI would be flaky
for reasons that have nothing to do with this code.
"""
import io
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import scraper as S  # noqa: E402

SRC = io.open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                           "scraper.py"), encoding="utf-8").read()


def _code_only(src: str) -> str:
    return "\n".join(ln for ln in src.splitlines()
                     if not ln.lstrip().startswith("#"))


class TestTheyAreRegistered(unittest.TestCase):
    """A scraper class with no dispatch entry falls through to generic Playwright and
    yields nothing — which is how successfactors_api sat unimplemented for nine large
    employers while reporting clean runs."""

    def test_classes_exist(self):
        self.assertTrue(hasattr(S, "TaleoScraper"))
        self.assertTrue(hasattr(S, "BrassRingScraper"))

    def test_dispatch_entries_exist(self):
        self.assertIn('"taleo_api": taleo_scraper', SRC)
        self.assertIn('"brassring_api": brassring_scraper', SRC)

    def test_they_are_actually_instantiated(self):
        """Registered but never constructed passes `None` into the dispatch table, which
        reads as "no scraper for this method" and silently falls back."""
        self.assertIn("taleo = TaleoScraper(client)", SRC)
        self.assertIn("brassring = BrassRingScraper(client)", SRC)

    def test_they_are_passed_to_scrape_target(self):
        self.assertIn("taleo_scraper=taleo", SRC)
        self.assertIn("brassring_scraper=brassring", SRC)


class TestTaleoRequestContract(unittest.TestCase):
    """Each of these three was the difference between 1,243 roles and zero, and none of
    them announces itself — the endpoint answers 500 either way."""

    def test_it_sends_a_referer(self):
        self.assertIn('"Referer": page_url', SRC)

    def test_it_sends_the_tz_header(self):
        """Lost once already: the exploratory request that proved this worked happened to
        carry `tz`, the first implementation did not, and three tenants went to zero with
        only an HTTP 500 to show for it."""
        self.assertIn('"tz": "GMT+00:00"', SRC)

    def test_the_portal_id_is_read_not_guessed(self):
        """Portal ids are per-tenant (101430233 for IEEE, 8140753014 for Textron). A
        wrong one answers 200 with careerSectionUnAvailable, i.e. an employer that looks
        empty rather than misconfigured."""
        self.assertIn("_PORTAL_RE", SRC)
        self.assertIn("careerSectionUnAvailable", SRC)

    def test_an_unavailable_section_warns_rather_than_returning_empty(self):
        """ScrapeWarningCapture turns a warning into health status `error`; returning []
        quietly would record `empty`, which is the distinction target_health exists for."""
        # The code occurrence, not the docstring one that explains it — the class
        # docstring necessarily names the same symbol.
        i = SRC.index('data.get("careerSectionUnAvailable")')
        self.assertIn("log.warning", SRC[i:i + 500])

    def test_url_parsing_accepts_both_configured_shapes(self):
        parts = S.TaleoScraper._parts
        self.assertEqual(parts({"scrape_url": "https://ieee.taleo.net/careersection/2/jobsearch.ftl"}),
                         ("ieee", "2"))
        self.assertEqual(parts({"scrape_url": "https://textron.taleo.net/careersection/textron/jobsearch.ftl?x=1"}),
                         ("textron", "textron"))
        self.assertEqual(parts({"scrape_url": "https://acme.taleo.net"}), ("acme", "careers"))
        self.assertEqual(parts({"scrape_url": "https://boards.greenhouse.io/acme"}), ("", ""))

    def test_location_column_index_comes_from_the_response(self):
        """Tenants configure which columns their board shows. Assuming index 1 puts the
        posting DATE in the location field on any tenant that reorders them."""
        self.assertIn("locationsColumns", SRC)


class TestBrassRingRequestContract(unittest.TestCase):
    def test_the_session_token_is_sent(self):
        """Without `encryptedSessionValue` the endpoint answers 200 with an empty job
        list — a result that is indistinguishable from an employer with no openings."""
        self.assertIn("encryptedSessionValue", SRC)
        self.assertIn("CookieValue", SRC)

    def test_a_missing_session_token_refuses_loudly(self):
        i = SRC.index('self._hidden(html, "CookieValue")')
        block = SRC[i:i + 700]
        self.assertIn("log.warning", block)
        self.assertIn("return None", block)

    def test_tenant_ids_are_read_case_insensitively(self):
        """`partnerid` on the home URL, `partnerId` elsewhere — both are in the wild."""
        ids = S.BrassRingScraper._ids
        self.assertEqual(
            ids({"scrape_url": "https://sjobs.brassring.com/TGnewUI/Search/Home/Home?partnerid=25526&siteid=5032"}),
            ("25526", "5032"))
        self.assertEqual(
            ids({"scrape_url": "https://sjobs.brassring.com/x?partnerId=1&siteId=2"}), ("1", "2"))
        self.assertEqual(ids({"scrape_url": "https://sjobs.brassring.com/x"}), ("", ""))

    def test_fields_are_read_by_name_with_fallbacks(self):
        """Fields live in a per-tenant Questions[] array, not fixed keys. A tenant that
        names its title field differently must skip the row, never store a wrong one."""
        self.assertIn("_TITLE_KEYS", SRC)
        self.assertIn("_LOC_KEYS", SRC)


class TestSlashDatesAreNotGuessed(unittest.TestCase):
    """Both vendors emit "09/10/2026", which is Sep 10 in the US and 10 Sep almost
    everywhere else. Neither parsed at all before this, so both would have written NULL
    for every posting date — the dateless-source problem, reintroduced by new sources."""

    def test_unambiguous_dates_parse_whatever_the_flag_says(self):
        for flag in (False, True):
            self.assertEqual(S.parse_posted_date("25/12/2025", dayfirst=flag), "2025-12-25")
            self.assertEqual(S.parse_posted_date("12/25/2025", dayfirst=flag), "2025-12-25")

    def test_the_ambiguous_case_follows_the_caller(self):
        self.assertEqual(S.parse_posted_date("01/02/2026", dayfirst=False), "2026-01-02")
        self.assertEqual(S.parse_posted_date("01/02/2026", dayfirst=True), "2026-02-01")

    def test_textual_months_are_always_safe(self):
        for v in ("Sep 10, 2026", "September 10, 2026", "10 Sep 2026"):
            self.assertEqual(S.parse_posted_date(v), "2026-09-10", v)

    def test_a_future_date_is_refused(self):
        """A posting date in the future is a parsing artefact, never a fact. The read
        path already discards them; better not to write one."""
        self.assertIsNone(S.parse_posted_date("12/31/2099"))

    def test_silence_is_still_none(self):
        for v in (None, "", "not a date", "coming soon"):
            self.assertIsNone(S.parse_posted_date(v), repr(v))


class TestAggregatorDetectionIsSuffixMatched(unittest.TestCase):
    """A substring test over these names matched six real employer boards —
    `rumbleboxinglivingstonnj.applytojob.com` and friends, because "bo-XING-" contains
    "xing", plus a genuine JazzHR tenant called `linkedin48`. Same trap the parked-domain
    pattern already documents, which is why that one is end-anchored too."""

    def test_real_aggregators(self):
        for u in ("https://unstop.com/jobs/1", "https://in.linkedin.com/jobs/view/1",
                  "https://www.naukri.com/job-listings-x", "https://old.reddit.com/r/forhire/1",
                  "https://weworkremotely.com/remote-jobs/1"):
            self.assertTrue(S.is_aggregator_url(u), u)

    def test_employer_boards_that_merely_contain_the_letters(self):
        for u in ("https://rumbleboxinglivingstonnj.applytojob.com/apply/1",
                  "https://linkedin48.applytojob.com/apply/1",
                  "https://notlinkedin.com/careers/1",
                  "https://boards.greenhouse.io/acme/jobs/1"):
            self.assertFalse(S.is_aggregator_url(u), u)

    def test_garbage_is_not_an_aggregator(self):
        for u in ("", None, "javascript:;", "not a url"):
            self.assertFalse(S.is_aggregator_url(u), repr(u))

    def test_the_filter_does_not_exclude_on_absence(self):
        """The column is NULL on every row ingested before it existed. `= FALSE` would
        discard the whole back catalogue instead of the ~1.3% this removes."""
        import dashboard as D
        src = io.open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                   "dashboard.py"), encoding="utf-8").read()
        self.assertIn("is_aggregator IS NOT TRUE", src)
        self.assertNotIn("is_aggregator = FALSE", _code_only(src))


if __name__ == "__main__":
    unittest.main(verbosity=2)
