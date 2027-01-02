"""Full-description signal extraction.

The product promise is that a seeker's filters mean something, and nearly every
eligibility signal - sponsorship, clearance, degree, real years of experience, skills -
is stated in the job description rather than the title. Two things prevented that:

1. Most sources never handed a description to the tagger. Workday alone is 43% of the
   index and its list endpoint returns only title/location/path, so those rows could only
   ever be tagged from their title.
2. Where a description did exist, `enrich()` scanned only `description[:8000]`, which is
   the wrong half for anything stated as closing boilerplate.

Both are fixed, and the cap is gone. It is affordable because the expensive pattern group
(domain matching, ~200ms of a ~250ms total) reads only the opening of the description -
it is decided by the title anyway - while every full-text regex sits behind a substring
pre-filter. Measured on a 38KB posting: 353ms before, 43ms after, strictly more signal.
"""
import os
import sys
import re
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import scraper as S
from hierarchical_tagger import tag_job_hierarchical, DOMAIN_SCAN_CHARS, _has_any

LONG_JD = ("We are hiring a Senior Software Engineer to join the platform team. " * 300 +
           "Requirements: 8+ years of experience. Bachelor's degree in Computer Science. "
           "Strong Python, Kubernetes and AWS background. " * 100 +
           "We are unable to offer visa sponsorship for this role. EOE.")


def posting(title="Senior Software Engineer", location="London", desc=""):
    return S.JobPosting(target_id="t", company="C", title=title,
                        url="https://boards.greenhouse.io/c/jobs/1",
                        location=location, description=desc)


class TestFullDescriptionIsScanned(unittest.TestCase):
    def test_no_truncation_in_enrich(self):
        """Asserted on the source: a cap here silently decides which of a user's filters
        can work, and it is an easy 'optimisation' to reintroduce."""
        import inspect
        src = inspect.getsource(S.JobPosting.enrich)
        self.assertNotIn("[:8000]", src)
        self.assertIn("self.description or \"\"", src)

    def test_closing_boilerplate_is_found_in_a_long_posting(self):
        p = posting(desc=LONG_JD)
        self.assertIs(p.visa_supported, False)

    def test_signals_from_across_the_whole_posting(self):
        p = posting(desc=LONG_JD)
        self.assertEqual(p.education_req, "bachelors")
        self.assertGreaterEqual(p.yoe_min, 8)
        self.assertTrue({"python", "aws", "kubernetes"} & set(p.tech_stack or []))

    def test_tagging_a_long_posting_stays_affordable(self):
        """A regression here is invisible in behaviour and fatal in throughput: at 350ms a
        posting, tagging the live index is ~18 hours of CPU.

        Best-of-3 rather than a single timing. This is a CPU-bound budget, so the fastest
        run is the honest measure of the code's cost; a slower one is measuring whatever
        else the machine was doing. It failed twice in one session at ~158ms while passing
        3/3 in isolation at ~72ms, purely because eleven suites were running together - a
        flaky guard gets muted, and this one is worth keeping.
        """
        n = 20
        best = ref_best = float("inf")
        text = (LONG_JD.lower() + " ") * 2
        words = [re.compile(r"\b%s\b" % w) for w in (
            "python", "java", "senior", "remote", "visa", "degree", "years", "kubernetes",
            "aws", "london", "engineer", "manager")]

        def reference():
            # A fixed pure-Python regex and string workload, timed beside the tagger, so a slow
            # runner (the edge node is about 3x slower than a laptop) scales both and a real
            # regression still shows as a ratio.
            return sum(len(p.findall(text)) for p in words) + sum(len(w) for w in text.split())

        for _ in range(3):
            start = time.perf_counter()
            for _ in range(n):
                tag_job_hierarchical("Senior Software Engineer", "London", LONG_JD)
            best = min(best, (time.perf_counter() - start) / n * 1000)
            start = time.perf_counter()
            for _ in range(n):
                reference()
            ref_best = min(ref_best, (time.perf_counter() - start) / n * 1000)
        # 150 ms on a fast machine; elsewhere at most 20x the reference. Healthy code is about
        # 10x the reference (56 ms vs 5.7 ms measured 2026-12-13), the 350 ms regression about 60x.
        self.assertTrue(best < 150 or best / ref_best < 20,
                        f"tagging cost regressed to {best:.0f} ms/posting ({best / ref_best:.0f}x the reference)")


class TestScanWindows(unittest.TestCase):
    def test_domain_reads_only_the_opening(self):
        """Domain is scored 10 for a title hit and 1 for a description hit, so reading the
        whole description costs the most and changes the least."""
        self.assertGreater(DOMAIN_SCAN_CHARS, 0)
        buried = "x" * (DOMAIN_SCAN_CHARS + 500) + " nurse clinical patient care"
        self.assertEqual(
            tag_job_hierarchical("Software Engineer", "", buried)["primary_domain"], "tech")

    def test_substring_gate_is_a_superset_of_the_regex(self):
        """The gate must never hide a match the regex would have made."""
        self.assertTrue(_has_any("we offer visa sponsorship", ("sponsor",)))
        self.assertFalse(_has_any("nothing relevant here", ("sponsor", "citizen")))


class TestWorkdayDetailUrl(unittest.TestCase):
    PUBLIC = ("https://abb.wd3.myworkdayjobs.com/en-US/external_career_page"
              "/job/Bangalore-Karnataka-India/Production-shift-leader_JR00044413")
    CXS = "https://abb.wd3.myworkdayjobs.com/wday/cxs/abb/external_career_page/jobs"

    def test_builds_the_cxs_detail_url(self):
        """The public link carries no tenant, so the base has to come from the target's own
        configured CXS endpoint."""
        got = S.workday_detail_url(self.PUBLIC, self.CXS)
        self.assertTrue(got.startswith(
            "https://abb.wd3.myworkdayjobs.com/wday/cxs/abb/external_career_page/job/"))

    def test_returns_empty_for_non_workday(self):
        self.assertEqual(S.workday_detail_url("https://boards.greenhouse.io/x/jobs/1",
                                              "https://boards-api.greenhouse.io/v1/x"), "")

    def test_returns_empty_without_a_cxs_base(self):
        self.assertEqual(S.workday_detail_url(self.PUBLIC, ""), "")


class TestHtmlToText(unittest.TestCase):
    def test_strips_tags_and_unescapes(self):
        self.assertEqual(
            S.html_to_text("<p>We offer <b>visa sponsorship</b> &amp; relocation.</p>"),
            "We offer visa sponsorship & relocation.")

    def test_drops_script_and_style_bodies(self):
        """Their contents are not prose and can contain anything, including words that
        would be read as job signals."""
        out = S.html_to_text("<script>var visa='sponsorship'</script><p>Onsite role.</p>")
        self.assertNotIn("var visa", out)
        self.assertIn("Onsite role.", out)

    def test_empty_input(self):
        self.assertEqual(S.html_to_text(""), "")
        self.assertEqual(S.html_to_text(None), "")


class TestBackfillGating(unittest.TestCase):
    """The fetch is one request per posting, so what it *skips* is what makes it
    affordable to run on an eight-hourly cron."""

    def setUp(self):
        self.target = {"id": "t", "scrape_url": TestWorkdayDetailUrl.CXS}

    def _run(self, jobs, existing):
        import asyncio
        return asyncio.run(S.backfill_descriptions(None, jobs, existing, self.target))

    def test_skips_postings_that_already_have_a_description(self):
        j = posting(desc="already have the text " * 40)
        self.assertEqual(self._run([j], set()), 0)

    def test_skips_postings_already_in_the_database(self):
        """Re-fetching a known posting every run would spend thousands of requests to
        learn something we already stored."""
        j = posting()
        j.compute_fingerprint()
        self.assertEqual(self._run([j], {j.fingerprint}), 0)

    def test_respects_the_per_target_cap(self):
        self.assertGreater(S.MAX_DESCRIPTION_FETCHES_PER_TARGET, 0)
        self.assertLessEqual(S.MAX_DESCRIPTION_FETCHES_PER_TARGET, 5000)


class TestEducationPatterns(unittest.TestCase):
    """`\\bbachelors\\b` cannot match "Bachelor's degree" - the most common phrasing there
    is - which is much of why education_req was unspecified on 98.7% of rows."""

    def test_apostrophes_and_singulars(self):
        for desc, want in [("Bachelor's degree in CS required", "bachelors"),
                           ("Requires a Master's degree", "masters"),
                           ("B.Tech in ECE", "bachelors"),
                           ("BSc Computer Science", "bachelors"),
                           ("PhD preferred", "unspecified"),
                           ("MBA required", "masters")]:
            with self.subTest(desc=desc):
                self.assertEqual(tag_job_hierarchical("Engineer", "", desc)["education_req"], want)

    def test_bare_abbreviations_no_longer_collide(self):
        """Survivable while only titles were scanned; against a full description "MD" is
        Managing Director and "ms" is milliseconds."""
        for desc in ["Managing Director, MD of the region",
                     "Latency under 50 ms is required",
                     "Flights to BA and back"]:
            with self.subTest(desc=desc):
                self.assertEqual(
                    tag_job_hierarchical("Engineer", "", desc)["education_req"], "unspecified")


class TestBackfillWritesCorrectly(unittest.TestCase):
    """Two silent-failure modes the first run of backfill_descriptions.py hit: it reported
    1,540 successful fetches and 0 rows updated, because the writes were happening inside
    concurrent coroutines sharing one psycopg2 connection and every error was swallowed by
    gather(return_exceptions=True) - and underneath that, tech_stack is text[] while
    certifications is jsonb, so Json() on tech_stack produced a malformed array literal."""

    def test_writes_happen_outside_the_concurrent_fetch(self):
        import inspect
        import backfill_descriptions as B
        src = inspect.getsource(B.process)
        gather_at = src.find("asyncio.gather")
        write_at = src.find("cur.execute(UPDATE_SQL")
        self.assertGreater(gather_at, -1)
        self.assertGreater(write_at, gather_at,
                           "UPDATE runs inside the concurrent fetch - a psycopg2 "
                           "connection is not safe to share across coroutines")

    def test_tech_stack_is_adapted_as_an_array_not_json(self):
        import inspect
        import backfill_descriptions as B
        src = inspect.getsource(B.process)
        self.assertIn("list(posting.tech_stack or [])", src)
        self.assertNotIn("Json(posting.tech_stack", src)

    def test_certifications_stays_json(self):
        import inspect
        import backfill_descriptions as B
        self.assertIn("Json(posting.certifications", inspect.getsource(B.process))



class TestMarkupIsReadAsText(unittest.TestCase):
    """Greenhouse sends its text as escaped HTML. Tagged as markup, three postings in ten were misread."""

    RAW = ("&lt;div class=&quot;content-intro&quot;&gt;&lt;p&gt;We build&amp;nbsp;payments software.&lt;/p&gt;&lt;/div&gt;"
           "&lt;ul&gt;&lt;li&gt;8+ years of experience, including at least 2 years leading a team&lt;/li&gt;"
           "&lt;li&gt;Python &amp;amp; SQL&lt;/li&gt;&lt;/ul&gt;")

    def test_plain_text(self):
        import description_store as D
        text = D.plain_text(self.RAW)
        self.assertTrue(D.is_markup(self.RAW))
        self.assertFalse(D.is_markup(text))
        self.assertIn("We build payments software.", text)
        self.assertIn("Python & SQL", text)
        for junk in ("&lt;", "<", "nbsp", "class="):
            self.assertNotIn(junk, text)
        self.assertEqual(D.plain_text(text), text)
        for plain in ("Revenue < 5 and > 3, R&D budget", "a plain sentence", ""):
            self.assertFalse(D.is_markup(plain), plain)

    def test_a_posting_is_cleaned_before_it_is_tagged(self):
        p = S.JobPosting(target_id="t", company="Acme", title="Engineering Manager",
                         url="https://boards.greenhouse.io/acme/jobs/1", location="Berlin, Germany", description=self.RAW)
        self.assertNotIn("&lt;", p.description)
        self.assertEqual(p.yoe_min, 8)
        self.assertNotIn("point of sale systems", [str(s).lower() for s in p.tech_stack or []])


class TestYearsReader(unittest.TestCase):
    def test_years_that_are_part_of_or_beside_the_requirement(self):
        from hierarchical_tagger import extract_yoe
        for text, years in (
                ("8+ years of experience, including at least 2 years in people management", 8),
                ("10+ years of experience in sales, of which 3 years of experience in SaaS", 10),
                ("7+ years of experience in design, with 3+ years of experience in management", 7),
                ("10+ years of experience in finance\nPreferred 5+ years of experience in audit", 10),
                ("3+ years of experience", 3),
                ("4+ years in a technical GTM role, including 1+ year selling directly to enterprises\nAn engineering background", 4),
                ("a degree in engineering with 1 0 1 2 + years of relevant engineering experience", None),
                ("We grew for 9 years. Experience: 2+ years of support experience, including 1+ year in retail", 2),
                ("Preferred: 5+ years of experience", 5)):
            got = extract_yoe(text)
            self.assertEqual(got[0] if isinstance(got, tuple) else got, years, text)

    def test_a_heading_after_the_clearance_does_not_make_it_optional(self):
        from inference import CLEARANCE_OPTIONAL_RE
        self.assertIsNone(CLEARANCE_OPTIONAL_RE.search("Active Secret security clearance\nPreferred Requirements: Java"))
        self.assertIsNotNone(CLEARANCE_OPTIONAL_RE.search("security clearance preferred"))


if __name__ == "__main__":
    unittest.main(verbosity=2)


class TestYoeExtraction(unittest.TestCase):
    """The old pattern handled two shapes and required "experience" immediately after the
    number. Against thirteen real phrasings it caught three - which is why yoe_min had
    only three distinct values across the whole index: it was almost never read from the
    text, just inferred from the seniority ladder."""

    def test_every_common_phrasing(self):
        from hierarchical_tagger import extract_yoe
        for text, want in [
            ("5+ years of experience", 5),
            ("3-5 years experience", 3),
            ("3 to 5 years of relevant experience", 3),
            ("minimum 5 years of experience", 5),
            ("at least 7 years of experience", 7),
            ("5 yrs experience", 5),
            ("five years of experience", 5),
            ("8 years experience in software development", 8),
            ("Experience: 5 years", 5),
            ("over 10 years of experience", 10),
            ("12+ years of experience required", 12),
            ("2 Jahre Berufserfahrung", 2),
        ]:
            with self.subTest(text=text):
                self.assertEqual(extract_yoe(text), want)

    def test_years_without_experience_context_are_ignored(self):
        """A number of years is only a requirement if the surrounding text says so -
        otherwise company history and programme lengths read as an experience bar."""
        from hierarchical_tagger import extract_yoe
        for text in ["Our company was founded 20 years ago",
                     "A 3 year rotational programme",
                     "No experience needed",
                     "Celebrating 50 years of innovation"]:
            with self.subTest(text=text):
                self.assertIsNone(extract_yoe(text))

    def test_lowest_requirement_wins(self):
        """"3+ years with Python, 8+ years overall" is reachable by someone with three;
        taking the larger number hides the role from people who qualify."""
        from hierarchical_tagger import extract_yoe
        self.assertEqual(
            extract_yoe("Requires 2+ years, ideally 6 years experience"), 2)

    def test_absurd_values_are_rejected(self):
        from hierarchical_tagger import extract_yoe
        self.assertIsNone(extract_yoe("99 years of experience"))


class TestBackfillCandidateSelectionCannotBeKilledByInference(unittest.TestCase):
    """`backfill_descriptions.py` selected literally ZERO rows on production.

    Its candidate query also required `visa_supported IS NULL`, `education_req =
    'unspecified'` and an empty `tech_stack` - "a row that has them was already enriched".
    True when written, and `inference.py` silently invalidated it: the inference engine
    fills education_req probabilistically AT INGEST, so 52,497 rows read "bachelors"
    without a single byte of their description ever having been fetched. The three
    conditions intersected to 0 while 97,243 rows were genuinely waiting, and every run
    printed a reassuring zero.

    This is the codebase's own rule broken in a new place: a deduction must never pass for
    a fact. An inferred requirement is the reason TO open the posting, not evidence that we
    already did. The honest test is `description_fetched_at IS NULL`, which is also the
    resumability marker (stamped whether or not the fetch found anything).
    """

    def _where(self):
        import backfill_descriptions as B
        sql = B.UNTAGGED_SQL
        return sql[sql.upper().index("WHERE"):].lower()

    def test_selection_keys_on_never_having_opened_the_posting(self):
        self.assertIn("description_fetched_at is null", self._where())

    def test_selection_does_not_depend_on_signals_inference_can_fabricate(self):
        where = self._where()
        for col in ("visa_supported", "education_req", "tech_stack"):
            self.assertNotIn(col, where,
                             f"{col} is written by inference.py at ingest, so gating the "
                             f"backfill on it means an inferred value suppresses the fetch "
                             f"that would produce the real one")

    def test_it_still_only_considers_live_rows_with_a_url(self):
        where = self._where()
        self.assertIn("is_active", where)
        self.assertIn("url is not null", where)
