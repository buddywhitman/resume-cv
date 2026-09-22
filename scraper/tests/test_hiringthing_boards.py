"""HiringThing: the vendor where the tenant is a whole host, and nobody's host is ours.

Every other vendor read here is `<slug>.applytojob.com` or `apply.workable.com/<slug>` —
one domain, and the only unknown is the slug. HiringThing is white-labelled: a 40-child
sample of its sitemap index hit 18 registrable domains (prismhr-hire.com,
empeon-recruit.com, oasisrecruit.com, rippling-ats.com, apply-now.us, ...) with exactly
one board on hiringthing.com. There is therefore no domain to append a slug to, which
removes the temptation that produced this codebase's six recorded mis-resolutions — and
makes the sitemap the only honest source of a host. That is the property this file pins:
a host that was not read out of the vendor's own sitemap must never appear.

The rest is the shape of the board page, measured 2026-09-22 on live boards:

  * the employer names itself in `og:title` and nowhere else — the listing page carries
    no ld+json at all;
  * `job-description` on the listing is a stopword-stripped search blob, not prose, so it
    must not reach a card;
  * pay is machine-readable per row, and incomplete on a large share of the rows that
    have it at all.

Fixtures are verbatim-shaped fragments of real boards (WeldWerks Brewing, Ovation Bistro
& Bar, Castellum.AI). No network.
"""
import asyncio
import html as html_mod
import json
import socket
import sys
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent.parent))

import discover_ats_tenants as D  # noqa: E402
import scraper as S  # noqa: E402

SPEC = D.VENDOR_DIRECTORIES["hiringthing"]


def _salary(props):
    return ('<div class="job-salary"> <div data-react-class="HiringThing.Components.'
            'JobSalary" data-react-props="%s"></div> </div>'
            % html_mod.escape(json.dumps(props), quote=True))


def _row(job_id, title, location="Greeley, CO", salary=None, description="blob text"):
    loc = ('<div class="job-location"> %s </div>' % location) if location else ""
    return (
        '<div class="job-container" data-job-id="%s"> <div class="job-content-header"> '
        '<div class="job-headline"> <div class="job-title-and-category"> '
        '<a class="mobile-apply-link" href="/job/%s/%s"> <h2>%s</h2> </a> </div> '
        '<div class="job-location-and-category"> %s %s </div> </div> </div> '
        '<div class="job-description"> %s </div> </div>'
        % (job_id, job_id, title.lower().replace(" ", "-"), title, loc,
           _salary(salary) if salary else "", description))


HOURLY = {"minSalary": {"amount": "17.00", "currency": "USD"},
          "maxSalary": {"amount": "18.00", "currency": "USD"},
          "payFrequency": "hourly"}
# 87 of the 206 rows carrying this widget had a null minSalary. Currency lives inside the
# amount object, so a null amount takes the currency with it.
NO_CURRENCY = {"minSalary": None, "maxSalary": None, "payFrequency": "annually"}

BOARD = ('<meta property="og:title" content="WeldWerks Brewing" />'
         + _row("328630", "Packaging Technician", salary=HOURLY)
         + _row("328631", "Taproom Ambassador"))

# What a reseller serves for a subdomain that is not a tenant: 200, a couple of KB, no
# rows at all. Measured on definitely-not-a-tenant-xyz123.prismhr-hire.com.
PLACEHOLDER = ('<html><head><title>PrismHR Hiring</title>'
               '<meta property="og:title" content="PrismHR Hiring" /></head>'
               "<body><p>Powered by HiringThing</p></body></html>")


class _Resp:
    def __init__(self, text, status=200):
        self.text, self.status_code = text, status


class _Client:
    def __init__(self, text, status=200):
        self._r = _Resp(text, status)
        self.urls = []

    async def get(self, url, *a, **k):
        self.urls.append(url)
        return self._r


def scrape(page, host="weldwerks.opendoor-ats.com", name="WeldWerks", status=200):
    client = _Client(page, status)
    target = {"id": "weldwerks", "name": name, "scrape_url": f"https://{host}/"}
    jobs = asyncio.run(S.HiringThingScraper(client).scrape(target))
    return jobs, client


class TestTheHostIsReadFromTheSitemapNotAssembled(unittest.TestCase):
    """The failure this vendor cannot have. With 18 reseller domains there is no pattern
    to complete a host from, so the only safe source is the sitemap that names it — and a
    host that came from anywhere else is the us-bancorp mistake with more surface area."""

    INDEX = ("<sitemapindex><sitemap><loc>https://s3/cid_1_sitemap.xml.gz</loc></sitemap>"
             "<sitemap><loc>https://s3/cid_2_sitemap.xml.gz</loc></sitemap>"
             "<sitemap><loc>https://s3/cid_3_sitemap.xml.gz</loc></sitemap></sitemapindex>")
    # One customer id, two hosts — real: cactusfeeders and cactus-varied-industries are
    # both primepay-recruit.com tenants under one cid.
    CHILD_1 = ("<urlset><url><loc>https://cactusfeeders.primepay-recruit.com/job/214757/a"
               "</loc></url><url><loc>https://cactus-varied-industries.primepay-recruit."
               "com/job/214758/b</loc></url></urlset>")
    CHILD_2 = ("<urlset><url><loc>https://oak.empeon-recruit.com/job/998133/teacher"
               "</loc></url></urlset>")

    def _harvest(self, pages=0, child_3=None):
        bodies = {"https://s3/cid_1_sitemap.xml.gz": self.CHILD_1,
                  "https://s3/cid_2_sitemap.xml.gz": self.CHILD_2,
                  "https://s3/cid_3_sitemap.xml.gz": child_3}
        self.fetched = []

        def fake(url, **kw):
            self.fetched.append(url)
            if url in bodies:
                if bodies[url] is None:
                    raise OSError("503")
                return bodies[url]
            return self.INDEX

        with mock.patch.object(D, "fetch", fake):
            return D.harvest_hiringthing("hiringthing", SPEC, pages)

    def test_every_host_named_by_a_child_is_returned(self):
        self.assertEqual(
            self._harvest(child_3="<urlset></urlset>"),
            {"cactusfeeders.primepay-recruit.com",
             "cactus-varied-industries.primepay-recruit.com",
             "oak.empeon-recruit.com"})

    def test_one_customer_sitemap_can_name_more_than_one_employer(self):
        """Hosts are collected per URL, not per child. Taking the first host of each child
        would silently drop the second employer, and nothing downstream would notice."""
        got = self._harvest(child_3="<urlset></urlset>")
        self.assertIn("cactus-varied-industries.primepay-recruit.com", got)

    def test_an_unreadable_child_costs_its_own_employers_not_the_run(self):
        got = self._harvest(child_3=None)
        self.assertEqual(len(got), 3)

    def test_pages_bounds_how_many_children_a_run_reads(self):
        got = self._harvest(pages=1)
        self.assertEqual(got, {"cactusfeeders.primepay-recruit.com",
                               "cactus-varied-industries.primepay-recruit.com"})

    def test_a_host_with_no_posting_url_behind_it_is_not_harvested(self):
        """The index itself, the vendor's marketing pages, anything that is not a
        `/job/<id>/` URL: not an employer board, so not a candidate."""
        got = self._harvest(child_3="<urlset><url><loc>https://www.hiringthing.com/"
                                    "pricing</loc></url></urlset>")
        self.assertNotIn("www.hiringthing.com", got)


class TestTheAlreadyConfiguredTestDoesNotMatchOtherVendors(unittest.TestCase):
    """`tenant_re` here answers "is this host already in targets.json?" — and targets.json
    is mostly other vendors. A pattern that matched any host would still be correct (only
    an identical host collides) but would report a nonsense candidate count; one that
    matched too little would re-add every board on every run."""

    def _found(self, blob):
        return {m.group(1) for m in SPEC["tenant_re"].finditer(blob)}

    def test_a_configured_hiringthing_board_is_recognised(self):
        self.assertEqual(
            self._found("https://weldwerks.opendoor-ats.com/ "
                        "https://weldwerks.opendoor-ats.com/"),
            {"weldwerks.opendoor-ats.com"})

    def test_other_vendors_urls_are_not_mistaken_for_tenants(self):
        self.assertEqual(self._found(
            "https://boards.greenhouse.io/acme https://jobs.lever.co/acme "
            "https://apply.workable.com/api/v3/accounts/acme/jobs "
            "https://q.applytojob.com/apply/"), set())


class TestOnlyABoardWithRolesIsWritten(unittest.TestCase):
    """ADR 015: nothing is written that was not checked. Here the check has to carry the
    weight alone — this vendor has no "Inactive Career Page" text, so a subdomain that
    was never a tenant and one whose customer left both serve a 200 placeholder."""

    def _verify(self, page):
        with mock.patch.object(D, "fetch", lambda *a, **k: page):
            return D.verify(SPEC, "weldwerks.opendoor-ats.com")

    def test_a_placeholder_page_is_empty_not_ok(self):
        self.assertEqual(self._verify(PLACEHOLDER)[0], "empty")

    def test_a_board_with_roles_is_ok_and_carries_the_employers_own_name(self):
        kind, payload = self._verify(BOARD)
        self.assertEqual(kind, "ok")
        self.assertEqual(payload[1], "WeldWerks Brewing")
        self.assertEqual(payload[2], 2)

    def test_a_vendor_with_no_lapsed_page_does_not_need_an_inactive_pattern(self):
        """The generic verify used to index `spec["inactive"]` unconditionally, which is a
        KeyError for this vendor — i.e. every candidate counted as an error."""
        self.assertNotIn("inactive", SPEC)
        self.assertEqual(self._verify(BOARD)[0], "ok")

    def test_the_row_marker_needs_a_real_posting_not_the_word(self):
        self.assertFalse(SPEC["row_marker"].search(
            '<style>.job-container { margin: 0 }</style><h2>Current Openings</h2>'))


class TestABlockedProbeIsRetriedRatherThanCountedAsGone(unittest.TestCase):
    """The first full pass called 2,955 of 3,470 harvested hosts unreachable. Probed
    again one at a time, 30 of 30 sampled answered with live roles — the failure was our
    own request rate, and every one of those employers was dropped for that whole run.
    `verify`'s own docstring says "the vendor lists a tenant that has lapsed" and "our
    probe was throttled" want opposite responses; before this they got the same one."""

    def _verify(self, *outcomes):
        """Each outcome is a page to return or an exception to raise, in order."""
        self.calls = []

        def fetch(*a, **k):
            out = outcomes[len(self.calls)]
            self.calls.append(out)
            if isinstance(out, Exception):
                raise out
            return out

        with mock.patch.object(D, "fetch", fetch), \
                mock.patch.object(D.time, "sleep", lambda s: None):
            return D.verify(SPEC, "weldwerks.opendoor-ats.com")

    def test_a_reset_connection_is_asked_again_and_the_board_is_kept(self):
        kind, payload = self._verify(ConnectionResetError(10054), BOARD)
        self.assertEqual(kind, "ok")
        self.assertEqual(payload[1], "WeldWerks Brewing")

    def test_a_host_that_is_really_gone_costs_one_extra_request_not_a_loop(self):
        self.assertEqual(self._verify(*[socket.gaierror("no such host")] * 2)[0], "error")
        self.assertEqual(len(self.calls), 2)

    def test_a_404_is_an_answer_and_is_not_retried(self):
        """An HTTP status means the host talked to us. Retrying it doubles the requests
        against a vendor that just told us the tenant does not exist."""
        err = urllib.error.HTTPError("https://x/", 404, "Not Found", {}, None)
        self.assertEqual(self._verify(err, BOARD), ("http", 404))
        self.assertEqual(len(self.calls), 1)


class TestTheBoardIsParsedIntoPostings(unittest.TestCase):
    def test_both_rows_are_found(self):
        jobs, _ = scrape(BOARD)
        self.assertEqual([j.title for j in jobs],
                         ["Packaging Technician", "Taproom Ambassador"])

    def test_the_relative_href_becomes_a_url_on_this_employers_host(self):
        jobs, _ = scrape(BOARD)
        self.assertEqual(jobs[0].url,
                         "https://weldwerks.opendoor-ats.com/job/328630/"
                         "packaging-technician")

    def test_the_job_id_is_the_vendors_own(self):
        self.assertEqual(scrape(BOARD)[0][0].job_id, "328630")

    def test_the_board_is_fetched_at_the_root_whatever_the_target_url_says(self):
        _, client = scrape(BOARD)
        self.assertEqual(client.urls, ["https://weldwerks.opendoor-ats.com/"])

    def test_location_is_taken_from_the_row(self):
        self.assertEqual(scrape(BOARD)[0][0].location, "Greeley, CO")

    def test_a_row_with_no_location_does_not_borrow_the_next_rows(self):
        """The hazard that splitting on the row marker exists to prevent: with an
        end-anchored pattern the locationless row runs into the next one."""
        page = ('<meta property="og:title" content="X" />'
                + _row("1", "First Role", location="")
                + _row("2", "Second Role", location="Denver, CO"))
        jobs, _ = scrape(page)
        self.assertEqual([j.title for j in jobs], ["First Role", "Second Role"])
        self.assertEqual(jobs[0].location, "")

    def test_the_stopword_blob_never_becomes_a_description(self):
        """Verbatim from a live board: "will regularly review incoming resumes reach out
        openings arise". It is the employer's text with the grammar removed — real, and
        unreadable. Descriptions come from backfill_descriptions.py instead."""
        jobs, _ = scrape(BOARD)
        self.assertEqual(jobs[0].description, "")

    def test_a_non_200_returns_none_so_the_target_is_not_recorded_as_empty(self):
        jobs, _ = scrape(BOARD, status=403)
        self.assertIsNone(jobs)

    def test_a_non_200_warns(self):
        with self.assertLogs(S.log, level="WARNING"):
            scrape(BOARD, status=403)


class TestTheEmployerNamesItself(unittest.TestCase):
    """The subdomain is a slug (`ca25`, `oak`, `walnuthill`) and the domain belongs to a
    payroll reseller, so neither half of the host is the employer's name."""

    def test_the_company_comes_from_og_title(self):
        self.assertEqual(scrape(BOARD)[0][0].company, "WeldWerks Brewing")

    def test_entities_in_the_name_are_decoded(self):
        page = ('<meta property="og:title" content="O&#39;Hara Corporation" />'
                + _row("1", "Diesel Mechanic"))
        self.assertEqual(scrape(page)[0][0].company, "O'Hara Corporation")

    def test_it_falls_back_to_the_target_name_rather_than_the_host(self):
        jobs, _ = scrape(_row("1", "Diesel Mechanic"), name="Quiet Co")
        self.assertEqual(jobs[0].company, "Quiet Co")


class TestStatedPayIsStoredAndGuessedPayIsNot(unittest.TestCase):
    """Pay is the one field here the employer typed into a form rather than into prose,
    so it is a fact when it is complete and nothing when it is not."""

    def test_a_complete_widget_gives_all_four_fields(self):
        j = scrape(BOARD)[0][0]
        self.assertEqual((j.salary_min, j.salary_max, j.salary_currency, j.salary_period),
                         (17.0, 18.0, "USD", "hour"))

    def test_a_row_with_no_widget_states_no_pay(self):
        j = scrape(BOARD)[0][1]
        self.assertIsNone(j.salary_min)
        self.assertEqual(j.salary_currency, "")

    def test_an_amountless_widget_is_not_a_salary(self):
        page = ('<meta property="og:title" content="X" />'
                + _row("1", "Analyst", salary=NO_CURRENCY))
        j = scrape(page)[0][0]
        self.assertIsNone(j.salary_min)
        self.assertEqual(j.salary_period, "")

    def test_an_unrecognised_pay_period_drops_the_salary_rather_than_guessing_one(self):
        page = ('<meta property="og:title" content="X" />'
                + _row("1", "Analyst", salary={**HOURLY, "payFrequency": "per shift"}))
        self.assertIsNone(scrape(page)[0][0].salary_min)

    def test_the_vendors_period_words_map_onto_the_columns_vocabulary(self):
        """db_schema.py stores year|month|week|day|hour. Measured across ten boards the
        vendor says hourly (137), annually (31), weekly (11)."""
        self.assertEqual(
            {S.HiringThingScraper._PERIOD[k] for k in ("hourly", "annually", "weekly")},
            {"hour", "year", "week"})
        self.assertLessEqual(set(S.HiringThingScraper._PERIOD.values()),
                             {"year", "month", "week", "day", "hour"})


class TestTheScraperIsActuallyWired(unittest.TestCase):
    """A reader reachable from nothing is a reader that ingests nothing."""

    SRC = (Path(__file__).parent.parent / "scraper.py").read_text(encoding="utf-8")

    def test_the_method_is_in_the_dispatch_table(self):
        self.assertIn('"hiringthing_html": hiringthing_scraper,', self.SRC)

    def test_the_scraper_is_constructed_and_passed_to_scrape_target(self):
        self.assertIn("hiringthing = HiringThingScraper(client)", self.SRC)
        self.assertIn("hiringthing_scraper=hiringthing", self.SRC)

    def test_discovery_writes_the_method_the_dispatch_table_answers_to(self):
        self.assertEqual(SPEC["method"], "hiringthing_html")

    def test_ingest_time_description_fetching_is_off_for_this_bulk_vendor(self):
        """Thousands of tenants with a handful of roles each: the per-TARGET cap that
        protects every other source never binds, so the run would fire one request per
        posting at one origin. backfill_descriptions.py covers it out of band."""
        self.assertIn("hiringthing_html", S.BULK_VENDOR_METHODS)

    def test_the_vendor_gate_is_not_narrower_than_the_global_limit(self):
        """Same trap as JazzHR: the per-target task takes the global semaphore first, so a
        narrower vendor gate parks the difference while holding global slots."""
        self.assertGreaterEqual(S.HIRINGTHING_CONCURRENCY, S.SCRAPE_CONCURRENCY)
        self.assertGreater(S.HIRINGTHING_DELAY, 0)


if __name__ == "__main__":
    unittest.main()
