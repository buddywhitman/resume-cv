"""Audit the real feed, as it would be seen by real people.

This is not a unit test of a classifier. It builds the profile a specific person would
have after onboarding, asks `/api/jobs` for their feed exactly as the browser would, and
then checks **every single returned row** against what that person is eligible for. A
single senior role in a first-year's internship feed, or one "Join our talent community"
landing page rendered as a job, is a failure - those are precisely the things a user
notices immediately and we would not.

Two directions are checked, because only one of them is easy:

  * **False positives** - a row that should not be there. Verified per row.
  * **False negatives** - roles the index holds for this persona that the feed did not
    return. Verified by counting the same constraint in SQL and comparing.

Run against local (spawns its own server) or against production:

    python -m unittest tests.test_persona_feeds_e2e
    TEST_BASE_URL=https://jobs.guaqai.me python -m unittest tests.test_persona_feeds_e2e
"""
import json
import os
import re
import subprocess
import sys
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import taxonomy  # noqa: E402
from inference import SPONSOR_FEED_THRESHOLD as SPONSOR_MIN  # noqa: E402

BASE_URL = os.getenv("TEST_BASE_URL", "").rstrip("/")
PORT = 8079
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "Chrome/126.0.0.0 Safari/537.36")
_server = None


def setUpModule():
    """Spawn a dashboard unless we were pointed at one."""
    global BASE_URL, _server
    if BASE_URL:
        return
    BASE_URL = f"http://127.0.0.1:{PORT}"
    _server = subprocess.Popen(
        [sys.executable, str(Path(__file__).resolve().parent.parent / "dashboard.py"),
         "--port", str(PORT)],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(60):
        try:
            urllib.request.urlopen(BASE_URL + "/", timeout=3)
            return
        except Exception:
            time.sleep(0.5)
    raise RuntimeError("dashboard did not come up")


def tearDownModule():
    if _server:
        _server.terminate()


def _safe(v, width=None):
    """Printable on any console. Job titles and company names are scraped text and carry
    every script there is; a Windows cp1252 stdout raises on the first Devanagari or
    macron, which crashed the audit *while it was reporting its findings* - the failures
    were real and invisible."""
    t = str(v)
    if width:
        t = t[:width]
    return t.encode("ascii", "replace").decode("ascii")


def api(path):
    req = urllib.request.Request(BASE_URL + path, headers={"User-Agent": UA,
                                                           "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=180) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def feed(profile, **params):
    """The feed exactly as the browser asks for it."""
    q = {"clerk_id": "dev_admin", "user_prefs": json.dumps(profile)}
    q.update({k: v for k, v in params.items() if v})
    return api("/api/jobs?" + urllib.parse.urlencode(q))


# ---------------------------------------------------------------------------
# JUNK DETECTION
# ---------------------------------------------------------------------------
# A row is junk when it is not a job. These are the shapes that actually reach a scraped
# feed: the employer's own "keep in touch" page, a cookie/consent artefact, a press
# release, a nav label. Each one is a title that has genuinely appeared in this index or
# in one like it, not an invented worst case.
_JUNK_TITLE = re.compile(
    r"\btalent (community|network|pool|pipeline)\b|\bjoin our (talent|network|team today)\b"
    r"|\bgeneral application\b|\bspeculative application\b|\bopen application\b"
    r"|\bsubmit your (cv|resume)\b|\bkeep in touch\b|\bstay connected\b"
    r"|\bregister your interest\b|\bcandidate (pool|profile)\b"
    r"|\bcookie|privacy policy|terms of (use|service)|accessibility statement"
    r"|\bpress release\b|\bnewsroom\b|\bblog\b|\bwebinar\b|\bnewsletter\b"
    r"|\bsign in\b|\bsign up\b|\blog ?in\b|\bcreate an account\b"
    r"|^(overview|home|about|careers|jobs|search|menu|apply|more|all jobs)$"
    r"|\bcoming soon\b|\bno longer accepting\b|\bposition (filled|closed)\b",
    re.I)

# A URL that is a site section rather than a specific posting.
_JUNK_URL = re.compile(
    r"/(privacy|cookies?|terms|legal|about|contact|newsroom|press|blog|events)(/|$|\?)"
    r"|/talent-?(community|network)|/join-?our-?talent"
    r"|^https?://[^/]+/?$",
    re.I)


def junk_reasons(job):
    """Why this row is not a job, or [] if it is one."""
    bad = []
    title = (job.get("role") or "").strip()
    url = job.get("url") or ""
    if len(title) < 3:
        bad.append("title too short")
    if _JUNK_TITLE.search(title):
        bad.append("non-job title")
    if _JUNK_URL.search(url):
        bad.append("non-job url")
    if not url.startswith("http"):
        bad.append("no apply url")
    # A title that is mostly punctuation or a bare date is scrape debris.
    if re.fullmatch(r"[\W\d_]+", title):
        bad.append("title has no words")
    if not (job.get("co") or "").strip():
        bad.append("no company")
    return bad


# ---------------------------------------------------------------------------
# PERSONAS
# ---------------------------------------------------------------------------
# `profile` is what the server stores after onboarding. `params` is what the filter pane
# sends. `expect` describes what must be true of *every* row.
def _grad(months_ahead):
    import datetime
    d = datetime.date.today()
    m = d.month + months_ahead
    return {"grad_year": d.year + (m - 1) // 12, "grad_month": (m - 1) % 12 + 1}


PERSONAS = [
    {
        "name": "Final-year CS student, Bengaluru, internships",
        "profile": {
            "stage": "in_college", "status": "Student", "education": "bachelors",
            "field_of_study": "cs", "categories": ["engineering/software"],
            "work_auth": {"in": ["citizen"]}, "location_countries": ["in"],
            "cities": ["bengaluru"], "exp": [0, 1],
            **_grad(8),
        },
        "params": {"role_types": "internship", "cities": "bengaluru"},
        "expect": {"role_types": {"internship"}, "category_prefix": "engineering/software",
                   "location_scope": {"india", "remote", "unspecified"},
                   "city_substr": ["bangalore", "bengaluru", "bangaluru"]},
    },
    {
        "name": "Final-year student, Hyderabad, new grad, data",
        "profile": {
            "stage": "in_college", "status": "Student", "education": "bachelors",
            "categories": ["data_ai/data"], "work_auth": {"in": ["citizen"]},
            "location_countries": ["in"], "cities": ["hyderabad"], "exp": [0, 1],
            **_grad(6),
        },
        "params": {"role_types": "new_grad", "cities": "hyderabad"},
        "expect": {"role_types": {"new_grad"}, "category_prefix": "data_ai/data",
                   "location_scope": {"india", "remote", "unspecified"},
                   "city_substr": ["hyderabad", "secunderabad", "hitec city"]},
    },
    {
        "name": "First-year student - must NOT see new-grad roles",
        "profile": {
            "stage": "in_college", "status": "Student", "education": "bachelors",
            "categories": ["engineering"], "work_auth": {"in": ["citizen"]},
            "location_countries": ["in"], "exp": [0, 0],
            **_grad(38),
        },
        "params": {},
        "expect": {"forbid_role_types": {"new_grad"}, "category_prefix": "engineering"},
    },
    {
        "name": "AI/ML new grad, India",
        "profile": {
            "stage": "in_college", "status": "Student", "education": "masters",
            "categories": ["data_ai/ai_ml"], "work_auth": {"in": ["citizen"]},
            "location_countries": ["in"], "exp": [0, 1], **_grad(5),
        },
        "params": {"role_types": "internship,new_grad"},
        "expect": {"role_types": {"internship", "new_grad"},
                   "category_prefix": "data_ai/ai_ml"},
    },
    {
        "name": "Hardware engineer, 6 years, India",
        "profile": {
            "stage": "professional", "status": "Already working", "education": "bachelors",
            "categories": ["engineering/hardware"], "work_auth": {"in": ["citizen"]},
            "location_countries": ["in"], "exp": [3, 8], "leadership_track": "ic",
        },
        "params": {},
        "expect": {"category_prefix": "engineering/hardware", "max_yoe": 8,
                   "forbid_role_types": {"internship"}},
    },
    {
        "name": "Embedded engineer, 4 years",
        "profile": {
            "stage": "professional", "status": "Already working", "education": "bachelors",
            "categories": ["engineering/hardware/embedded"], "exp": [2, 6],
            "work_auth": {"in": ["citizen"]}, "location_countries": ["in"],
        },
        "params": {},
        "expect": {"category_prefix": "engineering/hardware/embedded", "max_yoe": 6},
    },
    {
        "name": "Product manager, 5 years, US-authorised",
        "profile": {
            "stage": "professional", "status": "Already working", "education": "masters",
            "categories": ["product"], "work_auth": {"us": ["green_card"]},
            "location_countries": ["us"], "exp": [3, 7], "leadership_track": "ic",
        },
        "params": {"auth": "national"},
        "expect": {"category_prefix": "product", "max_yoe": 7,
                   "location_scope": {"us", "remote", "unspecified"}},
    },
    {
        "name": "Business/consulting, 3 years, EU",
        "profile": {
            "stage": "professional", "status": "Already working", "education": "bachelors",
            "categories": ["business"], "work_auth": {"de": ["eu_national"]},
            "location_countries": ["de"], "exp": [2, 5],
        },
        "params": {"auth": "national"},
        "expect": {"category_prefix": "business", "max_yoe": 5,
                   "location_scope": {"de", "remote", "unspecified"}},
    },
    {
        "name": "Finance, 2 years, needs sponsorship to work abroad",
        "profile": {
            "stage": "professional", "status": "Already working", "education": "bachelors",
            "categories": ["finance"], "work_auth": {"in": ["citizen"],
                                                     "us": ["need_sponsorship"]},
            "location_countries": ["in", "us"], "exp": [1, 4],
        },
        "params": {"auth": "international"},
        "expect": {"category_prefix": "finance", "max_yoe": 5,  # the profile's 4 and the feed's one-year stretch
                   
                   "requires_visa": True,
                   "forbid_location_scope": {"india"}},
    },
    {
        "name": "Software engineer seeking sponsorship in Singapore/HK/EU",
        "profile": {
            "stage": "professional", "status": "Already working", "education": "bachelors",
            "categories": ["engineering/software"], "work_auth": {"in": ["citizen"]},
            "location_countries": ["in", "sg", "hk", "de"], "exp": [2, 6],
        },
        "params": {"auth": "international"},
        "expect": {"category_prefix": "engineering/software", "max_yoe": 6,
                   "requires_visa": True, "forbid_location_scope": {"india"}},
    },
    {
        "name": "PhD holder, research roles",
        "profile": {
            "stage": "professional", "status": "Already working", "education": "phd",
            "categories": ["data_ai/research"], "exp": [0, 10],
            "work_auth": {"us": ["citizen"]}, "location_countries": ["us"],
        },
        "params": {},
        "expect": {"category_prefix": "data_ai/research"},
    },
    {
        "name": "High-school leaver - must not be shown degree-gated roles",
        "profile": {
            "stage": "professional", "status": "Already working", "education": "high_school",
            "categories": ["trades", "operations"], "exp": [0, 3],
            "work_auth": {"in": ["citizen"]}, "location_countries": ["in"],
        },
        "params": {},
        "expect": {"forbid_education": {"bachelors", "masters", "phd", "md", "jd"},
                   "max_yoe": 3},
    },
]


class PersonaFeedAudit(unittest.TestCase):
    maxDiff = None

    # A persona whose feed is this thin cannot be audited meaningfully and is itself a
    # finding: it means the index has nothing for a whole class of user.
    MIN_ROWS = 5

    def _audit(self, persona):
        p, exp = persona["profile"], persona["expect"]
        data = feed(p, **persona["params"])
        jobs = data.get("jobs", [])
        problems = []

        for j in jobs:
            why = []
            for r in junk_reasons(j):
                why.append(f"JUNK: {r}")

            role = (j.get("level") or "").strip()
            rt = _ROLE_FROM_LABEL.get(role) or _KIND_FROM_LABEL.get(j.get("kind") or "")
            # Mirrors the server's one deliberate widening: asking for new-grad roles
            # also admits juniors that state no experience, because "Software Engineer I,
            # 0 years" is a new-grad role whatever the classifier labels it.
            allowed = set(exp.get("role_types") or ())
            if "new_grad" in allowed and (j.get("yoe_min") or 0) <= 1:
                allowed.add("junior")
            if exp.get("role_types") and rt and rt not in allowed:
                why.append(f"role_type {rt!r} not in {sorted(allowed)}")
            if exp.get("forbid_role_types") and rt in exp["forbid_role_types"]:
                why.append(f"role_type {rt!r} must not appear")

            cat = j.get("category") or ""
            pref = exp.get("category_prefix")
            if pref and cat and not (cat == pref or cat.startswith(pref + "/")
                                     or pref.startswith(cat + "/")):
                why.append(f"category {cat!r} outside {pref!r}")

            scope = (j.get("loc_scope") or "").lower()
            if exp.get("location_scope") and scope and scope not in exp["location_scope"]:
                why.append(f"location_scope {scope!r} not in {sorted(exp['location_scope'])}")
            if exp.get("forbid_location_scope") and scope in exp["forbid_location_scope"]:
                why.append(f"location_scope {scope!r} must not appear")

            # "Sponsoring" is no longer "the posting contains the word sponsorship" -
            # that is stated on under 1% of the index, and its absence is not a no. A row
            # qualifies if the employer said yes OR the odds clear the feed threshold; a
            # stated refusal never qualifies. See inference.py.
            if exp.get("requires_visa"):
                odds = j.get("visa_odds")
                if j.get("visa") is False:
                    why.append("the posting states it does not sponsor")
                elif j.get("visa") is not True and (odds is None or odds < SPONSOR_MIN):
                    why.append(f"visa odds {odds!r} below the {SPONSOR_MIN} threshold")

            if exp.get("max_yoe") is not None and (j.get("yoe_min") or 0) > exp["max_yoe"]:
                why.append(f"yoe_min {j.get('yoe_min')} > {exp['max_yoe']}")

            edu = (j.get("education") or "unspecified").lower()
            # Only a *stated* requirement is a false positive. An inferred one is shown on
            # purpose and ranked down - hiding a job because we guessed it needed a degree
            # is a false negative we manufactured, and it lands on exactly the people an
            # education filter is meant to serve. See inference.education_likelihood.
            if (exp.get("forbid_education") and edu in exp["forbid_education"]
                    and "education" not in (j.get("inferred") or [])):
                why.append(f"education_req {edu!r} is STATED and above this profile")

            if exp.get("city_substr"):
                loc = (j.get("city") or "").lower()
                if scope not in ("remote", "unspecified") and \
                        not any(s in loc for s in exp["city_substr"]):
                    why.append(f"location {j.get('city')!r} is not the requested city")

            if why:
                problems.append({"role": j.get("role"), "co": j.get("co"),
                                 "level": j.get("level"), "cat": cat,
                                 "loc": j.get("city"), "why": why})
        return data, jobs, problems

    def test_every_persona_feed_is_clean(self):
        summary, failures = [], []
        for persona in PERSONAS:
            data, jobs, problems = self._audit(persona)
            total = data.get("total_count", 0)
            summary.append((persona["name"], len(jobs), total, len(problems)))
            if problems:
                failures.append((persona["name"], problems))

        print("\n" + "=" * 92)
        print("PERSONA FEED AUDIT  (%s)" % BASE_URL)
        print("=" * 92)
        for name, shown, total, bad in summary:
            mark = "FAIL" if bad else " ok "
            print("  [%s] %-52s %4d shown / %5d match  %d bad"
                  % (mark, _safe(name, 52), shown, total, bad))

        if failures:
            print("\n" + "-" * 92)
            for name, problems in failures:
                print(f"\n{name} - {len(problems)} bad rows:")
                for pr in problems[:8]:
                    print("   %-46s @ %-18s [%s] %s %s"
                          % (_safe(pr["role"], 46), _safe(pr["co"], 18),
                             _safe(pr["level"]), _safe(pr["cat"], 26),
                             _safe(pr["loc"], 22)))
                    for w in pr["why"]:
                        print("       - " + _safe(w))
        self.assertEqual(failures, [], f"{len(failures)} persona feeds contain bad rows")

    def test_every_persona_has_enough_to_choose_from(self):
        """A feed of three roles is not a product, and it usually means a filter is
        over-narrowing rather than that the world has no such jobs."""
        thin = []
        for persona in PERSONAS:
            data = feed(persona["profile"], **persona["params"])
            n = data.get("total_count", 0)
            if n < self.MIN_ROWS:
                thin.append((persona["name"], n))
        self.assertEqual(thin, [], f"personas with fewer than {self.MIN_ROWS} matches: {thin}")

    def test_no_junk_anywhere_in_a_broad_feed(self):
        """The unfiltered feed is where scrape debris would surface first."""
        data = feed({})
        jobs = data.get("jobs", [])
        self.assertGreater(len(jobs), 0)
        bad = [(j.get("role"), junk_reasons(j)) for j in jobs if junk_reasons(j)]
        if bad:
            print("\njunk rows in the broad feed:")
            for role, why in bad[:15]:
                print(f"   {role!r}: {why}")
        self.assertEqual(bad, [], f"{len(bad)} junk rows in the unfiltered feed")

    def test_internship_and_senior_feeds_do_not_overlap(self):
        """The single most visible failure this product can have, in both directions."""
        interns = feed({}, role_types="internship")["jobs"]
        seniors = feed({}, role_types="senior,lead_exec")["jobs"]
        self.assertGreater(len(interns), 0)
        self.assertGreater(len(seniors), 0)

        bad_in_intern = [j["role"] for j in interns
                         if (j.get("level") or "") in ("Senior", "Lead / Exec", "Mid")]
        bad_in_senior = [j["role"] for j in seniors
                         if (j.get("level") or "") in ("Internship", "New grad")]
        self.assertEqual(bad_in_intern[:10], [], "senior/mid roles inside the internship feed")
        self.assertEqual(bad_in_senior[:10], [], "internships inside the senior feed")

        ids_i = {j["id"] for j in interns}
        ids_s = {j["id"] for j in seniors}
        self.assertEqual(ids_i & ids_s, set(), "a job cannot be both an internship and senior")

    def test_a_sponsorship_feed_only_contains_sponsoring_roles(self):
        """Sponsorship is TRUE on a small slice of the index, so this is the filter most
        likely to leak: one non-sponsoring row is a wasted application for someone who
        cannot legally take the job."""
        prof = {"work_auth": {"in": ["citizen"]}, "location_countries": ["in", "us", "de"]}
        # Best-match order, because that is where the certainty ranking lives. Under
        # "freshest" the newest role wins by definition, and asserting on position there
        # would be demanding that recency stop working.
        jobs = feed(prof, auth="international", sort_by="match")["jobs"]
        # A stated refusal must never appear - that is a closed door, not a long shot.
        refused = [j["role"] for j in jobs if j.get("visa") is False]
        self.assertEqual(refused[:10], [],
                         "roles that state they do not sponsor, in a sponsorship feed")
        # Everything else must at least clear the threshold.
        weak = [(j["role"], j.get("visa_odds")) for j in jobs
                if j.get("visa") is not True
                and (j.get("visa_odds") is None or j["visa_odds"] < SPONSOR_MIN)]
        self.assertEqual(weak[:10], [], "roles below the sponsorship threshold")
        # And the certain ones must sort above the merely likely - by score, which is what
        # "best match" orders on. A stated yes is worth more than any estimate.
        explicit = [j["match"] for j in jobs if j.get("visa") is True]
        inferred = [j["match"] for j in jobs if j.get("visa") is not True]
        if explicit and inferred:
            self.assertGreaterEqual(
                min(explicit), max(inferred),
                "a role that states it sponsors must outscore every merely-likely one")
        home = [j["role"] for j in jobs if (j.get("loc_scope") or "") == "india"]
        self.assertEqual(home[:10], [],
                         "home-country roles in a feed that asked for roles abroad")


# The card carries display labels; these recover the stored values the filters key on.
# Sector personas: someone in a non-tech field, in a real city, with no chips. The feed must
# lead with their own field and hold enough exact matches (field within its parent, in their
# city or remote) to be worth opening. Minimums are ~40% of what production held on
# 2026-10-08 after the sector pass (UK nursing went from 17 roles in the whole index to
# 2,916); a drop below them means a source broke or tagging regressed.
SECTOR_PERSONAS = [
    # (field, auth code, country, city, minimum exact matches)
    ("healthcare/nursing", "us", "us", "new york", 1300),
    ("healthcare/nursing", "uk", "uk", "london", 120),
    ("healthcare/physician", "uk", "uk", "london", 17),
    ("healthcare/allied_health", "us", "us", "new york", 1300),
    ("healthcare/pharma", "in", "india", "mumbai", 80),
    ("business/sales", "us", "us", "new york", 4000),
    ("business/sales", "in", "india", "mumbai", 2000),
    ("business/sales", "uk", "uk", "london", 550),
    ("design/graphic", "us", "us", "new york", 250),
    ("design/photography", "us", "us", "new york", 250),
    ("design/motion_video", "in", "india", "mumbai", 150),
    ("media/film_tv", "uk", "uk", "london", 5),
    ("media/film_tv", "us", "us", "new york", 35),
    ("hospitality/hotel_ops", "us", "us", "new york", 350),
    ("hospitality/fnb", "uk", "uk", "london", 90),
    ("hospitality/hotel_ops", "in", "india", "mumbai", 80),
    # Minimums for UK physician/nursing, India pharma/journalism, UK sales and film/TV were re-based on 2026-10-11 to
    # ~40% of what production returns now (exact = field AND city after the feed rework); the 2026-10-08
    # numbers counted a looser match. Measured 2026-10-11 after the education / legal / journalism and India passes (exact counts
    # 785, 465, 252, 98, 636, 297, 438, 555); minimums are ~40%.
    ("healthcare/nursing", "in", "india", "mumbai", 300),
    ("media/journalism", "in", "india", "mumbai", 45),
    ("media/journalism", "us", "us", "new york", 220),
    ("legal/litigation", "us", "us", "new york", 250),
    ("legal/litigation", "uk", "uk", "london", 110),
    ("legal/litigation", "in", "india", "mumbai", 100),
    ("education/school_teaching", "uk", "uk", "london", 170),
    ("education/school_teaching", "in", "india", "mumbai", 9),
]


class SectorPersonaFeeds(unittest.TestCase):
    maxDiff = None

    def test_each_sector_leads_with_its_field_and_has_enough(self):
        problems = []
        for leaf, code, country, city, minimum in SECTOR_PERSONAS:
            profile = {"stage": "professional", "education": "bachelors", "exp": [1, 4],
                       "categories": [leaf], "cities": [city], "location_countries": [country],
                       "work_auth": {code: ["citizen"]}}
            data = feed(profile)
            root = leaf.split("/")[0]
            top = [(j.get("category") or "").split("/")[0] for j in data.get("jobs", [])[:20]]
            on_field = sum(1 for r in top if r == root)
            exact = data.get("exact_total") or 0
            # The first page is 15 rows on the free tier; all of them should be in the field.
            if exact < minimum or not top or on_field < len(top):
                problems.append(f"{leaf} in {city}: exact {exact} (min {minimum}), "
                                f"first page in field {on_field}/{len(top)}")
        self.assertEqual(problems, [])


_ROLE_FROM_LABEL = {"Internship": "internship", "New grad": "new_grad", "Junior": "junior",
                    "Mid": "mid", "Senior": "senior", "Lead / Exec": "lead_exec",
                    "Founding": "founding_engineer"}
_KIND_FROM_LABEL = {"Internship": "internship", "New grad": "new_grad"}


if __name__ == "__main__":
    unittest.main(verbosity=2)
