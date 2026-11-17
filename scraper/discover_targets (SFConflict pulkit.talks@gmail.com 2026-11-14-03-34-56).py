"""Discover new company job boards from the jobs we have already ingested.

Aggregator sources (RemoteOK, Remotive, WeWorkRemotely, HN, speedyapply, LinkedIn…) hand
us individual postings, and those postings link straight at the employer's ATS:

    https://job-boards.greenhouse.io/canonical/jobs/7123456
    https://jobs.ashbyhq.com/snowflake/....
    https://crowdstrike.wd5.myworkdayjobs.com/en-US/crowdstrikecareers/job/...

Each of those slugs is a *whole company board*. We were storing the one job the aggregator
happened to surface and throwing away the address of every other role that employer has
open. Measured on the live index: **399 boards we could scrape and don't** - Canonical,
Snowflake, Supabase, CrowdStrike, Logitech, Airbus, Capgemini, H&M, Renesas among them.

This is the self-improving half of coverage: every scrape surfaces more ATS URLs, which
yields more boards, which yields more jobs and more URLs. It needs no external list and no
guessing - unlike the bulk generators that invented `targets.json` in the first place
(ADR 015), every target added here is proven to exist before it is written.

    python discover_targets.py              # report what would be added
    python discover_targets.py --apply      # write targets.json (backs up first)
    python discover_targets.py --dedupe     # report targets that scrape the same board
    python discover_targets.py --dedupe --apply   # remove them (writes an undo file)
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

from dotenv import load_dotenv

from repair_targets import board_key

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
    list is not added - it costs nothing to rediscover it later from a fresh URL.
    """
    return board_check(kind, slug)[0]


def board_check(kind, slug):
    """(has open roles, the employer name the ATS itself reports or None).

    The ATS's own name is the only trustworthy one. The name on the ingested row is
    whatever target produced that row, and when that target is a different board the
    name is simply wrong (see `name_from_row`)."""
    spec = ATS[kind]
    try:
        data = fetch_json(spec["verify"].format(slug=slug))
    except Exception:
        return False, None
    if spec["keys"] is None:
        return isinstance(data, list) and len(data) > 0, None
    for k in spec["keys"]:
        v = data.get(k) if isinstance(data, dict) else None
        if isinstance(v, list) and v:
            if kind == "smartrecruiters_api":
                company = (v[0].get("company") or {}) if isinstance(v[0], dict) else {}
                # A feed whose postings belong to another company is not this board.
                if (company.get("identifier") or slug).lower() != slug.lower():
                    return False, None
                return True, (company.get("name") or "").strip() or None
            if kind == "greenhouse_api":
                try:
                    meta = fetch_json(f"https://boards-api.greenhouse.io/v1/boards/{slug}")
                    return True, (meta.get("name") or "").strip() or None
                except Exception:
                    return True, None
            return True, None
    return False, None


def name_from_row(kind, slug, company, row_method, row_board):
    """The name an ingested row may lend to the board its URL points at, or None.

    Aggregator rows (LinkedIn, RemoteOK, a careers page linking out) name the employer
    whose board they link to, which is why discovery reads them. A row produced by a
    scraper of the SAME ATS for a DIFFERENT board is the opposite case: its company is
    the scraping target's name, not the linked board's. SmartRecruiters served other
    companies' postings under optimus-prime and visteon, and this function's absence
    named 102 new boards "Optimus Prime", "Visteon", "Prodrive", "Segger" and
    "Wandelbots"; the next scrape filed ~40,000 roles under them."""
    if not company:
        return None
    if row_method == kind and row_board and row_board != slug:
        return None
    return company


def _slug_title(slug):
    """Last-resort display name from a board slug: 'greene-king2' -> 'Greene King'."""
    s = re.sub(r"\d+$", "", slug.split("|")[0])
    return " ".join(w.capitalize() for w in re.split(r"[-_]+", s) if w) or slug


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


def configured_boards(targets):
    """Every board already in the catalogue: (scrape_method, slug) keys, plus the raw
    scrape_urls. Read from scrape_url AND careers_url through `board_key`, which parses
    the API form scrape_urls are actually stored in. The human-URL patterns this used to
    use never matched `boards-api.greenhouse.io/v1/boards/x` or `api.lever.co/...`, and
    WORKDAY_RE read `/wday/cxs/tenant/site` as site "wday" - so almost nothing counted as
    configured and 24 of the 25 boards a38de92 "discovered" were already targets."""
    keys, urls = set(), set()
    for t in targets:
        urls.add(t.get("scrape_url") or "")
        for u in (t.get("scrape_url"), t.get("careers_url")):
            k = board_key(u)
            if k:
                keys.add(k)
    return keys, urls


def _dedupe_key(t):
    """What a target actually scrapes. Same vendor + same board = the same requests and
    the same rows, whatever the id or display name says."""
    k = board_key(t.get("scrape_url"))
    if k and k[0] == t.get("scrape_method"):
        return k
    return (t.get("scrape_method"), t.get("scrape_url"))


# Target keys that change what a scrape of the same URL returns, per the scraper that
# reads them. Two entries that differ in one of these are two queries, not duplicates.
# Keyed by method because a stale key the scraper never reads (a Workday target still
# carrying the `eightfold_domain` of its pre-repair config) is not a difference.
_QUERY_KEYS = {
    "linkedin_jobs_api": ("linkedin_keywords", "linkedin_location", "linkedin_depth", "linkedin_filters"),
    "phenom_api": ("ref_num",),
    "eightfold_api": ("eightfold_domain",),
    "reddit_api": ("subreddit",),
}
# Flags that only ever widen what is kept; merged into the survivor so removing a
# duplicate cannot narrow coverage.
_UNION_FLAGS = ("relax_location", "is_campus_board")


def _name_in_url(t):
    name = re.sub(r"[^a-z0-9]", "", (t.get("name") or "").lower())
    return len(name) > 2 and name in re.sub(r"[^a-z0-9]", "", (t.get("scrape_url") or "").lower())


def dedupe_targets(targets):
    """(kept_targets, removed) where removed is [{"index", "kept_as", "target"}].

    Keeps, per group of targets that scrape the same board, the entry most likely to own
    that board's rows in production: a hand-curated one (no `discovered_from`) over a
    discovered one, then one whose name is in the board's own URL (the `intuit` entry,
    not `credit-karma`, for jobs.intuit.com - the survivor's name goes on every row),
    then the earliest in the file - discovery appends, so earlier is older, and a
    generated `-workday`/`-greenhouse` suffix is always the later copy.
    Unresolvable entries are never touched (they don't scrape), and entries that differ in
    a query-shaping key are not duplicates."""
    groups = {}
    for i, t in enumerate(targets):
        if t.get("unresolvable") or not t.get("scrape_url"):
            continue
        qk = _QUERY_KEYS.get(t.get("scrape_method"), ())
        key = (_dedupe_key(t), tuple(json.dumps(t.get(k), sort_keys=True) for k in qk))
        groups.setdefault(key, []).append(i)
    drop = {}
    for idxs in groups.values():
        if len(idxs) < 2:
            continue
        keep = min(idxs, key=lambda i: (bool(targets[i].get("discovered_from")),
                                        not _name_in_url(targets[i]), i))
        for i in idxs:
            # Only discovered copies are removed. A hand-curated entry is somebody's
            # deliberate repair (`skyworks-solutions` is pinned by
            # test_degraded_target_repairs) and owns production rows under its id, so
            # two curated entries on one board are reported for a human, not resolved.
            if i != keep and targets[i].get("discovered_from"):
                drop[i] = keep
    kept = [dict(t) for t in targets]
    for i, k in drop.items():
        for flag in _UNION_FLAGS:
            if targets[i].get(flag) and not kept[k].get(flag):
                kept[k][flag] = targets[i][flag]
    removed = [{"index": i, "kept_as": targets[k]["id"], "target": targets[i]}
               for i, k in sorted(drop.items())]
    return [t for i, t in enumerate(kept) if i not in drop], removed


def run_dedupe(apply):
    targets = json.loads(TARGETS_FILE.read_text(encoding="utf-8"))
    kept, removed = dedupe_targets(targets)
    groups = len({r["kept_as"] for r in removed})
    print(f"{len(targets)} targets; {len(removed)} duplicate entries in {groups} groups")
    seen = {}
    for t in kept:
        if not t.get("unresolvable") and t.get("scrape_url"):
            seen.setdefault(_dedupe_key(t), []).append(t["id"])
    curated = [ids for ids in seen.values() if len(ids) > 1]
    if curated:
        print(f"{len(curated)} board(s) still scraped by more than one hand-curated "
              f"target (left for a human): {curated[:10]}")
    for r in removed[:20]:
        print(f"   {r['target']['id']:44} -> kept {r['kept_as']}")
    if not apply or not removed:
        print("\n(dry run - pass --apply to write targets.json)" if not apply else "")
        return
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d")
    undo = TARGETS_FILE.with_name(f"targets_dedupe_{stamp}.json")
    undo.write_text(json.dumps(removed, indent=2), encoding="utf-8")
    TARGETS_FILE.write_text(json.dumps(kept, indent=2), encoding="utf-8")
    print(f"\nundo file: {undo}  (each entry: original index, full target, id kept)")
    print(f"written: {len(kept)} targets (-{len(removed)})")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--workers", type=int, default=12)
    ap.add_argument("--limit", type=int, default=0, help="cap how many new boards to verify")
    ap.add_argument("--dedupe", action="store_true",
                    help="instead of discovering, find targets that scrape the same board")
    args = ap.parse_args()

    if args.dedupe:
        run_dedupe(args.apply)
        return

    import psycopg2

    targets = json.loads(TARGETS_FILE.read_text(encoding="utf-8"))
    existing_ids = {t["id"] for t in targets}
    configured, configured_urls = configured_boards(targets)

    conn = psycopg2.connect(DB_DSN, connect_timeout=10)
    with conn.cursor() as cur:
        cur.execute("SELECT url, company, target_id FROM jobs "
                    "WHERE is_active AND url ~ '^https?://';")
        rows = cur.fetchall()
    print(f"scanning {len(rows)} ingested job URLs for employer boards")

    # Which board each row's own target scrapes, so a same-ATS row pointing at a
    # different board cannot lend that board its target's name (name_from_row).
    own_board = {}
    for t in targets:
        k = board_key(t.get("scrape_url"))
        own_board[t["id"]] = (t.get("scrape_method"), k[1] if k else None)

    # slug -> a company name seen with it, for a human-readable target name
    candidates = {}
    for url, company, target_id in rows:
        row_method, row_board = own_board.get(target_id, (None, None))
        for kind, spec in ATS.items():
            m = re.search(spec["pattern"], url)
            if m:
                slug = m.group(1).lower()
                if (kind, slug) not in configured:
                    name = name_from_row(kind, slug, company, row_method, row_board)
                    if candidates.get((kind, slug)) is None:
                        candidates[(kind, slug)] = name
        m = WORKDAY_RE.search(url)
        if m:
            tenant, dc, site = m.group(1).lower(), m.group(2).lower(), m.group(3)
            if ("workday_api", f"{tenant}/{site.lower()}") not in configured:
                # Workday board keys are tenant/site; another site of the SAME tenant is
                # the same employer, so only a different tenant withholds the name.
                rb = (row_board or "").split("/")[0] or None
                name = name_from_row("workday_api", tenant, company, row_method, rb)
                if candidates.get(("workday_api", f"{tenant}|{dc}|{site}")) is None:
                    candidates[("workday_api", f"{tenant}|{dc}|{site}")] = name

    print(f"candidate boards not already configured: {len(candidates)}")
    items = list(candidates.items())
    if args.limit:
        items = items[:args.limit]

    def verify(item):
        (kind, slug), name = item
        if kind == "workday_api":
            tenant, dc, site = slug.split("|")
            return (item, workday_has_jobs(tenant, dc, site), None)
        ok, ats_name = board_check(kind, slug)
        return (item, ok, ats_name)

    with cf.ThreadPoolExecutor(args.workers) as ex:
        verified = list(ex.map(verify, items))

    # The ATS's own name wins, then a row's name, then the slug.
    good = [((kind, slug), ats_name or name or _slug_title(slug))
            for ((kind, slug), name), ok, ats_name in verified if ok]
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
        if scrape_url in configured_urls:
            continue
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
        print("\n(dry run - pass --apply to write targets.json)")
        return

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    backup = TARGETS_FILE.with_suffix(f".json.bak-discover-{stamp}")
    shutil.copy2(TARGETS_FILE, backup)
    TARGETS_FILE.write_text(json.dumps(targets + new_targets, indent=2), encoding="utf-8")
    print(f"\nbackup:  {backup}")
    print(f"written: {len(targets) + len(new_targets)} targets (+{len(new_targets)})")


if __name__ == "__main__":
    main()
