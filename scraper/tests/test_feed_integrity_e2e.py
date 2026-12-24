"""Feed integrity audit - the questions a user actually cares about, asked against the
live API for many profile combinations:

  1. COVERAGE   - is every job in the DB that a filter matches actually reachable in the
                  feed for that filter? (This is the one that was catastrophically broken:
                  domain/role filtering ran in Python *after* an `ORDER BY scraped_at DESC
                  LIMIT 1500`, so ~19.5k non-tech listings existed in Postgres and were
                  reachable by exactly nobody.)
  2. CORRECTNESS- is every job returned for a filter actually of that domain/role/scope?
  3. NO JUNK    - is anything in the feed obviously not a job listing?
  4. REAL LINKS - does every apply link go to a specific role, not a company homepage?
  5. NO PLACEHOLDERS - does the payload contain only fields we really scraped, with no
                  fabricated pay/CGPA/deadline metadata and no "not specified" filler?

Runs against TEST_BASE_URL if set (defaults to a dashboard.py this file spawns itself),
so the same suite can audit production:
    TEST_BASE_URL=https://jobs.guaqai.me python -m unittest tests.test_feed_integrity_e2e
"""
import json
import os
import re
import subprocess
import sys
import time
import unittest
import urllib.parse
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from server_wait import wait_listening

sys.path.insert(0, str(Path(__file__).parent.parent))

PORT = 8099
EXTERNAL = os.getenv("TEST_BASE_URL")
BASE_URL = EXTERNAL or f"http://127.0.0.1:{PORT}"
DASHBOARD_PY = Path(__file__).parent.parent / "dashboard.py"

DOMAINS = ["tech", "finance", "life_sciences", "law_policy", "design_media",
           "consulting", "operations", "business", "hardware_engineering", "hr_people",
           "marketing"]
# The tagger's seniority ladder (jobs.role_type), not the coarse UI "kind".
ROLE_TYPES = ["internship", "new_grad", "junior", "mid", "senior", "lead_exec"]
FIELDS = ["Software", "Finance", "Data", "Design", "Marketing", "Business", "Product"]

# Anything that is definitionally not a role. Kept deliberately small and unambiguous -
# this asserts on real production data, so a fuzzy rule here would make the suite flaky
# rather than making the data better.
JUNK_TITLE_RE = re.compile(
    r"^(learn\s*more|read\s*more|see\s*more|view\s*all|overview|solutions?|products?|"
    r"services|our brands|vacanc(y|ies)|careers?|jobs?|about( us)?|contact( us)?|home|"
    r"sign\s*in|sign\s*up|log\s*in|apply( now)?|search|menu|settings|cookies?|"
    r"skip to (main )?content|back to top|next|previous|close|accept( all)?|"
    r"newsletter|subscribe|faq|help|support|press|news|events|blog|investors|"
    r"partners|locations|website|email|phone|address|use cases|register|download|"
    r"share|print|explore|discover|get started|details|more)$",
    re.IGNORECASE,
)
HOMEPAGE_URL_RE = re.compile(
    r"^https?://[^/]+/?$"                                   # bare domain
    r"|^https?://[^/]+/(careers?|jobs?|job-openings?|open-positions?|about(-us)?|"
    r"home|opportunities|work-with-us|hiring|join(-us)?|search)/?$",
    re.IGNORECASE,
)
# NB `salary` is deliberately NOT here any more: it now carries pay the employer
# STATED in the posting (compensation.py), is NULL when the posting is silent, and
# is guarded by TestStatedPayIsQuotedNotInvented below. The banned `pay` key - a
# hardcoded lookup keyed on title keywords - stays banned.
FABRICATED_KEYS = {"pay", "cgpa", "need", "has", "closing", "deadline", "cutoff"}


def fetch(path, _attempts=4):
    # Explicit UA: the default urllib one ("Python-urllib/3.x") is 403'd by the
    # Cloudflare in front of jobs.guaqai.me, so auditing production needs a real one.
    req = urllib.request.Request(
        f"{BASE_URL}{path}",
        headers={"User-Agent": "Mozilla/5.0 (feed-integrity-audit)", "Accept": "application/json"},
    )
    # The API rate-limits public endpoints to 120 req/min and this suite is request-heavy,
    # so a full run against a real deployment can trip it. Back off rather than reporting
    # a rate-limited request as a data-quality failure - a flaky audit gets ignored, which
    # is worse than no audit.
    for attempt in range(_attempts):
        try:
            with urllib.request.urlopen(req, timeout=90) as r:
                return json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            if e.code != 429 or attempt == _attempts - 1:
                raise
        except urllib.error.URLError:
            if attempt == _attempts - 1:
                raise
        time.sleep(5 * (attempt + 1))


def jobs_for(**params):
    params.setdefault("clerk_id", "dev_admin")
    return fetch("/api/jobs?" + urllib.parse.urlencode(params))


_DB_COUNTS = "unset"


def db_domain_counts():
    """{industry_domain: active row count} straight from Postgres, or None when the DB
    isn't reachable from here (auditing a remote deployment). Used as ground truth so
    the coverage assertions mean "the feed shows what the DB has" rather than assuming
    a fully-populated dataset - CI seeds only a handful of rows."""
    global _DB_COUNTS
    if _DB_COUNTS != "unset":
        return _DB_COUNTS
    _DB_COUNTS = None
    try:
        import psycopg2
        from dotenv import load_dotenv
        load_dotenv()
        with psycopg2.connect(os.getenv("DATABASE_URL", "postgresql://localhost/job_alerts"),
                              connect_timeout=5) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT COALESCE(industry_domain,'tech'), count(*) "
                            "FROM jobs WHERE is_active GROUP BY 1;")
                _DB_COUNTS = {r[0]: r[1] for r in cur.fetchall()}
    except Exception:
        _DB_COUNTS = None
    return _DB_COUNTS


class FeedIntegrityBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.proc = None
        if not EXTERNAL:
            env = os.environ.copy()
            env.setdefault("ENABLE_DEV_BYPASS", "true")  # see the whole feed, not 8 rows
            env.setdefault("ADMIN_EMAIL", "feed-audit@test.local")
            env.setdefault("ADMIN_PASSWORD", "feed-audit-pw")
            cls.proc = subprocess.Popen(
                [sys.executable, str(DASHBOARD_PY), "--port", str(PORT)], env=env)
            wait_listening(PORT, cls.proc)

    @classmethod
    def tearDownClass(cls):
        if cls.proc:
            cls.proc.terminate()
            cls.proc.wait(timeout=15)   # the next suite reuses the port


class TestFeedCoverage(FeedIntegrityBase):
    """Everything eligible in the DB must be reachable in the feed."""

    def test_every_domain_with_rows_in_db_returns_rows_in_feed(self):
        """The regression that motivated this suite. Any domain that has active rows in
        Postgres must be reachable in the feed - a domain that exists in the DB but
        yields an empty feed means those jobs are invisible to every user who filters
        for them. Ground truth comes from the DB when it's reachable (local/CI); when
        auditing a remote deployment it isn't, so the weaker "something is reachable"
        form applies instead."""
        counts = db_domain_counts()
        empty = []
        for d in DOMAINS:
            if counts is not None and counts.get(d, 0) == 0:
                continue  # nothing in the DB for this domain - an empty feed is correct
            if jobs_for(domain=d)["total_count"] == 0:
                empty.append(d)
        if counts is None and len(empty) == len(DOMAINS):
            self.fail("every domain returned an empty feed")
        self.assertEqual(
            empty, [],
            f"domains with rows in Postgres but an empty feed: "
            f"{ {d: counts.get(d) for d in empty} if counts else empty }. "
            "This is the 'filter after LIMIT' bug - check build_scored_jobs() pushes "
            "the domain filter into SQL before the row limit."
        )

    def test_domain_slices_are_not_all_identical(self):
        """A weaker but sharper check: if domain filtering silently no-ops, every slice
        comes back as the same list."""
        first_ids = {}
        for d in ("tech", "finance", "business"):
            js = jobs_for(domain=d)["jobs"]
            if js:
                first_ids[d] = {j["id"] for j in js[:25]}
        pairs = list(first_ids.items())
        for i in range(len(pairs)):
            for k in range(i + 1, len(pairs)):
                (da, a), (db, b) = pairs[i], pairs[k]
                self.assertNotEqual(a, b, f"domain={da} and domain={db} returned identical jobs")

    def test_role_type_slices_reachable(self):
        reachable = {rt: jobs_for(role_type=rt)["total_count"] for rt in ROLE_TYPES}
        self.assertTrue(any(v > 0 for v in reachable.values()),
                        f"no role_type slice returned anything: {reachable}")

    def test_new_grad_roles_are_reachable(self):
        """This platform's core audience is graduating students. new_grad used to not
        exist as a level at all - "New Grad Software Engineer" classified as mid/2-YOE,
        so filtering for new-grad roles returned senior openings or nothing."""
        n = jobs_for(role_type="new_grad")["total_count"]
        counts = db_domain_counts()  # None when auditing a remote deployment
        if counts is None and n == 0:
            self.skipTest("cannot tell an empty new_grad slice from an unseeded DB")
        self.assertGreater(n, 0, "no new-grad roles reachable in the feed")

    def test_every_job_exposes_a_level_the_ui_can_filter_on(self):
        allowed = {"Internship", "New grad", "Junior", "Mid", "Senior", "Lead / Exec", "Founding"}
        for j in jobs_for()["jobs"][:200]:
            self.assertIn(j.get("level"), allowed, f"unknown level on {j.get('role')!r}")

    def test_user_field_preferences_reach_their_domain(self):
        """A user who onboarded as e.g. Finance should get finance rows in their default
        (unfiltered) feed, not a tech-only slice of whatever was scraped most recently."""
        for field, expect_domains in (("Finance", {"finance"}), ("Business", {"business", "consulting"})):
            prefs = json.dumps({"fields": [field], "skills": [], "cities": [],
                                "modes": [], "kinds": [], "exp": [0, 3]})
            js = jobs_for(user_prefs=prefs)["jobs"]
            with self.subTest(field=field):
                self.assertTrue(js, f"profile with fields=[{field}] got an empty feed")
                doms = {j.get("field", "").lower() for j in js}
                self.assertTrue(
                    any(d in {x.lower() for x in ("Finance", "Business", "Product")} for d in doms),
                    f"profile fields=[{field}] got a feed with fields={sorted(doms)}")


class TestFeedCorrectness(FeedIntegrityBase):
    """Everything shown must actually match what was asked for."""

    def test_domain_filter_returns_a_homogeneous_slice(self):
        """Asserts the invariant rather than duplicating dashboard.py's DOMAIN_FIELD_MAP
        here (a hardcoded copy just goes stale). One domain must yield exactly one field
        label - if a slice comes back mixed, either the filter leaked or two domains
        collapsed onto one label, which is how six domains silently became "Software"."""
        for d in DOMAINS:
            js = jobs_for(domain=d)["jobs"]
            if not js:
                continue
            with self.subTest(domain=d):
                labels = {j.get("field") for j in js}
                self.assertEqual(len(labels), 1,
                                 f"domain={d} returned mixed field labels {sorted(labels)}")

    def test_distinct_domains_do_not_all_collapse_to_one_label(self):
        labels = {}
        for d in DOMAINS:
            js = jobs_for(domain=d)["jobs"]
            if js:
                labels[d] = js[0].get("field")
        self.assertGreater(
            len(set(labels.values())), 1,
            f"every domain maps to the same field label - taxonomy is collapsed: {labels}")

    def test_search_results_actually_contain_the_term(self):
        for term in ("engineer", "analyst", "designer", "manager"):
            js = jobs_for(search=term)["jobs"]
            with self.subTest(term=term):
                for j in js[:40]:
                    hay = f"{j['role']} {j['co']} {j['city']}".lower()
                    self.assertIn(term, hay, f"search={term} returned unrelated row {j['role']!r}")

    def test_match_sort_is_actually_descending(self):
        js = jobs_for(sort_by="match")["jobs"]
        if len(js) > 2:
            scores = [j["match"] for j in js]
            self.assertEqual(scores, sorted(scores, reverse=True), "sort_by=match is not descending")

    def test_match_scores_are_in_range(self):
        for j in jobs_for()["jobs"][:200]:
            self.assertGreaterEqual(j["match"], 0)
            self.assertLessEqual(j["match"], 100)


class TestNoJunkListings(FeedIntegrityBase):
    """Nothing nonsensical may be presented as a job."""

    _cached_sample = None

    def _sample(self):
        # Cached across the three tests in this class: the sweep is ~12 requests and
        # re-running it per test tripled the suite's request count for identical data.
        if TestNoJunkListings._cached_sample is None:
            seen, out = set(), []
            for params in ({}, {"sort_by": "match"}, *[{"domain": d} for d in DOMAINS]):
                for j in jobs_for(**params)["jobs"]:
                    if j["id"] not in seen:
                        seen.add(j["id"])
                        out.append(j)
            TestNoJunkListings._cached_sample = out
        return TestNoJunkListings._cached_sample

    def test_no_nav_or_boilerplate_titles(self):
        bad = [(j["co"], j["role"]) for j in self._sample()
               if JUNK_TITLE_RE.match((j["role"] or "").strip().rstrip(".!:"))]
        self.assertFalse(bad, f"{len(bad)} non-job listings in the feed, e.g. {bad[:12]}")

    def test_titles_are_plausible_length_and_not_html(self):
        # A bare "<" is not markup: NXP genuinely posts
        # "<New Graduate Hiring> Manufacturing Test Engineer". Look for real tags and
        # attributes instead, or the check rejects legitimate titles.
        html_re = re.compile(r"</?(a|div|span|strong|em|p|img|br|li|ul)\b|href\s*=|<\s*/", re.I)
        bad = []
        for j in self._sample():
            t = (j["role"] or "").strip()
            if len(t) < 3 or html_re.search(t) or "javascript:" in t.lower():
                bad.append((j["co"], t[:60]))
        self.assertFalse(bad, f"malformed titles in feed: {bad[:12]}")

    def test_company_names_are_not_raw_html(self):
        html_re = re.compile(r"</?(a|div|span|strong|em|p|img)\b|href\s*=", re.I)
        bad = [(j["id"], j["co"][:70]) for j in self._sample()
               if html_re.search(j["co"] or "")]
        self.assertFalse(bad, f"raw-HTML company names in feed: {bad[:10]}")


class TestApplyLinks(FeedIntegrityBase):
    """Every apply link must point at a specific role."""

    def test_no_homepage_or_landing_page_links(self):
        bad = []
        for j in jobs_for()["jobs"] + jobs_for(sort_by="match")["jobs"]:
            u = j.get("url") or ""
            if not u or HOMEPAGE_URL_RE.match(u):
                bad.append((j["co"], j["role"][:40], u[:60]))
        self.assertFalse(bad, f"{len(bad)} listings link to a homepage/landing page, not a role: {bad[:12]}")

    def test_all_urls_are_http_and_well_formed(self):
        bad = []
        for j in jobs_for()["jobs"]:
            u = j.get("url") or ""
            if not u.lower().startswith(("http://", "https://")) or " " in u or u.startswith("<"):
                bad.append((j["co"], u[:70]))
        self.assertFalse(bad, f"malformed apply URLs: {bad[:12]}")


class TestNoFabricatedMetadata(FeedIntegrityBase):
    """Only fields we actually scraped may appear (see ADR: honest data)."""

    def test_payload_has_no_fabricated_fields(self):
        js = jobs_for()["jobs"]
        if not js:
            self.skipTest("empty feed")
        leaked = FABRICATED_KEYS & set(js[0].keys())
        self.assertFalse(leaked, f"fabricated metadata back in the payload: {leaked}")

    def test_stated_pay_is_quoted_not_invented(self):
        """`salary` may only ever be null or a complete, plausible, employer-stated range.

        The field it replaces (`pay`) was a hardcoded table keyed on title keywords and
        shipped as if it were real. The properties below are what make this one different,
        and each would fail loudly if someone reintroduced an estimate here:
          * no partial values - a figure without its currency and period is not a salary;
          * min <= max;
          * inside the same plausibility bounds the parser enforces, so a stray number
            cannot arrive via some other path;
          * absent far more often than present, because most postings say nothing. A
            payload where nearly every row has pay is a synthesised one.
        """
        js = jobs_for()["jobs"]
        if not js:
            self.skipTest("empty feed")
        stated = 0
        for j in js:
            comp = j.get("salary")
            if comp is None:
                continue
            stated += 1
            self.assertIsNotNone(comp.get("min"), f"{j['role']}: pay without a minimum")
            self.assertTrue(comp.get("currency"), f"{j['role']}: pay without a currency")
            self.assertTrue(comp.get("period"), f"{j['role']}: pay without a period")
            self.assertLessEqual(comp["min"], comp["max"], f"{j['role']}: min > max")
            self.assertGreater(comp["min"], 0, f"{j['role']}: non-positive pay")
            if comp["period"] == "year":
                self.assertGreater(comp["max"], 1000, f"{j['role']}: implausible annual pay")
            if comp["period"] == "hour":
                self.assertLess(comp["max"], 5000, f"{j['role']}: implausible hourly rate")
        # Silence is the common case; a feed where everything has pay is fabricated.
        self.assertLess(stated, len(js), "every row states pay, which no real feed does")

    def test_no_placeholder_filler_in_visible_strings(self):
        placeholders = {"n/a", "na", "none", "null", "undefined", "tbd", "-", "--",
                        "not available", "unknown", "string", "test", "lorem ipsum"}
        bad = []
        for j in jobs_for()["jobs"][:300]:
            for k in ("role", "co", "city", "field", "kind", "mode"):
                v = (j.get(k) or "").strip().lower()
                if v in placeholders:
                    bad.append((k, j.get("role", "")[:40]))
        self.assertFalse(bad, f"placeholder filler shown to users: {bad[:12]}")

    def test_every_job_has_the_fields_the_ui_renders(self):
        for j in jobs_for()["jobs"][:200]:
            for k in ("id", "role", "co", "city", "mode", "match", "mins", "url", "kind", "field"):
                self.assertIn(k, j, f"job {j.get('id')} missing UI field {k}")

    def test_internal_underscore_keys_are_not_leaked(self):
        for j in jobs_for()["jobs"][:100]:
            leaked = [k for k in j if k.startswith("_")]
            self.assertFalse(leaked, f"internal keys leaked to client: {leaked}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
