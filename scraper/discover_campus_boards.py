#!/usr/bin/env python3
"""Find the *separate* student / early-careers boards employers run alongside their main
careers site, and add them as their own verified targets.

Why this is its own pass
------------------------
Several large employers do not list campus roles on the board we scrape at all. Goldman
Sachs runs higher.gs.com/campus; JPMorgan has /careers/students-and-graduates; Jane
Street's internships live under /join-jane-street/internships. Their main search returns
nothing for those roles, so no amount of title parsing or description fetching recovers
them - the posting was never fetched. That is a coverage hole aimed squarely at this
platform's core audience.

Method: for every configured target, probe a short list of campus paths on hosts we
*already know are real* (the target's own careers host and its ATS slug), and keep only
the ones that answer with actual roles. Verification is the whole point - `targets.json`
is full of invented entries precisely because nobody checked (ADR 015), and a campus board
is exactly the kind of plausible-looking URL that is easy to guess and wrong.

Not on the 8-hour cron: this makes a network call per candidate. Run it after a prune, the
same way discover_targets.py is run.

    python discover_campus_boards.py                 # report only (default)
    python discover_campus_boards.py --apply         # write verified boards to targets.json
    python discover_campus_boards.py --limit 200     # probe only the first N targets
"""
from __future__ import annotations
from crawl_policy import BOT_UA

import argparse
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import taxonomy
from verify_targets import probe_within

TARGETS_FILE = Path(__file__).parent / "targets.json"
UA = (BOT_UA)

# Paths worth probing on an employer's own careers host, ordered by how often they are the
# real one. Kept short on purpose: this is one request each against thousands of targets,
# and a long tail of rare spellings costs far more than the boards it would find.
CAMPUS_PATHS = [
    "/campus", "/students", "/early-careers", "/earlycareers", "/university",
    "/students-and-graduates", "/graduates", "/campus-hiring", "/internships",
    "/careers/students", "/careers/campus", "/careers/early-careers",
    "/careers/university", "/careers/internships",
]

# Subdomains employers put campus boards on. `higher.` is Goldman's.
CAMPUS_HOSTS = ["higher", "campus", "students", "university"]

# A page is only a campus board if it both answers and looks like a job listing. Two
# independent signals so a marketing landing page ("Learn about our internships!") does
# not get added as a scrape target that will return zero rows for ever.
_JOB_MARKUP = re.compile(
    r"greenhouse\.io|lever\.co|ashbyhq|myworkdayjobs|smartrecruiters|icims|"
    r"workable|eightfold|phenompeople|successfactors|"
    r"data-job-id|job-card|job-tile|job-listing|jobs?-results|/job/|/jobs/",
    re.I)
_ROLE_WORDS = re.compile(
    r"\b(intern(ship)?|graduate|analyst|engineer|associate|trainee|programme|program)\b",
    re.I)
MIN_ROLE_MENTIONS = 4


def fetch(url: str, timeout: int = 20) -> tuple[int, str, str]:
    """(status, final_url, body). Never raises - an unreachable probe is just a miss."""
    req = urllib.request.Request(url, headers={
        "User-Agent": UA,
        "Accept": "text/html,application/xhtml+xml,application/json",
    })
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read(400_000).decode("utf-8", "replace")
            return r.status, r.geturl(), body
    except urllib.error.HTTPError as e:
        return e.code, url, ""
    except Exception:
        return 0, url, ""


def looks_like_a_campus_board(url: str, body: str) -> bool:
    """Both an ATS/job-markup signal and enough role words to be a listing, not a pitch."""
    if not body or not _JOB_MARKUP.search(body):
        return False
    return len(_ROLE_WORDS.findall(body)) >= MIN_ROLE_MENTIONS


def candidates_for(target: dict) -> list[str]:
    """Campus URLs worth probing for one target, derived only from hosts it already names.

    Never invents a hostname. `targets.json` earned its 3,335 dead hostnames by guessing
    `https://www.<id>.com/careers`; the same mistake in campus clothing would be no better.
    """
    base = target.get("careers_url") or target.get("scrape_url") or ""
    if not base.startswith("http"):
        return []
    try:
        parts = urllib.parse.urlsplit(base)
    except ValueError:
        return []
    host, scheme = parts.netloc, parts.scheme or "https"
    if not host:
        return []

    out = []
    for path in CAMPUS_PATHS:
        out.append(f"{scheme}://{host}{path}")
    # Campus subdomains, on the registrable part of the same host - higher.gs.com from
    # gs.com, not from some hostname we made up.
    bare = host[4:] if host.startswith("www.") else host
    root = ".".join(bare.split(".")[-2:]) if bare.count(".") >= 1 else bare
    for sub in CAMPUS_HOSTS:
        out.append(f"{scheme}://{sub}.{root}/campus")
        out.append(f"{scheme}://{sub}.{root}/")
    # Dedup while preserving probe order.
    seen, uniq = set(), []
    for u in out:
        if u not in seen:
            seen.add(u)
            uniq.append(u)
    return uniq


def probe_target(target: dict) -> dict | None:
    """The first campus URL for this target that verifiably lists roles, or None."""
    for url in candidates_for(target):
        status, final_url, body = fetch(url)
        if status != 200:
            continue
        # A redirect straight back to the generic careers page is not a campus board -
        # this is the same "a 200 is not proof" rule target_resolver already enforces
        # (next.com/careers 200s by redirecting to apple.com).
        if not taxonomy.is_campus_url(final_url):
            continue
        if looks_like_a_campus_board(final_url, body):
            return {
                "id": f"{target['id']}-campus",
                "name": f"{target.get('name', target['id'])} (Campus)",
                "tier": target.get("tier", 2),
                "track": target.get("track", ["software"]),
                "ats": "custom",
                "careers_url": final_url,
                "scrape_url": final_url,
                "scrape_method": "playwright_html",
                "is_campus_board": True,
                "discovered_from": target["id"],
            }
    return None


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--apply", action="store_true",
                    help="write verified campus boards into targets.json")
    ap.add_argument("--limit", type=int, default=0,
                    help="probe only the first N targets (0 = all)")
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--minutes", type=float, default=0, help="stop probing after this long and write what was found")
    args = ap.parse_args()

    targets = json.loads(TARGETS_FILE.read_text(encoding="utf-8"))
    have = {t["id"] for t in targets}
    # Skip targets that already have a campus sibling, and campus boards themselves.
    todo = [t for t in targets
            if not t.get("is_campus_board") and f"{t['id']}-campus" not in have]
    if args.limit:
        todo = todo[:args.limit]

    print(f"probing {len(todo)} targets for a separate campus board "
          f"({len(CAMPUS_PATHS) + 2 * len(CAMPUS_HOSTS)} candidates each, "
          f"{args.workers} workers)")

    found = []
    for i, (_target, result) in enumerate(probe_within(probe_target, todo, args.workers, args.minutes), 1):
        if result:
            found.append(result)
            print(f"  + {result['id']:<40} {result['scrape_url']}")
        if i % 100 == 0:
            print(f"  ... {i}/{len(todo)} probed, {len(found)} found")

    print(f"\n{len(found)} verified campus boards")
    if not found:
        return 0
    if not args.apply:
        print("dry run - pass --apply to write them into targets.json")
        return 0

    targets.extend(found)
    TARGETS_FILE.write_text(json.dumps(targets, indent=1, ensure_ascii=False),
                            encoding="utf-8")
    print(f"wrote {len(found)} boards -> {TARGETS_FILE}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
