"""Seed-free ATS tenant discovery, and the JazzHR reader it feeds.

Context for whoever changes this next. `discover_targets.py` can only ever find employers
whose board is already linked from a posting we ingested, which is why `applytojob.com`
appeared in **0** of 386,014 live rows despite JazzHR publishing 7,600 tenants and ~115,000
open roles. `discover_ats_tenants.py` closes that by reading the directory the vendor
itself publishes for Google for Jobs — measured, not guessed.

Two enumeration approaches were tried first and failed; the module docstring records them
so they are not retried. This file pins the things that broke while building the reader.

Fixtures are verbatim-shaped fragments of real boards (10Pearls, Brennan Center, Ease Inc,
160 Driving Academy) rather than live fetches, so the suite stays offline and deterministic.
"""
import asyncio
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import scraper as S  # noqa: E402
import discover_ats_tenants as D  # noqa: E402


def _row(href, title, location_li):
    return (
        '<li class="list-group-item">\n'
        "  <h3 class='list-group-item-heading'>\n"
        f'    <a href="{href}">\n      {title}                     </a>\n'
        "  </h3>\n"
        "  <ul class='list-inline list-group-item-text'>\n"
        f"    {location_li}\n"
        "  </ul>\n"
        "</li>\n"
    )


LOC = "<li><i class='fa fa-map-marker'></i>New York, NY</li>"
ORG_LD = ('<script type="application/ld+json">'
          '{"@context":"http://schema.org","@type":"Organization","name":"Ease Inc"}'
          "</script>")

# Ease Inc's real board emits http:// hrefs. 10Pearls' emits https://. Both are live.
BOARD_HTTP = ORG_LD + _row(
    "http://easeinc.applytojob.com/apply/vMHpWDZa3l/Account-Executive",
    "Account Executive", LOC)

BOARD_HTTPS = ORG_LD + _row(
    "https://easeinc.applytojob.com/apply/vMHpWDZa3l/Account-Executive",
    "Account Executive", LOC)

# A row whose location list is empty, followed by a normal row. This is the shape that
# breaks an end-anchored row regex: it has no inner </li> of its own to stop at.
BOARD_EMPTY_LOC = ORG_LD + _row(
    "https://x.applytojob.com/apply/AAAAAA/First-Role", "First Role", "") + _row(
    "https://x.applytojob.com/apply/BBBBBB/Second-Role", "Second Role", LOC)

INACTIVE_BOARD = "<html><head><title>JazzHR - Inactive Career Page</title></head></html>"

# JazzHR ships its row class inside every board's inline CSS, whether or not the board has
# any roles. A liveness probe keying on the class name would pass a board with none.
CSS_ONLY = ("<style>.job-board-list .jobs-list .list-group-item .list-group-item-heading a"
            " {color: #dc1f0f}</style><h2>Current Openings</h2>")


class _Resp:
    def __init__(self, text, status=200):
        self.text, self.status_code = text, status


class _Client:
    def __init__(self, text, status=200):
        self._r = _Resp(text, status)

    async def get(self, *a, **k):
        return self._r


def scrape(html, tid="easeinc", status=200):
    target = {"id": tid, "name": tid,
              "scrape_url": f"https://{tid}.applytojob.com/apply/"}
    return asyncio.run(S.JazzHRScraper(_Client(html, status)).scrape(target))


class TestTheHttpSchemeBugThatSilentlyReturnedZero(unittest.TestCase):
    """The first version of the href pattern required `https://`. Ease Inc's board serves
    `http://`, so a board that visibly listed a role parsed as zero roles — with no error,
    no warning, and a clean `empty` health status. Across 7,600 tenants that is an unknown
    but certainly non-zero slice of the vendor silently missing."""

    def test_an_http_href_still_yields_the_role(self):
        jobs = scrape(BOARD_HTTP)
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0].title, "Account Executive")

    def test_the_stored_url_is_normalised_to_https(self):
        """Dedup is sha1(url) (ADR 020), so the same posting reachable under both schemes
        would store as two rows for one job if the scheme were kept verbatim."""
        self.assertTrue(scrape(BOARD_HTTP)[0].url.startswith("https://"))

    def test_both_schemes_produce_the_identical_fingerprint(self):
        a, b = scrape(BOARD_HTTP)[0], scrape(BOARD_HTTPS)[0]
        self.assertEqual(a.url, b.url)
        self.assertEqual(a.fingerprint, b.fingerprint)


class TestRowsAreSplitNotEndAnchored(unittest.TestCase):
    """A row's location sits in a nested <ul><li>…</li></ul>. An end-anchored pattern has
    to stop at that inner </li>, so a row with an EMPTY location list runs on into the next
    row — merging two postings and dropping one. Splitting on the row-start marker cannot
    do that, because a chunk ends where the next row begins."""

    def test_a_row_with_no_location_does_not_swallow_the_next_row(self):
        jobs = scrape(BOARD_EMPTY_LOC, tid="x")
        self.assertEqual([j.title for j in jobs], ["First Role", "Second Role"])

    def test_the_locationless_row_reports_no_location_rather_than_the_next_rows(self):
        first = scrape(BOARD_EMPTY_LOC, tid="x")[0]
        self.assertEqual(first.location, "")


class TestALapsedTenantIsNotReportedAsAnEmptyBoard(unittest.TestCase):
    """A lapsed JazzHR tenant keeps serving a 200 page titled "Inactive Career Page" with
    no roles. To anything that only counts rows that reads as a healthy employer with
    nothing open this week — which is exactly the distinction `target_health` exists to
    draw. It must warn, so `ScrapeWarningCapture` records `error`, not `empty`."""

    def test_it_yields_nothing(self):
        self.assertEqual(scrape(INACTIVE_BOARD, tid="160drivingacademy"), [])

    def test_it_warns_so_the_run_is_recorded_as_error(self):
        with self.assertLogs(S.log, level="WARNING") as cm:
            scrape(INACTIVE_BOARD, tid="160drivingacademy")
        self.assertIn("inactive career page", " ".join(cm.output).lower())


class TestTheEmployerNamesItself(unittest.TestCase):
    """The tenant subdomain is a slug (`easeinc`, `160drivingacademy`). Storing that as the
    company name is the same class of defect as fabricated metadata, and inventing one from
    the slug is how six employers have already been mis-resolved here. The board's own
    Organization JSON-LD is the employer stating its own name."""

    def test_company_comes_from_the_boards_json_ld(self):
        self.assertEqual(scrape(BOARD_HTTP)[0].company, "Ease Inc")

    def test_it_falls_back_to_the_target_name_rather_than_inventing_one(self):
        html = _row("https://q.applytojob.com/apply/CCCCCC/Role", "Role", LOC)
        target = {"id": "q", "name": "Quiet Co",
                  "scrape_url": "https://q.applytojob.com/apply/"}
        jobs = asyncio.run(S.JazzHRScraper(_Client(html)).scrape(target))
        self.assertEqual(jobs[0].company, "Quiet Co")


class TestANonZeroStatusFallsBackRatherThanReportingEmpty(unittest.TestCase):
    def test_a_403_returns_none_so_playwright_takes_over(self):
        """Returning [] on a throttled fetch would record the employer as having no roles.
        `None` is this codebase's 'I could not read this' signal and triggers the fallback."""
        self.assertIsNone(scrape(BOARD_HTTPS, status=403))


class TestDiscoveryPromotesOnlyVerifiedBoards(unittest.TestCase):
    """ADR 015 exists because something wrote thousands of targets nobody had checked. A
    7,600-row import is precisely where that discipline is most tempting to drop."""

    spec = D.VENDOR_DIRECTORIES["jazzhr"]

    def test_the_liveness_probe_ignores_the_row_class_in_css(self):
        """JazzHR inlines its row class into every board's CSS, roles or not. Keying the
        probe on that class name would promote empty boards."""
        self.assertFalse(self.spec["row_marker"].search(CSS_ONLY))

    def test_the_liveness_probe_accepts_a_real_posting_link_in_either_scheme(self):
        self.assertTrue(self.spec["row_marker"].search(BOARD_HTTP))
        self.assertTrue(self.spec["row_marker"].search(BOARD_HTTPS))

    def test_the_tenant_pattern_pulls_the_slug_from_a_directory_url(self):
        m = self.spec["tenant_re"].search(
            "https://brennancenter.applytojob.com/apply/XHbuW49NAY/Program-Associate?source=GS")
        self.assertEqual(m.group(1), "brennancenter")

    def test_org_name_reads_the_json_ld(self):
        self.assertEqual(D.org_name(ORG_LD), "Ease Inc")

    def test_org_name_returns_empty_rather_than_guessing(self):
        self.assertEqual(D.org_name("<html>no ld+json here</html>"), "")


class TestTheScraperIsActuallyWired(unittest.TestCase):
    """CLAUDE.md: check a new server capability has a caller. Two paid features here were
    fully built and reachable from nothing at all."""

    def test_jazzhr_api_is_in_the_dispatch_table(self):
        src = (Path(__file__).parent.parent / "scraper.py").read_text(encoding="utf-8")
        self.assertIn('"jazzhr_api": jazzhr_scraper,', src)

    def test_the_scraper_is_constructed_and_passed_to_scrape_target(self):
        src = (Path(__file__).parent.parent / "scraper.py").read_text(encoding="utf-8")
        self.assertIn("jazzhr = JazzHRScraper(client)", src)
        self.assertIn("jazzhr_scraper=jazzhr", src)

    def test_the_discovery_tool_writes_that_same_method(self):
        self.assertEqual(D.VENDOR_DIRECTORIES["jazzhr"]["method"], "jazzhr_api")


class TestCertificateTransparencyStaysRejected(unittest.TestCase):
    """Measured and rejected: Workday serves tenants off a wildcard cert, so crt.sh for
    `%.myworkdayjobs.com` returned 124 names of which every one was infrastructure and none
    an employer; and Greenhouse/Lever/Ashby/SmartRecruiters/Workable are path-based, so
    there is no tenant hostname ever logged. Recorded so the next pass does not spend an
    afternoon rediscovering it."""

    def test_the_reasoning_is_written_down_where_it_will_be_found(self):
        doc = D.__doc__ or ""
        self.assertIn("Certificate Transparency", doc)
        self.assertIn("wildcard", doc)


if __name__ == "__main__":
    unittest.main()


class TestOneVendorMustNotMonopoliseTheRun(unittest.TestCase):
    """Acquiring 7,073 boards from one vendor in a single pass created two scheduling
    hazards that neither existed before, because no vendor had ever backed more than a few
    hundred targets.

    Both are the same underlying shape: a limit that was correct when targets were spread
    across many hosts becomes a bottleneck when 70% of them resolve to one.
    """

    def test_the_vendor_gate_is_not_narrower_than_the_global_limit(self):
        """The per-target task takes the GLOBAL semaphore first and the vendor gate second.
        A gate narrower than the global limit therefore does not slow the vendor — it parks
        the difference *holding global slots*, starving every other target behind it. With
        most of the catalogue on one vendor that throttles the whole run to gate width.
        Rate limiting is JAZZHR_DELAY's job; the gate is only a ceiling."""
        self.assertGreaterEqual(S.JAZZHR_CONCURRENCY, S.SCRAPE_CONCURRENCY)

    def test_there_is_still_a_courtesy_delay(self):
        """If the gate cannot be the rate limiter, the delay has to be."""
        self.assertGreater(S.JAZZHR_DELAY, 0)

    def _targets(self, spec):
        return [{"id": f"{m}-{i}", "scrape_method": m}
                for m, n in spec for i in range(n)]

    def test_a_dominant_vendor_is_broken_up(self):
        """The real shape: one huge contiguous block plus a few small ones."""
        out = S.interleave_by_method(
            self._targets([("workday_api", 5), ("greenhouse_api", 5), ("jazzhr_api", 40)]))
        runs, longest = 1, 1
        for a, b in zip(out, out[1:]):
            runs = runs + 1 if a["scrape_method"] == b["scrape_method"] else 1
            longest = max(longest, runs)
        head = out[:12]
        self.assertLess(len([t for t in head if t["scrape_method"] == "jazzhr_api"]), 12,
                        "the first concurrency window is entirely one vendor")
        self.assertGreater(len({t["scrape_method"] for t in head}), 1)

    def test_no_target_is_lost_or_duplicated(self):
        """An ordering change that drops targets would silently shrink coverage — the
        failure mode this codebase has hit repeatedly, and the one nobody notices."""
        src = self._targets([("a", 7), ("b", 3), ("c", 100), ("d", 1)])
        out = S.interleave_by_method(src)
        self.assertEqual(len(out), len(src))
        self.assertEqual(sorted(t["id"] for t in out), sorted(t["id"] for t in src))

    def test_it_is_deterministic(self):
        src = self._targets([("a", 9), ("b", 30), ("c", 4)])
        self.assertEqual([t["id"] for t in S.interleave_by_method(src)],
                         [t["id"] for t in S.interleave_by_method(src)])

    def test_a_single_method_is_returned_unchanged(self):
        src = self._targets([("only", 5)])
        self.assertEqual([t["id"] for t in S.interleave_by_method(src)],
                         [t["id"] for t in src])

    def test_targets_with_no_method_are_still_scheduled(self):
        src = [{"id": "x"}, {"id": "y", "scrape_method": "workday_api"}]
        self.assertEqual(len(S.interleave_by_method(src)), 2)


class TestTheOneTimeBackfillIsNotRunInsideTheCron(unittest.TestCase):
    """~110,000 postings arrive new to Postgres in the first run after this acquisition.
    The ingest-time description fetch caps per TARGET (400), which never binds at ~15 roles
    per employer — so the cap that protects every other source protects nothing here, and
    the run would fire ~110k requests at one vendor at up to 72 concurrent. Two failures at
    once: abusive to the vendor, and slow enough to push healthy employers past
    TARGET_TIMEOUT_SECONDS and record them as timeouts."""

    def test_the_bulk_vendor_is_excluded_from_ingest_time_fetching(self):
        self.assertIn("jazzhr_api", S.BULK_VENDOR_METHODS)

    def test_ordinary_sources_still_fetch_descriptions_at_ingest(self):
        """The exclusion must stay narrow: description coverage is documented as the feed's
        quality ceiling, so this must not quietly become the default for everything."""
        for method in ("greenhouse_api", "lever_api", "workday_api", "playwright_html"):
            self.assertNotIn(method, S.BULK_VENDOR_METHODS)


class TestTitlesAreUnescapedNotJustDetagged(unittest.TestCase):
    """Caught on the live index after the first production scrape: a stored title read
    "Staff/Senior DevOps Consultant - SRE (BI &amp; Data Ecosystems)". Board markup is
    HTML-escaped, and stripping tags alone leaves the entities behind."""

    def test_entities_are_decoded(self):
        html_ = _row("https://x.applytojob.com/apply/DDDDDD/R",
                     "SRE (BI &amp; Data) &ndash; Sr&#39;s", LOC)
        self.assertEqual(scrape(html_, tid="x")[0].title, "SRE (BI & Data) – Sr's")

    def test_entities_in_the_location_are_decoded_too(self):
        html_ = _row("https://x.applytojob.com/apply/EEEEEE/R", "Analyst",
                     "<li><i class='fa fa-map-marker'></i>Rock &amp; Roll, TN</li>")
        self.assertEqual(scrape(html_, tid="x")[0].location, "Rock & Roll, TN")

    def test_tags_are_stripped_before_unescaping_not_after(self):
        """Unescaping first would turn an escaped tag in the employer's own text into a
        real one, which the strip would then eat — silently deleting part of the title."""
        self.assertEqual(S._clean_text("Dev &lt;b&gt;Lead&lt;/b&gt;"), "Dev <b>Lead</b>")

    def test_nbsp_collapses_to_a_normal_space(self):
        self.assertEqual(S._clean_text("Senior&nbsp;&nbsp;Engineer"), "Senior Engineer")
