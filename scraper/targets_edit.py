#!/usr/bin/env python3
"""Write verified board resolutions into targets.json as TEXT edits (shared by scripts/coverage/apply_resolved.py
and coverage_worker.py; lives at the package root so the deployed container has it).

Input: a JSON list of {"id", "name", "scrape_method", "scrape_url", "careers_url", "ats", ...extra}.
Each entry is re-verified here (the board must answer and return roles) before anything is
written. An existing id has only its own block replaced (old keys kept unless overridden,
`repaired_from` records the old method); a new id is appended before the final `]`.
The file is never loaded and re-dumped, so every other entry's bytes (Unicode, mixed line
endings) stay as they were.

    python scripts/coverage/apply_resolved.py resolved.json            # dry run
    python scripts/coverage/apply_resolved.py resolved.json --apply
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

SCRAPER = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRAPER))
TARGETS = SCRAPER / "targets.json"


def verify(e: dict) -> int:
    """Roles the board returns right now; 0 = not proven."""
    import probe_employer_boards as P
    m, url = e["scrape_method"], e["scrape_url"]
    if m == "workday_api":
        mo = re.match(r"https://([^.]+)\.(wd\d+)\.myworkdayjobs\.com/wday/cxs/([^/]+)/([^/]+)/jobs", url)
        return P.workday_roles(mo.group(3), mo.group(2), mo.group(4)) if mo else 0
    if m == "custom_site":   # read two detail pages through the real reader: records prove markup + same-site fetch
        import asyncio, httpx, custom_site
        from crawl_policy import BOT_UA, request_hook
        probe = {"id": "probe-" + e["id"], "name": e["name"], "site": {**e["site"], "max_details": 2}}

        async def go():
            async with httpx.AsyncClient(headers={"User-Agent": BOT_UA}, trust_env=False,
                                         event_hooks={"request": [request_hook]}) as c:
                return len(await custom_site.CustomSiteReader(c).read(probe) or [])
        try:
            return asyncio.run(go())
        finally:
            (custom_site.STATE_DIR / ("probe-" + e["id"] + ".json")).unlink(missing_ok=True)
    if m == "niche_ats":
        import custom_site, niche_ats, asyncio, httpx
        from crawl_policy import BOT_UA
        v, sl = e["board"]["vendor"], e["board"]["slug"]

        async def go():
            async with httpx.AsyncClient(headers={"User-Agent": BOT_UA}, timeout=20, trust_env=False) as c:
                _, text, _ = await custom_site.polite_get(c, url, site={"url": url},
                                                          headers=niche_ats.feed_headers(v, sl))
            return len(niche_ats.parse(v, text or "", sl))
        try:
            return asyncio.run(go())
        except Exception:
            return 0
    kind = {"greenhouse_api": "greenhouse_api", "lever_api": "lever_api", "ashby_api": "ashby_api",
            "smartrecruiters_api": "smartrecruiters_api", "workable_api": "workable_api"}.get(m)
    if kind:
        slug = re.search(r"(?:boards/|postings/|job-board/|companies/|accounts/)([^/?]+)", url).group(1)
        return P.board_roles(kind, slug)
    cls = {"peoplestrong_api": "PeopleStrongScraper", "ripplehire_api": "RippleHireScraper", "successfactors_api": "SuccessFactorsScraper", "oracle_api": "OracleCloudHCMScraper",
           "phenom_api": "PhenomPeopleScraper", "recruitee_api": "RecruiteeScraper",
           "keka_api": "KekaScraper", "darwinbox_api": "DarwinboxScraper", "avature_api": "AvatureScraper"}.get(m)
    if cls:   # read the board with the production scraper itself, through the polite client
        import asyncio, httpx, scraper, crawl_policy

        async def go():
            async with httpx.AsyncClient(headers={"User-Agent": crawl_policy.BOT_UA}, follow_redirects=True, trust_env=False,
                                         event_hooks={"request": [crawl_policy.request_hook]}) as c:
                return len(await getattr(scraper, cls)(c).scrape(dict(e)) or [])
        try:
            return asyncio.run(go())
        except Exception:
            return 0
    return 0


def block_span(text: str, tid: str):
    m = re.search(r'^(\s*)\{\r?\n\s*"id": "%s",?\r?\n' % re.escape(tid), text, re.M) or \
        re.search(r'^(\s*)\{\r?\n(?:\s*"[a-z_]+": [^\n]*\r?\n)*?\s*"id": "%s",?\r?\n' % re.escape(tid), text, re.M)
    if not m:
        return None
    indent = m.group(1)
    end = re.compile(r'^%s\}' % re.escape(indent), re.M).search(text, m.end())
    return m.start(), end.end()


def remove_items(ids, targets_path=None) -> list:
    """Take entries out of targets.json as a TEXT edit, so every other line stays as it is. Returns the ids removed."""
    path = Path(targets_path) if targets_path else TARGETS
    raw, gone = path.read_bytes().decode("utf-8"), []
    for tid in ids:
        span = block_span(raw, tid)
        if not span:
            continue
        s0, t0 = span
        if raw[t0:t0 + 1] == ",":
            t0 += 1
        else:                                       # the last entry: the one before it loses its comma
            s0 = len(raw[:s0].rstrip().rstrip(","))
        raw = raw[:s0].rstrip(" \t") + raw[t0:].lstrip("\r\n") if raw[:s0].endswith("\n") else raw[:s0] + raw[t0:]
        gone.append(tid)
    json.loads(raw)
    if gone:
        path.write_bytes(raw.encode("utf-8"))
    return gone


def apply_items(items, apply: bool = False, targets_path=None, default_source="bangalore_employer_list", log=print) -> dict:
    """Re-verify each resolved board and write it as a TEXT edit. Returns {id: roles} for the ones written
    (or that would be, on a dry run). Shared by the CLI below and coverage_worker.py."""
    path = Path(targets_path) if targets_path else TARGETS
    raw = path.read_bytes().decode("utf-8")
    nl = "\r\n" if "\r\n" in raw else "\n"
    done = {}
    for e in items:
        n = verify(e)
        if n <= 0:
            log(f"SKIP {e['id']}: board did not answer with roles")
            continue
        existing = json.loads(raw)
        cur = next((t for t in existing if t["id"] == e["id"]), None)
        entry = dict(cur or {})
        if cur and cur.get("scrape_method") != e["scrape_method"]:
            entry["repaired_from"] = cur.get("scrape_method")
        entry.update({k: v for k, v in e.items()})
        entry.setdefault("tier", 2)
        entry.setdefault("track", ["software"])
        entry.setdefault("discovered_from", default_source)
        body = json.dumps(entry, indent=2, ensure_ascii=False)
        body = "\n".join("  " + ln for ln in body.split("\n")).replace("\n", nl)
        span = block_span(raw, e["id"]) if cur else None
        log(f"{'REPLACE' if cur else 'ADD    '} {e['id']:<28} {e['scrape_method']:<16} {n} roles")
        done[e["id"]] = n
        if not apply:
            continue
        if cur:
            s0, t0 = span
            raw = raw[:s0] + body + raw[t0:]
        else:
            k = raw.rstrip().rfind("]")
            head = raw[:k].rstrip()
            raw = head + "," + nl + body + nl + "]" + nl
        json.loads(raw)
    if apply and done:
        path.write_bytes(raw.encode("utf-8"))
    return done
