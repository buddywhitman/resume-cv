#!/usr/bin/env python3
"""Can a career site be read with custom_site? Read-only probe, respectful.

    python scripts/coverage/probe_custom_site.py candidates.json out.json [--workers 6]
candidates.json: [{"name", "careers_url"}]. For each site: robots.txt must allow us; the Sitemap lines
(or /sitemap.xml) are read (children one level); URLs whose path looks like a posting
(/job/, /jobs/<id>, /position, /opening, /vacanc, /career/<slug>) are grouped by path prefix; two sampled
detail pages must carry schema.org JobPosting JSON-LD. Only then is a `custom_site` config proposed.
No JS rendering, no bypass: a site that answers 403/429/challenge is reported `blocked` and left alone.
"""
from __future__ import annotations

import argparse
import asyncio
import collections
import json
import re
import sys
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))
import httpx  # noqa: E402

import custom_site as cs  # noqa: E402
from crawl_policy import BOT_UA, is_allowed  # noqa: E402

POSTING = re.compile(r"/(jobs?|positions?|openings?|vacanc\w*|careers?|requisitions?|job-detail|jobdetail)/[^/?#]*\d[^/?#]*|/(jobs?|positions?|openings?)/[a-z0-9-]{8,}", re.I)


async def probe(client, cand):
    home = cand["careers_url"]
    p = urllib.parse.urlsplit(home)
    base = f"{p.scheme}://{p.hostname}"
    site = {"url": home, "hosts": [p.hostname, "www." + p.hostname.removeprefix("www.")]}
    out = {"name": cand["name"], "careers_url": home}
    if not is_allowed(base + "/") or not is_allowed(home):
        return {**out, "verdict": "robots-disallowed"}
    try:
        _, robots, _ = await cs.polite_get(client, base + "/robots.txt", site=site)
        maps = re.findall(r"(?im)^\s*sitemap:\s*(\S+)", robots or "") or [base + "/sitemap.xml"]
    except cs.SiteBlocked:
        return {**out, "verdict": "blocked"}
    except Exception:
        maps = [base + "/sitemap.xml"]
    urls, queue, seen = [], list(maps[:3]), set()
    try:
        while queue and len(seen) < 6:
            sm = queue.pop(0)
            if sm in seen or not cs.same_site(sm, site):
                continue
            seen.add(sm)
            try:
                _, text, _ = await cs.polite_get(client, sm, site=site)
            except cs.SiteBlocked:
                raise
            except Exception:
                continue
            u, kids = cs.parse_sitemap(text or "")
            urls += [x for x, _ in u if cs.same_site(x, site)]
            queue += [k for k in kids if re.search(r"job|career|position|opening|vacanc", k, re.I)] or kids[:2]
    except cs.SiteBlocked:
        return {**out, "verdict": "blocked"}
    posts = [u for u in urls if POSTING.search(urllib.parse.urlsplit(u).path)]
    if not posts:
        return {**out, "verdict": "no-posting-urls-in-sitemap", "sitemap_urls": len(urls)}
    def head(u):   # path up to and including the posting keyword: /en/job/ , /careers/job-detail/
        m = re.match(r"(.*?/(?:jobs?|positions?|openings?|vacanc\w*|requisitions?|job-detail|jobdetail)/)", urllib.parse.urlsplit(u).path, re.I)
        return m.group(1) if m else re.sub(r"[^/]+$", "", urllib.parse.urlsplit(u).path)
    prefix = collections.Counter(head(u) for u in posts).most_common(1)[0][0]
    group = [u for u in posts if urllib.parse.urlsplit(u).path.startswith(prefix)]
    hits = 0
    for u in group[:2]:
        if not is_allowed(u):
            continue
        try:
            _, html, _ = await cs.polite_get(client, u, accept="text/html", site=site)
        except cs.SiteBlocked:
            return {**out, "verdict": "blocked"}
        except Exception:
            continue
        hits += bool(cs.detail_records(html or "", u))
    if not hits:
        return {**out, "verdict": "no-jobposting-jsonld", "posting_urls": len(group)}
    sm_url = next((m for m in maps if cs.same_site(m, site)), maps[0])
    return {**out, "verdict": "ok", "posting_urls": len(group), "json_ld_samples": f"{hits}/2",
            "site": {"kind": "sitemap", "url": sm_url, "job_url": "^" + re.escape(base + prefix),
                     "max_details": 100}}


async def main_async(cands, workers):
    sem = asyncio.Semaphore(workers)
    async with httpx.AsyncClient(headers={"User-Agent": BOT_UA}, follow_redirects=False, timeout=20,
                                 trust_env=False) as client:
        async def one(c):
            async with sem:
                try:
                    return await probe(client, c)
                except Exception as e:
                    return {"name": c["name"], "careers_url": c["careers_url"], "verdict": f"error: {type(e).__name__}"}
        return await asyncio.gather(*(one(c) for c in cands))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("candidates")
    ap.add_argument("out")
    ap.add_argument("--workers", type=int, default=6)
    a = ap.parse_args()
    res = asyncio.run(main_async(json.loads(Path(a.candidates).read_text(encoding="utf-8")), a.workers))
    Path(a.out).write_text(json.dumps(res, indent=2, ensure_ascii=False), encoding="utf-8")
    print(collections.Counter(r["verdict"] for r in res))
    return 0


if __name__ == "__main__":
    sys.exit(main())
