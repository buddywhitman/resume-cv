"""Find Darwinbox career sites (`<slug>.darwinbox.in`) by employer name. Polite and evidenced.

    python scripts/coverage/darwinbox_tenants.py out.json cand.json [cand2.json ...]

Candidate files are the sector_candidates format ({group: [[id, name, url, market], ...]}).
A slug is tried only when its host resolves in DNS (an unknown tenant does not), then ONE POST to the
same JSON endpoint DarwinboxScraper reads, with its headers and the EmployedBot UA, robots checked via
crawl_policy. A hit is kept when the board returns live roles. Hits still need a name check by a
reviewer: the tenant slug is derived from the employer's name, the board itself does not name its owner.
Paced at one request a second.
"""
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "..")); from crawl_policy import BOT_UA  # noqa: E402,E401
import json
import socket
import sys
import time
import urllib.request
from pathlib import Path

from india_ats_tenants import slugs   # same slug rules: full name or id, 5+ chars, never a generic word

GAP = 1.0


def resolves(host: str) -> bool:
    try:
        socket.getaddrinfo(host, 443)
        return True
    except OSError:
        return False


def roles(slug: str):
    import crawl_policy
    origin = f"https://{slug}.darwinbox.in"
    api = f"{origin}/ms/candidateapi/job/alljobs?companyId=main"
    try:
        crawl_policy.check_sync(api)
        req = urllib.request.Request(api, data=json.dumps({"companyId": "main", "page": 1, "sort_option": "new", "limit": 100}).encode(),
                                     headers={"User-Agent": BOT_UA, "Content-Type": "application/json", "Accept": "application/json",
                                              "Origin": origin, "Referer": f"{origin}/ms/candidatev2/main/careers/allJobs"})
        with urllib.request.urlopen(req, timeout=20) as r:
            rows = (json.loads(r.read().decode("utf-8", "replace")) or {}).get("data") or []
    except Exception:
        return 0, ""
    return len(rows), (rows[0].get("title") or "") if rows else ""


def main():
    out, files = sys.argv[1], sys.argv[2:]
    rows = []
    for f in files:
        for group, rs in json.loads(Path(f).read_text(encoding="utf-8")).items():
            if not group.startswith("_"):
                rows += [(tid, name) for tid, name, _u, _m in rs]
    found = []
    for i, (tid, name) in enumerate(rows):
        for slug in slugs(tid, name):
            if not resolves(f"{slug}.darwinbox.in"):
                continue
            time.sleep(GAP)
            n, first = roles(slug)
            if n:
                found.append({"id": tid, "name": name, "slug": slug, "jobs": n, "first_title": first,
                              "scrape_method": "darwinbox_api", "ats": "darwinbox",
                              "scrape_url": f"https://{slug}.darwinbox.in/", "careers_url": f"https://{slug}.darwinbox.in/ms/candidatev2/main/careers/allJobs"})
                print(f"  + {name} -> {slug}.darwinbox.in ({n} jobs, e.g. {first!r})", flush=True)
                break
        if i % 50 == 0:
            print(f"{i}/{len(rows)} checked, {len(found)} found", flush=True)
    Path(out).write_text(json.dumps(found, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"{len(rows)} employers, {len(found)} boards")


if __name__ == "__main__":
    main()
