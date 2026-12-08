#!/usr/bin/env python3
"""Write verified board resolutions into targets.json as TEXT edits.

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

SCRAPER = Path(__file__).resolve().parent.parent.parent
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
                _, text, _ = await custom_site.polite_get(c, url, site={"url": url})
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
    cls = {"peoplestrong_api": "PeopleStrongScraper", "oracle_api": "OracleCloudHCMScraper",
           "phenom_api": "PhenomPeopleScraper", "recruitee_api": "RecruiteeScraper",
           "keka_api": "KekaScraper", "darwinbox_api": "DarwinboxScraper"}.get(m)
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


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("resolved")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--trust-verified-roles", action="store_true",
                    help="when this machine is throttled (Workday 429), accept an entry carrying `verified_roles` > 0 "
                         "that was proven from another host (edge node) today")
    a = ap.parse_args()
    items = json.loads(Path(a.resolved).read_text(encoding="utf-8"))
    raw = TARGETS.read_bytes().decode("utf-8")
    nl = "\r\n" if "\r\n" in raw else "\n"
    done = 0
    for e in items:
        n = verify(e) or (int(e.get("verified_roles") or 0) if a.trust_verified_roles else 0)
        if n <= 0:
            print(f"SKIP {e['id']}: board did not answer with roles")
            continue
        existing = json.loads(raw)
        cur = next((t for t in existing if t["id"] == e["id"]), None)
        entry = dict(cur or {})
        if cur and cur.get("scrape_method") != e["scrape_method"]:
            entry["repaired_from"] = cur.get("scrape_method")
        entry.update({k: v for k, v in e.items()})
        entry.setdefault("tier", 2)
        entry.setdefault("track", ["software"])
        entry.setdefault("discovered_from", "bangalore_employer_list")
        body = json.dumps(entry, indent=2, ensure_ascii=False)
        body = "\n".join("  " + ln for ln in body.split("\n")).replace("\n", nl)
        span = block_span(raw, e["id"]) if cur else None
        print(f"{'REPLACE' if cur else 'ADD    '} {e['id']:<28} {e['scrape_method']:<16} {n} roles")
        if not a.apply:
            continue
        if cur:
            s, t = span
            raw = raw[:s] + body + raw[t:]
        else:
            k = raw.rstrip().rfind("]")
            head = raw[:k].rstrip()
            raw = head + "," + nl + body + nl + "]" + nl
        json.loads(raw)
        done += 1
    if a.apply and done:
        TARGETS.write_bytes(raw.encode("utf-8"))
    print(f"{done} written" if a.apply else "dry run")
    return 0


if __name__ == "__main__":
    sys.exit(main())
