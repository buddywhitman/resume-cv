"""Self-check for JobPosting title sanitization (scraper.py __post_init__).

Some playwright_html targets hand back a whole job-card's innerText (title +
location + pay + posted-date, newline-joined) instead of just the heading.
JobPosting must keep only the first line, capped to a sane length, so bad
scrapes don't pollute the dashboard with unreadable titles.
"""
import importlib.util
import sys
import unittest
from pathlib import Path

# scraper.py has sibling-module imports of its own (target_resolver, etc.) that need
# scraper/ on sys.path regardless of how *this* file resolves its own import below.
sys.path.insert(0, str(Path(__file__).parent.parent))

# Load scraper/scraper.py by explicit path rather than `from scraper import ...` — this
# test can be run as bare "tests.test_job_posting_title_sanitization" (cwd=scraper/) or as
# "scraper.tests.test_job_posting_title_sanitization" (cwd=repo root); the latter loads the
# scraper/ *package* into sys.modules first, and a plain `import scraper` then resolves to
# that package instead of the sibling scraper.py module of the same name.
_spec = importlib.util.spec_from_file_location("_scraper_module", Path(__file__).parent.parent / "scraper.py")
_scraper = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_scraper)
JobPosting = _scraper.JobPosting
is_valid_job_url = _scraper.is_valid_job_url
is_probably_a_job_title = _scraper.is_probably_a_job_title


class TestJobPostingTitleSanitization(unittest.TestCase):
    def test_strips_trailing_lines(self):
        j = JobPosting(
            target_id="wn", company="Working Nomads",
            title="Remote Tax Analyst (Direct Tax)\nRemote\nEMEA, LATAM, Canada, USA\n$29,900 - $67,300/yr\n2 days ago",
            url="https://example.com/job/1",
        )
        self.assertEqual(j.title, "Remote Tax Analyst (Direct Tax)")

    def test_leaves_clean_title_untouched(self):
        j = JobPosting(target_id="x", company="X", title="Software Engineer Intern", url="https://example.com/job/2")
        self.assertEqual(j.title, "Software Engineer Intern")

    def test_caps_length(self):
        j = JobPosting(target_id="x", company="X", title="A" * 300, url="https://example.com/job/3")
        self.assertEqual(len(j.title), 180)


class TestIsValidJobUrl(unittest.TestCase):
    def test_rejects_js_handler_placeholders(self):
        self.assertFalse(is_valid_job_url("javascript:;"))
        self.assertFalse(is_valid_job_url("#"))
        self.assertFalse(is_valid_job_url(""))
        self.assertFalse(is_valid_job_url(None))

    def test_accepts_real_links(self):
        self.assertTrue(is_valid_job_url("https://example.com/job/1"))
        self.assertTrue(is_valid_job_url("http://example.com/job/1"))

    def test_rejects_generic_landing_pages(self):
        self.assertFalse(is_valid_job_url("https://example.com/"))
        self.assertFalse(is_valid_job_url("https://example.com/careers"))
        self.assertFalse(is_valid_job_url("https://example.com/careers/"))
        self.assertFalse(is_valid_job_url("https://example.com/jobs"))
        self.assertFalse(is_valid_job_url("https://example.com/about-us"))

    def test_accepts_specific_ats_links(self):
        self.assertTrue(is_valid_job_url("https://job-boards.greenhouse.io/worldquant/jobs/4314066006"))
        self.assertTrue(is_valid_job_url("https://example.com/careers/software-engineer-intern"))


class TestIsProbablyAJobTitle(unittest.TestCase):
    def test_rejects_nav_menu_labels(self):
        for bad in ["Careers", "About Us", "Contact", "Sign In", "View all jobs", "Learn more"]:
            self.assertFalse(is_probably_a_job_title(bad), bad)

    def test_rejects_empty(self):
        self.assertFalse(is_probably_a_job_title(""))
        self.assertFalse(is_probably_a_job_title(None))

    def test_accepts_real_titles(self):
        self.assertTrue(is_probably_a_job_title("Software Engineer Intern"))
        self.assertTrue(is_probably_a_job_title("Quantitative Research Intern (July 2026)"))


if __name__ == "__main__":
    unittest.main()
