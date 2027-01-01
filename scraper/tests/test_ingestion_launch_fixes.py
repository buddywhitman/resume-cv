"""Regression tests for the pre-launch ingestion audit (2026-09-28).

Each class names the measured failure it guards against. No DB, no network: scrapers are
driven through httpx.MockTransport or stub objects, and the DB layer through a fake
cursor.
"""
import asyncio
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import httpx

import scraper as S
import repair_targets as R
import discover_targets as D
import hierarchical_tagger as H
import taxonomy

SRC = open(os.path.join(HERE, "scraper.py"), encoding="utf-8").read()
TARGETS = json.load(open(os.path.join(HERE, "targets.json"), encoding="utf-8"))
BY_ID = {t["id"]: t for t in TARGETS}


def _job(title, location, url):
    return S.JobPosting(target_id="t", company="Acme", title=title, url=url, location=location)


class _Stub:
    def __init__(self, result):
        self.result = result

    async def scrape(self, target):
        return self.result


def _scrape_target(target, primary, pw):
    """scrape_target with every scraper slot filled by `primary` except Playwright."""
    return asyncio.run(S.scrape_target(target, *([primary] * 18), pw))


class TestRegionalDedupIsGone(unittest.TestCase):
    """deduplicate_regional_jobs kept only the Asia copy of any title posted in several
    regions - measured 116/888 Databricks, 30/701 Stripe, 19/916 Veeva real roles dropped
    per run, then retired by the stale purge. ADR 020's URL fingerprint is the dedup."""

    def test_same_title_in_two_regions_both_survive(self):
        jobs = [_job("Software Engineer", "Bengaluru, India", "https://x.com/jobs/1"),
                _job("Software Engineer", "San Francisco, CA", "https://x.com/jobs/2")]
        out = _scrape_target({"id": "t", "name": "Acme", "scrape_method": "greenhouse_api",
                              "scrape_url": "https://boards-api.greenhouse.io/v1/boards/x/jobs"},
                             _Stub(jobs), _Stub([]))
        self.assertEqual({j.location for j in out}, {"Bengaluru, India", "San Francisco, CA"})

    def test_the_function_no_longer_exists(self):
        self.assertNotIn("deduplicate_regional_jobs", SRC)


class TestPartialReadsDoNotPurge(unittest.TestCase):
    """A read that is not the whole board must never trigger the stale purge."""

    def setUp(self):
        import tempfile
        from pathlib import Path
        self._tmp = tempfile.TemporaryDirectory()
        self._old = S.custom_site_reader.STATE_DIR
        S.custom_site_reader.STATE_DIR = Path(self._tmp.name)
        S.WORKDAY_PACER.interval = S.WORKDAY_MIN_INTERVAL

    def tearDown(self):
        S.custom_site_reader.STATE_DIR = self._old
        self._tmp.cleanup()

    def _collect(self, coro_fn):
        sink = []
        token = S.read_incomplete_ctx.set(sink)
        try:
            result = coro_fn()
        finally:
            S.read_incomplete_ctx.reset(token)
        return result, sink

    def test_the_generic_fallback_marks_the_read_incomplete(self):
        """Postman: Greenhouse 404 -> fallback read the marketing site -> purge retired
        every real Postman row while the status stayed ok."""
        target = {"id": "t", "name": "Acme", "scrape_method": "greenhouse_api",
                  "scrape_url": "https://boards-api.greenhouse.io/v1/boards/x/jobs",
                  "careers_url": "https://acme.com/careers"}
        rows = [_job("Software Engineer", "Remote", "https://acme.com/careers/jobs/1")]
        out, sink = self._collect(lambda: _scrape_target(target, _Stub(None), _Stub(rows)))
        self.assertEqual(len(out), 1)
        self.assertTrue(sink and "fallback" in sink[0])

    def test_a_clean_api_read_is_complete(self):
        target = {"id": "t", "name": "Acme", "scrape_method": "greenhouse_api",
                  "scrape_url": "https://boards-api.greenhouse.io/v1/boards/x/jobs"}
        rows = [_job("Software Engineer", "Remote", "https://boards.greenhouse.io/x/jobs/1")]
        _, sink = self._collect(lambda: _scrape_target(target, _Stub(rows), _Stub([])))
        self.assertEqual(sink, [])

    def test_workday_keeps_the_pages_it_got_and_flags_the_one_it_missed(self):
        def handler(request):
            if request.method == "GET":
                return httpx.Response(200, text="")
            off = json.loads(request.content)["offset"]
            if off == 20:
                return httpx.Response(500)
            page = [{"title": f"Software Engineer {off + i}", "locationsText": "Remote",
                     "externalPath": f"/job/x_{off + i}"} for i in range(20)]
            return httpx.Response(200, json={"total": 60 if off == 0 else 0,
                                             "jobPostings": page})

        async def run():
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
                return await S.WorkdayScraper(c).scrape({
                    "id": "wd", "name": "Acme",
                    "scrape_url": "https://acme.wd1.myworkdayjobs.com/wday/cxs/acme/Ext/jobs"})

        jobs, sink = self._collect(lambda: asyncio.run(run()))
        self.assertEqual(len(jobs), 40, "the rows that did arrive must be kept")
        self.assertTrue(any("offset 20" in s for s in sink))

    def test_workday_reads_the_pages_it_missed_first_next_run(self):
        """A board too big for one budget must converge: failed offsets lead the next run."""
        seen = []
        broken = {40}

        def handler(request):
            if request.method == "GET":
                return httpx.Response(200, text="")
            off = json.loads(request.content)["offset"]
            seen.append(off)
            if off in broken:
                return httpx.Response(500)
            page = [{"title": f"Software Engineer {off + i}", "locationsText": "Remote",
                     "externalPath": f"/job/x_{off + i}"} for i in range(20)]
            return httpx.Response(200, json={"total": 100 if off == 0 else 0, "jobPostings": page})

        async def run():
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
                return await S.WorkdayScraper(c).scrape({
                    "id": "wd-resume", "name": "Acme",
                    "scrape_url": "https://acme.wd1.myworkdayjobs.com/wday/cxs/acme/Ext/jobs"})

        self._collect(lambda: asyncio.run(run()))
        seen.clear(); broken.clear()
        self._collect(lambda: asyncio.run(run()))
        self.assertEqual(seen[:2], [0, 40])           # page one for the total, then the owed page

    def _slow_board(self, interval, limit, pages=30):
        """A board read while the vendor only takes one request per `interval` seconds."""
        asked = []

        def handler(request):
            if request.method == "GET":
                return httpx.Response(200, text="")
            off = json.loads(request.content)["offset"]
            asked.append(off)
            page = [{"title": f"Software Engineer {off + i}", "locationsText": "Remote",
                     "externalPath": f"/job/x_{off + i}"} for i in range(20)]
            return httpx.Response(200, json={"total": pages * 20 if off == 0 else 0, "jobPostings": page})

        async def run():
            # wait_for_hard is what throws a board away at its limit, so it is part of the test.
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as c:
                return await S.wait_for_hard(S.WorkdayScraper(c).scrape({
                    "id": "wd-slow", "name": "Acme", "timeout_seconds": limit,
                    "scrape_url": "https://acme.wd1.myworkdayjobs.com/wday/cxs/acme/Ext/jobs"}), limit)

        pacer = S.AdaptivePacer(interval, start=interval)
        with mock.patch.object(S, "WORKDAY_PACER", pacer):
            jobs, sink = self._collect(lambda: asyncio.run(run()))
        return jobs, sink, asked

    def test_a_board_with_a_long_line_keeps_its_pages_and_goes_on_next_run(self):
        """Applied Materials and 166 other boards timed out on every read for weeks: the page was let
        in before the limit, then stood in line past it, and everything read was thrown away."""
        jobs, sink, first = self._slow_board(interval=0.25, limit=2.0)
        self.assertEqual(len(jobs), 20 * len(first))
        self.assertGreater(len(first), 2)
        self.assertIn(S.WORKDAY_BUDGET_SPENT, sink)
        _, _, second = self._slow_board(interval=0.25, limit=2.0)
        self.assertEqual(set(first) & set(second), {0}, "the next run reads other pages")

    def test_no_slot_is_taken_that_cannot_be_used(self):
        import time
        p = S.AdaptivePacer(5.0, start=5.0)
        p.next_at = far = time.monotonic() + 300
        self.assertFalse(asyncio.run(p.wait(time.monotonic() + 100)))
        self.assertEqual(p.next_at, far)
        self.assertTrue(asyncio.run(S.AdaptivePacer(0.01).wait()), "callers without a limit queue as before")

    def test_the_first_page_of_a_board_goes_ahead_of_deep_pages(self):
        import time
        order = []

        async def go():
            p = S.AdaptivePacer(0.05, start=0.05)
            end = time.monotonic() + 30

            async def page(name, first=False):
                await p.wait(end, first)
                order.append(name)
            deep = [asyncio.create_task(page(i)) for i in range(20)]
            await asyncio.sleep(0.01)
            await asyncio.gather(page("one", True), *deep)
        asyncio.run(go())
        self.assertLessEqual(order.index("one"), S.AdaptivePacer.AHEAD + 2)
        self.assertEqual(len(order), 21)

    def test_nothing_read_in_time_is_a_failure_not_an_empty_board(self):
        i = SRC.index('if target_status == "ok" and not jobs:')
        self.assertIn("if warnings_seen.messages or incomplete:", SRC[i:i + 700])

    def test_an_incomplete_read_becomes_degraded_before_the_purge_guard(self):
        i = SRC.index('if target_status == "ok" and incomplete:')
        j = SRC.index("db.confirm_board(")
        self.assertLess(i, j)
        self.assertIn('"degraded"', SRC[i:i + 200])

    def test_degraded_is_recorded_without_counting_as_a_failure(self):
        """Backoff is for sources we cannot reach; a partial read reached the board."""
        class Cur:
            calls = []

            def execute(self, sql, params=None):
                self.calls.append((sql, params))

            def fetchone(self):
                return (100, "acme.com")

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        class Conn:
            cur = Cur()

            def cursor(self):
                return self.cur

            def commit(self):
                pass

        db = S.DB.__new__(S.DB)
        db.conn = Conn()
        db.record_target_health({"id": "t", "name": "T"}, "degraded", 50, 0,
                                "workday page at offset 20 failed", jobs_kept=50,
                                apply_host="acme.com")
        params = next(p for q, p in Cur.calls if "INSERT INTO target_health" in q)
        self.assertEqual(params[3], "ok", "last_ok_at / consecutive_failures key off mechanical ok")
        self.assertEqual(params[4], "degraded")
        self.assertIn("offset 20", params[-3])
        # The read history (target_reads) keeps the same verdict.
        self.assertEqual(Cur.calls[-1][1][:2], ("t", "degraded"))


class TestGenericPageJobUrlGate(unittest.TestCase):
    """Nav/product links named with role nouns ("API designer", "Partner Program",
    "Become Partner Dealer") passed the title test on the generic tier."""

    def test_product_and_nav_links_are_not_postings(self):
        for url in ("https://www.postman.com/product/api-designer/",
                    "https://www.postman.com/partner-program/",
                    "https://example-dealer.com/cardealers"):
            self.assertFalse(S.looks_like_a_job_url(url), url)

    def test_real_posting_urls_pass(self):
        for url in ("https://jobs.apple.com/en-us/details/200554363/software-engineer",
                    "https://www.metacareers.com/jobs/123/",
                    "https://acme.com/careers/senior-engineer",
                    "https://acme.com/vacancies/42",
                    "https://boards.greenhouse.io/acme/jobs/1",
                    "https://acme.com/about?gh_jid=123"):
            self.assertTrue(S.looks_like_a_job_url(url), url)

    def test_the_playwright_tier_applies_it(self):
        pw = S.PlaywrightScraper(browser=None, db=None)

        async def inner(target):
            return [_job("API designer", "", "https://www.postman.com/product/api-designer/"),
                    _job("Software Engineer", "", "https://acme.com/careers/jobs/1")]
        pw._scrape_inner = inner
        out = asyncio.run(pw.scrape({"id": "t"}))
        self.assertEqual([j.title for j in out], ["Software Engineer"])


class TestResumeStateIsPerRun(unittest.TestCase):
    """Keyed by date, the 08:00/16:00 crons skipped everything 00:00 finished."""

    def setUp(self):
        self.path = Path(tempfile.mkdtemp()) / "state.json"
        self.now = datetime(2026, 9, 28, 8, 0, 0)

    def _write(self, **state):
        self.path.write_text(json.dumps(state), encoding="utf-8")

    def test_a_finished_run_is_not_resumed(self):
        self._write(started_at=(self.now - timedelta(hours=1)).isoformat(), finished=True,
                    completed=["a", "b"])
        self.assertEqual(S.load_resume_state(self.path, self.now)["completed"], [])

    def test_a_recent_crashed_run_is_resumed(self):
        self._write(started_at=(self.now - timedelta(hours=2)).isoformat(), finished=False,
                    completed=["a", "b"])
        self.assertEqual(S.load_resume_state(self.path, self.now)["completed"], ["a", "b"])

    def test_the_previous_cron_slots_crash_is_not_resumed(self):
        self._write(started_at=(self.now - timedelta(hours=8)).isoformat(), finished=False,
                    completed=["a"])
        self.assertEqual(S.load_resume_state(self.path, self.now)["completed"], [])

    def test_the_old_date_keyed_file_starts_fresh(self):
        self._write(date="2026-09-28", completed=["a"])
        self.assertEqual(S.load_resume_state(self.path, self.now)["completed"], [])

    @unittest.skipIf(os.name == "nt", "fcntl lock is Linux-only (the edge node)")
    def test_a_second_run_cannot_take_the_lock(self):
        lock = Path(tempfile.mkdtemp()) / "run.lock"
        first = S.acquire_run_lock(lock)
        self.assertIsNotNone(first)
        self.assertIsNone(S.acquire_run_lock(lock))


class TestRepairNeverOverwritesALiveBoardWithAGuess(unittest.TestCase):
    def test_a_name_derived_slug_is_never_exact(self):
        """A|L MEDIA -> `almedia` (a Berlin startup's Ashby board) was trusted as exact."""
        slugs = dict(R.candidate_slugs({"id": "a-l-media-prismhr-hire-com", "name": "A|L MEDIA"}))
        self.assertIs(slugs["almedia"], False)

    def test_a_name_guess_on_a_nameless_ats_is_refused(self):
        saved = R.PROBERS
        R.PROBERS = [("ashby_api", lambda slug: ("https://api.ashbyhq.com/x", None, 42)
                      if slug == "almedia" else None, False)]
        try:
            self.assertIsNone(R.find_board({"id": "a-l-media-prismhr-hire-com",
                                            "name": "A|L MEDIA"}))
        finally:
            R.PROBERS = saved

    def test_a_live_current_board_is_left_alone(self):
        saved = R._PROBER_BY_METHOD["greenhouse_api"]
        R._PROBER_BY_METHOD["greenhouse_api"] = (lambda slug: ("u", "Acme", 3), True)
        try:
            self.assertTrue(R.current_board_is_live({
                "scrape_method": "greenhouse_api",
                "scrape_url": "https://boards-api.greenhouse.io/v1/boards/acme/jobs?content=true"}))
        finally:
            R._PROBER_BY_METHOD["greenhouse_api"] = saved

    def test_playwright_targets_remain_repairable(self):
        self.assertFalse(R.current_board_is_live({"scrape_method": "playwright_html",
                                                  "scrape_url": "https://acme.com/careers"}))

    def test_provenance_is_the_real_previous_method(self):
        src = open(os.path.join(HERE, "repair_targets.py"), encoding="utf-8").read()
        self.assertNotIn('t["repaired_from"] = "playwright_html"', src)


class TestBoardIdentity(unittest.TestCase):
    def test_api_and_human_urls_name_the_same_board(self):
        pairs = [
            ("https://boards-api.greenhouse.io/v1/boards/acme/jobs?content=true",
             "https://job-boards.greenhouse.io/acme/jobs/123"),
            ("https://api.lever.co/v0/postings/acme?mode=json", "https://jobs.lever.co/acme/abc"),
            ("https://acme.wd5.myworkdayjobs.com/wday/cxs/acme/External/jobs",
             "https://acme.wd5.myworkdayjobs.com/en-US/External/job/Paris/X_1"),
        ]
        for api, human in pairs:
            self.assertEqual(R.board_key(api), R.board_key(human), api)

    def test_the_workday_api_form_is_not_site_wday(self):
        key = R.board_key("https://acme.wd5.myworkdayjobs.com/wday/cxs/acme/External/jobs")
        self.assertEqual(key, ("workday_api", "acme/external"))

    def test_discovery_sees_api_form_targets_as_configured(self):
        keys, _ = D.configured_boards([{
            "scrape_url": "https://boards-api.greenhouse.io/v1/boards/acme/jobs?content=true"}])
        self.assertIn(("greenhouse_api", "acme"), keys)


class TestDedupeTargets(unittest.TestCase):
    def _t(self, tid, url, method="greenhouse_api", **kw):
        return {"id": tid, "name": kw.pop("name", "Acme"), "scrape_method": method,
                "scrape_url": url, **kw}

    def test_keeps_the_curated_then_oldest_entry(self):
        gh = "https://boards-api.greenhouse.io/v1/boards/acme/jobs?content=true"
        kept, removed = D.dedupe_targets([
            self._t("acme-greenhouse", gh, discovered_from="ingested_job_urls"),
            self._t("acme", gh),
            self._t("other", "https://api.lever.co/v0/postings/other?mode=json", "lever_api"),
        ])
        self.assertEqual([t["id"] for t in kept], ["acme", "other"])
        self.assertEqual(removed[0]["kept_as"], "acme")
        self.assertEqual(removed[0]["target"]["id"], "acme-greenhouse")

    def test_prefers_the_entry_named_on_the_board(self):
        url = "https://jobs.intuit.com/search-jobs/results"
        kept, _ = D.dedupe_targets([
            self._t("credit-karma", url, "talentbrew_api", name="Credit Karma",
                    discovered_from="x"),
            self._t("intuit", url, "talentbrew_api", name="Intuit", discovered_from="x")])
        self.assertEqual([t["id"] for t in kept], ["intuit"])

    def test_hand_curated_entries_are_never_removed(self):
        """They are deliberate (skyworks-solutions is a documented repair) and own
        production rows under their id; two on one board are for a human to resolve."""
        gh = "https://boards-api.greenhouse.io/v1/boards/acme/jobs"
        kept, removed = D.dedupe_targets([self._t("acme", gh), self._t("acme-india", gh)])
        self.assertEqual((len(kept), removed), (2, []))

    def test_different_queries_of_one_url_are_not_duplicates(self):
        url = "https://www.linkedin.com/jobs/"
        kept, removed = D.dedupe_targets([
            self._t("a", url, "linkedin_jobs_api", linkedin_location="Pune"),
            self._t("b", url, "linkedin_jobs_api", linkedin_location="Noida")])
        self.assertEqual(len(kept), 2)
        self.assertEqual(removed, [])

    def test_widening_flags_survive_on_the_keeper(self):
        gh = "https://boards-api.greenhouse.io/v1/boards/acme/jobs"
        kept, _ = D.dedupe_targets([self._t("acme", gh),
                                    self._t("acme-2", gh, relax_location=True,
                                            discovered_from="x")])
        self.assertTrue(kept[0]["relax_location"])

    def test_unresolvable_entries_are_untouched(self):
        gh = "https://boards-api.greenhouse.io/v1/boards/acme/jobs"
        kept, removed = D.dedupe_targets([self._t("acme", gh),
                                          self._t("acme-old", gh, unresolvable=True)])
        self.assertEqual(len(kept), 2)


class TestProgrammeStaffAreNotTheCohort(unittest.TestCase):
    CASES = {
        "Director, Internship Programs": "lead_exec",
        "Research Intern Supervisor": "mid",
        "Intern Program Coordinator": "mid",
        "Manager, Early in Career Sales Talent (ASE)": "mid",
        "Graduate Recruitment Manager": "mid",
        "Associate General Counsel": "senior",
        # controls: the cohort itself keeps its level
        "Software Engineer Intern": "internship",
        "Program Manager Intern": "internship",
        "Recruiting Intern": "internship",
        "Summer Intern - Program Management": "internship",
        "Store Manager Trainee": "new_grad",
        "Graduate Engineer Trainee": "new_grad",
        "Associate Product Manager": "junior",
        "Junior Project Manager": "junior",
    }

    def test_levels(self):
        for title, want in self.CASES.items():
            got = S.JobPosting(target_id="t", company="Acme", title=title,
                               url="https://boards.greenhouse.io/acme/jobs/1").role_type
            self.assertEqual(got, want, title)

    def test_title_evidence_is_not_marked_inferred(self):
        """retag_jobs.py only overwrites stored levels with non-inferred ones."""
        self.assertFalse(H.tag_job_hierarchical("Research Intern Supervisor")["exp_level_inferred"])

    def test_programme_staff_are_not_internship_employment(self):
        self.assertEqual(taxonomy.classify_employment_type(
            "We run our summer internship programme for 200 interns.",
            title="Director, Internship Programs"), "full_time")
        self.assertEqual(taxonomy.classify_employment_type("", title="Software Engineer Intern"),
                         "internship")

    def test_senior_roles_are_not_internships_off_their_description(self):
        """25,647 live mid/senior roles were typed internship because the description named
        interns before it said full-time. The title still decides; a real internship stays one."""
        r = H.tag_job_hierarchical("Staff Software Engineer", description=(
            "Full-time role. You will mentor our interns and help run the internship program."))
        self.assertEqual(r["employment_type"], "full_time")
        self.assertEqual(H.tag_job_hierarchical(
            "Software Engineer Intern", description="12 week summer internship.")["employment_type"],
            "internship")
        self.assertEqual(taxonomy.classify_employment_type(
            "Contract, 6 months. We also hire interns.", title="Senior Engineer", entry_level=False),
            "contract")

    def test_student_type_repair_keeps_title_evidence(self):
        from retag_jobs import student_type_change as change
        self.assertEqual(change("senior", "internship", "Staff Software Engineer"), "full_time")
        self.assertIsNone(change("senior", "internship", "Senior Summer Analyst"))
        self.assertIsNone(change("internship", "internship", "Data Analyst"))
        self.assertIsNone(change("mid", "full_time", "Data Analyst"))

    def test_zero_years_still_means_new_grad(self):
        """docs/sprint.txt WARNING: never regress "0 years => new_grad"."""
        r = H.tag_job_hierarchical("Software Engineer", description="0-1 years of experience")
        self.assertEqual(r["exp_level"], "new_grad")


class TestCatalogueState(unittest.TestCase):
    def test_tos_restricted_sources_are_disabled(self):
        for t in TARGETS:
            if t.get("scrape_method") == "reddit_api":
                self.assertTrue(t.get("unresolvable") and t.get("unresolvable_reason"), t["id"])

    def test_linkedin_and_naukri_carry_their_eight_hour_window(self):
        # Access to both is on the condition of at least 8 hours between scraping
        # attempts, enforced by claim_source_window in every run. A target without the
        # window would be scraped on every run, so it may not exist even disabled.
        for t in TARGETS:
            if t.get("scrape_method") == "linkedin_jobs_api" or t["id"] == "naukri" \
                    or "naukri.com" in (t.get("scrape_url") or ""):
                self.assertGreaterEqual(t.get("min_interval_hours") or 0, 8, t["id"])
                self.assertIn(t.get("rate_window"), ("linkedin", "naukri"), t["id"])

    def test_wrongly_repaired_targets_are_back_on_their_own_boards(self):
        self.assertEqual(BY_ID["flextronics-careers"]["scrape_url"],
                         "https://flextronics.wd1.myworkdayjobs.com/wday/cxs/flextronics/Careers/jobs")
        self.assertEqual(BY_ID["atozmedia"]["scrape_method"], "jazzhr_api")
        self.assertEqual(BY_ID["a-l-media-prismhr-hire-com"]["scrape_method"], "hiringthing_html")
        for tid in ("coupa", "greenlight", "picsart", "prophecysimpledatalabs", "raine"):
            # (some of these were also duplicates and left the catalogue in the dedupe)
            self.assertNotIn("repaired_from", BY_ID.get(tid, {}), tid)

    def test_dead_boards_are_disabled(self):
        for tid in ("postman", "phonepe"):
            self.assertTrue(BY_ID[tid].get("unresolvable"), tid)

    def test_board_names_match_the_board(self):
        self.assertEqual(BY_ID["icapitalnetwork"]["name"], "iCapital")
        self.assertEqual(BY_ID["nucleus-software"]["name"], "Nucleus Global")

    def test_no_two_active_targets_scrape_the_same_board(self):
        kept, removed = D.dedupe_targets(TARGETS)
        self.assertEqual(removed, [], [r["target"]["id"] for r in removed[:10]])


if __name__ == "__main__":
    unittest.main()
