"""Ingest-time classification (`JobPosting.enrich`) and role-search coverage.

Guards two structural coverage bugs, both of which were live:

1. Nothing on the ingest path ever classified a posting. `hierarchical_tagger` existed
   but its only caller was a manual whole-table script, so every scraped row went in as
   `industry_domain='tech'`, `role_type='new_grad'`, `yoe_min=0`, `tech_stack=[]` and
   stayed that way. Measured before the fix: 12.4k of 37.7k active rows — everything
   scraped in the previous four days — were 100% tech / 100% yoe 0 / 100% no stack.
   Since eligibility matching reads exactly those columns, a third of the catalogue was
   matched against the wrong profile.

2. Every keyword-driven ATS scraper only ever *asked upstream* for early-career terms,
   so senior and non-tech roles at those employers could never enter the index at all.
"""
import importlib
import importlib.util
import os
import sys
import unittest
from pathlib import Path

# scraper.py has sibling-module imports of its own that need scraper/ on sys.path.
sys.path.insert(0, str(Path(__file__).parent.parent))

# Load scraper/scraper.py by explicit path. Run as "scraper.tests.test_ingest_enrichment"
# (cwd=repo root) a plain `import scraper` resolves to the scraper/ *package*, not the
# sibling module of the same name — see the same note in
# test_job_posting_title_sanitization.py.
_spec = importlib.util.spec_from_file_location(
    "_scraper_module", Path(__file__).parent.parent / "scraper.py")
S = importlib.util.module_from_spec(_spec)
sys.modules["_scraper_module"] = S
_spec.loader.exec_module(S)


def _reload_scraper():
    """Re-exec scraper.py so module-level env reads (SCRAPE_ROLE_TYPE) are re-evaluated."""
    _spec.loader.exec_module(S)


class TestIngestEnrichment(unittest.TestCase):
    """Every posting must be classified at construction, not by a later manual pass."""

    @staticmethod
    def mk(title, location=""):
        return S.JobPosting(target_id="t", company="C", title=title,
                            url="https://acme.com/jobs/123", location=location)

    def test_seniority_ladder_is_populated(self):
        cases = {
            "Software Engineer Intern (Summer 2027)": "internship",
            "Junior Business Analyst": "junior",
            "Data Analyst II": "mid",
            "Senior Staff Software Engineer, Backend": "senior",
            "VP, Corporate Counsel": "lead_exec",
            "Founding Engineer": "founding_engineer",
        }
        for title, expected in cases.items():
            with self.subTest(title=title):
                self.assertEqual(self.mk(title).role_type, expected)

    def test_internship_in_title_always_wins(self):
        """Mis-filing an internship as mid-level costs a student the roles they are
        actually searching for, so an explicit "intern" beats the ladder."""
        # NB "Graduate Trainee" is deliberately NOT here — see TestNewGradDetection.
        # It is a full-time new-grad programme (especially in India), not an internship,
        # and filing it as one was the bug.
        for t in ["Software Engineering Intern", "Summer Intern - Data Science",
                  "Co-op Engineer", "Industrial Placement - Finance"]:
            with self.subTest(title=t):
                self.assertEqual(self.mk(t).role_type, "internship")

    def test_domain_is_not_blanket_tech(self):
        cases = {
            "Registered Nurse - ICU": "life_sciences",
            "VP, Corporate Counsel": "law_policy",
            "Warehouse Associate": "operations",
            "Senior Staff Software Engineer": "tech",
        }
        for title, expected in cases.items():
            with self.subTest(title=title):
                self.assertEqual(self.mk(title).industry_domain, expected)

    def test_yoe_is_extracted(self):
        self.assertGreater(self.mk("Senior Software Engineer").yoe_min, 0)
        self.assertEqual(self.mk("Software Engineer Intern").yoe_min, 0)

    def test_enrichment_never_drops_a_posting(self):
        """A tagging failure must not lose an otherwise-valid job."""
        for weird in ["?" * 200, "职位", "a b", "   "]:
            with self.subTest(title=repr(weird)):
                j = self.mk(weird)
                self.assertIsNotNone(j.role_type)
                self.assertIsNotNone(j.industry_domain)

    def test_backfill_matches_ingest_exactly(self):
        """retag_jobs.py must classify an existing row identically to a fresh scrape — it
        builds a JobPosting rather than re-implementing the mapping, and this is the
        assertion that keeps it that way. Its predecessor (patch_tagging.py) had its own
        copy of the field mapping, which is how backfill and ingest drifted apart."""
        import retag_jobs
        title, loc, url = "Senior Data Engineer", "Berlin, Germany", "https://acme.com/j/9"
        backfilled = retag_jobs.classify(title, loc, url)
        fresh = self.mk(title, loc)
        self.assertEqual(backfilled[0], fresh.industry_domain)
        self.assertEqual(backfilled[1], fresh.role_type)
        self.assertEqual(backfilled[2], fresh.yoe_min)

    def test_certifications_is_json_adapted_for_the_jsonb_column(self):
        """`certifications` is jsonb while `tech_stack` is text[]; psycopg2 adapts a bare
        Python list to text[], which fails the whole batch with "column is of type jsonb
        but expression is of type text[]". Latent until ingest-time tagging started
        producing non-empty values — it killed every insert for a target the first time
        one appeared. Assert the insert path wraps it."""
        import inspect
        src = inspect.getsource(S.DB.insert_many)
        self.assertIn("Json(", src,
                      "certifications must be Json()-adapted for its jsonb column")

    def test_description_reaches_the_tagger(self):
        """Greenhouse already fetched descriptions and used them for eligibility but never
        passed them on, so tech_stack was empty for ~99% of rows. With a description the
        stack must actually populate (measured: 1% -> 70% coverage)."""
        j = S.JobPosting(target_id="t", company="C", title="Backend Engineer",
                         url="https://acme.com/j/1", location="Remote",
                         description="You will work with Python, Kubernetes and PostgreSQL on AWS.")
        self.assertTrue(j.tech_stack, "tech_stack should be populated from the description")


class TestNewGradDetection(unittest.TestCase):
    """New-grad is a distinct tier, and getting it wrong is this platform's worst failure
    mode: its core audience is graduating students. Before this, "New Grad Software
    Engineer" classified as **mid with 2 YOE** — invisible to every user filtering for
    new-grad roles. 152 live "New College Grad - ..." rows were filed as mid."""

    @staticmethod
    def lvl(title, desc=""):
        return S.JobPosting(target_id="t", company="C", title=title,
                            url="https://acme.com/jobs/1", description=desc).role_type

    def test_explicit_new_grad_phrasings(self):
        for t in ["New Grad Software Engineer",
                  "2027 New College Graduate - Software Engineer",
                  "New College Grad - Photolithography Process Engineer",
                  "Recent Graduate Analyst",
                  "University Graduate, Data Scientist",
                  "Software Engineer - University Graduate - Europe"]:
            with self.subTest(title=t):
                self.assertEqual(self.lvl(t), "new_grad")

    def test_programme_and_regional_phrasings(self):
        """Graduate schemes and the terms actually used in India/UK hiring."""
        for t in ["Graduate Program 2027", "Graduate Programme 2027", "Graduate Scheme",
                  "Fresher Software Developer", "Graduate Engineer Trainee",
                  "Management Trainee", "Software Developer Trainee",
                  "Campus Hire - SDE 1", "Software Engineer, Early Career",
                  "Entry Level Analyst", "Graduate Engineer"]:
            with self.subTest(title=t):
                self.assertEqual(self.lvl(t), "new_grad")

    def test_zero_yoe_in_text_implies_new_grad(self):
        """The keyword/YOE combination the tiering is built on."""
        self.assertEqual(self.lvl("Software Engineer (0-1 years experience)"), "new_grad")
        self.assertEqual(self.lvl("Analyst", "We require 0 years of experience."), "new_grad")

    def test_new_grad_always_reports_zero_required_experience(self):
        """A stray "3 years" elsewhere in the text must not make a new-grad role look
        unreachable to the people it is aimed at."""
        j = S.JobPosting(target_id="t", company="C", title="New Grad Engineer",
                         url="https://acme.com/j/1",
                         description="Join our 3 years of experience graduate rotation.")
        self.assertEqual(j.role_type, "new_grad")
        self.assertEqual(j.yoe_min, 0)

    def test_internship_still_beats_new_grad(self):
        """A posting that is both a graduate programme and an internship is an
        internship — students filter on that distinction."""
        for t in ["Spring 2027 Graduate Engineer Internship/Co-op",
                  "Summer Analyst", "Software Engineering Intern", "Co-op Engineer"]:
            with self.subTest(title=t):
                self.assertEqual(self.lvl(t), "internship")

    def test_seniority_beats_new_grad(self):
        for t, exp in [("Sr. Data Engineer I", "senior"),
                       ("Senior Graduate Program Manager", "senior"),
                       ("Head of Early Careers", "lead_exec")]:
            with self.subTest(title=t):
                self.assertEqual(self.lvl(t), exp)

    def test_hiring_roles_about_campus_are_not_new_grad_openings(self):
        """"Campus Recruiter" is a job for a recruiter, not a campus hire. Without this
        guard these pollute exactly the feed students depend on."""
        for t in ["Campus Recruiter",
                  "Early Career Talent Development Programs Specialist"]:
            with self.subTest(title=t):
                self.assertNotEqual(self.lvl(t), "new_grad")

    def test_academic_posts_are_not_new_grad(self):
        self.assertNotEqual(self.lvl("Graduate Research Assistant"), "new_grad")

    def test_explicit_title_level_is_not_overridden_by_a_yoe_phrase(self):
        """YOE is usually lifted from a description and often a nice-to-have; the title is
        the stronger signal. This used to demote senior roles to junior."""
        j = S.JobPosting(target_id="t", company="C", url="https://acme.com/j/1",
                         title="Senior Engineer", description="2+ years experience preferred")
        self.assertEqual(j.role_type, "senior")


class TestEligibilitySignals(unittest.TestCase):
    """Signals that decide whether a seeker can actually take the job. All of these were
    extracted at ingest and then thrown away at read time, so nobody could filter on
    them — and two of them reported a default as if it were a finding."""

    @staticmethod
    def mk(title="Backend Engineer", location="Berlin, Germany", desc=""):
        return S.JobPosting(target_id="t", company="C", title=title,
                            url="https://acme.com/j/1", location=location, description=desc)

    def test_module_loads_when_not_registered_in_sys_modules(self):
        """retag_jobs.py and several test modules load scraper.py by path. A *string*
        dataclass annotation ("bool | None") makes dataclasses resolve the type through
        sys.modules[cls.__module__], which is None in that situation — and the whole
        module then fails to import with a bare AttributeError. CI caught this; a local
        run did not, because the local loader happened to register the module first."""
        import importlib.util
        from pathlib import Path
        spec = importlib.util.spec_from_file_location(
            "_unregistered_scraper_probe", Path(__file__).parent.parent / "scraper.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)          # deliberately NOT added to sys.modules
        self.assertTrue(hasattr(mod, "JobPosting"))

    def test_visa_is_tri_state(self):
        """None = the posting never mentioned sponsorship. Collapsing that into False told
        every international seeker that no job sponsors."""
        self.assertIs(self.mk(desc="H1B sponsorship available").visa_supported, True)
        self.assertIs(self.mk(desc="No sponsorship offered").visa_supported, False)
        self.assertIsNone(self.mk(desc="Great team, free lunch").visa_supported)

    def test_explicit_refusal_beats_a_mention(self):
        j = self.mk(desc="We cannot offer visa sponsorship; no sponsorship available.")
        self.assertIs(j.visa_supported, False)

    def test_education_defaults_to_unspecified_not_high_school(self):
        """Most postings state no education requirement; defaulting to the lowest rung
        invents a requirement the employer never set."""
        self.assertEqual(self.mk(title="Account Executive").education_req, "unspecified")

    def test_a_gated_field_infers_its_degree_and_marks_it_as_a_gate(self):
        """Silent engineering postings get the degree the field requires, marked
        `education_field` (estimated on the card, but able to exclude in the feed)."""
        j = self.mk()
        self.assertEqual(j.education_req, "bachelors")
        self.assertIn("education_field", j.inferred_signals)
        self.assertNotIn("education", j.inferred_signals)

    def test_work_arrangement_reads_the_description(self):
        """`mode` used to be a substring check on the location string alone, which
        produced 99.3% "Onsite" and zero Hybrid across the whole live feed."""
        self.assertEqual(self.mk(desc="This is a hybrid role").work_arrangement, "hybrid")
        self.assertEqual(self.mk(desc="Fully remote").work_arrangement, "remote")
        self.assertEqual(self.mk(location="Austin, TX", desc="On-site position").work_arrangement, "on_site")

    def test_work_arrangement_unknown_is_not_onsite(self):
        self.assertEqual(self.mk(desc="Join our team").work_arrangement, "unspecified")

    def test_signals_are_persisted_not_recomputed(self):
        """They must be columns so the filters can run in SQL before the row LIMIT."""
        import db_schema
        for col in ("work_arrangement", "visa_supported", "relocation_supported",
                    "location_scope"):
            self.assertIn(col, db_schema.JOBS_TABLE_MIGRATIONS_SQL)


class TestScrapeWarningCapture(unittest.TestCase):
    """Most scrapers catch their own HTTP failures, log a warning and return [], so a
    broken source and an empty careers page both look like zero rows. That is what made
    target_health report dead sources as "empty"."""

    def test_captures_warnings_emitted_during_the_block(self):
        import logging
        logger = logging.getLogger("job_scraper")
        with S.ScrapeWarningCapture(logger) as cap:
            logger.warning("[workday:acme] fetch error: boom")
            logger.info("this is not a warning")
        self.assertEqual(len(cap.messages), 1)
        self.assertIn("fetch error", cap.first)

    def test_clean_run_captures_nothing(self):
        import logging
        logger = logging.getLogger("job_scraper")
        with S.ScrapeWarningCapture(logger) as cap:
            logger.info("all good")
        self.assertEqual(cap.messages, [])
        self.assertEqual(cap.first, "")

    def test_handler_is_detached_afterwards(self):
        """A leaked handler would keep accumulating across every later target."""
        import logging
        logger = logging.getLogger("job_scraper")
        before = len(logger.handlers)
        with S.ScrapeWarningCapture(logger):
            pass
        self.assertEqual(len(logger.handlers), before)


class TestConcurrentWarningAttribution(unittest.TestCase):
    """Targets are scraped concurrently, so warning capture must be per-task. If one
    target's failure leaked into another's sink, `target_health` would name the wrong
    broken source — worse than not tracking it, because it sends you debugging a healthy
    integration."""

    def test_sinks_are_isolated_across_concurrent_tasks(self):
        import asyncio, logging
        logger = logging.getLogger("job_scraper")

        async def one(name, emit):
            with S.ScrapeWarningCapture(logger) as cap:
                await asyncio.sleep(0)          # force interleaving
                if emit:
                    logger.warning(f"[{name}] fetch error: boom")
                await asyncio.sleep(0)
                return name, list(cap.messages)

        async def main():
            return await asyncio.gather(one("a", True), one("b", False), one("c", True))

        results = dict((n, m) for n, m in asyncio.run(main()))
        self.assertEqual(len(results["a"]), 1, "target a should see only its own warning")
        self.assertEqual(results["b"], [], "target b logged nothing and must capture nothing")
        self.assertEqual(len(results["c"]), 1, "target c should see only its own warning")
        self.assertIn("[a]", results["a"][0])
        self.assertIn("[c]", results["c"][0])

    def test_router_handler_is_attached_only_once(self):
        """The router stays on the logger for the process lifetime; attaching one per
        target would duplicate every record N times."""
        import logging
        logger = logging.getLogger("job_scraper")
        S.ScrapeWarningCapture(logger)
        before = len(logger.handlers)
        for _ in range(5):
            S.ScrapeWarningCapture(logger)
        self.assertEqual(len(logger.handlers), before)


class TestScrapeConcurrency(unittest.TestCase):
    def test_concurrency_is_configured_and_bounded(self):
        """A full sequential pass took ~7h against an 8-hour cron, so runs stopped
        finishing and 68% of the catalogue went 15-18 days without a refresh."""
        self.assertGreater(S.SCRAPE_CONCURRENCY, 1, "sequential scraping cannot finish a pass")
        self.assertLessEqual(S.SCRAPE_CONCURRENCY, 64, "unbounded concurrency would exhaust sockets/Chromium")

    def test_run_gathers_targets_and_survives_one_failure(self):
        import inspect
        src = inspect.getsource(S.main)
        self.assertIn("asyncio.gather", src)
        self.assertIn("return_exceptions=True", src,
                      "one unhandled target failure must not abandon the whole pass")
        self.assertIn("Semaphore", src)


class TestSelfHealingBackoff(unittest.TestCase):
    """target_health recorded failures but nothing acted on them, so a target broken for a
    month was retried every 8 hours forever — spending the scrape budget on sources that
    cannot work while healthy ones queued behind them."""

    def test_transient_failures_are_retried_immediately(self):
        """One or two failures is noise (a blip, an ATS hiccup) and must not defer."""
        for fails in (0, 1, 2):
            self.assertEqual(S.backoff_hours(fails), 0.0)

    def test_backoff_grows_with_consecutive_failures(self):
        seq = [S.backoff_hours(f) for f in (2, 4, 8, 20)]
        self.assertEqual(seq, sorted(seq), "backoff must be monotonically non-decreasing")
        self.assertGreater(seq[-1], seq[0])

    def test_a_target_is_never_permanently_disabled(self):
        """The worst offender still gets retried, so a source that recovers heals itself
        with no human intervention. An infinite/None backoff would make coverage loss
        permanent and invisible."""
        worst = S.backoff_hours(10_000)
        self.assertLess(worst, 24 * 14, "even a long-dead target must be retried")
        self.assertGreater(worst, 0)

    def test_success_resets_the_counter(self):
        """Recovery has to be immediate, not decayed — otherwise a fixed source stays
        throttled. Asserted on the SQL because that is where the reset lives."""
        import inspect
        src = inspect.getsource(S.DB.record_target_health)
        self.assertIn("THEN 0", src)
        self.assertIn("consecutive_failures", src)


class TestPaginationBudget(unittest.TestCase):
    """"all" mode paginates properly, which the old 45s/2s-per-page budget could not
    finish — every large Workday target timed out with zero rows."""

    def test_timeout_accommodates_a_deep_paginated_fetch(self):
        # Workday caps page size at 20 (50/100 return nothing - measured), so a full
        # MAX_JOBS_PER_TARGET fetch is MAX/20 sequential pages.
        pages = S.MAX_JOBS_PER_TARGET / 20
        sleep_budget = pages * S.WORKDAY_PAGE_DELAY
        self.assertLess(sleep_budget, S.TARGET_TIMEOUT_SECONDS,
                        "inter-page sleep alone exceeds the per-target timeout")

    def test_timeout_still_bounds_one_target(self):
        self.assertLessEqual(S.TARGET_TIMEOUT_SECONDS, 300)


class TestRoleSearchCoverage(unittest.TestCase):
    """The scrapers must be able to ask upstream for *everything*."""

    @staticmethod
    def terms(mode):
        old = os.environ.get("SCRAPE_ROLE_TYPE")
        os.environ["SCRAPE_ROLE_TYPE"] = mode
        try:
            _reload_scraper()
            return S.role_search_terms()
        finally:
            if old is None:
                os.environ.pop("SCRAPE_ROLE_TYPE", None)
            else:
                os.environ["SCRAPE_ROLE_TYPE"] = old
            _reload_scraper()

    def test_all_mode_sends_an_unrestricted_query(self):
        self.assertEqual(self.terms("all"), [""])

    def test_all_is_the_default(self):
        old = os.environ.pop("SCRAPE_ROLE_TYPE", None)
        try:
            _reload_scraper()
            self.assertEqual(S.role_search_terms(), [""],
                             "default must fetch every role, not just early-career")
        finally:
            if old is not None:
                os.environ["SCRAPE_ROLE_TYPE"] = old
            _reload_scraper()

    def test_narrow_modes_still_work_for_targeted_rescrapes(self):
        self.assertIn("intern", self.terms("internship"))
        self.assertIn("graduate", self.terms("both"))

    def test_unknown_mode_falls_back_to_unrestricted(self):
        self.assertEqual(self.terms("nonsense-value"), [""])

    def test_per_target_cap_exists_and_is_sane(self):
        """In "all" mode a single large tenant could otherwise monopolise a whole run."""
        self.assertGreater(S.MAX_JOBS_PER_TARGET, 0)
        self.assertLessEqual(S.MAX_JOBS_PER_TARGET, 100000)


if __name__ == "__main__":
    unittest.main(verbosity=2)
