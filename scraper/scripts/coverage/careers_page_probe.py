"""Which employers' own careers pages list readable jobs, when no ATS board was found.

    python scripts/coverage/careers_page_probe.py candidates.json out.json [--workers 3]

`candidates.json` is the sector_candidates format ({sector: [[id, name, url, market], ...]});
`url` may be a careers page or just the homepage. Each page is loaded in an ordinary headless
Chromium. If it lists no jobs, the employer's own "Careers"/"Jobs" link is followed (two hops
at most, same site or a known ATS host). Jobs are read the two ways the production
`playwright_html` scraper reads them: schema.org JobPosting markup, and links whose text names
a role (`is_probably_a_job_title`) and whose URL names a posting (`looks_like_a_job_url`).

Nothing is guessed. A candidate is reported `ok` only with at least MIN_JOBS distinct real
titles on the employer's page; `out.json` records the page the jobs were found on, so the
target scrapes that page and not the homepage. Pages that answer with a bot challenge are
reported `blocked` and left alone.
"""
import os as _os, sys as _sys; _sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "..")); from crawl_policy import BOT_UA  # noqa: E402,E401
import asyncio
import json
import re
import sys
import urllib.parse
from pathlib import Path

SCRAPER = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SCRAPER))

from scraper import (_ATS_HOST_RE, is_probably_a_job_title, is_valid_job_url,  # noqa: E402
                     looks_like_a_job_url)

UA = (BOT_UA)
MIN_JOBS = 2
CAREERS_LINK_RE = re.compile(
    r"\b(careers?|jobs?|job openings?|current openings|openings|vacanc(y|ies)|join us|"
    r"join our team|work with us|we'?re hiring|opportunities)\b", re.I)
FEED_URL_RE = re.compile(r"job|vacanc|opening|requisition|posting|career|position", re.I)
ANALYTICS_RE = re.compile(r"google|doubleclick|facebook|hotjar|clarity|analytics|gtm|"
                          r"segment|mixpanel|hubspot|linkedin|twitter|tiktok|bing", re.I)
BLOCK_RE = re.compile(r"sorry, you have been blocked|checking your browser|verify you are "
                      r"human|access denied|attention required", re.I)

READ_PAGE = """() => {
  const ld = [];
  for (const s of document.querySelectorAll('script[type="application/ld+json"]')) {
    try { ld.push(JSON.parse(s.textContent)); } catch (e) {}
  }
  const anchors = Array.from(document.querySelectorAll('a[href]')).map(a => ({
    text: (a.innerText || '').trim(), href: a.href}));
  return {ld, anchors, frames: Array.from(document.querySelectorAll('iframe[src]')).map(f => f.src),
          text: (document.body ? document.body.innerText : '').slice(0, 4000)};
}"""


def job_postings(ld):
    """Every schema.org JobPosting in a page's ld+json, however nested (@graph, ItemList)."""
    out, stack = [], list(ld)
    while stack:
        node = stack.pop()
        if isinstance(node, list):
            stack.extend(node)
        elif isinstance(node, dict):
            t = node.get("@type")
            if t == "JobPosting" or (isinstance(t, list) and "JobPosting" in t):
                out.append(node)
            for k in ("@graph", "itemListElement", "item", "mainEntity"):
                if k in node:
                    stack.append(node[k])
    return out


def read_jobs(page_data, page_url):
    """(titles, kind) found on one page: JobPosting markup first, else role-named job links."""
    titles = {}
    for jp in job_postings(page_data.get("ld") or []):
        title = " ".join(str(jp.get("title") or "").split())
        if title and is_probably_a_job_title(title, jp.get("url") or page_url):
            titles.setdefault(title.lower(), title)
    if titles:
        return titles, "jsonld"
    for a in page_data.get("anchors") or []:
        text, href = " ".join(a.get("text", "").split()), a.get("href", "")
        if 5 <= len(text) <= 120 and looks_like_a_job_url(href) and is_valid_job_url(href) \
                and is_probably_a_job_title(text, href):
            titles.setdefault(text.lower(), text)
    return titles, "anchors" if titles else ""


def same_site(a, b):
    ha, hb = urllib.parse.urlparse(a).netloc.lower(), urllib.parse.urlparse(b).netloc.lower()
    base = lambda h: ".".join(h.split(".")[-3:] if h.endswith((".co.in", ".co.uk")) else h.split(".")[-2:])
    return base(ha) == base(hb)


def careers_links(page_data, page_url):
    seen, out = set(), []
    for a in page_data.get("anchors") or []:
        href, text = a.get("href", ""), a.get("text", "")
        if not href.startswith("http") or href in seen:
            continue
        if not (same_site(href, page_url) or _ATS_HOST_RE.match(href)):
            continue
        path = urllib.parse.urlparse(href).path
        if CAREERS_LINK_RE.search(text) or CAREERS_LINK_RE.search(path.replace("-", " ").replace("/", " ")):
            seen.add(href)
            out.append(href)
    return out[:4]


async def probe(get_browser, cand, sem):
    tid, name, url, sector = cand
    res = {"id": tid, "name": name, "sector": sector, "start": url, "status": "none"}
    ats, feeds, visited = set(), [], []
    async with sem:
        try:
            await _probe(await get_browser(), url, res, ats, feeds, visited)
        except Exception as e:
            # A crashed page or browser is this candidate's failure, not the run's.
            res.update(status="error", error=str(e)[:120])
    res["ats_hosts"] = sorted(ats)[:5]
    res["feeds"] = list(dict.fromkeys(feeds))[:6]
    res["visited"] = visited
    return res


async def _probe(browser, url, res, ats, feeds, visited):
    ctx = await browser.new_context(user_agent=UA, viewport={"width": 1280, "height": 900},
                                    locale="en-IN")
    ctx.on("request", lambda r: ats.add(urllib.parse.urlparse(r.url).netloc)
           if _ATS_HOST_RE.match(r.url) else None)

    # The page's own job feed, when it loads one: a JSON request whose URL names jobs.
    # Across many employers these show which job systems are worth a reader (Acko's
    # jobs come from careers.kula.ai, which nothing here reads yet).
    def on_response(r):
        if r.request.resource_type in ("xhr", "fetch") and r.status == 200 \
                and FEED_URL_RE.search(r.url) and not ANALYTICS_RE.search(r.url):
            feeds.append(r.url[:300])
    ctx.on("response", on_response)
    page = await ctx.new_page()
    try:
        queue = [url]
        while queue and len(visited) < 4:
            u = queue.pop(0)
            if u in visited:
                continue
            visited.append(u)
            try:
                await page.goto(u, wait_until="domcontentloaded", timeout=45000)
                await page.wait_for_timeout(5000)
                data = await page.evaluate(READ_PAGE)
            except Exception as e:
                res["error"] = str(e)[:120]
                continue
            if BLOCK_RE.search(data.get("text", "")):
                res["status"] = "blocked"
                break
            titles, kind = read_jobs(data, page.url)
            if len(titles) >= MIN_JOBS:
                res.update(status="ok", page=page.url, kind=kind, jobs=len(titles),
                           sample=list(titles.values())[:6])
                break
            for f in data.get("frames") or []:
                if _ATS_HOST_RE.match(f):
                    ats.add(urllib.parse.urlparse(f).netloc)
            if len(visited) < 3:
                queue.extend(c for c in careers_links(data, page.url) if c not in visited)
    finally:
        try:
            await ctx.close()
        except Exception:
            pass


async def main():
    cand_path, out_path = sys.argv[1], sys.argv[2]
    workers = int(sys.argv[sys.argv.index("--workers") + 1]) if "--workers" in sys.argv else 3
    cands = json.loads(Path(cand_path).read_text(encoding="utf-8"))
    # Progress goes to <out>.jsonl as each candidate finishes, so a stopped run resumes
    # where it left off instead of re-loading every page.
    progress = Path(out_path + ".jsonl")
    results = [json.loads(ln) for ln in progress.read_text(encoding="utf-8").splitlines()
               if ln.strip()] if progress.exists() else []
    done = {r["id"] for r in results}
    rows = [(tid, name, url, sector) for sector, rs in cands.items() if not sector.startswith("_")
            for tid, name, url, _ in rs if tid not in done]
    from playwright.async_api import async_playwright
    async with async_playwright() as p:
        holder, lock = [await p.chromium.launch(headless=True)], asyncio.Lock()

        async def get_browser():
            async with lock:
                if not holder[0].is_connected():
                    holder[0] = await p.chromium.launch(headless=True)
                return holder[0]

        sem = asyncio.Semaphore(workers)
        for coro in asyncio.as_completed([probe(get_browser, c, sem) for c in rows]):
            r = await coro
            results.append(r)
            with progress.open("a", encoding="utf-8") as f:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
            print(f"{r['status']:8} {r['id']:36} {r.get('jobs', 0):4} {r.get('kind', '')} "
                  f"{r.get('page', '')[:80]} {','.join(r['ats_hosts'])}", flush=True)
        await holder[0].close()
    Path(out_path).write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    n = {s: sum(r["status"] == s for r in results) for s in ("ok", "blocked", "none", "error")}
    print(f"{len(results)} candidates: {n}")


def _selftest():
    ld = [{"@context": "https://schema.org", "@graph": [
        {"@type": "WebPage"},
        {"@type": "ItemList", "itemListElement": [
            {"@type": "ListItem", "item": {"@type": "JobPosting", "title": "Staff Nurse - ICU"}}]}]},
        {"@type": "JobPosting", "title": "Graphic Designer"}]
    assert sorted(j["title"] for j in job_postings(ld)) == ["Graphic Designer", "Staff Nurse - ICU"]
    titles, kind = read_jobs({"ld": [], "anchors": [
        {"text": "Area Sales Manager", "href": "https://example.in/careers/job/123-area-sales-manager"},
        {"text": "Careers", "href": "https://example.in/careers"},
        {"text": "Read our blog", "href": "https://example.in/blog/hiring"}]}, "https://example.in/careers")
    assert kind == "anchors" and list(titles.values()) == ["Area Sales Manager"], titles
    assert same_site("https://careers.apollohospitals.com/x", "https://www.apollohospitals.com/")
    assert same_site("https://jobs.example.co.in/", "https://www.example.co.in/")
    assert not same_site("https://example.co.in/", "https://other.co.in/")


if __name__ == "__main__":
    if sys.argv[1:] == ["--selftest"]:
        _selftest()
        print("ok")
    else:
        asyncio.run(main())
