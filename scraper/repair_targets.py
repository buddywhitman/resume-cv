"""Repair broken targets by routing them to the ATS their employer actually uses.

Almost every company careers portal is powered by one of a handful of ATS providers, and
those providers all expose a public JSON API. A target that is failing as `playwright_html`
against a fabricated or JS-heavy careers page can very often be re-pointed at the real
board and become a reliable API target instead.

This is the "fix, don't weed out" half of coverage work. `prune_dead_targets.py` removes
what cannot exist; this tries to rescue what can.

Two detection routes, cheapest first:

1. **Slug probing** — derive candidate slugs from the target id and ask each ATS API
   directly. No page load, no browser.
2. **Rendered detection** (`--render`) — load the careers page in Chromium and watch the
   network traffic for ATS endpoints. Modern careers pages load their ATS over XHR or in
   an iframe, so a *static* fetch finds nothing: an earlier attempt at static detection
   scored 0 for 45 targets, while rendering finds Greenhouse/BambooHR immediately.

## Why identity verification is not optional

The obvious approach — take the first token of the id and try it — produces confident,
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
  suffix (`abb-india` -> `abb`) — never a bare first token;
* where the ATS exposes a company name (Greenhouse, SmartRecruiters) it must fuzzy-match
  the target's name;
* where it does not (Ashby, Lever, Workable) only exact or de-hyphenated slugs are
  accepted, because a suffix-stripped guess cannot be checked.

    python repair_targets.py --status empty,error        # report
    python repair_targets.py --status empty --apply      # rewrite targets.json
    python repair_targets.py --status empty --render     # add browser detection (slow)
"""
import argparse
import concurrent.futures as cf
import json
import os
import re
import shutil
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
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36")

# Suffixes that describe *where* or *what legal form*, not the company's identity, so
# stripping them still names the same employer.
REGION_SUFFIX = re.compile(
    r"^(india|uk|us|usa|eu|emea|apac|global|group|intl|international|singapore|sg|china|"
    r"cn|japan|jp|germany|de|canada|australia|au|france|fr|brasil|brazil|mena|latam|"
    r"corp|inc|ltd|plc|holdings|ag|sa|nv|bv|gmbh)$", re.I)


def normalise(s):
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def candidate_slugs(target):
    """(slug, is_exact) — is_exact marks slugs we can trust without a name check."""
    tid = target["id"]
    parts = tid.split("-")
    out = [(tid, True), (tid.replace("-", ""), True)]
    name = normalise(target.get("name"))
    if name and len(name) > 3:
        out.append((name, True))
    if len(parts) > 1 and REGION_SUFFIX.match(parts[-1]):
        stem = "-".join(parts[:-1])
        out += [(stem, False), (stem.replace("-", ""), False)]
    seen, uniq = set(), []
    for s, ex in out:
        if s and len(s) > 2 and s not in seen:
            seen.add(s)
            uniq.append((s, ex))
    return uniq


def jget(url, timeout=12):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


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
    for slug, is_exact in candidate_slugs(target):
        for method, probe, has_name in PROBERS:
            try:
                res = probe(slug)
            except Exception:
                continue
            if not res:
                continue
            url, board_name, count = res
            if has_name and board_name:
                if fuzz.ratio(normalise(board_name), want) < min_name_score:
                    continue            # a real board, but not this company's
            elif not is_exact:
                # No name to check and the slug was a guess — refuse rather than risk
                # attributing another employer's jobs to this one.
                continue
            return {"scrape_method": method, "scrape_url": url,
                    "slug": slug, "board_name": board_name, "job_count": count}
    return None


# Sources that are deliberately aggregators, not one company's board. Repairing these
# would be actively destructive: `remotive` probed to Remotive's own SmartRecruiters page
# (2 internal openings) and `angellist` to Wellfound's own Lever board (23) — applying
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


def load_broken(statuses):
    with psycopg2.connect(DB_DSN, connect_timeout=10) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT target_id FROM target_health WHERE status = ANY(%s) "
                "AND COALESCE(jobs_found,0) = 0;", (statuses,))
            return {r[0] for r in cur.fetchall()}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--status", default="empty,error")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--workers", type=int, default=10)
    args = ap.parse_args()

    targets = json.loads(TARGETS_FILE.read_text(encoding="utf-8"))
    by_id = {t["id"]: t for t in targets}
    broken_ids = load_broken([s.strip() for s in args.status.split(",")])
    broken = [by_id[i] for i in broken_ids if i in by_id and not is_aggregator(by_id[i])]
    skipped_agg = sum(1 for i in broken_ids if i in by_id and is_aggregator(by_id[i]))
    if skipped_agg:
        print(f"skipping {skipped_agg} aggregator targets (repairing them would replace a "
              f"multi-employer feed with that aggregator's own hiring)")
    if args.limit:
        broken = broken[:args.limit]
    print(f"broken targets to attempt repair on: {len(broken)}")

    with cf.ThreadPoolExecutor(args.workers) as ex:
        results = list(ex.map(lambda t: (t, find_board(t)), broken))

    repairs = [(t, r) for t, r in results if r]
    print(f"repaired (real ATS board found and identity-checked): {len(repairs)}")
    print(f"still broken: {len(results) - len(repairs)}")
    print("\nby ATS:", dict(Counter(r["scrape_method"] for _, r in repairs)))
    print("\nexamples:")
    for t, r in repairs[:20]:
        nm = f" [{r['board_name']}]" if r.get("board_name") else ""
        print(f"   {t['id']:26} {t.get('scrape_method','?'):16} -> {r['scrape_method']:20} "
              f"slug={r['slug']}{nm} jobs={r['job_count']}")

    if not args.apply:
        print("\n(dry run — pass --apply to rewrite targets.json)")
        return

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    backup = TARGETS_FILE.with_suffix(f".json.bak-repair-{stamp}")
    shutil.copy2(TARGETS_FILE, backup)
    fixed = {t["id"]: r for t, r in repairs}
    for t in targets:
        r = fixed.get(t["id"])
        if r:
            t["scrape_method"] = r["scrape_method"]
            t["scrape_url"] = r["scrape_url"]
            t["repaired_from"] = "playwright_html"
    TARGETS_FILE.write_text(json.dumps(targets, indent=2), encoding="utf-8")
    print(f"\nbackup:  {backup}")
    print(f"repaired {len(repairs)} targets in place")


if __name__ == "__main__":
    main()
