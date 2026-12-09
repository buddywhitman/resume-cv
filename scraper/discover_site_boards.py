"""Seed -> verified ATS board, for niche startups: read the board link off the employer's own page.

A seed is {name, url} from a public directory whose terms allow it (YC's public company list,
accelerator portfolios, Indian startup lists; see docs/ingestion.md "Startup discovery"). Nothing is
guessed: for each seed we fetch its homepage and a few careers-like pages (robots.txt checked, one
request at a time per host, 2 s apart, honest EmployedBot UA, stop on 403/429), collect every link,
and keep one that points at an ATS we read (Greenhouse, Lever, Ashby, Workable, SmartRecruiters via
repair_targets.board_key; Personio, Breezy, BambooHR, Rippling, Gem, Pinpoint via niche_ats). The board
must then answer with live roles. The target name is the seed's own name.

    python discover_site_boards.py seeds.json out.json [--workers 6] [--limit N]
    python scripts/coverage/apply_resolved.py out.json --apply      # text edit, re-verifies each
seeds.json: [{"name": "Acme", "url": "https://acme.com"}, ...]
"""
from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
import time
import urllib.parse
from pathlib import Path

import httpx

import custom_site as cs
import niche_ats
from crawl_policy import BOT_UA, is_allowed
from discover_targets import ATS, configured_boards
from repair_targets import board_key

TARGETS = Path(__file__).parent / "targets.json"
CAREER_HINT = re.compile(r"career|jobs|join[-_ ]?us|hiring|work[-_ ]?with|openings|vacanc", re.I)
HREF = re.compile(r"""(?:href|src|data-src|action)=["']([^"']+)["']""", re.I)
ANY_URL = re.compile(r"""https?://[^\s"'<>\\)]+""", re.I)
GUESS_PATHS = ("/careers", "/jobs", "/careers/", "/company/careers")


def find_board(html: str, base: str):
    """First (vendor, slug) an ATS link in this page names, or None."""
    urls = [urllib.parse.urljoin(base, h) for h in HREF.findall(html)] + ANY_URL.findall(html)
    for u in urls:
        d = niche_ats.detect_vendor(u)
        if d:
            return "niche_ats", d
        k = board_key(u)
        if k and k[0] != "workday_api":
            return k[0], (k[0], k[1])
    return None


def career_links(html: str, base: str) -> list[str]:
    host = urllib.parse.urlsplit(base).hostname
    out = []
    for h in HREF.findall(html):
        u = urllib.parse.urljoin(base, h).split("#")[0]
        if urllib.parse.urlsplit(u).hostname == host and CAREER_HINT.search(urllib.parse.urlsplit(u).path):
            out.append(u)
    return list(dict.fromkeys(out))[:3]


def entry(seed: dict, kind: str, found) -> dict:
    name, home = seed["name"], seed["url"]
    tid = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    if kind == "niche_ats":
        vendor, slug = found
        return {"id": tid, "name": name, "ats": vendor, "scrape_method": "niche_ats",
                "board": {"vendor": vendor, "slug": slug}, "scrape_url": niche_ats.feed_url(vendor, slug),
                "careers_url": niche_ats.board_url(vendor, slug), "tier": 3, "track": ["general"],
                "discovered_from": "seed_careers_page"}
    method, slug = found
    spec = ATS[method]
    return {"id": tid, "name": name, "ats": method.split("_")[0], "scrape_method": method,
            "scrape_url": spec["scrape"].format(slug=slug), "careers_url": home, "tier": 3,
            "track": ["general"], "discovered_from": "seed_careers_page"}


def public_host(url: str) -> bool:
    """False for a host that is not a public internet address: loopback, private, link-local, reserved,
    multicast, or an internal-looking name. Every address the name resolves to must be public (an
    internal address among them is enough to refuse). Redirects are never followed here, so checking
    each URL before it is fetched covers the whole read."""
    import ipaddress
    import socket
    host = (urllib.parse.urlsplit(url).hostname or "").rstrip(".").lower()
    if not host or host == "localhost" or host.endswith((".localhost", ".local", ".internal", ".lan", ".home.arpa")):
        return False
    try:
        infos = socket.getaddrinfo(host, None)
    except OSError:
        return False
    return bool(infos) and all(ipaddress.ip_address(i[4][0].split("%")[0]).is_global for i in infos)


async def read_seed(client: httpx.AsyncClient, seed: dict):
    home = seed["url"]
    host = (urllib.parse.urlsplit(home).hostname or "").lower()
    bare = host[4:] if host.startswith("www.") else host
    site = {"url": home, "hosts": [bare, "www." + bare]}   # the apex <-> www redirect is the same site
    pages = [home]
    seen = set()
    while pages and len(seen) < 5:
        u = pages.pop(0)
        if u in seen or not is_allowed(u) or not public_host(u):
            continue
        seen.add(u)
        try:
            _, html, _ = await cs.polite_get(client, u, accept="text/html", site=site)
        except cs.SiteBlocked:
            return None, "blocked"
        except Exception:
            continue
        hit = find_board(html or "", u)
        if hit:
            return hit, "ok"
        if u == home:
            pages += career_links(html or "", u) or [urllib.parse.urljoin(home, p) for p in GUESS_PATHS[:2]]
    return None, "no-board-link"


async def verify(client: httpx.AsyncClient, kind: str, found) -> int:
    """Live roles the board returns now (0 = not proven)."""
    if kind == "niche_ats":
        vendor, slug = found
        url = niche_ats.feed_url(vendor, slug)
        try:
            _, text, _ = await cs.polite_get(client, url, site={"url": url})
        except Exception:
            return 0
        return len(niche_ats.parse(vendor, text or "", slug))
    import probe_employer_boards as P
    return await asyncio.to_thread(P.board_roles, kind, found[1])


async def main_async(seeds, workers):
    keys, _ = configured_boards(json.loads(TARGETS.read_text(encoding="utf-8")))
    existing_niche = {(t["board"]["vendor"], t["board"]["slug"]) for t in json.loads(TARGETS.read_text(encoding="utf-8"))
                      if t.get("board")}
    sem, out, stats = asyncio.Semaphore(workers), [], {}
    async with httpx.AsyncClient(headers={"User-Agent": BOT_UA}, follow_redirects=False, trust_env=False,
                                 timeout=20) as client:
        async def one(seed):
            async with sem:
                try:
                    hit, why = await read_seed(client, seed)
                except Exception:   # a malformed seed URL must not stop the run
                    stats["bad-seed"] = stats.get("bad-seed", 0) + 1
                    return
                if not hit:
                    stats[why] = stats.get(why, 0) + 1
                    return
                kind, found = hit
                if (kind == "niche_ats" and found in existing_niche) or (kind != "niche_ats" and (kind, found[1]) in keys):
                    stats["already-configured"] = stats.get("already-configured", 0) + 1
                    return
                n = await verify(client, kind, found)
                if n <= 0:
                    stats["board-empty-or-dead"] = stats.get("board-empty-or-dead", 0) + 1
                    return
                e = entry(seed, kind, found)
                e["discovered_roles"] = n
                out.append(e)
                stats["verified"] = stats.get("verified", 0) + 1
        async def safe(seed):
            try:
                await one(seed)
            except Exception as e:   # one bad seed (malformed URL, odd page) never stops the run
                stats["error"] = stats.get("error", 0) + 1
        await asyncio.gather(*(safe(s) for s in seeds))
    return out, stats


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("seeds")
    ap.add_argument("out")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()
    seeds = json.loads(Path(a.seeds).read_text(encoding="utf-8"))
    if a.limit:
        seeds = seeds[:a.limit]
    t0 = time.time()
    out, stats = asyncio.run(main_async(seeds, a.workers))
    Path(a.out).write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"{len(seeds)} seeds in {time.time() - t0:.0f}s -> {len(out)} verified boards; {stats}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
