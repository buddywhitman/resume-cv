#!/usr/bin/env python3
"""Check that every configured target's endpoint still answers, and fix the ones that moved.

The gap this fills
------------------
`prune_dead_targets.py` removes a target only when its *hostname* does not resolve. That
catches the fabricated entries (ADR 015) and nothing else. It cannot see the failure that
actually accumulates in a live catalogue:

    boards-api.greenhouse.io resolves perfectly. The slug on the end of it does not exist
    any more, because the employer moved to Ashby eighteen months ago.

The host is fine, DNS is fine, the scraper runs without throwing - and the target returns
zero rows for ever while `target_health` records `empty`, which is indistinguishable from
"this employer has nothing open right now". Microsoft's move to a different vendor sat
undetected for weeks on exactly this (ADR 024).

So this probes the **configured endpoint itself**, one request per target, and sorts the
answers into four buckets:

  * **live**   - returns roles. Nothing to do.
  * **empty**  - answers, but with no roles. Usually genuine; left alone.
  * **gone**   - 404/410/422, or a slug the ATS says it has never heard of. Deprecated.
  * **error**  - timeout, connection reset, throttling. *Inconclusive*, and never acted on.

For a `gone` target it then looks for where the employer went, using the same verified
probing as `probe_employer_boards.py`. Found, and the target is repaired in place; not
found, and it is removed only if it has never produced a job - the rule
`prune_dead_targets.py` already holds, and for the same reason: deleting a source that
works to tidy a list is a far worse outcome than leaving a dead one in.

    python verify_targets.py                        # report
    python verify_targets.py --apply                # repair what moved, drop what is gone
    python verify_targets.py --methods greenhouse_api,lever_api
"""
from __future__ import annotations
from crawl_policy import BOT_UA

import argparse
import json
import os
import random
import re
import shutil
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import psycopg2
from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).parent))
import probe_employer_boards as probe_mod  # noqa: E402

load_dotenv()
DB_DSN = os.getenv("DATABASE_URL", "postgresql://localhost/job_alerts")
TARGETS_FILE = Path(__file__).parent / "targets.json"
UA = (BOT_UA)

# Methods whose scrape_url IS a JSON endpoint returning a list of roles. These are the
# ones a single request can decide.
JSON_METHODS = {
    "greenhouse_api": ("jobs",),
    "lever_api": None,                    # bare list
    "ashby_api": ("jobs", "jobPostings"),
    "smartrecruiters_api": ("content",),
    "workable_api": ("results", "jobs"),
}
# Aggregators and multi-query sources build their own URLs and cannot be judged by their
# configured scrape_url, which is a human-facing page.
SKIP_METHODS = {
    "unstop_api", "linkedin_jobs_api", "reddit_api", "hn_hiring_api", "remoteok_api",
    "remotive_api", "weworkremotely_api", "arbeitnow_api", "github_api", "naukri_api",
    "speedyapply_api", "google_api", "microsoft_api",
}


def _get(url, timeout=25, cap=None):
    """`cap` truncates the body - only ever safe for HTML, where we look for a marker.

    Never truncate a JSON response. A Greenhouse board fetched with content=true carries
    every job description and runs to megabytes; cutting it at 400KB yields a fragment
    that json.loads rejects, and the target reads as broken. That misreported 402 healthy
    boards as errors on the first run of this script, which would have been an excellent
    way to delete half the catalogue.
    """
    req = urllib.request.Request(url, headers={"User-Agent": UA,
                                               "Accept": "application/json, text/html"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, (r.read(cap) if cap else r.read())


def check_json(target):
    url = target.get("scrape_url") or ""
    keys = JSON_METHODS[target["scrape_method"]]
    try:
        status, raw = _get(url)
    except urllib.error.HTTPError as e:
        # 404/410 are the ATS saying this board does not exist. 422 is Workday-speak for
        # the same. Everything else (403, 429, 5xx) is throttling or a bad day.
        return ("gone", f"HTTP {e.code}") if e.code in (404, 410, 422) else ("error", f"HTTP {e.code}")
    except Exception as e:
        return "error", type(e).__name__
    try:
        data = json.loads(raw.decode("utf-8", "replace"))
    except Exception:
        return "error", "not json"
    if keys is None:
        n = len(data) if isinstance(data, list) else 0
    else:
        n = 0
        for k in keys:
            v = data.get(k) if isinstance(data, dict) else None
            if isinstance(v, list):
                n = len(v)
                break
    return ("live", n) if n else ("empty", 0)


# A Workday board has two URLs: the one a person visits and the one the API answers on.
# 25 targets were configured with the first, which the scraper cannot read at all - they
# have produced nothing for as long as they have existed while reporting a clean run,
# which is precisely the silent-zero failure target_health was built to surface.
# The mapping is exact, so repairing it is a transformation rather than a guess:
#   https://adobe.wd5.myworkdayjobs.com/en-US/external_experience
#   -> https://adobe.wd5.myworkdayjobs.com/wday/cxs/adobe/external_experience/jobs
_WD_HUMAN_RE = re.compile(
    r"^https?://(?P<tenant>[a-z0-9-]+)\.(?P<dc>wd\d+)\.myworkdayjobs\.com/"
    r"(?:[a-z]{2}-[A-Z]{2}/)?(?P<site>[A-Za-z0-9_-]+)/?$", re.I)


def m_site(url: str) -> str:
    m = _WD_HUMAN_RE.match((url or "").strip())
    return m.group("site") if m else "?"


def cxs_url_from_human(url: str):
    """The CXS endpoint for a human-facing Workday URL, or None if it isn't one."""
    m = _WD_HUMAN_RE.match((url or "").strip())
    if not m:
        return None
    t, dc, site = m.group("tenant"), m.group("dc"), m.group("site")
    return f"https://{t}.{dc}.myworkdayjobs.com/wday/cxs/{t}/{site}/jobs"


def check_workday(target):
    """Workday's CXS endpoint distinguishes its failure modes, which is what makes this
    decidable: 404 means the datacentre knows the tenant but not the site, 422 means the
    tenant or datacentre is wrong. Either way the configured URL is deprecated."""
    url = target.get("scrape_url") or ""
    if "/wday/cxs/" not in url:
        # It may just be the human-facing form of a perfectly good board.
        fixed = cxs_url_from_human(url)
        if not fixed:
            # scrape_method says Workday but the URL is not a Workday board at all -
            # the employer migrated off it. There is no Workday scraper that can read
            # this, so it is a silent zero every run. The page may still be a real
            # careers page, so hand it to the generic Playwright path rather than
            # deleting an employer we might still be able to read.
            return "mismethod", url
        state, _detail = check_workday(dict(target, scrape_url=fixed))
        if state == "live":
            return "malformed", fixed
        # The transform is exact, so a 404/422 on the derived endpoint is the board
        # itself being gone, not a URL we guessed wrong. Reporting it as "error" left
        # these targets out of the removal path entirely - they stayed configured,
        # reported clean runs, and produced nothing.
        if state == "gone":
            return "gone", f"site {m_site(url)} no longer exists"
        return "error", f"not a cxs url ({state})"
    body = json.dumps({"searchText": "", "limit": 20, "offset": 0,
                       "appliedFacets": {}}).encode()
    req = urllib.request.Request(url, data=body, headers={
        "User-Agent": UA, "Content-Type": "application/json",
        "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            d = json.loads(r.read().decode("utf-8", "replace"))
        n = len(d.get("jobPostings") or [])
        return ("live", n) if n else ("empty", 0)
    except urllib.error.HTTPError as e:
        return ("gone", f"HTTP {e.code}") if e.code in (404, 410, 422) else ("error", f"HTTP {e.code}")
    except Exception as e:
        return "error", type(e).__name__


def check_html(target):
    """For the HTML-rendered sources, only a hard 404/410 is evidence. A page that loads
    but shows nothing is not proof - it may be JS-rendered, which is the whole reason
    those targets use Playwright rather than a fetch."""
    url = target.get("scrape_url") or target.get("careers_url") or ""
    if not url.startswith("http"):
        return "error", "no url"
    try:
        status, raw = _get(url, cap=400_000)
    except urllib.error.HTTPError as e:
        return ("gone", f"HTTP {e.code}") if e.code in (404, 410) else ("error", f"HTTP {e.code}")
    except Exception as e:
        return "error", type(e).__name__
    return "unknown", status


def check(target):
    m = target.get("scrape_method") or ""
    if m in SKIP_METHODS:
        return "skipped", m
    if m in JSON_METHODS:
        return check_json(target)
    if m == "workday_api":
        return check_workday(target)
    return check_html(target)


# A local dev database answers "has this target ever produced a job" for a handful of
# targets and "no" for everything else, which turns every 404 into a removal. Measured:
# the dev DB here held 8,899 rows across 122 targets against production's 335,303 across
# ~1,900 - pointing this tool at it marked 122 live employers removable in one run.
# `prune_dead_targets.py` already refuses to run below this bar for the same reason; the
# rule belongs to anything that decides deletions on "has it ever produced".
MIN_PROVEN_TARGETS = 500


def load_job_counts():
    """How many rows each target has ever produced. A target that has produced any is
    never removed, whatever a probe says today.

    Returns None - meaning *nothing is removable* - if the counts cannot be read or the
    database does not look like production. Failing closed is the whole point: a wrong
    answer here deletes employers that are working."""
    try:
        with psycopg2.connect(DB_DSN, connect_timeout=10) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT target_id, COUNT(*) FROM jobs GROUP BY 1;")
                counts = dict(cur.fetchall())
    except Exception as e:
        print(f"  (could not read job counts: {e}; nothing will be removed)")
        return None
    if len(counts) < MIN_PROVEN_TARGETS:
        print(f"  (DATABASE_URL knows only {len(counts)} producing targets, under the "
              f"{MIN_PROVEN_TARGETS} this expects of production - that reads as "
              f"'never produced' for almost every target, so nothing will be removed.\n"
              f"   Point DATABASE_URL at the real database, or run this inside the "
              f"edge-node container.)")
        return None
    return counts


def probe_within(fn, items: list, workers: int, minutes: float = 0):
    """(item, fn(item)) for every item, or for as many as fit in `minutes`, in a random order then,
    so a job that never reaches the end of the catalogue covers a different part each time."""
    items = list(items)
    if minutes:
        random.shuffle(items)
    stop = time.monotonic() + minutes * 60 if minutes else float("inf")
    step = max(1, workers) * 4
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for i in range(0, len(items), step):
            if time.monotonic() >= stop:
                print(f"time is up: {i} of {len(items)} probed, the rest left for the next run")
                return
            chunk = items[i:i + step]
            yield from zip(chunk, pool.map(fn, chunk))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--apply", action="store_true",
                    help="repair targets that moved, remove ones that are gone")
    ap.add_argument("--methods", default="", help="only these scrape_methods")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--minutes", type=float, default=0, help="stop probing after this long and apply what was found")
    ap.add_argument("--no-migrate", action="store_true",
                    help="skip looking for where a dead target moved to")
    args = ap.parse_args()

    targets = json.loads(TARGETS_FILE.read_text(encoding="utf-8"))
    wanted = {m.strip() for m in args.methods.split(",") if m.strip()}
    todo = [t for t in targets if not wanted or t.get("scrape_method") in wanted]
    if args.limit:
        todo = todo[:args.limit]
    print(f"probing {len(todo)} configured endpoints ({args.workers} workers)")

    results = {}
    for t, res in probe_within(check, todo, args.workers, args.minutes):
        results[t["id"]] = res

    buckets = {}
    for tid, (state, detail) in results.items():
        buckets.setdefault(state, []).append((tid, detail))
    print()
    for state in ("live", "empty", "malformed", "mismethod", "gone", "error",
                  "unknown", "skipped"):
        if state in buckets:
            print("  %-9s %5d" % (state, len(buckets[state])))
    # Why the errors happened matters: a wall of 403/429 means we are being throttled and
    # the run proves nothing, whereas timeouts point at genuinely slow or dead hosts.
    # Reporting a throttled probe as a broken target is how a working source gets deleted.
    if buckets.get("error"):
        from collections import Counter
        kinds = Counter(d for _tid, d in buckets["error"])
        print("     error breakdown: %s" % dict(kinds.most_common(6)))

    by_id = {t["id"]: t for t in targets}
    malformed = dict(buckets.get("malformed", []))
    if malformed:
        print(f"\n=== {len(malformed)} Workday targets pointed at the human-facing URL ===")
        print("    never readable by the scraper; the CXS mapping is exact, so repairing")
        print("    these is a transformation rather than a guess")
        for tid, fixed in list(malformed.items())[:20]:
            print("   %-30s -> %s" % (tid[:30], fixed[:74]))

    mismethod = [tid for tid, _ in buckets.get("mismethod", [])]
    if mismethod:
        print(f"\n=== {len(mismethod)} targets whose scrape_method does not match their URL ===")
        print("    configured for an ATS API the URL is not on, so no scraper can read them -")
        print("    a silent zero every run. Handed to the generic Playwright path, which can")
        print("    at least read a page; never deleted, since it is usually a real careers site.")
        for tid in mismethod[:20]:
            print("   %-30s %s" % (tid[:30], (by_id[tid].get("scrape_url") or "")[:74]))

    gone = [tid for tid, _ in buckets.get("gone", [])]
    if not gone and not malformed and not mismethod:
        print("\nnothing deprecated, malformed or mis-configured")
        return 0

    print(f"\n=== {len(gone)} deprecated endpoints ===")
    for tid in gone[:25]:
        t = by_id[tid]
        print("   %-34s %-20s %s"
              % (tid[:34], t.get("scrape_method"), dict(results)[tid][1]))

    # Where did they go? Same verified probing as probe_employer_boards - a board is only
    # accepted if it answers *and* returns roles.
    migrated = {}
    if not args.no_migrate:
        print(f"\nlooking for where {len(gone)} employers moved to...")
        with ThreadPoolExecutor(max_workers=max(2, args.workers // 2)) as pool:
            for tid, found in zip(gone, pool.map(probe_mod.probe, gone)):
                if found:
                    migrated[tid] = found
                    print("   %-30s -> %-20s %s (%d roles)"
                          % (tid[:30], found["kind"], found["slug"], found["roles"]))

    counts = load_job_counts()
    removable = []
    if counts is not None:
        removable = [tid for tid in gone
                     if tid not in migrated and counts.get(tid, 0) == 0]
    kept = [tid for tid in gone if tid not in migrated and tid not in removable]

    print(f"\n  migrated (repairable)      : {len(migrated)}")
    print(f"  gone and never produced    : {len(removable)}  (removable)")
    print(f"  gone but produced before   : {len(kept)}  (kept - a source that worked is "
          f"never deleted on one probe)")

    if not args.apply:
        print("\ndry run - pass --apply to write")
        return 0

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    backup = TARGETS_FILE.with_suffix(f".json.bak-verify-{stamp}")
    shutil.copy2(TARGETS_FILE, backup)

    for tid in mismethod:
        t = by_id[tid]
        t["scrape_method"] = "playwright_html"
        t["repaired_from"] = t.get("repaired_from") or "verify_targets:mismethod"
    for tid, fixed in malformed.items():
        t = by_id[tid]
        t["scrape_url"] = fixed
        t["repaired_from"] = t.get("repaired_from") or "verify_targets:workday-cxs"
    for tid, found in migrated.items():
        t = by_id[tid]
        t["scrape_method"] = found["kind"]
        t["scrape_url"] = found["scrape"]
        t["ats"] = found["kind"].replace("_api", "")
        t["repaired_from"] = t.get("repaired_from") or "verify_targets"
    out = [t for t in targets if t["id"] not in set(removable)]
    TARGETS_FILE.write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"\nbackup: {backup}")
    print(f"repaired {len(migrated)} migrated + {len(malformed)} malformed + "
          f"{len(mismethod)} mis-configured, removed {len(removable)}; "
          f"{len(out)} targets remain")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
