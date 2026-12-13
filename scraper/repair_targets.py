"""Repair broken targets by routing them to the ATS their employer actually uses.

Almost every company careers portal is powered by one of a handful of ATS providers, and
those providers all expose a public JSON API. A target that is failing as `playwright_html`
against a fabricated or JS-heavy careers page can very often be re-pointed at the real
board and become a reliable API target instead.

This is the "fix, don't weed out" half of coverage work. `prune_dead_targets.py` removes
what cannot exist; this tries to rescue what can.

Two detection routes, cheapest first:

1. **Slug probing** - derive candidate slugs from the target id and ask each ATS API
   directly. No page load, no browser.
2. **Rendered detection** (`--render`) - load the careers page in Chromium and watch the
   network traffic for ATS endpoints. Modern careers pages load their ATS over XHR or in
   an iframe, so a *static* fetch finds nothing: an earlier attempt at static detection
   scored 0 for 45 targets, while rendering finds Greenhouse/BambooHR immediately.

## Why identity verification is not optional

The obvious approach - take the first token of the id and try it - produces confident,
silent, wrong answers. Measured:

| target | naive slug | what that board actually is |
|---|---|---|
| `atlas-copco` (industrial, 50k staff) | `atlas` | a startup hiring a "Founding Applied AI Engineer" |
| `eon` (German energy utility) | `eon` | a space startup |
| `icon-plc` (clinical research org) | `icon` | a startup hiring "Founding Sales" |
| `sona-blw` (Indian auto parts) | `sona` | an unrelated ML startup |

Attributing another company's jobs to an MNC is data corruption, not a coverage win, and
nothing downstream would ever flag it. So:

* candidate slugs are only the id, the de-hyphenated id, or the id minus a *region/legal*
  suffix (`abb-india` -> `abb`) - never a bare first token;
* where the ATS exposes a company name (Greenhouse, SmartRecruiters) it must fuzzy-match
  the target's name;
* where it does not (Ashby, Lever, Workable) only the id or de-hyphenated id is
  accepted, because a suffix-stripped or name-derived guess cannot be checked;
* a target whose CURRENT board still answers with jobs is never touched. Measured on the
  first automated `--apply` (a38de92): `flextronics-careers` (Flex, a live 1,610-role
  Workday tenant) was rewritten to Greenhouse `flex`, a New York fintech that is also
  called "Flex" - a fuzzy name match cannot separate homonyms, but re-reading the board
  we already had would have shown there was nothing to repair.

    python repair_targets.py --status empty,error        # report
    python repair_targets.py --status empty --apply      # rewrite targets.json
    python repair_targets.py --status empty --render     # add browser detection (slow)
"""
from crawl_policy import BOT_UA
import crawl_policy
import argparse
import asyncio
import concurrent.futures as cf
import json
import os
import re
import shutil
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import psycopg2
from dotenv import load_dotenv
from rapidfuzz import fuzz

load_dotenv()
DB_DSN = os.getenv("DATABASE_URL", "postgresql://localhost/job_alerts")
TARGETS_FILE = Path(__file__).parent / "targets.json"
UA = (BOT_UA)

# Suffixes that describe *where* or *what legal form*, not the company's identity, so
# stripping them still names the same employer.
REGION_SUFFIX = re.compile(
    r"^(india|uk|us|usa|eu|emea|apac|global|group|intl|international|singapore|sg|china|"
    r"cn|japan|jp|germany|de|canada|australia|au|france|fr|brasil|brazil|mena|latam|"
    r"corp|inc|ltd|plc|holdings|ag|sa|nv|bv|gmbh)$", re.I)


def normalise(s):
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def candidate_slugs(target):
    """(slug, is_exact) - is_exact marks slugs we can trust without a name check.

    The normalised NAME is a guess, never exact: "A|L MEDIA" -> `almedia` is a Berlin
    startup's Ashby board, which a38de92 wrote over a US media firm's HiringThing board
    because this used to mark it exact and Ashby exposes no name to check."""
    tid = target["id"]
    parts = tid.split("-")
    out = [(tid, True), (tid.replace("-", ""), True)]
    name = normalise(target.get("name"))
    if name and len(name) > 3:
        out.append((name, False))
    if len(parts) > 1 and REGION_SUFFIX.match(parts[-1]):
        stem = "-".join(parts[:-1])
        out += [(stem, False), (stem.replace("-", ""), False)]
    seen, uniq = set(), []
    for s, ex in out:
        if s and len(s) > 2 and s not in seen:
            seen.add(s)
            uniq.append((s, ex))
    return uniq


class RateLimited(Exception):
    """The ATS throttled us, so we learned nothing about this slug.

    This has to be distinct from a 404. A sweep over every playwright_html target fires
    ~5 probes per candidate slug at 5 providers - tens of thousands of requests - and all
    of them start returning 429 partway through. Swallowed as a miss, that reads as "this
    company has no board" and the target gets written off, differently on every run.
    """


def jget(url, timeout=12):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        if e.code in (429, 503):
            raise RateLimited(f"{e.code} from {url}") from e
        raise


def _gh(slug):
    d = jget(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs")
    if not d.get("jobs"):
        return None
    name = None
    try:
        name = jget(f"https://boards-api.greenhouse.io/v1/boards/{slug}").get("name")
    except Exception:
        pass
    return (f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true", name, len(d["jobs"]))


def _lever(slug):
    d = jget(f"https://api.lever.co/v0/postings/{slug}?mode=json")
    if not (isinstance(d, list) and d):
        return None
    return (f"https://api.lever.co/v0/postings/{slug}?mode=json", None, len(d))


def _ashby(slug):
    d = jget(f"https://api.ashbyhq.com/posting-api/job-board/{slug}")
    js = d.get("jobs") or d.get("jobPostings") or []
    if not js:
        return None
    return (f"https://api.ashbyhq.com/posting-api/job-board/{slug}", None, len(js))


def _sr(slug):
    d = jget(f"https://api.smartrecruiters.com/v1/companies/{slug}/postings?limit=1")
    c = d.get("content") or []
    if not c:
        return None
    name = (c[0].get("company") or {}).get("name")
    return (f"https://api.smartrecruiters.com/v1/companies/{slug}/postings", name, d.get("totalFound"))


def _workable(slug):
    d = jget(f"https://apply.workable.com/api/v3/accounts/{slug}/jobs")
    js = d.get("results") or d.get("jobs") or []
    if not js:
        return None
    return (f"https://apply.workable.com/api/v3/accounts/{slug}/jobs", None, len(js))


# (method, prober, exposes_company_name)
PROBERS = [
    ("greenhouse_api", _gh, True),
    ("smartrecruiters_api", _sr, True),
    ("lever_api", _lever, False),
    ("ashby_api", _ashby, False),
    ("workable_api", _workable, False),
]


def find_board(target, min_name_score=80):
    want = normalise(target.get("name") or target["id"])
    throttled = False
    for slug, is_exact in candidate_slugs(target):
        for method, probe, has_name in PROBERS:
            try:
                res = probe(slug)
            except RateLimited:
                throttled = True
                continue
            except Exception:
                continue
            if not res:
                continue
            url, board_name, count = res
            if has_name and board_name:
                if fuzz.ratio(normalise(board_name), want) < min_name_score:
                    continue            # a real board, but not this company's
            elif not is_exact:
                # No name to check and the slug was a guess - refuse rather than risk
                # attributing another employer's jobs to this one.
                continue
            return {"scrape_method": method, "scrape_url": url,
                    "slug": slug, "board_name": board_name, "job_count": count}
    # Inconclusive, not "no board" - say so rather than letting the caller write the
    # target off on the strength of a throttled probe.
    return {"throttled": True} if throttled else None


# Sources that are deliberately aggregators, not one company's board. Repairing these
# would be actively destructive: `remotive` probed to Remotive's own SmartRecruiters page
# (2 internal openings) and `angellist` to Wellfound's own Lever board (23) - applying
# either would swap a feed of thousands of jobs from many employers for that aggregator's
# own hiring. The identity check can't catch this, because the company name genuinely does
# match; the target simply isn't meant to be a company board.
AGGREGATOR_METHODS = {
    "remotive_api", "remoteok_api", "weworkremotely_api", "arbeitnow_api",
    "hn_hiring_api", "linkedin_jobs_api", "unstop_api", "speedyapply_api",
    "reddit_api", "github_api", "naukri_api",
}
AGGREGATOR_IDS = {
    "remotive", "remoteok", "weworkremotely", "arbeitnow", "angellist", "wellfound",
    "naukri", "unstop", "speedyapply", "vizajobs", "working-nomads", "up2staff",
    "jobgether", "remoterocketship", "crunchboard", "ycombinator", "yc-jobs", "yc_jobs",
    "ripplematch", "hn_hiring", "linkedin_jobs",
}


def is_aggregator(target):
    return (target.get("scrape_method") in AGGREGATOR_METHODS
            or target["id"] in AGGREGATOR_IDS)


# ---------------------------------------------------------------------------
# Rendered detection
#
# Slug probing only finds a board whose slug we can guess from the target id. The large
# employers don't work that way: BP is Workday tenant `bpinternational` on site
# `bpCareers`, J&J is `jj`/`JJ`, SoundCloud is Greenhouse `soundcloud71`. None of those
# are derivable from the id, but every one of them is visible the moment the careers page
# runs its own JavaScript - the page fetches its jobs from the ATS in front of us.
#
# Evidence is ranked, because not all of it means the same thing:
#
#   strong  network XHR + iframe src. The page itself is talking to this ATS, so the ATS
#           is where its jobs live.
#   weak    anchor hrefs. A single link to someone else's posting proves nothing - the
#           sample hit `jobs.ashbyhq.com/artie/<uuid>` on an aggregator page and would
#           have repointed that target at an unrelated company. Only a board *root* URL
#           counts, and the slug still has to pass the same identity check as everywhere
#           else in this file.
#
# Every detection is verified against the live API before it is written, so a wrong guess
# costs a request, not a corrupted target.
# ---------------------------------------------------------------------------

# Detect only what we can actually scrape afterwards. iCIMS shows up regularly (AXA,
# Latham & Watkins in the sample) but `scraper.py` has no iCIMS scraper, so detecting it
# would swap one non-working target for another.
_WORKDAY_RE = re.compile(
    r"https?://([a-z0-9-]+)\.(wd\d+)\.myworkdayjobs\.com/(?:[a-z]{2}-[A-Z]{2}/)?([A-Za-z0-9_-]+)", re.I)
_SLUG_BOARD_RES = [
    ("greenhouse_api", re.compile(r"(?:job-boards|boards|boards-api)\.greenhouse\.io/(?:v1/boards/|embed/job_board(?:/js)?\?for=)?([A-Za-z0-9_-]+)", re.I)),
    ("lever_api", re.compile(r"(?:jobs|api)\.lever\.co/(?:v0/postings/)?([A-Za-z0-9_-]+)", re.I)),
    ("ashby_api", re.compile(r"(?:jobs|api)\.ashbyhq\.com/(?:posting-api/job-board/)?([A-Za-z0-9_-]+)", re.I)),
    ("smartrecruiters_api", re.compile(r"(?:jobs|api|careers)\.smartrecruiters\.com/(?:v1/companies/)?([A-Za-z0-9_-]+)", re.I)),
    ("workable_api", re.compile(r"apply\.workable\.com/(?:api/v3/accounts/)?([A-Za-z0-9_-]+)", re.I)),
]
_PROBER_BY_METHOD = {m: (p, has_name) for m, p, has_name in PROBERS}
# A board URL in its API form: `/wday/cxs/<tenant>/<site>/jobs`. `_WORKDAY_RE` reads the
# human form only, and on an API URL it captures site = "wday".
_WORKDAY_CXS_RE = re.compile(r"https?://[^/]+/wday/cxs/([A-Za-z0-9_-]+)/([A-Za-z0-9_-]+)", re.I)
_NOT_A_SLUG = {"v1", "v0", "api", "embed", "boards", "job_board", "posting-api",
               "companies", "accounts", "postings", "jobs", "static", "assets"}


def drop_already_scraped(repairs, targets):
    """Split repairs into (kept, covered). A repair is covered when its new board is
    already read by a different target, or by an earlier repair in the same run.
    `covered` holds (target, repair, id of the target already reading that board)."""
    owner = {}
    for t in targets:
        k = board_key(t.get("scrape_url"))
        if k and k not in owner:
            owner[k] = t.get("id")
    kept, covered = [], []
    for t, r in repairs:
        k = board_key(r.get("scrape_url"))
        other = owner.get(k) if k else None
        if other and other != t.get("id"):
            covered.append((t, r, other))
            continue
        if k:
            owner[k] = t.get("id")
        kept.append((t, r))
    return kept, covered


def board_key(url):
    """(scrape_method, slug) naming the ATS board a URL points at, in either its human
    or its API form, or None. The one identity discovery and dedup both compare on -
    `discover_targets` used to match human-URL patterns against scrape_urls stored in API
    form, never saw them as configured, and re-added 24 of the 25 boards it "found"."""
    if not url:
        return None
    m = _WORKDAY_CXS_RE.search(url)
    if m:
        return ("workday_api", f"{m.group(1).lower()}/{m.group(2).lower()}")
    m = _WORKDAY_RE.search(url)
    if m and m.group(3).lower() != "wday":
        return ("workday_api", f"{m.group(1).lower()}/{m.group(3).lower()}")
    for method, rx in _SLUG_BOARD_RES:
        m = rx.search(url)
        if m and m.group(1).lower() not in _NOT_A_SLUG:
            return (method, m.group(1).lower())
    return None


def current_board_is_live(target):
    """Does the target's configured scrape_url still answer?

    Checked before any repair, because a target lands in `load_broken` for reasons that
    are not "the board is gone" (one timeout, a degraded job count) and what follows can
    only ever be a guess. A live board is never replaced by a guess. Throttled counts as
    live: not knowing is not a reason to overwrite. `playwright_html` returns False -
    nothing short of rendering the page can say, and rescuing those targets is what this
    script exists for."""
    method, url = target.get("scrape_method"), target.get("scrape_url")
    if not url or method == "playwright_html":
        return False
    key = board_key(url)
    try:
        cxs, dc = _WORKDAY_CXS_RE.search(url), re.search(r"\.(wd\d+)\.", url)
        if method == "workday_api" and cxs:
            if not dc:
                return True     # shared wdN.myworkdaysite.com host: not probed, not touched
            # Site names are case-sensitive, so the URL's own spelling, not board_key's.
            code, data, _ = _workday_call(cxs.group(1), dc.group(1), cxs.group(2), timeout=25)
            return code in (429, 503) or bool((data or {}).get("jobPostings"))
        if key and key[0] == method and method in _PROBER_BY_METHOD:
            return bool(_PROBER_BY_METHOD[method][0](key[1]))
        # A vendor this file has no prober for (JazzHR, HiringThing, Phenom...): its own
        # scraper in scraper.py reads it. Still being served is enough to leave it alone.
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status < 400
    except RateLimited:
        return True
    except urllib.error.HTTPError as e:
        return e.code in (429, 503)
    except Exception:
        return False


def _workday_board(tenant, dc, site):
    """Workday needs tenant+datacentre+site, so it can't go through the slug probers."""
    url = f"https://{tenant}.{dc}.myworkdayjobs.com/wday/cxs/{tenant}/{site}/jobs"
    body = json.dumps({"searchText": "", "limit": 20, "offset": 0, "appliedFacets": {}}).encode()
    req = urllib.request.Request(url, data=body, headers={
        "User-Agent": UA, "Content-Type": "application/json", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            d = json.loads(r.read().decode("utf-8", "replace"))
    except Exception:
        return None
    n = d.get("total") or len(d.get("jobPostings") or [])
    if not d.get("jobPostings"):
        return None
    return {"scrape_method": "workday_api", "scrape_url": url,
            "slug": f"{tenant}/{site}", "board_name": None, "job_count": n}


def _board_from_url(url, target, strong):
    """Turn one observed URL into a verified board config, or None."""
    m = _WORKDAY_RE.search(url)
    if m:
        return _workday_board(m.group(1).lower(), m.group(2).lower(), m.group(3))
    for method, rx in _SLUG_BOARD_RES:
        m = rx.search(url)
        if not m:
            continue
        slug = m.group(1)
        # Slugs that are really API path segments, not a board.
        if slug.lower() in _NOT_A_SLUG:
            continue
        probe, has_name = _PROBER_BY_METHOD.get(method, (None, False))
        if not probe:
            continue
        try:
            res = probe(slug)
        except Exception:
            continue
        if not res:
            continue
        board_url, board_name, count = res
        want = normalise(target.get("name") or target["id"])
        if has_name and board_name and fuzz.ratio(normalise(board_name), want) < 80:
            continue                      # a real board, but not this company's
        if not strong and not has_name:
            # Weak evidence with no name to check against: refuse. This is the
            # aggregator case - a link to another employer's Ashby posting.
            continue
        return {"scrape_method": method, "scrape_url": board_url,
                "slug": slug, "board_name": board_name, "job_count": count}
    return None


# ---------------------------------------------------------------------------
# Workday tenant/site discovery
#
# Workday needs three things - tenant, datacentre, site - and only the tenant is ever
# guessable from a company name. Brute-forcing all three is ~100 requests per company,
# which does not scale to a whole catalogue.
#
# What makes it cheap is that the CXS endpoint distinguishes its two failure modes:
#
#     right datacentre + right site  -> 200 with jobs
#     right datacentre + wrong site  -> 404
#     wrong datacentre / no tenant   -> 422
#
# So one probe per datacentre with a deliberately bogus site name finds the datacentre in
# ~10 requests, and site names are only worth trying once a datacentre has answered 404. A
# company not on Workday costs ten cheap requests and stops.
#
# The tenant is taken from the target's own id, never guessed at, so this cannot attribute
# another employer's board; and every hit is confirmed by a 200 carrying real postings, so
# a wrong site name yields a missing target rather than a wrong one. Site names in the wild
# are arbitrary strings (`External_Career_Site_Barclays`, `Careers_at_Quantiphi`,
# Flowserve's `applied`), so expect this to place most tenants and leave a tail that needs
# the URL read off the careers page instead.
# ---------------------------------------------------------------------------
# wd102 hosts JioStar (231 roles) and was missing, so its render hit was unplaceable.
WORKDAY_DCS = ["wd1", "wd3", "wd5", "wd2", "wd10", "wd12", "wd101", "wd102", "wd103", "wd105",
               "wd108", "wd501", "wd502", "wd505"]


def _workday_site_names(stem, name):
    cap, up = stem.capitalize(), stem.upper()
    pretty = "".join(w.capitalize() for w in (name or stem).replace("-", " ").split())
    out = ["Ext", "External", "Careers", "careers", "search", "Search",
           cap + "Careers", cap + "_Careers", stem + "careers", stem + "_careers",
           "External_Career_Site", "ExternalCareerSite", "External_Careers",
           cap + "_External", "Global", "GlobalCareers", "CareerSite", "jobs",
           pretty + "Careers", pretty + "_Careers", cap, pretty,
           up, up + "Careers", up + "_Careers", "Jobs", "Career", "Corporate",
           "External_Career_Site_" + cap, "careers-at-" + stem]
    seen, uniq = set(), []
    for s in out:
        if s and s not in seen:
            seen.add(s)
            uniq.append(s)
    return uniq


def _workday_call(tenant, dc, site, timeout=10):
    url = f"https://{tenant}.{dc}.myworkdayjobs.com/wday/cxs/{tenant}/{site}/jobs"
    body = json.dumps({"searchText": "", "limit": 20, "offset": 0, "appliedFacets": {}}).encode()
    req = urllib.request.Request(url, data=body, headers={
        "User-Agent": UA, "Content-Type": "application/json", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read().decode("utf-8", "replace")), url
    except urllib.error.HTTPError as e:
        return e.code, None, url
    except Exception:
        return 0, None, url


def find_workday_board(target):
    """Locate a target's Workday board from its id alone, or None."""
    stem = target["id"].replace("-", "").replace("_", "")
    if len(stem) < 3:
        return None
    dc = None
    for candidate in WORKDAY_DCS:
        code, _, _ = _workday_call(stem, candidate, "ZzNoSuchSiteZz", timeout=8)
        if code == 404:                      # the tenant lives in this datacentre
            dc = candidate
            break
    if not dc:
        return None
    for site in _workday_site_names(stem, target.get("name")):
        code, data, url = _workday_call(stem, dc, site)
        if code == 200 and (data or {}).get("jobPostings"):
            return {"scrape_method": "workday_api", "scrape_url": url,
                    "slug": f"{stem}/{site}", "board_name": None,
                    "job_count": data.get("total") or len(data["jobPostings"]),
                    "careers_url": f"https://{stem}.{dc}.myworkdayjobs.com/en-US/{site}"}
    return None


def _registrable(url):
    """Rough eTLD+1. Good enough to tell `hopin.com` from `ringcentral.com`."""
    host = urllib.parse.urlparse(url or "").netloc.lower().split(":")[0]
    host = re.sub(r"^www\.", "", host)
    parts = host.split(".")
    if len(parts) < 2:
        return host
    # Handle co.uk / com.au / co.in style suffixes.
    if len(parts) >= 3 and parts[-2] in {"co", "com", "org", "net", "gov", "ac"}:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:])


def _left_the_company(configured, landed):
    """True when the careers page redirected to a *different company's* domain.

    Comparing registrable domains literally is too strict: an employer routinely owns
    several spellings of its own name and redirects between them. `heidelberg-materials.com`
    lands on `heidelbergmaterials.com` and `upm-kymmene.com` on `upm.com` - both the same
    company, both flagged as acquisitions by a plain string comparison. So compare the
    names with punctuation removed and accept either containing the other, which still
    separates `hopin.com` from `ringcentral.com`.
    """
    if not landed:
        return False
    a, b = _registrable(configured), _registrable(landed)
    if not a or not b or a == b:
        return False
    # Compare the name label, not the suffix: `.com` vs `.co.uk` is not a move.
    sa = re.sub(r"[^a-z0-9]", "", a.split(".")[0])
    sb = re.sub(r"[^a-z0-9]", "", b.split(".")[0])
    if not sa or not sb:
        return True
    if sa == sb:
        return False
    # Containment only counts for a stem long enough not to collide by accident
    # ("hp" would otherwise match "hpe", "shopify", "sharp"...).
    if len(sa) >= 4 or len(sb) >= 4:
        if sa in sb or sb in sa:
            return False
    return True


async def _sniff_one(browser, target, timeout_ms=22000):
    """Load a careers page and report the ATS it fetches its jobs from."""
    url = target.get("scrape_url") or target.get("careers_url")
    if not url:
        return None
    ctx = await browser.new_context(user_agent=UA, viewport={"width": 1280, "height": 800},
                                    locale="en-US")
    page = await ctx.new_page()
    observed = []
    page.on("request", lambda r: observed.append(r.url))
    try:
        try:
            from playwright_stealth import Stealth
            await Stealth().apply_stealth_async(page)
        except Exception:
            pass
        try:
            await crawl_policy.goto(page, url, wait_until="domcontentloaded", timeout=timeout_ms)
        except Exception:
            return None
        await page.wait_for_timeout(3500)

        # Where we actually ended up. `hopin.com` redirects to `ringcentral.com` (the
        # company was acquired), so its page advertises RingCentral's Workday tenant and
        # the sweep would have filed RingCentral's 72 roles under the company name
        # "Hopin". Workday exposes no board name, so the fuzzy identity check used
        # elsewhere in this file has nothing to compare against - the redirect is the
        # only signal that the target no longer names a distinct employer.
        landed = page.url

        strong = list(observed) + [f.url for f in page.frames if f.url]
        for u in strong:
            found = _board_from_url(u, target, strong=True)
            if found:
                found["landed_on"] = landed
                found["redirected"] = _left_the_company(url, landed)
                return found
        try:
            anchors = await page.evaluate(
                "()=>Array.from(document.querySelectorAll('a[href]')).map(a=>a.href)")
        except Exception:
            anchors = []
        for u in anchors:
            found = _board_from_url(u, target, strong=False)
            if found:
                found["landed_on"] = landed
                found["redirected"] = _left_the_company(url, landed)
                return found
        return None
    finally:
        await ctx.close()


async def _render_detect(targets, concurrency=5):
    from playwright.async_api import async_playwright
    out = {}
    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=True)
        sem = asyncio.Semaphore(concurrency)

        async def one(t):
            async with sem:
                try:
                    r = await asyncio.wait_for(_sniff_one(browser, t), timeout=90)
                except Exception:
                    r = None
            if r:
                out[t["id"]] = r
                print(f"   {t['id']:26} -> {r['scrape_method']:20} "
                      f"slug={r['slug']} jobs={r['job_count']}", flush=True)

        await asyncio.gather(*(one(t) for t in targets))
        await browser.close()
    return out


def load_broken(statuses):
    """Target ids worth attempting a repair on.

    `degraded` targets are excluded from the `jobs_found = 0` filter on purpose - that's
    the whole point of the status: a target can be `degraded` while still returning rows
    (Microsoft's Eightfold migration kept returning exactly one, a stray Bing URL, for
    weeks). Filtering degraded rows down to zero-job ones would make this function blind
    to the failure mode it exists to catch.
    """
    with psycopg2.connect(DB_DSN, connect_timeout=10) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT target_id FROM target_health WHERE status = ANY(%s) "
                "AND (status = 'degraded' OR COALESCE(jobs_found,0) = 0);", (statuses,))
            return {r[0] for r in cur.fetchall()}


def load_health(target_ids):
    """target_health rows for these ids, keyed by target_id - the pre-repair status,
    reason and job count that make an audit row mean something."""
    if not target_ids:
        return {}
    with psycopg2.connect(DB_DSN, connect_timeout=10) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT target_id, status, degraded_reason, jobs_found FROM target_health "
                "WHERE target_id = ANY(%s);", (list(target_ids),))
            return {r[0]: {"status": r[1], "degraded_reason": r[2], "jobs_found": r[3] or 0}
                    for r in cur.fetchall()}


def record_repairs(repairs, health_before):
    """Write an audit row per applied repair so an automated run is reviewable and
    revertible from the DB, not just from a targets.json.bak file on whichever machine
    ran it."""
    try:
        with psycopg2.connect(DB_DSN, connect_timeout=10) as conn:
            with conn.cursor() as cur:
                for t, r in repairs:
                    before = health_before.get(t["id"], {})
                    cur.execute(
                        """
                        INSERT INTO target_repairs
                            (target_id, trigger_status, trigger_reason, prev_config,
                             new_config, jobs_before, outcome)
                        VALUES (%s, %s, %s, %s::jsonb, %s::jsonb, %s, 'pending');
                        """,
                        (t["id"], before.get("status", ""), before.get("degraded_reason", ""),
                         json.dumps({"scrape_method": t.get("scrape_method"),
                                    "scrape_url": t.get("scrape_url")}),
                         json.dumps({"scrape_method": r["scrape_method"],
                                    "scrape_url": r["scrape_url"]}),
                         before.get("jobs_found", 0)))
            conn.commit()
    except Exception as e:
        print(f"warning: could not write target_repairs audit rows: {e}")


def update_repair_outcomes_on(conn) -> list[dict]:
    """The DB half of `update_repair_outcomes`, taking an existing connection.

    Split out so the running dashboard (which already holds a pool onto the real
    production database) can trigger this from an admin action - `POST
    /api/admin/run-maintenance` - without needing a second DSN or shell access to the
    edge node. Pure classification of data already in Postgres; touches no target
    outside `target_repairs`, so it is safe to expose as a one-click admin operation.
    """
    results = []
    with conn.cursor() as cur:
        cur.execute("""
            SELECT r.id, r.target_id, r.jobs_before, h.jobs_found, h.status
            FROM target_repairs r JOIN target_health h ON h.target_id = r.target_id
            WHERE r.outcome = 'pending' AND h.last_run_at > r.repaired_at;
        """)
        rows = cur.fetchall()
        for rid, tid, before, after, status in rows:
            after = after or 0
            if status in ("ok",) and after > max(before, 1) * 1.1:
                outcome = "improved"
            elif status in ("empty", "error", "timeout") or after < before * 0.5:
                outcome = "reverted"   # candidate for a human to actually revert
            else:
                outcome = "no_change"
            cur.execute(
                "UPDATE target_repairs SET jobs_after = %s, outcome = %s WHERE id = %s;",
                (after, outcome, rid))
            results.append({"target": tid, "before": before, "after": after,
                            "outcome": outcome})
        conn.commit()
    return results


def update_repair_outcomes():
    """CLI entry point - opens its own connection and prints, then delegates."""
    with psycopg2.connect(DB_DSN, connect_timeout=10) as conn:
        results = update_repair_outcomes_on(conn)
        for r in results:
            print(f"   {r['target']:26} before={r['before']:<6} after={r['after']:<6} "
                 f"-> {r['outcome']}")
        print(f"updated {len(results)} pending repair(s)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--status", default="degraded,empty,error")
    ap.add_argument("--method", default="",
                    help="select targets by scrape_method straight from targets.json "
                         "instead of by target_health status. Use this to sweep every "
                         "playwright_html target: it needs no DB, which also avoids "
                         "pointing a repair run at a dev database that only knows about "
                         "a fraction of the targets production actually scrapes.")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--workers", type=int, default=10)
    ap.add_argument("--render", action="store_true",
                    help="also load each page in Chromium and detect the ATS it fetches "
                         "jobs from (slow, but finds boards no slug guess can)")
    ap.add_argument("--ids-file", default="",
                    help="re-check only these target ids (one per line). A full render "
                         "sweep takes over an hour, so this is how you re-verify a "
                         "previous run's hits after changing a safety check.")
    ap.add_argument("--workday-scan", action="store_true",
                    help="probe each target's id as a Workday tenant. Cheap (no browser) "
                         "and finds boards no slug guess reaches, because it locates the "
                         "datacentre from Workday's own 404-vs-422 distinction first.")
    ap.add_argument("--render-only", action="store_true",
                    help="skip slug probing and go straight to rendered detection")
    ap.add_argument("--render-concurrency", type=int, default=5)
    ap.add_argument("--allow-redirected", action="store_true",
                    help="accept boards found on a careers page that redirected to a "
                         "different company's domain (acquisitions). Off by default: the "
                         "acquirer's roles would be filed under the acquired name.")
    ap.add_argument("--update-outcomes", action="store_true",
                    help="skip repair entirely; instead close the loop on repairs from a "
                         "previous run by comparing their target's job count now against "
                         "before, and mark each pending target_repairs row improved/"
                         "no_change/reverted. Run this before a repair pass, not after - "
                         "the target needs a rescrape between the repair and the check.")
    args = ap.parse_args()

    if args.update_outcomes:
        update_repair_outcomes()
        return

    targets = json.loads(TARGETS_FILE.read_text(encoding="utf-8"))
    by_id = {t["id"]: t for t in targets}
    if args.ids_file:
        broken_ids = {ln.strip() for ln in Path(args.ids_file).read_text().splitlines()
                      if ln.strip()}
    elif args.method:
        wanted = {m.strip() for m in args.method.split(",")}
        broken_ids = {t["id"] for t in targets if t.get("scrape_method") in wanted}
    else:
        broken_ids = load_broken([s.strip() for s in args.status.split(",")])
    broken = [by_id[i] for i in broken_ids if i in by_id and not is_aggregator(by_id[i])]
    skipped_agg = sum(1 for i in broken_ids if i in by_id and is_aggregator(by_id[i]))
    if skipped_agg:
        print(f"skipping {skipped_agg} aggregator targets (repairing them would replace a "
              f"multi-employer feed with that aggregator's own hiring)")
    if args.limit:
        broken = broken[:args.limit]
    with cf.ThreadPoolExecutor(args.workers) as ex:
        live = {t["id"] for t, ok in zip(broken, ex.map(current_board_is_live, broken)) if ok}
    if live:
        print(f"leaving {len(live)} target(s) alone: their current board still answers")
        broken = [t for t in broken if t["id"] not in live]
    print(f"broken targets to attempt repair on: {len(broken)}")

    if args.workday_scan:
        print(f"\nscanning {len(broken)} targets for a Workday board...", flush=True)
        with cf.ThreadPoolExecutor(args.workers) as ex:
            wd = list(ex.map(lambda t: (t, find_workday_board(t)), broken))
        found = [(t, r) for t, r in wd if r]
        for t, r in found:
            print(f"   {t['id']:26} -> workday_api {r['slug']} jobs={r['job_count']}", flush=True)
        print(f"workday scan found {len(found)}")
        results = wd
    elif args.render_only:
        # Slug probing already ran in an earlier pass, and re-running it across every
        # playwright_html target means ~25 probes each against five providers - tens of
        # thousands of requests that throttle all of them and teach us nothing new.
        results = [(t, None) for t in broken]
    else:
        with cf.ThreadPoolExecutor(args.workers) as ex:
            results = list(ex.map(lambda t: (t, find_board(t)), broken))

    throttled = [t for t, r in results if r and r.get("throttled")]
    # Finding the board the target already points at is not a repair (a38de92 recorded
    # five of these - coupa, greenlight, picsart, prophecysimpledatalabs, raine - as
    # "repaired from playwright_html", which none of them were).
    repairs = [(t, r) for t, r in results if r and not r.get("throttled")
               and r["scrape_url"] != t.get("scrape_url")]
    if throttled:
        print(f"inconclusive (ATS throttled the probe, NOT proof of no board): "
              f"{len(throttled)} - re-run these later")

    if args.render or args.render_only:
        # Only the ones slug probing could not place - rendering is ~5s a page.
        placed = {t["id"] for t, _ in repairs}
        todo = [t for t, r in results if not r or r.get("throttled")]
        print(f"\nrendering {len(todo)} targets slug probing could not place...", flush=True)
        found = asyncio.run(_render_detect(todo, args.render_concurrency))
        moved = {i: r for i, r in found.items() if r.get("redirected")}
        if moved and not args.allow_redirected:
            # The careers page redirected off this employer's domain, so the board it
            # advertises belongs to whoever absorbed them. Writing it would file the
            # acquirer's roles under the acquired company's name - a wrong-company
            # attribution nothing downstream would flag. Report, don't apply.
            print(f"\nheld back {len(moved)} target(s) whose careers page redirects to "
                  f"another company (likely acquired - pass --allow-redirected to take "
                  f"them anyway):")
            for i, r in moved.items():
                print(f"   {i:26} -> {r['scrape_method']} slug={r['slug']} "
                      f"(landed on {_registrable(r.get('landed_on'))})")
            found = {i: r for i, r in found.items() if not r.get("redirected")}
        repairs += [(by_id[i], r) for i, r in found.items() if i not in placed]
        print(f"rendered detection added {len(found)}")

    # A board another active target already scrapes is not a repair: rewriting this one
    # onto it makes two targets read the same board, and every posting is stored twice
    # (amplitude was moved onto the Ashby board amplitude-ashby already read, 2026-12-13,
    # and the weekly maintenance commit broke the catalogue test on main). Report it; the
    # broken target is redundant and prune_dead_targets retires it.
    repairs, covered = drop_already_scraped(repairs, targets)
    if covered:
        print(f"\nheld back {len(covered)} repair(s) onto a board another target already scrapes:")
        for t, r, other in covered:
            print(f"   {t['id']:26} -> {r['scrape_method']} slug={r.get('slug')} (already read by {other})")

    print(f"repaired (real ATS board found and identity-checked): {len(repairs)}")
    print(f"still broken: {len(results) - len(repairs) - len(throttled)}")
    print("\nby ATS:", dict(Counter(r["scrape_method"] for _, r in repairs)))
    print("\nexamples:")
    for t, r in repairs[:20]:
        nm = f" [{r['board_name']}]" if r.get("board_name") else ""
        print(f"   {t['id']:26} {t.get('scrape_method','?'):16} -> {r['scrape_method']:20} "
              f"slug={r['slug']}{nm} jobs={r['job_count']}")

    if not args.apply:
        print("\n(dry run - pass --apply to rewrite targets.json)")
        return

    try:
        health_before = load_health([t["id"] for t, _ in repairs])
        record_repairs(repairs, health_before)
    except Exception as e:
        # A missing/unreachable DB must not block the actual repair (targets.json is the
        # thing that matters); it only means this run won't be reviewable in the audit
        # table, which is announced rather than silently swallowed.
        print(f"warning: repair audit trail not recorded ({e})")

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    backup = TARGETS_FILE.with_suffix(f".json.bak-repair-{stamp}")
    shutil.copy2(TARGETS_FILE, backup)
    fixed = {t["id"]: r for t, r in repairs}
    for t in targets:
        r = fixed.get(t["id"])
        if r:
            # Provenance is what it actually was, not an assumption.
            t["repaired_from"] = t.get("scrape_method") or "unknown"
            t["scrape_method"] = r["scrape_method"]
            t["scrape_url"] = r["scrape_url"]
    TARGETS_FILE.write_text(json.dumps(targets, indent=2), encoding="utf-8")
    print(f"\nbackup:  {backup}")
    print(f"repaired {len(repairs)} targets in place")


if __name__ == "__main__":
    main()
