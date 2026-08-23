"""Discover new company job boards from the jobs we have already ingested.

Aggregator sources (RemoteOK, Remotive, WeWorkRemotely, HN, speedyapply, LinkedIn…) hand
us individual postings, and those postings link straight at the employer's ATS:

    https://job-boards.greenhouse.io/canonical/jobs/7123456
    https://jobs.ashbyhq.com/snowflake/....
    https://crowdstrike.wd5.myworkdayjobs.com/en-US/crowdstrikecareers/job/...

Each of those slugs is a *whole company board*. We were storing the one job the aggregator
happened to surface and throwing away the address of every other role that employer has
open. Measured on the live index: **399 boards we could scrape and don't** — Canonical,
Snowflake, Supabase, CrowdStrike, Logitech, Airbus, Capgemini, H&M, Renesas among them.

This is the self-improving half of coverage: every scrape surfaces more ATS URLs, which
yields more boards, which yields more jobs and more URLs. It needs no external list and no
guessing — unlike the bulk generators that invented `targets.json` in the first place
(ADR 015), every target added here is proven to exist before it is written.

    python discover_targets.py              # report what would be added
    python discover_targets.py --apply      # write targets.json (backs up first)
"""
import argparse
import concurrent.futures as cf
import json
import os
import re
import shutil
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import psycopg2
from dotenv import load_dotenv

load_dotenv()
DB_DSN = os.getenv("DATABASE_URL", "postgresql://localhost/job_alerts")
TARGETS_FILE = Path(__file__).parent / "targets.json"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0 Safari/537.36"

# slug -> (scrape_url template, verify url template, json key that must be a non-empty list)
ATS = {
    "greenhouse_api": {
        "pattern": r"(?:job-boards|boards)\.greenhouse\.io/([A-Za-z0-9_-]+)",
        "scrape": "https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true",
        "verify": "https://boards-api.greenhouse.io/v1/boards/{slug}/jobs",
        "keys": ("jobs",),
    },
    "lever_api": {
        "pattern": r"jobs\.lever\.co/([A-Za-z0-9_-]+)",
        "scrape": "https://api.lever.co/v0/postings/{slug}?mode=json",
        "verify": "https://api.lever.co/v0/postings/{slug}?mode=json",
        "keys": None,          # returns a bare list
    },
    "ashby_api": {
        "pattern": r"jobs\.ashbyhq\.com/([A-Za-z0-9_-]+)",
        "scrape": "https://api.ashbyhq.com/posting-api/job-board/{slug}",
        "verify": "https://api.ashbyhq.com/posting-api/job-board/{slug}",
        "keys": ("jobs", "jobPostings"),
    },
    "smartrecruiters_api": {
        "pattern": r"jobs\.smartrecruiters\.com/([A-Za-z0-9_-]+)",
        "scrape": "https://api.smartrecruiters.com/v1/companies/{slug}/postings",
        "verify": "https://api.smartrecruiters.com/v1/companies/{slug}/postings?limit=1",
        "keys": ("content",),
    },
    "workable_api": {
        "pattern": r"apply\.workable\.com/([A-Za-z0-9_-]+)",
        "scrape": "https://apply.workable.com/api/v3/accounts/{slug}/jobs",
        "verify": "https://apply.workable.com/api/v3/accounts/{slug}/jobs",
        "keys": ("results", "jobs"),
    },
}

# Workday needs tenant + datacentre + site, not a single slug.
WORKDAY_RE = re.compile(
    r"https?://([a-z0-9-]+)\.(wd\d+)\.myworkdayjobs\.com/(?:[a-z]{2}-[A-Z]{2}/)?([A-Za-z0-9_-]+)",
    re.IGNORECASE)


def fetch_json(url, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def board_has_jobs(kind, slug):
    """Only add a board we can prove exists *and* currently lists roles.

    `targets.json` is full of invented entries precisely because nobody checked (ADR 015).
    An unverified guess here would repeat that, so a board that 404s or returns an empty
    list is not added — it costs nothing to rediscover it later from a fresh URL.
    """
    spec = ATS[kind]
    try:
        data = fetch_json(spec["verify"].format(slug=slug))
    except Exception:
        return False
    if spec["keys"] is None:
        return isinstance(data, list) and len(data) > 0
    for k in spec["keys"]:
        v = data.get(k) if isinstance(data, dict) else None
        if isinstance(v, list) and v:
            return True
    return False


def workday_has_jobs(tenant, dc, site):
    url = f"https://{tenant}.{dc}.myworkdayjobs.com/wday/cxs/{tenant}/{site}/jobs"
    body = json.dumps({"searchText": "", "limit": 20, "offset": 0, "appliedFacets": {}}).encode()
    req = urllib.request.Request(url, data=body, headers={
        "User-Agent": UA, "Content-Type": "application/json", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            d = json.loads(r.read().decode("utf-8", "replace"))
        return bool(d.get("jobPostings"))
    except Exception:
        return False


def slugify(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:60]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--workers", type=int, default=12)
    ap.add_argument("--limit", type=int, default=0, help="cap how many new boards to verify")
    args = ap.parse_args()

    targets = json.loads(TARGETS_FILE.read_text(encoding="utf-8"))
    existing_ids = {t["id"] for t in targets}
    configured = set()
    for t in targets:
        blob = f"{t.get('scrape_url','')} {t.get('careers_url','')}"
        for kind, spec in ATS.items():
            m = re.search(spec["pattern"], blob)
            if m:
                configured.add((kind, m.group(1).lower()))
        m = WORKDAY_RE.search(blob)
        if m:
            configured.add(("workday_api", f"{m.group(1).lower()}/{m.group(3).lower()}"))

    conn = psycopg2.connect(DB_DSN, connect_timeout=10)
    with conn.cursor() as cur:
        cur.execute("SELECT url, company FROM jobs WHERE is_active AND url ~ '^https?://';")
        rows = cur.fetchall()
    print(f"scanning {len(rows)} ingested job URLs for employer boards")

    # slug -> a company name seen with it, for a human-readable target name
    candidates = {}
    for url, company in rows:
        for kind, spec in ATS.items():
            m = re.search(spec["pattern"], url)
            if m:
                slug = m.group(1).lower()
                if (kind, slug) not in configured:
                    candidates.setdefault((kind, slug), company or slug)
        m = WORKDAY_RE.search(url)
        if m:
            tenant, dc, site = m.group(1).lower(), m.group(2).lower(), m.group(3)
            if ("workday_api", f"{tenant}/{site.lower()}") not in configured:
                candidates.setdefault(("workday_api", f"{tenant}|{dc}|{site}"), company or tenant)

    print(f"candidate boards not already configured: {len(candidates)}")
    items = list(candidates.items())
    if args.limit:
        items = items[:args.limit]

    def verify(item):
        (kind, slug), name = item
        if kind == "workday_api":
            tenant, dc, site = slug.split("|")
            return (item, workday_has_jobs(tenant, dc, site))
        return (item, board_has_jobs(kind, slug))

    with cf.ThreadPoolExecutor(args.workers) as ex:
        verified = list(ex.map(verify, items))

    good = [it for it, ok in verified if ok]
    print(f"verified as live boards with open roles: {len(good)} of {len(items)}")

    new_targets = []
    for (kind, slug), name in good:
        if kind == "workday_api":
            tenant, dc, site = slug.split("|")
            tid = slugify(f"{tenant}-{site}")
            scrape_url = f"https://{tenant}.{dc}.myworkdayjobs.com/wday/cxs/{tenant}/{site}/jobs"
            careers = f"https://{tenant}.{dc}.myworkdayjobs.com/en-US/{site}"
        else:
            tid = slugify(slug)
            scrape_url = ATS[kind]["scrape"].format(slug=slug)
            careers = scrape_url
        if tid in existing_ids:
            tid = slugify(f"{tid}-{kind.split('_')[0]}")
            if tid in existing_ids:
                continue
        existing_ids.add(tid)
        new_targets.append({
            "id": tid,
            "name": (name or tid)[:80],
            "scrape_method": kind,
            "scrape_url": scrape_url,
            "careers_url": careers,
            "tier": 3,
            "track": "general",
            "discovered_from": "ingested_job_urls",
        })

    print(f"\nwould add {len(new_targets)} targets:")
    for t in new_targets[:15]:
        print(f"   {t['id']:34} {t['scrape_method']:22} {t['scrape_url'][:60]}")

    if not args.apply:
        print("\n(dry run — pass --apply to write targets.json)")
        return

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    backup = TARGETS_FILE.with_suffix(f".json.bak-discover-{stamp}")
    shutil.copy2(TARGETS_FILE, backup)
    TARGETS_FILE.write_text(json.dumps(targets + new_targets, indent=2), encoding="utf-8")
    print(f"\nbackup:  {backup}")
    print(f"written: {len(targets) + len(new_targets)} targets (+{len(new_targets)})")


if __name__ == "__main__":
    main()
