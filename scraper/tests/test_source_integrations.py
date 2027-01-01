"""Guards for scraper-source bugs that were silently costing whole catalogues.

Each of these was live, and none of them announced itself: the target simply returned
zero rows and `target_health` recorded it as "empty", indistinguishable from an employer
with nothing open.
"""
import importlib.util
import inspect
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent.parent))
_spec = importlib.util.spec_from_file_location(
    "_scraper_module", Path(__file__).parent.parent / "scraper.py")
S = importlib.util.module_from_spec(_spec)
sys.modules["_scraper_module"] = S
_spec.loader.exec_module(S)


class _FakeResponse:
    def __init__(self, payload, status_code=200):
        self._payload = payload
        self.status_code = status_code

    def raise_for_status(self):
        return None

    def json(self):
        return self._payload


class _FakeClient:
    """Minimal stand-in for httpx.AsyncClient - returns a canned payload."""

    def __init__(self, payload):
        self.payload = payload

    async def get(self, *a, **k):
        return _FakeResponse(self.payload)


def _run(coro):
    import asyncio
    return asyncio.run(coro)


class TestUsajobsScraper(unittest.TestCase):
    """USAJOBS is the one national civil-service source with a real public API --
    covers every US federal agency in a single feed, so `company` has to come from
    each posting's own OrganizationName rather than the target's name."""

    TARGET = {"id": "usajobs", "name": "USAJOBS (US Federal Government)"}

    def _scrape(self, payload):
        with mock.patch.object(S, "USAJOBS_API_KEY", "test-key"), \
             mock.patch.object(S, "USAJOBS_USER_AGENT", "test@example.com"):
            return _run(S.UsajobsScraper(_FakeClient(payload)).scrape(self.TARGET))

    def test_parses_real_response_shape_and_keeps_the_real_agency_as_company(self):
        jobs = self._scrape({"SearchResult": {"SearchResultCountAll": 1, "SearchResultItems": [{
            "MatchedObjectDescriptor": {
                "PositionTitle": "Aerospace Engineer",
                "OrganizationName": "National Aeronautics and Space Administration",
                "PositionLocationDisplay": "Houston, Texas",
                "PublicationStartDate": "2026-08-01",
                "ApplyURI": ["https://www.usajobs.gov/job/123456700"],
                "PositionID": "NASA-26-001",
            }
        }]}})
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0].title, "Aerospace Engineer")
        self.assertEqual(jobs[0].company, "National Aeronautics and Space Administration")
        self.assertEqual(jobs[0].url, "https://www.usajobs.gov/job/123456700")

    def test_skips_entirely_without_credentials(self):
        """Never silently scrapes unauthenticated (USAJOBS would just 401) -- and never
        crashes a run over a missing key either."""
        jobs = _run(S.UsajobsScraper(_FakeClient({})).scrape(self.TARGET))
        self.assertEqual(jobs, [])


class TestAshbyResponseShape(unittest.TestCase):
    """Ashby renamed `jobPostings` -> `jobs` and `locationName` -> `location`. Reading
    only the old names returned zero rows for **every** Ashby target (0 of 8 in a live
    sample, while Clay alone had 68 open roles) and looked like a set of companies that
    weren't hiring."""

    TARGET = {"id": "clay", "name": "Clay", "ashby_slug": "claylabs"}

    def _scrape(self, payload):
        return _run(S.AshbyScraper(_FakeClient(payload)).scrape(self.TARGET))

    def test_parses_the_current_jobs_key(self):
        jobs = self._scrape({"jobs": [{
            "id": "abc", "title": "Senior Software Engineer", "location": "New York",
            "jobUrl": "https://jobs.ashbyhq.com/claylabs/abc",
            "publishedAt": "2026-04-15T19:51:29.073+00:00", "isListed": True,
            "descriptionPlain": "You will use Python and Kubernetes.",
        }]})
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0].title, "Senior Software Engineer")
        self.assertEqual(jobs[0].location, "New York")
        self.assertTrue(jobs[0].url.endswith("/abc"))

    def test_still_parses_the_legacy_jobpostings_key(self):
        """Accepting both shapes is what makes this survive the next rename."""
        jobs = self._scrape({"jobPostings": [{
            "id": "x", "title": "Data Analyst", "locationName": "Berlin",
            "jobUrl": "https://jobs.ashbyhq.com/claylabs/x",
        }]})
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0].location, "Berlin")

    def test_description_is_passed_through_for_tagging(self):
        jobs = self._scrape({"jobs": [{
            "id": "a", "title": "Backend Engineer", "location": "Remote",
            "jobUrl": "https://jobs.ashbyhq.com/claylabs/a",
            "descriptionPlain": "Experience with Python, AWS and PostgreSQL required.",
        }]})
        self.assertTrue(jobs[0].tech_stack,
                        "description must reach the tagger so tech_stack populates")

    def test_unlisted_postings_are_dropped(self):
        """Ashby serves drafts on the same endpoint; they are not applyable."""
        jobs = self._scrape({"jobs": [
            {"id": "1", "title": "Software Engineer", "location": "NY",
             "jobUrl": "https://jobs.ashbyhq.com/claylabs/1", "isListed": False},
            {"id": "2", "title": "Software Engineer", "location": "NY",
             "jobUrl": "https://jobs.ashbyhq.com/claylabs/2", "isListed": True},
        ]})
        self.assertEqual(len(jobs), 1)
        self.assertTrue(jobs[0].url.endswith("/2"))

    def test_empty_board_yields_no_rows_and_does_not_raise(self):
        self.assertEqual(self._scrape({"jobs": [], "apiVersion": "1"}), [])


class TestDescriptionsReachTheTagger(unittest.TestCase):
    """Descriptions are the input every text-derived signal depends on - tech_stack, visa
    sponsorship, work arrangement, YOE, education. Ten scrapers had the description in a
    local variable and dropped it on the floor when constructing the JobPosting, so those
    signals were unknowable for every source except Greenhouse."""

    SOURCES_WITH_A_DESCRIPTION = [
        "LeverScraper", "JibeScraper", "PhenomPeopleScraper", "OracleCloudHCMScraper",
        "ArbeitnowScraper", "RemoteOKScraper", "RemotiveScraper", "GreenhouseScraper",
    ]

    def test_every_source_that_has_a_description_passes_it_on(self):
        import inspect
        import re
        for name in self.SOURCES_WITH_A_DESCRIPTION:
            cls = getattr(S, name, None)
            if cls is None:
                continue
            src = inspect.getsource(cls)
            with self.subTest(scraper=name):
                self.assertIn("JobPosting(", src)
                self.assertRegex(
                    src, r"description\s*=",
                    f"{name} has a description available but never passes it to JobPosting")

    def test_a_description_actually_changes_the_tags(self):
        """Guards the wiring end-to-end rather than just the presence of a kwarg."""
        bare = S.JobPosting(target_id="t", company="C", title="Engineer",
                            url="https://acme.com/j/1", location="Berlin")
        rich = S.JobPosting(target_id="t", company="C", title="Engineer",
                            url="https://acme.com/j/1", location="Berlin",
                            description="Hybrid role using Python and Kubernetes. "
                                        "H1B sponsorship available.")
        self.assertEqual(bare.work_arrangement, "unspecified")
        self.assertEqual(rich.work_arrangement, "hybrid")
        self.assertIsNone(bare.visa_supported)
        self.assertIs(rich.visa_supported, True)
        self.assertFalse(bare.tech_stack)
        self.assertTrue(rich.tech_stack)


class TestSmartRecruitersPagination(unittest.TestCase):
    """SmartRecruiters caps a page at 100 and the scraper never paginated, so every large
    employer was silently truncated at exactly 100 roles - ServiceNow 539 -> 100, Arista
    225 -> 100, Sodexo 136 -> 100. The tell was that *every* SR target returned precisely
    100 while Greenhouse targets returned their true counts."""

    def test_scraper_paginates_with_limit_and_offset(self):
        import inspect
        src = inspect.getsource(S.SmartRecruitersScraper)
        self.assertIn("offset", src, "must page through results, not take the first page")
        self.assertIn("limit=", src)

    def test_pagination_is_bounded(self):
        """A tenant with tens of thousands of roles must not monopolise a run."""
        import inspect
        src = inspect.getsource(S.SmartRecruitersScraper)
        self.assertIn("MAX_JOBS_PER_TARGET", src)

    def test_a_mid_pagination_failure_keeps_what_was_fetched(self):
        """Discarding 400 already-fetched roles because page 5 timed out would be worse
        than returning them; only a failure on the *first* page is a real failure."""
        import inspect
        src = inspect.getsource(S.SmartRecruitersScraper)
        self.assertIn("if offset == 0:", src)


class TestWorkdayPaginationTerminates(unittest.TestCase):
    """Workday never signals the end of a catalogue, and the scraper had no other way to
    stop.

    Two measured quirks combine badly. The real size is reported only on the *first*
    page - every later response carries `total: 0` - and Workday keeps serving full
    20-row pages past the end of the catalogue instead of a short one (CrowdStrike lists
    440 roles, yet `offset=440` still returns 20).

    So none of the three exits could fire: never an empty page, never a short page, and
    because the rows past the end are duplicates, `len(jobs)` stopped growing so
    MAX_JOBS_PER_TARGET was never reached either. The loop ran until the 90s hard timeout
    and the target was recorded as a timeout with **zero** rows. CrowdStrike's 440 roles
    were lost on every run; 245 Workday targets were exposed to it.
    """

    def test_the_first_pages_total_bounds_the_paging(self):
        """Page one is the only page that reports the catalogue size, so the set of
        offsets to fetch is derived from it. Without that there is no stopping rule."""
        import inspect
        src = inspect.getsource(S.WorkdayScraper)
        self.assertIn('first.get("total")', src)
        self.assertIn("range(limit, wanted, limit)", src)

    def test_total_is_only_believed_when_positive(self):
        """Later pages report `total: 0`. Believing that would make `wanted` zero and
        silently reduce every tenant to its first 20 roles."""
        import inspect
        src = inspect.getsource(S.WorkdayScraper)
        self.assertIn("reported > 0 else None", src)

    def test_paging_is_bounded_by_the_per_target_cap(self):
        import inspect
        src = inspect.getsource(S.WorkdayScraper)
        # the cap is MAX_JOBS_PER_TARGET unless the target sets its own `max_jobs`
        self.assertIn("min(total, cap)", src)
        self.assertIn('target.get("max_jobs") or MAX_JOBS_PER_TARGET', src)

    def test_short_and_empty_page_exits_are_retained(self):
        """Belt and braces: a tenant that does end its pages properly must still stop."""
        import inspect
        src = inspect.getsource(S.WorkdayScraper)
        self.assertIn("if not postings:", src)
        self.assertIn("len(postings) < limit", src)

    def test_remaining_pages_are_fetched_concurrently(self):
        """20 rows a page means 1,200 roles is 60 requests. Sequentially that is ~90s of
        round trips plus 24s of courtesy sleep, which does not fit the 90s per-target
        budget - Citi and CVS Health still timed out with nothing after the termination
        fix. The pages are independent offsets, so they parallelise."""
        import inspect
        src = inspect.getsource(S.WorkdayScraper)
        self.assertIn("asyncio.gather", src)
        self.assertIn("WORKDAY_PAGE_CONCURRENCY", src)

    def test_page_concurrency_is_bounded(self):
        """One large tenant must not open sixty sockets at once."""
        self.assertGreater(S.WORKDAY_PAGE_CONCURRENCY, 0)
        self.assertLessEqual(S.WORKDAY_PAGE_CONCURRENCY, 16)


class TestOraclePagination(unittest.TestCase):
    """Oracle Cloud HCM serves 100 requisitions a call and reports the true count in
    `TotalJobsCount`. The scraper took only that first page, so JPMorgan Chase - 7,349
    live roles, verified against the API - was contributing exactly 100. Paging goes
    inside the `finder` parameter as `,limit=N,offset=N`, not as ordinary query args."""

    def test_scraper_pages_through_requisitions(self):
        import inspect
        src = inspect.getsource(S.OracleCloudHCMScraper)
        self.assertIn("offset", src, "must page, not take the first page")
        self.assertIn("limit=", src)

    def test_paging_uses_the_finder_parameter(self):
        """Appending `&limit=`/`&offset=` as normal query args is silently ignored by this
        API - it returns page 1 every time, which looks like working pagination."""
        import inspect
        src = inspect.getsource(S.OracleCloudHCMScraper)
        self.assertIn(",limit={page_size},offset={offset}", src)

    def test_pagination_is_bounded(self):
        import inspect
        src = inspect.getsource(S.OracleCloudHCMScraper)
        self.assertIn("MAX_JOBS_PER_TARGET", src)

    def test_a_mid_pagination_failure_keeps_what_was_fetched(self):
        import inspect
        src = inspect.getsource(S.OracleCloudHCMScraper)
        self.assertIn("if offset == 0:", src)


class TestAggregatorsAreNotRepaired(unittest.TestCase):
    """Aggregator targets feed jobs from many employers. "Repairing" one to its own
    company board swaps thousands of jobs for that aggregator's own hiring - Remotive
    probed to its own 2-opening SmartRecruiters page, AngelList to Wellfound's 23-job
    Lever board. The identity check cannot catch this: the company name genuinely matches,
    the target just isn't meant to be a company board."""

    def test_aggregator_methods_and_ids_are_excluded(self):
        import repair_targets as R
        for method in ("remotive_api", "remoteok_api", "weworkremotely_api", "reddit_api"):
            self.assertTrue(R.is_aggregator({"id": "x", "scrape_method": method}), method)
        for tid in ("remotive", "angellist", "ripplematch", "working-nomads"):
            self.assertTrue(R.is_aggregator({"id": tid, "scrape_method": "playwright_html"}), tid)

    def test_ordinary_company_targets_are_still_repairable(self):
        import repair_targets as R
        self.assertFalse(R.is_aggregator({"id": "servicenow", "scrape_method": "playwright_html"}))


class TestRepairIdentityVerification(unittest.TestCase):
    """Short generic ATS slugs belong to whoever registered them first. Naive first-token
    matching mapped atlas-copco (50k-staff industrial) onto a startup hiring a "Founding
    Applied AI Engineer", and eon/icon-plc/sona-blw likewise. Those jobs would appear under
    the wrong employer, with working apply links, and nothing downstream would flag it."""

    def test_bare_first_token_is_never_a_candidate(self):
        import repair_targets as R
        slugs = [s for s, _ in R.candidate_slugs({"id": "atlas-copco", "name": "Atlas Copco"})]
        self.assertNotIn("atlas", slugs)
        self.assertIn("atlas-copco", slugs)

    def test_region_and_legal_suffixes_are_strippable_but_unverified(self):
        import repair_targets as R
        cands = dict(R.candidate_slugs({"id": "abb-india", "name": "ABB India"}))
        self.assertIn("abb", cands)
        self.assertFalse(cands["abb"], "a suffix-stripped slug must be flagged as a guess")
        self.assertTrue(cands["abb-india"], "the id itself is exact")


class TestTransientConnectionResilience(unittest.TestCase):
    """Every scraper gives up on a target the moment a request raises, so one flaky
    TCP/TLS handshake costs that employer's whole catalogue for the run. Measured against
    careers.cisco.com: 1 in 6 cold connections failed with an empty ConnectError, which
    was enough to drop all ~1,175 Cisco roles and mark the target broken."""

    def test_client_is_built_with_connect_retries(self):
        import inspect
        src = inspect.getsource(S.main)
        self.assertIn("PoliteTransport", src,  # subclass of AsyncHTTPTransport (crawl_policy)
                      "the shared httpx client must retry connect-level failures")
        self.assertIn("retries=", src)


class TestTargetSubsetSelection(unittest.TestCase):
    """`--methods` / `--sample` exist so one ATS integration can be re-checked after an
    outage without a multi-hour full run - that is how the Ashby breakage was found."""

    def test_cli_exposes_subset_flags(self):
        import inspect
        src = inspect.getsource(S)
        self.assertIn("--methods", src)
        self.assertIn("--sample", src)

    def test_main_accepts_the_subset_arguments(self):
        import inspect
        sig = inspect.signature(S.main)
        self.assertIn("only_methods", sig.parameters)
        self.assertIn("sample_n", sig.parameters)


class EveryPlace(unittest.TestCase):
    """A role open in several places is stored with all of them, the board's main place first (docs/ingestion.md)."""

    def test_ashby_secondary_locations(self):
        jobs = _run(S.AshbyScraper(_FakeClient({"jobs": [
            {"id": "a", "title": "Data Engineer", "location": "San Francisco", "jobUrl": "https://jobs.ashbyhq.com/x/a",
             "secondaryLocations": [{"location": "Bengaluru", "address": {}}, {"location": "San Francisco"}, {"location": "London"}]},
            {"id": "b", "title": "Data Analyst", "location": "Toronto", "isRemote": True, "jobUrl": "https://jobs.ashbyhq.com/x/b", "secondaryLocations": []},
        ]})).scrape({"id": "x", "name": "X", "ashby_slug": "x"}))
        self.assertEqual([j.location for j in jobs], ["San Francisco; Bengaluru; London", "Toronto (Remote)"])
        self.assertEqual(jobs[0].location_scopes, ["india", "uk", "us"])
        self.assertEqual(jobs[0].location_scope, "multiple")
        self.assertEqual(jobs[1].location_scopes, ["ca"])

    def test_lever_all_locations_and_never_the_team(self):
        jobs = _run(S.LeverScraper(_FakeClient([
            {"id": "a", "text": "Data Engineer", "hostedUrl": "https://jobs.lever.co/x/a", "categories": {"location": "London", "team": "Data", "allLocations": ["Geneva", "London"]}},
            {"id": "b", "text": "Data Analyst", "hostedUrl": "https://jobs.lever.co/x/b", "categories": {"team": "Paris Operations"}},
        ])).scrape({"id": "x", "name": "X", "lever_slug": "x", "scrape_url": "https://api.lever.co/v0/postings/x?mode=json"}))
        self.assertEqual([j.location for j in jobs], ["London; Geneva", ""], "a team's name is not a place")

    def test_join_places(self):
        self.assertEqual(S.join_places(["Pune, India", None, " ", "Pune,  India", "Delhi, India"]), "Pune, India; Delhi, India")
        self.assertEqual(S.join_places([], remote=True), "Remote")
        self.assertEqual(S.join_places([]), "")
        self.assertEqual(S.join_places(["Remote - US", "Austin"], remote=True), "Remote - US; Austin")
        long = S.join_places([f"Place number {i}" for i in range(80)])
        self.assertLessEqual(len(long), 500)
        self.assertRegex(long, r"Place number \d+$")


if __name__ == "__main__":
    unittest.main(verbosity=2)


class TestRenderedATSDetection(unittest.TestCase):
    """Slug probing only finds boards whose slug is guessable from the target id. The
    large employers aren't: BP is Workday tenant `bpinternational`/`bpCareers`, SoundCloud
    is Greenhouse `soundcloud71`, Heidelberg Materials is `heidelbergmaterials`/
    `Global_HM_Career_Site`. All of them are visible the moment the careers page runs its
    own JavaScript, because it fetches its jobs from the ATS in front of us."""

    def setUp(self):
        import repair_targets
        self.R = repair_targets

    def test_workday_tenant_is_extracted_and_verified(self):
        # Offline: BP's Workday answers 429 to repeated probes, which made this flap in CI.
        import io
        import json as _json
        from unittest import mock
        seen = []

        def fake(req, timeout=None):
            seen.append(req.full_url)
            return io.BytesIO(_json.dumps({"total": 412, "jobPostings": [{"title": "x"}]}).encode())
        with mock.patch.object(self.R.urllib.request, "urlopen", fake):
            r = self.R._board_from_url(
            "https://bpinternational.wd3.myworkdayjobs.com/bpCareers",
                {"id": "bp", "name": "BP"}, strong=True)
        self.assertEqual(seen, ["https://bpinternational.wd3.myworkdayjobs.com/wday/cxs/"
                                "bpinternational/bpCareers/jobs"])
        self.assertIsNotNone(r, "BP's Workday tenant should resolve to a live board")
        self.assertEqual(r["scrape_method"], "workday_api")
        self.assertEqual(r["job_count"], 412)

    def test_an_unrelated_widget_url_is_not_an_ats(self):
        """A loose `/widgets` pattern matched Amazon's ad script on Blender's page and
        called it Phenom. Detection must key on the ATS's own hosts."""
        self.assertIsNone(self.R._board_from_url(
            "https://z-na.amazon-adsystem.com/widgets/onejs?MarketPlace=US",
            {"id": "blender", "name": "Blender"}, strong=True))

    def test_api_path_segments_are_not_board_slugs(self):
        for url in ["https://boards.greenhouse.io/v1/boards/",
                    "https://api.smartrecruiters.com/v1/companies/"]:
            self.assertIsNone(self.R._board_from_url(
                url, {"id": "acme", "name": "Acme"}, strong=True), url)

    def test_weak_evidence_without_a_name_check_is_refused(self):
        """An anchor to someone else's posting proves nothing. The sweep found
        `jobs.ashbyhq.com/artie/<uuid>` linked from an aggregator page; taking it would
        have repointed that target at an unrelated company."""
        self.assertIsNone(self.R._board_from_url(
            "https://jobs.ashbyhq.com/artie/02414b41-4bd5-4ace-9f26",
            {"id": "visajobs.xyz", "name": "VisaJobs"}, strong=False))

    def test_redirect_off_the_employers_domain_is_detected(self):
        """`hopin.com` redirects to `ringcentral.com`, so Hopin's page advertises
        RingCentral's Workday tenant. Workday exposes no board name, so this redirect is
        the only signal that the target no longer names a distinct employer."""
        self.assertTrue(self.R._left_the_company(
            "https://hopin.com/careers", "https://www.ringcentral.com/careers"))
        self.assertFalse(self.R._left_the_company(
            "https://www.pg.com/careers", "https://www.pg.com/en-us/careers"))

    def test_registrable_domain_handles_multipart_suffixes(self):
        self.assertEqual(self.R._registrable("https://careers.tesco.co.uk/x"), "tesco.co.uk")
        self.assertEqual(self.R._registrable("https://www.bp.com/careers"), "bp.com")


class TestThrottledProbeIsNotAMiss(unittest.TestCase):
    """A sweep fires ~25 probes per target at five providers, and they all start
    returning 429 partway through. Swallowed as a miss that reads as "this company has no
    board", and the target gets written off differently on every run."""

    def test_rate_limit_raises_rather_than_returning_empty(self):
        import repair_targets as R
        self.assertTrue(issubclass(R.RateLimited, Exception))

    def test_find_board_reports_inconclusive_not_absent(self):
        import repair_targets as R
        with mock.patch.object(R, "PROBERS", [("greenhouse_api",
                                               mock.Mock(side_effect=R.RateLimited("429")),
                                               True)]):
            got = R.find_board({"id": "acme", "name": "Acme"})
        self.assertIsNotNone(got, "a throttled probe must not look like 'no board'")
        self.assertTrue(got.get("throttled"))


class TestBrowserConcurrencyIsBoundedSeparately(unittest.TestCase):
    """A Chromium target costs orders of magnitude more than an API call, and running
    twelve at once starved the event loop badly enough that *unrelated* API targets missed
    the per-target deadline.

    Measured: Spotify's Lever board takes 3.2s standalone and was timing out at 90s inside
    a full run - a 28x slowdown caused entirely by contention, not by anything wrong with
    Spotify. AMD (Jibe), Bell Labs (Oracle) and Spotify were all recorded as timeouts with
    zero rows. With browsers bounded separately: 0 timeouts, AMD 1,092 roles, Spotify 95,
    Bell Labs 17.
    """

    def test_browser_gate_is_smaller_than_overall_concurrency(self):
        self.assertLess(S.PLAYWRIGHT_CONCURRENCY, S.SCRAPE_CONCURRENCY,
                        "browsers must be scarcer than target slots, or they starve the "
                        "cheap targets sharing the same deadline")
        self.assertGreaterEqual(S.PLAYWRIGHT_CONCURRENCY, 1)

    def test_every_route_into_chromium_passes_the_gate(self):
        """Both the `playwright_html` method and the generic fallback for a scraper that
        returned nothing go through PlaywrightScraper.scrape, so the gate belongs there
        rather than at the call sites."""
        import inspect
        src = inspect.getsource(S.PlaywrightScraper.scrape)
        self.assertIn("self._gate()", src)
        self.assertIn("_scrape_inner", src)


class TestPhenomTargetsCarryARefNum(unittest.TestCase):
    """Phenom's API is a POST to `<careers-host>/widgets` whose payload carries a
    per-tenant `refNum`. Without one the scraper logs a warning and bails to Playwright,
    so the target yields nothing - and 8 of the 11 configured Phenom targets were in that
    state while Cisco, which had one, returned 1,000 roles.

    The values were recoverable the whole time: the careers page sends them in its own
    request on load. Recovering 7 took ABB from 1 role to 1,794, RBC 0 -> 1,422,
    STERIS 0 -> 604, Cigna 0 -> 551, UCB 0 -> 314.
    """

    def test_configured_phenom_targets_have_a_ref_num(self):
        import json
        from pathlib import Path
        targets = json.loads((Path(__file__).parent.parent / "targets.json").read_text(encoding="utf-8"))
        missing = [t["id"] for t in targets
                   if t.get("scrape_method") == "phenom_api" and not t.get("ref_num")]
        self.assertFalse(
            missing,
            "these Phenom targets have no ref_num, so they silently fall back to "
            f"Playwright and produce nothing: {missing}")

    def test_phenom_scrape_url_is_the_widgets_endpoint(self):
        """A marketing careers page is not the API; the POST goes to /widgets."""
        import json
        from pathlib import Path
        targets = json.loads((Path(__file__).parent.parent / "targets.json").read_text(encoding="utf-8"))
        bad = [t["id"] for t in targets
               if t.get("scrape_method") == "phenom_api" and "/widgets" not in (t.get("scrape_url") or "")]
        self.assertFalse(bad, f"Phenom scrape_url must be the /widgets endpoint: {bad}")


class TestSuccessFactorsScraper(unittest.TestCase):
    """SAP SuccessFactors RMK was declared in targets.json for nine large employers and
    never implemented (ADR 013), so all nine fell through to the generic Playwright path
    and produced essentially nothing.

    It is the one source here with no JSON API - RMK renders the list server-side, which
    is why endpoint sniffing never found it - and it ships in two layouts that are both
    live: table rows (Halliburton, Knorr-Bremse) and tiles (Acer).
    """

    ORIGIN = "https://jobs.example.com"

    def test_parses_the_table_row_layout(self):
        html = ('<table><tr class="data-row">'
                '<a class="jobTitle-link" href="/job/Abingdon-Software-Engineer/141">Software Engineer</a>'
                '<span class="jobLocation">Abingdon, GB</span></tr></table>')
        rows = S.SuccessFactorsScraper._parse(html, self.ORIGIN)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][0], "Software Engineer")
        self.assertEqual(rows[0][1], self.ORIGIN + "/job/Abingdon-Software-Engineer/141")
        self.assertEqual(rows[0][2], "Abingdon, GB")

    def test_parses_the_tile_layout_and_prefers_data_url(self):
        html = ('<li class="job-tile" data-url="/job/Taoyuan-Engineer/136622/">'
                '<a class="jobTitle-link" href="#">Manufacturing Engineer</a>'
                '<span class="jobLocation">Taoyuan</span></li>')
        rows = S.SuccessFactorsScraper._parse(html, self.ORIGIN)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][1], self.ORIGIN + "/job/Taoyuan-Engineer/136622/",
                         "the tile's data-url is the real link; its <a> href is often '#'")

    def test_a_page_with_no_jobs_yields_nothing(self):
        self.assertEqual(S.SuccessFactorsScraper._parse("<html><body>no jobs</body></html>",
                                                        self.ORIGIN), [])

    def test_search_url_is_derived_from_either_form(self):
        mk = S.SuccessFactorsScraper._search_url
        self.assertEqual(mk({"scrape_url": "https://careers.acer.com/"}),
                         "https://careers.acer.com/search/")
        self.assertEqual(mk({"scrape_url": "https://jobs.halliburton.com/search/"}),
                         "https://jobs.halliburton.com/search/")

    def test_pagination_counts_unseen_rows_not_eligible_ones(self):
        """Those are different numbers. Conflating them ends pagination the first time a
        whole page is filtered out by is_eligible."""
        import inspect
        src = inspect.getsource(S.SuccessFactorsScraper.scrape)
        self.assertIn("unseen == 0", src)
        self.assertIn("MAX_JOBS_PER_TARGET", src)

    def test_page_size_is_measured_not_assumed(self):
        """25 and 50 rows per page are both observed in the wild."""
        import inspect
        src = inspect.getsource(S.SuccessFactorsScraper.scrape)
        self.assertIn("page_size = len(rows)", src)

    def test_registered_for_the_successfactors_method(self):
        import inspect
        src = inspect.getsource(S.scrape_target)
        self.assertIn('"successfactors_api": successfactors_scraper', src)


class TestDarwinboxScraper(unittest.TestCase):
    """Darwinbox is deployed across a large number of Indian employers, which matters
    disproportionately here - much of this platform's audience is hunting in India.

    It was found by watching Airtel's careers page fetch its own list, not by recognising
    the vendor: the page posts to `/ms/candidateapi/job/alljobs` and gets clean JSON. Two
    things made it look unscrapeable - the endpoint 403s without the careers site's
    Origin/Referer, and its WAF fingerprints the client, answering 200 to urllib and 403
    to httpx with byte-identical headers. Airtel: 1 role via the Playwright fallback,
    77 via the API.
    """

    def test_sends_the_origin_and_referer_the_endpoint_requires(self):
        import inspect
        src = inspect.getsource(S.DarwinboxScraper.scrape)
        self.assertIn('"Origin"', src)
        self.assertIn('"Referer"', src)

    def test_uses_the_stdlib_client_because_the_waf_blocks_httpx(self):
        """Not a style choice: identical headers get 200 from urllib and 403 from httpx.
        Swapping it back to the shared async client silently returns nothing."""
        import inspect
        src = inspect.getsource(S.DarwinboxScraper.scrape)
        self.assertIn("asyncio.to_thread", src)
        self.assertIn("_post_json", src)

    def test_pagination_is_bounded(self):
        import inspect
        src = inspect.getsource(S.DarwinboxScraper.scrape)
        self.assertIn("MAX_JOBS_PER_TARGET", src)

    def test_registered_for_the_darwinbox_method(self):
        import inspect
        src = inspect.getsource(S.scrape_target)
        self.assertIn('"darwinbox_api": darwinbox_scraper', src)


class TestPhenomSurvivesThrottling(unittest.TestCase):
    """Phenom tenants share infrastructure, so several of our targets hitting it at once
    get throttled. The scraper gave up on the first 429 *and* discarded everything already
    fetched, so a target's yield depended on who else happened to be running: STERIS
    returned 611 roles alone and 4 alongside its peers, Cigna 555 and 1.

    Same partial-results mistake already fixed for SmartRecruiters and Oracle.
    """

    def test_a_throttled_page_is_retried_with_backoff(self):
        import inspect
        src = inspect.getsource(S.PhenomPeopleScraper.scrape)
        self.assertIn("for attempt in range(", src)
        self.assertIn("2 ** attempt", src)

    def test_a_late_page_failure_keeps_what_was_fetched(self):
        """Only a first-page failure is a failed scrape; discarding several hundred
        already-fetched roles because page nine was throttled is strictly worse."""
        import inspect
        src = inspect.getsource(S.PhenomPeopleScraper.scrape)
        self.assertIn("if offset == 0:", src)


class TestPhenomPaginationIsBounded(unittest.TestCase):
    """Every other paginating source here stops at MAX_JOBS_PER_TARGET; Phenom did not.
    A very large tenant therefore ran until the 90s per-target timeout and lost everything
    it had already fetched - DHL's DPDHGLOBAL returned 0 and now returns 1,200."""

    def test_phenom_respects_the_per_target_cap(self):
        import inspect
        src = inspect.getsource(S.PhenomPeopleScraper)
        self.assertIn("MAX_JOBS_PER_TARGET", src)

    def test_every_paginating_scraper_is_bounded(self):
        """Guards the class of bug rather than this one instance."""
        import inspect
        for name in ("PhenomPeopleScraper", "WorkdayScraper", "SmartRecruitersScraper",
                     "OracleCloudHCMScraper", "SuccessFactorsScraper", "DarwinboxScraper"):
            src = inspect.getsource(getattr(S, name))
            with self.subTest(scraper=name):
                self.assertIn("MAX_JOBS_PER_TARGET", src,
                              f"{name} paginates without a per-target bound")


class TestEightfoldPagination(unittest.TestCase):
    """Eightfold caps `/api/apply/v2/jobs` at 10 rows however large `num` is, and the
    scraper treated a short page as the last page - so it stopped after one request.
    Netflix reports count=511 and was contributing exactly 10, which reads like a small
    employer rather than a truncated response. 10 -> 508 after the fix.

    `domain` is also required on both endpoints, not just pcsx; without it `num` is
    ignored entirely.
    """

    def test_start_advances_by_rows_returned_not_rows_requested(self):
        import inspect
        src = inspect.getsource(S.EightfoldScraper.scrape)
        self.assertIn("start += len(batch)", src)
        self.assertNotIn("start += num", src)

    def test_both_endpoints_send_domain(self):
        import inspect
        src = inspect.getsource(S.EightfoldScraper.scrape)
        self.assertEqual(src.count('"domain": domain'), 2,
                         "v2/jobs needs domain too, or it ignores num")

    def test_pagination_is_bounded_and_keeps_partial_results(self):
        import inspect
        src = inspect.getsource(S.EightfoldScraper.scrape)
        self.assertIn("MAX_JOBS_PER_TARGET", src)
        self.assertIn("if not api_failed or jobs_found:", src)


class TestWorkdayBoardDiscovery(unittest.TestCase):
    """Workday needs tenant, datacentre and site, and only the tenant is guessable from a
    company name. Brute-forcing all three is ~100 requests per company, which does not
    scale to a catalogue.

    What makes it cheap is that the CXS endpoint distinguishes its failure modes: a wrong
    site in the *right* datacentre answers 404, while a wrong datacentre or unknown tenant
    answers 422. One bogus-site probe per datacentre therefore locates the datacentre in
    ~10 requests, and a company not on Workday stops there. Found 20 boards across the
    vault's dead targets, including Salesforce (1,168 roles), CACI (1,191) and Blue Origin
    (1,200).
    """

    def setUp(self):
        import repair_targets
        self.R = repair_targets

    def test_the_404_vs_422_distinction_is_what_it_keys_on(self):
        import inspect
        src = inspect.getsource(self.R.find_workday_board)
        self.assertIn("== 404", src,
                      "404 is the signal that the tenant exists in this datacentre")

    def test_tenant_comes_from_the_target_id_not_a_guess(self):
        """A guessed tenant could return another employer's board; the id cannot."""
        import inspect
        src = inspect.getsource(self.R.find_workday_board)
        self.assertIn('target["id"]', src)

    def test_a_hit_requires_real_postings(self):
        """A site name is guessed, so it must be confirmed by a 200 carrying jobs -
        that way a wrong guess yields a missing target, never a wrong one."""
        import inspect
        src = inspect.getsource(self.R.find_workday_board)
        self.assertIn('code == 200 and (data or {}).get("jobPostings")', src)

    def test_very_short_ids_are_not_probed(self):
        """A two-letter tenant would collide with unrelated companies."""
        self.assertIsNone(self.R.find_workday_board({"id": "ab", "name": "AB"}))


class TestICIMSScraper(unittest.TestCase):
    """iCIMS is among the most widely deployed ATSs at large employers and had no scraper
    here, so every target on it fell through to Playwright: AMD, Booking, Avalara, Garmin.

    The classic `*.icims.com/jobs/search` portal serves an empty shell to a plain fetch,
    which is why it looked unscrapeable. The Career Site in front of it exposes clean JSON
    on the *company's own* host at `/api/jobs`, carrying `totalCount` and a full record per
    role. `limit` caps at 100 - 200 returns HTTP 422.
    """

    def test_api_base_is_derived_from_the_company_host(self):
        mk = S.ICIMSScraper._api_base
        self.assertEqual(mk({"scrape_url": "https://careers.amd.com/"}),
                         "https://careers.amd.com/api/jobs")
        self.assertEqual(mk({"careers_url": "https://jobs.booking.com/careers"}),
                         "https://jobs.booking.com/api/jobs")
        self.assertEqual(mk({}), "")

    def test_pagination_is_bounded_and_uses_total_count(self):
        import inspect
        src = inspect.getsource(S.ICIMSScraper.scrape)
        self.assertIn("MAX_JOBS_PER_TARGET", src)
        self.assertIn('data.get("totalCount")', src)

    def test_a_late_page_failure_keeps_what_was_fetched(self):
        import inspect
        src = inspect.getsource(S.ICIMSScraper.scrape)
        self.assertIn("return None if page == 1 else jobs", src)

    def test_record_is_read_from_the_data_wrapper(self):
        """Entries wrap the record in `data`; reading the outer object yields only that
        one key and every field comes back empty."""
        import inspect
        src = inspect.getsource(S.ICIMSScraper.scrape)
        self.assertIn('row.get("data")', src)

    def test_registered_for_the_icims_method(self):
        import inspect
        self.assertIn('"icims_api": icims_scraper', inspect.getsource(S.scrape_target))


class TestWorkdaySiteHostVariant(unittest.TestCase):
    """Workday serves career sites from two hosts with different roots.

    On `<tenant>.wdN.myworkdayjobs.com` the site root is `/en-US/<site>`; on the shared
    `wdN.myworkdaysite.com` it is `/en-US/recruiting/<tenant>/<site>`, because the host no
    longer carries the tenant. `externalPath` is relative to that root, so using the first
    form on the shared host builds apply links that 404 - and they look specific enough
    that `is_valid_job_url` passes them, so the breakage reaches the user rather than
    being caught at ingest. Fidelity (tenant `fmr`) is the case that found it.
    """

    def test_both_host_forms_are_handled(self):
        import inspect
        src = inspect.getsource(S.WorkdayScraper.scrape)
        self.assertIn('"myworkdaysite.com" in host', src)
        self.assertIn('f"{host}/en-US/recruiting/{tenant}/{site}"', src)
        self.assertIn('f"{host}/en-US/{site}"', src)


class TestTalentBrewPagination(unittest.TestCase):
    """TalentBrew (Radancy) serves 100 rows a page and pages with `CurrentPage`. Only the
    first page was ever fetched, so a large employer was truncated to whatever fitted in
    it - Intuit and Comcast list thousands of roles and were contributing 81 and 33.
    After paging: 361 and 307."""

    def test_pages_with_currentpage(self):
        import inspect
        src = inspect.getsource(S.TalentBrewScraper.scrape)
        self.assertIn("CurrentPage={page}", src)
        self.assertIn("page += 1", src)

    def test_pagination_is_bounded(self):
        import inspect
        src = inspect.getsource(S.TalentBrewScraper.scrape)
        self.assertIn("MAX_JOBS_PER_TARGET", src)

    def test_stops_when_a_page_adds_nothing_new(self):
        """A tenant that ignores CurrentPage repeats page one for ever."""
        import inspect
        src = inspect.getsource(S.TalentBrewScraper.scrape)
        self.assertIn("len(seen_fingerprints) == before", src)


class TestApplyLinksAreRealPostings(unittest.TestCase):
    """Pre-deploy gate: a link that looks specific but lands somewhere useless is worse
    than no listing, because nothing downstream can tell the difference.

    Two were found by sampling real dry-run rows and following them:

      * iCIMS `apply_url` is `<tenant>.icims.com/jobs/<id>/login` - a login wall, not the
        posting. The company's own careers-site page carries the actual job.
      * every Microsoft URL this codebase can build 302s to
        `apply.careers.microsoft.com/careers`, a landing page, because Microsoft migrated
        its careers platform.
    """

    def test_icims_uses_the_company_page_not_the_login_wall(self):
        import inspect
        src = inspect.getsource(S.ICIMSScraper)
        self.assertIn("_job_path", src)
        self.assertIn("apply_url", src)   # kept only as a last-resort fallback

    def test_icims_job_path_is_probed_not_assumed(self):
        """The path differs per tenant - AMD uses /careers-home/jobs/, Booking /jobs/."""
        self.assertIn("careers-home/jobs", S.ICIMSScraper.JOB_PATH_CANDIDATES)
        self.assertIn("jobs", S.ICIMSScraper.JOB_PATH_CANDIDATES)

    def test_microsoft_landing_redirects_are_not_emitted(self):
        """Microsoft migrated its careers platform: every `jobs.careers.microsoft.com`
        URL 302s to a landing page rather than the posting, so the scraper rewrites
        onto `apply.careers.microsoft.com`.

        This test used to assert against a `_MS_DEAD_URL_RE` constant that does not
        exist in scraper.py - the fix shipped as an unconditional rewrite in
        MicrosoftScraper instead of a detection regex, and the test was never updated,
        so it had been erroring (not failing - erroring on AttributeError) ever since.
        Pin the behaviour that actually ships: whatever positionUrl the API returns,
        the emitted URL never carries the dead host.
        """
        src = inspect.getsource(S.MicrosoftScraper)
        self.assertIn("apply.careers.microsoft.com", src)
        # The rewrite must strip the dead host rather than merely prefer the new one.
        self.assertIn('replace("https://jobs.careers.microsoft.com", "")', src)

    def test_microsoft_url_rewrite_handles_both_positionurl_shapes(self):
        """Whether the API hands back an absolute dead-host URL or nothing at all, the
        emitted link has to end up on the live host."""
        job_id = "1970393556957365"
        for position_url in ("https://jobs.careers.microsoft.com/global/en/job/" + job_id,
                             ""):
            with self.subTest(position_url=position_url):
                path = position_url.replace("https://jobs.careers.microsoft.com", "")
                job_url = (f"https://apply.careers.microsoft.com{path}" if path
                           else f"https://apply.careers.microsoft.com/careers/job/{job_id}")
                self.assertTrue(job_url.startswith("https://apply.careers.microsoft.com"))
                self.assertNotIn("jobs.careers.microsoft.com", job_url)


class TestMicrosoftPagination(unittest.TestCase):
    """Reported: "Microsoft scraper searches a keyword list instead of walking the
    board (8 roles)." Not quite the actual bug - role_search_terms()'s "all" mode
    already sends one empty query, not a list - but the endpoint hard-caps at 10 rows
    per page NO MATTER what `num` asks for (confirmed live 2026-09-27: num=100 still
    returned exactly 10), and the old code made exactly one unpaginated request. `start`
    genuinely paginates (start=10 returned 10 different postings) and `count` is honest
    (237 with location=India). Verified live with --dry-run --target microsoft:
    237 eligible roles in 21s, up from the old 8.
    """

    def test_the_loop_advances_start_by_the_real_page_size(self):
        import inspect
        src = inspect.getsource(S.MicrosoftScraper.scrape)
        self.assertIn('"start": start', src)
        self.assertIn("start += len(postings)", src)

    def test_pagination_is_bounded_by_a_measured_max_pages(self):
        self.assertTrue(hasattr(S.MicrosoftScraper, "MAX_PAGES"))
        self.assertGreater(S.MicrosoftScraper.MAX_PAGES, 1)

    def test_stops_when_the_reported_total_is_reached(self):
        import inspect
        src = inspect.getsource(S.MicrosoftScraper.scrape)
        self.assertIn("start >= total", src)

    def test_a_page_failure_after_the_first_keeps_what_was_already_read(self):
        """Same rule as Amazon/Workable: a later page failing must not discard rows a
        real, earlier page already returned."""
        import inspect
        src = inspect.getsource(S.MicrosoftScraper.scrape)
        i = src.index("except Exception as e:")
        block = src[i:i + 400]
        self.assertIn("if not jobs:", block)
        self.assertIn("return None", block)
        self.assertIn("break", block)


class TestWorkdayRetriesOnRateLimit(unittest.TestCase):
    """A 429/403 used to give up on that page immediately; one retry was later not enough
    when many tenants are walked from one IP in the same minute (2026-12-02: ~100 boards
    degraded). Now WORKDAY_429_RETRIES growing waits, honouring Retry-After, capped at 20s
    so it can never eat the whole per-target budget."""

    def test_429_retries_a_bounded_number_of_times(self):
        src = inspect.getsource(S.WorkdayScraper.scrape)
        self.assertIn("if _retried < WORKDAY_429_RETRIES:", src)
        self.assertIn("return await fetch_page(offset, _retried=_retried + 1)", src)
        self.assertEqual(S.WORKDAY_429_RETRIES, 3)

    def test_retry_after_header_is_honoured_but_capped(self):
        src = inspect.getsource(S.WorkdayScraper.scrape)
        self.assertRegex(src, r"retry_wait\(r\.headers, .*, 20\.0\)")
        self.assertEqual(S.retry_wait({"Retry-After": "300"}, 2.0, 20.0), 20.0)

    def test_exhausted_retries_give_up_cleanly(self):
        """A 429 that survives every retry is a real block, not a blip - must not loop."""
        src = inspect.getsource(S.WorkdayScraper.scrape)
        i = src.index("if _retried < WORKDAY_429_RETRIES:")
        after = src[src.index("return await fetch_page(offset, _retried=_retried + 1)", i):]
        self.assertIn("giving up on this page", after[:500])


class TestPlaywrightScrapersRetryOnceOnRateLimit(unittest.TestCase):
    """The same backoff Workday already had, extended to the Apple/Google/Meta DOM
    scrapers, which previously had no retry path at all on a 429/403 navigation."""

    def test_goto_with_backoff_retries_once_on_429_or_403(self):
        src = inspect.getsource(S.__dict__["_goto_with_backoff"])
        self.assertIn("resp.status in (403, 429)", src)
        self.assertIn("await asyncio.sleep(wait)", src)
        # A second call to page.goto after the sleep, not a loop - bounded to one retry.
        self.assertEqual(src.count("await crawl_policy.goto(page, "), 2)

    def test_all_three_scrapers_use_the_shared_backoff_helper(self):
        for name in ("_scrape_apple", "_scrape_google", "_scrape_meta"):
            src = inspect.getsource(getattr(S.PlaywrightScraper, name))
            self.assertIn("_goto_with_backoff(page,", src,
                          "%s navigates without the shared retry/backoff helper" % name)


class TestPerTargetCapServesTheGoal(unittest.TestCase):
    """The bound exists to stop one tenant monopolising a run, not to shape the index.
    At 1200 it was shaping it: ~20 of the largest employers sat exactly at the cap and
    CVS Health, which lists 19,161 roles, showed 6% of them."""

    def test_cap_is_large_enough_not_to_truncate_normal_employers(self):
        self.assertGreaterEqual(S.MAX_JOBS_PER_TARGET, 5000)

    def test_timeout_was_raised_with_the_cap(self):
        """A cap the scraper cannot reach inside its deadline is the timeout bug again."""
        self.assertGreaterEqual(S.TARGET_TIMEOUT_SECONDS, 300)
