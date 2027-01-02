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

# Load scraper/scraper.py by explicit path rather than `from scraper import ...` - this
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
clean_job_title = _scraper.clean_job_title
is_eligible = _scraper.is_eligible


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

    def test_bare_about_landing_pages_are_still_rejected(self):
        """The general case the "about" check exists for: a true "about us" marketing
        page, with nothing job-specific after it."""
        self.assertFalse(is_valid_job_url("https://example.com/about"))
        self.assertFalse(is_valid_job_url("https://example.com/about/"))
        self.assertFalse(is_valid_job_url("https://example.com/about-us"))
        self.assertFalse(is_valid_job_url("https://example.com/about-us/"))

    def test_a_real_job_nested_under_about_is_not_rejected_for_that_alone(self):
        """Google's entire careers site is served from /about/careers/... - a real,
        specific job URL there legitimately starts with the exact segment
        _NON_JOB_SECTION_RE used to reject on sight, discarding all ~300 of its real
        postings once DOM extraction started returning canonical URLs instead of
        scraped anchor text. Anchored to end-of-path now, so a further path segment
        after /about/ is judged on its own terms instead of being written off."""
        self.assertTrue(is_valid_job_url(
            "https://www.google.com/about/careers/applications/jobs/results/"
            "128322892419998406-trust-and-safety-analyst"))
        # Still correctly rejected - matches "press-release" on its own, unrelated to
        # the about-landing-page fix.
        self.assertFalse(is_valid_job_url(
            "https://example.com/about/press-release/geopolitics-tops-the-agenda"))


class TestIsProbablyAJobTitle(unittest.TestCase):
    def test_rejects_nav_menu_labels(self):
        for bad in ["Careers", "About Us", "Contact", "Sign In", "View all jobs", "Learn more"]:
            self.assertFalse(is_probably_a_job_title(bad), bad)

    def test_rejects_empty(self):
        self.assertFalse(is_probably_a_job_title(""))
        self.assertFalse(is_probably_a_job_title(None))


    def test_a_refusal_has_a_reason(self):
        why = _scraper.drop_reason
        own = "https://careers.example.com/jobs/4411-data-engineer"
        self.assertEqual(why("Data Engineer", own), "")
        self.assertEqual(why("Data Engineer", "https://careers.example.com/careers"), "link")
        self.assertEqual(why("Skip to main content", own), "title")
        self.assertEqual(why("Join Our Talent Community", "https://x.wd1.myworkdayjobs.com/en-US/Careers/job/Join_R1"), "talent_pool")

    def test_a_job_systems_own_records_need_no_role_noun(self):
        why = _scraper.drop_reason
        own = "https://careers.outokumpu.com/job/Degerfors-Industrielektriker-dagtid/1462173633/"
        for title in ("Industrielektriker dagtid", "Front of House Team Member", "AM/DM Dispatch Planning"):
            self.assertEqual(why(title, own, "successfactors_api"), "", title)
        for title in ("Skip to main content", "Privacy Policy", ""):
            self.assertEqual(why(title, own, "successfactors_api"), "title", title)
        for title in ("Talent Pool - Nurses", "Initiativbewerbung (m/w/d)", "Candidature spontanée", "General Interest",
                      "Don't see your role? Apply here", "TEST - DO NOT APPLY", "Test Job", "Click here to apply",
                      "Apply Here!", "Apply online"):
            self.assertEqual(why(title, own, "jazzhr_api"), "talent_pool", title)
        for title in ("Test Engineer", "Interest Rate Derivatives Trader", "General Manager", "Testing Specialist", "Applied Scientist"):
            self.assertEqual(why(title, own, "jazzhr_api"), "", title)
        # A page's links still have to name a role, as does a row whose reader is not known.
        self.assertEqual(why("Industrielektriker dagtid", own, "playwright_html"), "title")
        self.assertEqual(why("Industrielektriker dagtid", own), "title")

    def test_the_nightly_purge_agrees_with_the_scraper(self):
        import purge_junk_listings as P
        own = "https://careers.outokumpu.com/job/Degerfors-Industrielektriker-dagtid/1462173633/"
        self.assertIsNone(P.classify("Industrielektriker dagtid", own, "successfactors_api"))
        self.assertEqual(P.classify("Industrielektriker dagtid", own, "playwright_html"), "not_a_job_title")
        self.assertEqual(P.classify("Data Engineer", "https://careers.example.com/careers", "jazzhr_api"), "bad_url")

    def test_every_link_reader_is_a_real_reader(self):
        import json, pathlib
        used = {t.get("scrape_method") for t in json.loads((pathlib.Path(_scraper.__file__).parent / "targets.json").read_text("utf-8"))}
        self.assertEqual(_scraper.LINK_READERS - used, set())

    def test_accepts_real_titles(self):
        self.assertTrue(is_probably_a_job_title("Software Engineer Intern"))
        self.assertTrue(is_probably_a_job_title("Quantitative Research Intern (July 2026)"))


class TestTwoTierTitleValidation(unittest.TestCase):
    """The blocklist alone let open-ended junk through: 110k live production rows
    contained "Overview", "Luxembourg", "Neck Creams", "1-800-MY-APPLE" and
    "Follow us on X" as job listings. A generic company page needs a positive
    role signal; an ATS host does not (and must not - that bar is English-biased)."""

    ATS = "https://job-boards.greenhouse.io/acme/jobs/123"
    SITE = "https://acme.com/careers/some-page"

    def test_rejects_marketing_and_nav_junk_from_generic_sites(self):
        for bad in ["Overview", "Luxembourg", "Neck Creams", "1-800-MY-APPLE",
                    "Follow us on X, formerly Twitter", "Solutions", "Our Brands",
                    "Skip to main content", "Read more", "Use Cases"]:
            self.assertFalse(is_probably_a_job_title(bad, self.SITE), bad)

    def test_accepts_real_roles_from_generic_sites(self):
        for good in ["Senior Software Engineer", "Data Analyst II", "Welder",
                     "Head of SMB Sales", "Mid-Market Account Executive"]:
            self.assertTrue(is_probably_a_job_title(good, self.SITE), good)

    def test_ats_host_bypasses_english_role_noun_bar(self):
        # Real postings a structured ATS returned; none contain an English role noun.
        for good in ["公正取引コンプライアンス",
                     "Banco de Talentos", "Liquidity & Financing"]:
            self.assertTrue(is_probably_a_job_title(good, self.ATS), good)

    def test_ats_host_still_rejects_explicit_boilerplate(self):
        for bad in ["Learn More", "Apply now", "Vacancies", "Careers"]:
            self.assertFalse(is_probably_a_job_title(bad, self.ATS), bad)

    def test_non_english_roles_on_generic_sites_still_accepted(self):
        for good in ["Werkstudent (m/w/d) Finance", "Estagio Curricular em Engenharia",
                     "Responsable Industrialisation Module", "Ingeniero de Software"]:
            self.assertTrue(is_probably_a_job_title(good, self.SITE), good)


class TestCleanJobTitle(unittest.TestCase):
    """Card-innerText scrapes mash location/company/date/salary into the title."""

    def test_strips_appended_location_and_age(self):
        self.assertEqual(
            clean_job_title("Chief Architect  Location: Bengaluru, Karnataka, India  1 day ago"),
            "Chief Architect")

    def test_strips_leading_date_and_trailing_company(self):
        self.assertEqual(
            clean_job_title("2026-08-16   Tooling Engineer   K2 Space Corporation - Los Angeles, CA"),
            "Tooling Engineer")

    def test_does_not_truncate_a_legitimately_spaced_title(self):
        # First segment has no role noun, so the run of spaces is not a field boundary.
        self.assertEqual(
            clean_job_title("New College Grad   - HBM Analog Verification Engineer"),
            "New College Grad - HBM Analog Verification Engineer")

    def test_leaves_clean_titles_untouched(self):
        for t in ["Software Engineer - Backend", "Data Analyst II", "Senior ML Engineer, Perception"]:
            self.assertEqual(clean_job_title(t), t)

    def test_still_takes_first_line(self):
        self.assertEqual(clean_job_title("Senior Software Engineer\nBangalore\n2 days ago"),
                         "Senior Software Engineer")

    def test_never_returns_empty(self):
        self.assertEqual(clean_job_title("1 day ago"), "1 day ago")


class TestWorkdayApplyUrlConstruction(unittest.TestCase):
    """Workday's externalPath is relative to the career-site root, not the host.
    Dropping the <site> segment 404'd every Workday posting (verified live against
    blackstone.wd1.myworkdayjobs.com: bare host -> 404, with site -> 200)."""

    @staticmethod
    def _base(api_url):
        host = api_url.split("/wday/cxs/")[0]
        base = host
        if "/wday/cxs/" in api_url:
            parts = [p for p in api_url.split("/wday/cxs/", 1)[1].split("/") if p]
            if len(parts) >= 2:
                base = f"{host}/en-US/{parts[1]}"
        return base

    def test_cxs_url_keeps_the_site_segment(self):
        self.assertEqual(
            self._base("https://blackstone.wd1.myworkdayjobs.com/wday/cxs/blackstone/Blackstone_Careers/jobs"),
            "https://blackstone.wd1.myworkdayjobs.com/en-US/Blackstone_Careers")

    def test_non_cxs_config_falls_back_to_host(self):
        self.assertEqual(self._base("https://airbus.wd3.myworkdayjobs.com/Airbus"),
                         "https://airbus.wd3.myworkdayjobs.com/Airbus")

    def test_built_url_is_still_a_valid_specific_job_link(self):
        base = self._base("https://boeing.wd1.myworkdayjobs.com/wday/cxs/boeing/EXTERNAL_CAREERS/jobs")
        self.assertTrue(is_valid_job_url(base + "/job/Seattle/Software-Engineer_JR123"))


class TestFingerprintIsTheUrl(unittest.TestCase):
    """A posting's identity is its apply URL. The fingerprint used to be
    sha1(target_id:url:title), which meant the same URL re-scraped with a slightly
    different title became a second row - 6,423 duplicate rows on the live index, one
    Toast error-page URL stored 23 times under 23 titles - and made it unsafe to add a
    second board for a company already covered by another ATS."""

    @staticmethod
    def fp(url, target="t", title="Engineer"):
        j = JobPosting(target_id=target, company="C", title=title, url=url)
        j.compute_fingerprint()
        return j.fingerprint

    def test_same_url_is_one_job_regardless_of_title(self):
        self.assertEqual(self.fp("https://x.com/j/1", title="Software Engineer"),
                         self.fp("https://x.com/j/1", title="Software Engineer II"))

    def test_same_url_is_one_job_across_targets(self):
        """Two boards covering the same employer must collapse, or acquiring a second
        board duplicates every shared role in the feed."""
        self.assertEqual(self.fp("https://x.com/j/1", target="greenhouse-acme"),
                         self.fp("https://x.com/j/1", target="acme-workday"))

    def test_trailing_slash_does_not_split_a_job(self):
        self.assertEqual(self.fp("https://x.com/j/1"), self.fp("https://x.com/j/1/"))

    def test_different_urls_stay_distinct(self):
        self.assertNotEqual(self.fp("https://x.com/j/1"), self.fp("https://x.com/j/2"))

    def test_query_string_is_part_of_identity(self):
        """?gh_jid= and friends identify the role on several ATSs - stripping the query
        would collapse genuinely different jobs into one."""
        self.assertNotEqual(self.fp("https://x.com/jobs?gh_jid=1"),
                            self.fp("https://x.com/jobs?gh_jid=2"))


class EmptyAddressParts(unittest.TestCase):
    def test_a_location_has_no_blank_part(self):
        for raw, want in (("San Francisco, California, , United States", "San Francisco, California, United States"),
                          (", , Pune, India", "Pune, India"), ("Pune, India", "Pune, India"), ("Remote", "Remote")):
            self.assertEqual(JobPosting(target_id="t", title="Engineer", company="Acme", url="https://a.test/1",
                                        location=raw).location, want)



if __name__ == "__main__":
    unittest.main()


class TestProgrammeLandingPages(unittest.TestCase):
    """A careers portal's nav links name a hiring *programme*, not a role.

    "Interns", "Students & Graduates", "Internship And Early Careers" and "Summer Intern
    Programs" all pass the role-noun test - they literally contain "intern"/"graduate" -
    and all four were sitting in the live feed as jobs, each linking to a landing page
    rather than a posting. Same for marketing calls to action that happen to contain a
    role noun ("Partner With Us", "Get Matched with a Financial Advisor").
    """

    NON_ATS = "https://www.example.com/careers"

    def test_programme_category_pages_are_rejected(self):
        for title in ["Interns", "Internship", "INTERNSHIP", "Intern and Grads",
                      "STUDENTS & GRADUATES", "Summer Intern Programs", "Graduates",
                      "Internship And Early Careers", "Experienced Professionals",
                      "Early Careers", "Apprenticeships", "Campus Hiring"]:
            self.assertFalse(is_probably_a_job_title(title, self.NON_ATS),
                             f"{title!r} is a programme landing page, not a role")

    def test_calls_to_action_are_rejected(self):
        for title in ["Partner With Us", "Get Matched with a Financial Advisor",
                      "Search graduate and intern roles", "Join our team",
                      "Work With Us", "Browse all openings", "Explore Opportunities"]:
            self.assertFalse(is_probably_a_job_title(title, self.NON_ATS),
                             f"{title!r} is a call to action, not a role")

    def test_real_roles_built_from_programme_words_survive(self):
        """The filter must not eat the roles it sits next to.

        "Graduate Trainee" is a standard, real, singular job title in India and is built
        entirely out of programme words - it is kept because nothing in it marks a
        *category* (no plural, no "programme"/"careers"/"opportunities").
        """
        for title in ["Graduate Trainee", "Management Trainee", "Graduate Engineer",
                      "Software Engineer Intern", "New Grad Software Engineer",
                      "Early Careers Software Engineer", "Apprentice Electrician",
                      "2026 Summer Internship - Data Science",
                      "Internship Programme 2027: Information Security Engineer"]:
            self.assertTrue(is_probably_a_job_title(title, self.NON_ATS),
                            f"{title!r} is a real posting and must be kept")

    def test_cta_verbs_do_not_eat_real_titles(self):
        """The call-to-action test keys on verb *plus* object, so a title that merely
        starts with one of those words is unaffected."""
        for title in ["Search Engineer", "Partner Solutions Architect",
                      "Work Package Manager", "Working Student - Embedded",
                      "Team Lead - Engineering", "Contact Center Representative",
                      "Learning and Development Manager", "Signal Processing Engineer"]:
            self.assertTrue(is_probably_a_job_title(title, self.NON_ATS),
                            f"{title!r} is a real posting and must be kept")

    def test_ats_hosted_rows_are_untouched(self):
        """Structured-API rows stay real by construction - the two-tier split is
        deliberate, so these English-only heuristics never run against them."""
        ats = "https://boards.greenhouse.io/acme/jobs/123"
        self.assertTrue(is_probably_a_job_title("Interns", ats))


class TestJobIdInQueryString(unittest.TestCase):
    """A generic path plus a role id in the query is a specific posting.

    This is how Greenhouse works whenever an employer serves its board from its own
    domain, which most large ones do - the path is a plain landing page and the role lives
    entirely in the query. Judging the path alone discarded every one of those postings:
    167 targets found 6,153 roles and inserted none, while `target_health` recorded status
    `ok` for all of them. Waymo 367, Elastic 241, Pinterest 219.

    `compute_fingerprint` already keeps the query string for exactly this reason (ADR 020),
    so the two are now consistent.
    """

    def test_greenhouse_custom_domain_urls_are_accepted(self):
        for url in ["https://careers.withwaymo.com/jobs?gh_jid=8049315",
                    "https://www.pinterestcareers.com/jobs/?gh_jid=8103612",
                    "https://www.digicert.com/careers/?gh_jid=8235633002",
                    "https://careers.nothing.tech/?gh_jid=4890242101",
                    "https://www.tower-research.com/open-positions/?gh_jid=7704976",
                    "https://motional.com/open-positions/?gh_jid=7869390003#/7869390003"]:
            self.assertTrue(is_valid_job_url(url), f"{url} is a specific posting")

    def test_landing_pages_without_a_job_id_are_still_rejected(self):
        for url in ["https://www.acme.com/careers", "https://www.acme.com/jobs",
                    "https://acme.com/", "https://acme.com/jobs?page=2",
                    "https://acme.com/careers?lang=en&utm_source=x"]:
            self.assertFalse(is_valid_job_url(url), f"{url} is a landing page")

    def test_an_empty_or_tiny_id_value_is_not_an_identifier(self):
        """`?id=` and `?id=1` are a filter or a stub, not a posting."""
        self.assertFalse(is_valid_job_url("https://acme.com/jobs?id="))
        self.assertFalse(is_valid_job_url("https://acme.com/jobs?id=1"))

    def test_non_http_and_placeholder_anchors_still_rejected(self):
        for url in ["javascript:;", "#", "", None, "mailto:a@b.c"]:
            self.assertFalse(is_valid_job_url(url))


class TestNoiseWordsDoNotEatRealRoles(unittest.TestCase):
    """`NOISE_NAV_RE` matches anywhere in the title, so every word in it must be
    unambiguous as a substring. Six were not, and each silently deleted a discipline:

      navigation  -> every "Guidance, Navigation & Control (GNC) Engineer"
      media       -> "Sr. Client Partner, Retail Media", "Engineering Manager II, Media Rendering"
      privacy     -> "Director of Privacy and Data Governance"
      home        -> "Sr. Client Account Manager, Home Retail"

    Measured against 4,920 real postings from ten live Greenhouse boards: 53 genuine roles
    rejected (1.08%), now 0.
    """

    NON_ATS = "https://acme.com/careers-page"

    def _kept(self, title):
        return is_eligible(title) and is_probably_a_job_title(title, self.NON_ATS)

    def test_titles_containing_a_nav_word_survive(self):
        for title in ["Guidance Navigation and Control (GNC) Engineer",
                      "Senior Guidance, Navigation & Control (GNC) Engineer",
                      "Director of Privacy and Data Governance",
                      "Sr. Client Partner, Retail Media", "Social Media Manager",
                      "Sr. Client Account Manager, Home Retail", "News Producer",
                      "Sustainability Manager", "Investor Relations Manager"]:
            self.assertTrue(self._kept(title), f"{title!r} is a real role")

    def test_the_bare_nav_labels_are_still_dropped(self):
        for title in ["Privacy Policy", "Terms of Service", "Cookie Settings",
                      "Contact Us", "About Us", "Media", "Navigation", "Home",
                      "Sign In", "News", "Investors", "Copyright 2026"]:
            self.assertFalse(self._kept(title), f"{title!r} is nav boilerplate")


class TestOccupationalCoverage(unittest.TestCase):
    """The role-noun list decides whether a posting from a non-ATS source survives, so a
    missing noun deletes that whole occupation from the platform.

    Measured against a spread of 59 ordinary real titles, 24 were being rejected - care
    work, the skilled trades, hospitality, allied health, and several standard tech
    titles. This platform is meant to serve every job seeker, not only the ones whose job
    title happened to already be in the regex.
    """

    NON_ATS = "https://acme.com/careers-page"

    def _kept(self, title):
        return is_eligible(title) and is_probably_a_job_title(title, self.NON_ATS)

    def test_care_and_social_work(self):
        for t in ["Social Worker", "Case Worker", "Youth Worker", "Care Worker",
                  "Support Worker", "Home Health Aide", "Medical Aide"]:
            self.assertTrue(self._kept(t), t)

    def test_skilled_trades(self):
        for t in ["Millwright", "Boilermaker", "Pipefitter", "Rigger", "Deckhand",
                  "CNC Machinist", "Welding Inspector"]:
            self.assertTrue(self._kept(t), t)

    def test_hospitality_and_retail(self):
        for t in ["Barista", "Server", "Bartender", "Line Cook", "Forklift Operator",
                  "Warehouse Associate"]:
            self.assertTrue(self._kept(t), t)

    def test_allied_health(self):
        for t in ["Radiographer", "Perfusionist", "Occupational Therapist",
                  "Certified Nursing Assistant"]:
            self.assertTrue(self._kept(t), t)

    def test_tech_titles_that_were_missing(self):
        for t in ["Scrum Master", "Product Owner", "Penetration Tester", "Threat Hunter",
                  "Credit Risk Modeller", "Motion Graphics Artist"]:
            self.assertTrue(self._kept(t), t)


class TestDomainParkingPagesAreNotJobs(unittest.TestCase):
    """A target whose domain lapsed resolves to whoever squatted it, and the Playwright
    path then scrapes the parking page as a careers page. Found by censusing apply-link
    hosts across the live index: hugedomains.com was the apply URL for 18 active rows
    across 2 employers, with titles like "Do you offer payment plans?" and "See more
    testimonials".

    The decision is made on the HOST, not the title, and that is the point. One of those
    rows is titled "How do I transfer to another registrar such as GoDaddy?" - which
    clears the role-noun bar honestly, because **registrar is a real job** (university
    registrar, medical registrar). Tightening the title rules to catch it would reject
    genuine registrar postings; a domain marketplace never serves a posting under any
    title, so the host is the safe place to decide.
    """

    def test_parking_hosts_are_rejected(self):
        for url in [
            "https://www.hugedomains.com/domain_profile.cfm?d=trydan.com",
            "https://www.hugedomains.com/payment-plan-setup.cfm?d=TryDan.com",
            "https://afternic.com/forsale/example.com",
            "https://sedo.com/search/details/?domain=foo.com",
            "https://dan.com/buy-domain/example.com",
        ]:
            self.assertFalse(is_valid_job_url(url), url)

    def test_a_real_employer_whose_domain_merely_contains_the_word_is_kept(self):
        """The host pattern is end-anchored so it cannot swallow a legitimate employer."""
        for url in [
            "https://boards.greenhouse.io/sedona/jobs/4012345",
            "https://jobs.lever.co/dandb/1234-5678",
            "https://careers.danaher.com/global/en/job/R123456/Scientist",
            "https://hugedomains.example.com/careers/job/99",
        ]:
            self.assertTrue(is_valid_job_url(url), url)


class TestHtmlEntitiesAreDecodedInTitles(unittest.TestCase):
    """Measured on the live index: 39 active rows across 12 unrelated targets (airbus,
    amgen, lg, hn-hiring, remote-ok, rupeek, techgig…) were showing users literal entity
    text - "Software Engineer, Data &amp; ML", "Sr Manager (Growth &amp; Strategy)".

    Decoded in `clean_job_title` rather than in each scraper, because that is the single
    choke point every source already routes through; fixing it per-source would mean
    remembering it ~30 times and getting it wrong on the next one."""

    def test_common_entities_are_decoded(self):
        for raw, want in [
            ("Software Engineer, Data &amp; ML", "Software Engineer, Data & ML"),
            ("Sr Manager (Growth &amp; Strategy)", "Sr Manager (Growth & Strategy)"),
            ("Developer &ndash; Platform", "Developer – Platform"),
            ("Engineer&#39;s Assistant", "Engineer's Assistant"),
            ("Data&nbsp;Analyst", "Data Analyst"),
        ]:
            self.assertEqual(clean_job_title(raw), want)

    def test_a_title_with_no_entities_is_untouched(self):
        for t in ["Senior Backend Engineer", "R&D Scientist", "Head Chef"]:
            self.assertEqual(clean_job_title(t), t)

    def test_it_still_only_shortens_and_never_empties(self):
        self.assertTrue(clean_job_title("&amp;"))
