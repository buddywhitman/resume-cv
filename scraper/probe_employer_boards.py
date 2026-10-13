#!/usr/bin/env python3
"""Find the real ATS board for a named employer, and add it only if it answers.

Why this exists
---------------
The index skews senior in India, badly: Hyderabad holds 2,828 roles of which 10 are
classified new-grad, while a person browsing by hand finds a hundred. The cause is not
classification - it is *which employers we scrape*. The configured targets are global
corporates' Workday boards, which post experienced roles; the companies that hire Indian
graduates in volume (the IT services majors, and the domestic product companies) were
either absent or pointed at a marketing page.

`discover_targets.py` can only find boards whose URLs already appear in ingested postings,
so it cannot reach an employer we have never scraped. This closes that gap from the other
side: give it a company name, and it probes the ATS slugs that company plausibly uses.

Every candidate must answer its API *and* return live roles before being written. That is
the whole difference between this and the generators that filled targets.json with 3,335
hostnames that never existed (ADR 015). A name that cannot be verified is simply skipped.

    python probe_employer_boards.py                     # report
    python probe_employer_boards.py --apply             # write verified boards
    python probe_employer_boards.py --names tcs,wipro   # probe specific ones
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

TARGETS_FILE = Path(__file__).parent / "targets.json"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "Chrome/126.0.0.0 Safari/537.36")

# Employers that hire Indian graduates at scale, and the domestic product companies whose
# early-career roles never appear on a global ATS. Names only - every slug below is
# derived and then verified, never assumed.
INDIA_MASS_RECRUITERS = [
    "cognizant", "mphasis", "coforge", "hexaware", "virtusa", "zensar", "cyient",
    "ltimindtree", "birlasoft", "happiestminds", "sonata-software", "mastek",
    "nucleus-software", "newgen", "ramco", "quest-global", "tata-elxsi",
    "kpit", "tavant", "brillio", "incedo", "gspann", "infogain", "clover",
    "swiggy", "zomato", "flipkart", "meesho", "cred", "razorpay", "zerodha",
    "groww", "phonepe", "dream11", "sharechat", "unacademy", "byjus", "vedantu",
    "physicswallah", "lenskart", "nykaa", "urban-company", "zetwerk", "delhivery",
    "ather-energy", "ola-electric", "postman", "browserstack", "chargebee",
    "hasura", "clevertap", "whatfix", "darwinbox", "innovaccer", "icertis",
    "mindtickle", "leadsquared", "capillary", "netcore", "moengage", "eightfold",
    "gupshup", "yellow-ai", "haptik", "observe-ai", "uniphore", "sarvam-ai",
    "krutrim", "fractal-analytics", "tredence", "latentview", "mu-sigma",
    "quantiphy", "course5i", "affine", "absolutdata",
]

# slug candidates are derived from the name: exact, de-hyphenated, and first-word.
# Suffixes a target id carries that an ATS slug will not. `uber_india` is Uber's board,
# `temporaltechnologies` is Temporal's - deriving only the literal id meant the migration
# search never tried the name the employer actually registered under.
_ID_SUFFIXES = (
    "india", "us", "usa", "uk", "emea", "apac", "global", "careers", "career",
    "jobs", "corp", "inc", "group", "technologies", "technology", "tech", "labs",
    "software", "systems", "solutions", "external", "ext",
    # Corporate forms and the one-word product qualifier a company drops from its
    # own board slug: Harvey AI registers as `harvey`, Evolution AB as `evolution`.
    # These are here so the trimming loop below can reach those boards *by rule*,
    # rather than by falling back to "just try the first word", which is what
    # actually found them before and cost four wrong employers to do it.
    "ai", "ab", "ag", "sa", "nv", "bv", "plc", "ltd", "limited", "llc", "gmbh",
    "holdings", "international",
)


def slug_candidates(name: str):
    base = name.lower().strip()
    parts = [p for p in base.replace("_", "-").split("-") if p]
    out = [base, base.replace("-", ""), base.replace("-", "_"), base.replace("_", "-"),
           "-".join(parts), "".join(parts)]
    # Drop trailing qualifiers, one at a time, longest form first.
    trimmed = list(parts)
    while len(trimmed) > 1 and trimmed[-1] in _ID_SUFFIXES:
        trimmed.pop()
        out.append("-".join(trimmed))
        out.append("".join(trimmed))
    # NOT the bare first word. `parts[0]` used to be offered unconditionally, which
    # is a different claim from everything else in this list: every other candidate
    # says "the same name, spelled another way", while the first word alone says
    # "some company whose name starts like this". On a shared ATS host the slug is
    # the *only* identity evidence there is, so that claim gets accepted by any
    # employer who got there first, and the roles are filed under our name:
    #     us-bancorp  -> greenhouse `us`     -> itel International
    #     galaxy_eye  -> greenhouse `galaxy` -> Galaxy Digital, Boston
    #     fi-money    -> lever `fi`          -> a New York company
    #     knight-swift-> smartrecruiters `knight` -> Knight Gayles, healthcare staffing
    # All four were live, populated boards, so a content check passes them happily -
    # the same trap as `felxport` -> Flexport. The suffix loop above already reaches
    # every legitimate shortening by rule; this line only added the illegitimate ones.
    # A single run-together id ("temporaltechnologies") hides the same suffix.
    for suf in _ID_SUFFIXES:
        if base.endswith(suf) and len(base) > len(suf) + 2:
            out.append(base[: -len(suf)].rstrip("-_"))
    seen, uniq = set(), []
    for s in out:
        if s and len(s) >= 2 and s not in seen:
            seen.add(s)
            uniq.append(s)
    return uniq


ATS = {
    "greenhouse_api": {
        "verify": "https://boards-api.greenhouse.io/v1/boards/{slug}/jobs",
        "scrape": "https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true",
        "keys": ("jobs",),
    },
    "lever_api": {
        "verify": "https://api.lever.co/v0/postings/{slug}?mode=json",
        "scrape": "https://api.lever.co/v0/postings/{slug}?mode=json",
        "keys": None,
    },
    "ashby_api": {
        "verify": "https://api.ashbyhq.com/posting-api/job-board/{slug}",
        "scrape": "https://api.ashbyhq.com/posting-api/job-board/{slug}",
        "keys": ("jobs", "jobPostings"),
    },
    "smartrecruiters_api": {
        # SmartRecruiters answers *every* slug with 200 {"content":[]}, so a non-empty
        # content list is the only proof (target_resolver learned this the hard way).
        "verify": "https://api.smartrecruiters.com/v1/companies/{slug}/postings?limit=1",
        "scrape": "https://api.smartrecruiters.com/v1/companies/{slug}/postings",
        "keys": ("content",),
    },
    "workable_api": {
        "verify": "https://apply.workable.com/api/v3/accounts/{slug}/jobs",
        "scrape": "https://apply.workable.com/api/v3/accounts/{slug}/jobs",
        "keys": ("results", "jobs"),
    },
}


def fetch_json(url, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": UA,
                                               "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def board_roles(kind, slug):
    """How many live roles this board returns, or 0. Never raises."""
    spec = ATS[kind]
    try:
        data = fetch_json(spec["verify"].format(slug=slug))
    except Exception:
        return 0
    if spec["keys"] is None:
        return len(data) if isinstance(data, list) else 0
    for k in spec["keys"]:
        v = data.get(k) if isinstance(data, dict) else None
        if isinstance(v, list):
            return len(v)
    return 0


# Workday needs tenant + datacentre + site, and only the tenant is guessable. The CXS
# endpoint distinguishes its failure modes - 404 means right datacentre/wrong site, 422
# means wrong datacentre or unknown tenant - so a few probes locate it or rule it out.
# Newer tenants live on wd10x/wd50x; the old five-item list could never place them.
WD_DCS = ["wd1", "wd2", "wd3", "wd5", "wd10", "wd12", "wd101", "wd102", "wd103", "wd105",
          "wd108", "wd501", "wd502", "wd505"]
WD_SITES = ["External", "careers", "Careers", "External_Career_Site",
            "ExternalCareerSite", "External_Careers", "jobs"]


def workday_roles(tenant, dc, site, timeout=20):
    url = f"https://{tenant}.{dc}.myworkdayjobs.com/wday/cxs/{tenant}/{site}/jobs"
    body = json.dumps({"searchText": "", "limit": 20, "offset": 0,
                       "appliedFacets": {}}).encode()
    req = urllib.request.Request(url, data=body, headers={
        "User-Agent": UA, "Content-Type": "application/json",
        "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            d = json.loads(r.read().decode("utf-8", "replace"))
        return len(d.get("jobPostings") or [])
    except urllib.error.HTTPError as e:
        # 404 = this datacentre knows the tenant, the site name is wrong. Worth continuing.
        return -1 if e.code == 404 else 0
    except Exception:
        return 0


def probe_workday(tenant):
    for dc in WD_DCS:
        hinted = False
        for site in WD_SITES:
            n = workday_roles(tenant, dc, site)
            if n > 0:
                return dc, site, n
            if n == -1:
                hinted = True
        if not hinted:
            continue        # wrong datacentre entirely; try the next
    return None


# The ATS families the previous pass could not see, and which is exactly where large
# Indian employers are: Darwinbox is Indian HR SaaS used across the IT services majors and
# banks, SuccessFactors serves a long tail of enterprises, and Phenom fronts several. A
# probe that only knew the Silicon Valley five found 4 boards out of 41 names.
def darwinbox_roles(slug, timeout=20):
    """Darwinbox tenants live at <slug>.darwinbox.in.

    Its WAF fingerprints the *client*, not the headers - byte-identical requests get 200
    from urllib and 403 from httpx - which is why the scraper uses the stdlib client for
    this one source, and why this probe does too.
    """
    host = f"https://{slug}.darwinbox.in"
    req = urllib.request.Request(host + "/ms/candidate/careers/", headers={
        "User-Agent": UA, "Accept": "text/html,application/json",
        "Origin": host, "Referer": host + "/"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read(200_000).decode("utf-8", "replace")
    except Exception:
        return 0
    # A live tenant renders job cards; a parked subdomain does not.
    hits = len(re.findall(r"job[-_]?(?:id|code|title)|/careers/job", body, re.I))
    return hits if hits >= 3 else 0


def successfactors_roles(host, timeout=20):
    """SAP RMK renders server-side - there is no JSON API, which is why watching for
    job-shaped JSON finds nothing on these tenants. Two layouts are both live."""
    req = urllib.request.Request(host.rstrip("/") + "/search/?startrow=0", headers={
        "User-Agent": UA, "Accept": "text/html"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read(300_000).decode("utf-8", "replace")
    except Exception:
        return 0
    rows = len(re.findall(r'class="[^"]*(?:data-row|job-tile)[^"]*"', body, re.I))
    return rows


def probe(name):
    """The first verified board for this employer, or None."""
    slugs = slug_candidates(name)
    for slug in slugs:
        for kind in ("greenhouse_api", "lever_api", "ashby_api",
                     "smartrecruiters_api", "workable_api"):
            n = board_roles(kind, slug)
            if n > 0:
                return {"kind": kind, "slug": slug, "roles": n,
                        "scrape": ATS[kind]["scrape"].format(slug=slug)}
    for slug in slugs:
        tenant = slug.replace("_", "").replace("-", "")
        wd = probe_workday(tenant)
        if wd:
            dc, site, n = wd
            return {"kind": "workday_api", "slug": f"{tenant}/{dc}/{site}", "roles": n,
                    "scrape": f"https://{tenant}.{dc}.myworkdayjobs.com/wday/cxs/{tenant}/{site}/jobs"}
        n = darwinbox_roles(tenant)
        if n:
            return {"kind": "darwinbox_api", "slug": tenant, "roles": n,
                    "scrape": f"https://{tenant}.darwinbox.in/"}
    # SuccessFactors and the rest sit on the employer's own host, so this needs a real
    # careers hostname rather than a slug. Only the obvious forms are tried - guessing
    # hostnames is how targets.json acquired 3,335 that never existed.
    for host in (f"https://careers.{name.replace('-', '')}.com",
                 f"https://jobs.{name.replace('-', '')}.com"):
        n = successfactors_roles(host)
        if n >= 3:
            return {"kind": "successfactors_api", "slug": host, "roles": n,
                    "scrape": host.rstrip("/") + "/search/"}
    return None


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--apply", action="store_true", help="write verified boards")
    ap.add_argument("--names", default="", help="comma-separated employers to probe")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--include-configured", action="store_true",
                    help="probe names that already exist as targets - the case where an "
                         "employer's configured board is dead and we want the new one")
    args = ap.parse_args()

    targets = json.loads(TARGETS_FILE.read_text(encoding="utf-8"))
    have = {t["id"] for t in targets}
    names = ([n.strip() for n in args.names.split(",") if n.strip()]
             if args.names else INDIA_MASS_RECRUITERS)
    todo = names if args.include_configured else [n for n in names if n not in have]
    print(f"probing {len(todo)} employers ({len(names) - len(todo)} already configured)")

    found = []
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        for name, res in zip(todo, pool.map(probe, todo)):
            if res:
                found.append((name, res))
                print(f"  + {name:<24} {res['kind']:<22} {res['slug']:<34} {res['roles']} roles")
            else:
                print(f"    {name:<24} no verified board")

    print(f"\n{len(found)} verified boards")
    if args.include_configured:
        # Replacement mode reports; wiring the result into an existing target is a
        # separate, deliberate step (verify_targets --apply), because overwriting a
        # configured board is not something to do as a side effect of a search.
        print("(replacement mode - apply these with verify_targets.py or by hand)")
        return 0
    if not found or not args.apply:
        if found:
            print("dry run - pass --apply to write them into targets.json")
        return 0

    for name, res in found:
        targets.append({
            "id": name,
            "name": name.replace("-", " ").title(),
            "tier": 2,
            "track": ["software"],
            "ats": res["kind"].replace("_api", ""),
            "careers_url": res["scrape"],
            "scrape_url": res["scrape"],
            "scrape_method": res["kind"],
            "discovered_from": "probe_employer_boards",
        })
    TARGETS_FILE.write_text(json.dumps(targets, indent=1, ensure_ascii=False),
                            encoding="utf-8")
    print(f"wrote {len(found)} boards -> {TARGETS_FILE} (now {len(targets)} targets)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
