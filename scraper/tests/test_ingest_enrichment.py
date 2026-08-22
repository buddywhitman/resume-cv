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
        for t in ["Software Engineering Intern", "Summer Intern - Data Science",
                  "Co-op Engineer", "Graduate Trainee"]:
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
