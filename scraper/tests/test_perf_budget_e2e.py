"""Performance budgets for a first-time visitor, measured against a running server.

Three layers, each with budgets that fail the suite when crossed:

1. Caching contract, per route (plus SQL statements and database time per warm request, read
   from the Server-Timing header db_timing.py adds): every 200 says how long it may be cached; every HTML page has an
   ETag and answers its own ETag with a 304; fingerprinted JS is cached for a year and immutable;
   text over 1.4 kB is compressed when the client accepts gzip. This is what keeps a reload from
   re-rendering the page on the server.
2. The server under a crowd of first-time users: CONCURRENCY clients with no cookies and no
   cached copies request every page at once, ROUNDS times over. p95 time-to-first-byte per page
   and zero errors. The first request to each page (cold render) has its own, looser budget.
3. Core Web Vitals in a real browser, cold cache, third-party scripts blocked: a mid-range phone
   (390 px, 4x CPU slowdown, 1.6 Mbit/s and 150 ms RTT, the Lighthouse mobile profile) and a
   desktop. LCP, CLS and Total Blocking Time against the "good" thresholds, plus bytes moved.

Budgets live in BUDGET below and only get tighter. A number that is over budget today and cannot
be fixed in the same change is a regression to fix, not a budget to raise.

    python tests/test_perf_budget_e2e.py                 # spawns dashboard.py (CI seeds a DB)
    TEST_BASE_URL=https://beta... python tests/test_perf_budget_e2e.py
    PERF_JSON=/tmp/perf.json python tests/test_perf_budget_e2e.py   # also write every number
    PERF_SKIP_VITALS=1 ...                                           # HTTP layers only
"""
import asyncio
import gzip
import http.client
import json
import os
import re
import sys
import threading
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import qa_audit  # noqa: E402

# Pages a first-time visitor lands on. The DB pages join when the server has data.
PAGES = ["/", "/blogs", "/docs", "/intel", "/help", "/employers", "/connectors", "/privacy-policy"]
DB_PAGES = ["/jobs", "/map", "/index"]
APP = "/?e2e_bypass=1"  # the signed-in shell, for the browser layer only
# What the landing page asks for on every first visit (the browser layer lists them as "api").
LANDING_API = ["/api/domains", "/api/landing/sample", "/api/onboarding/popularity", "/api/pricing",
               "/api/stats/live", "/api/taxonomy"]
# Answers that depend on who is asking (pricing follows the visitor's IP): browser cache only,
# never a shared cache, or one visitor's band is served to the next.
PER_VISITOR = {"/api/pricing"}

CONCURRENCY = int(os.environ.get("PERF_CONCURRENCY", "24"))
ROUNDS = int(os.environ.get("PERF_ROUNDS", "3"))

BUDGET = {
    # 2. server, milliseconds to first byte
    "cold_ttfb_ms": 3000,          # first ever request to a page (renders, warms caches)
    "html_p95_ms": 600,            # under CONCURRENCY first-time users
    "api_p95_ms": 800,             # the landing's own API calls, same crowd
    "queries": 6,                  # SQL statements in one warm request (Server-Timing db entry)
    "db_ms": 150,                  # time in the database for one warm request
    "errors": 0,                   # 5xx, resets and timeouts under that crowd
    # 1. weight, compressed bytes on the wire
    "html_kb": 120,                # one HTML document
    "js_kb": 420,                  # one script. app.js is ~394 kB: ratchet, bring it down
    # 3. vitals, Google's "good" thresholds; TBT is Lighthouse's mobile "good"
    "lcp_ms": 2500,
    "cls": 0.1,
    "tbt_ms": 300,
    "page_kb": 700,                # what a cold load transfers before the load event
}

COMPRESSIBLE = re.compile(r"text/|javascript|json|xml|svg")


def request(base: str, path: str, headers=None, timeout=20):
    """One GET on a fresh connection, as a first-time visitor's browser would open it.
    Returns (status, headers, body_len, ttfb_ms, total_ms)."""
    u = urllib.parse.urlsplit(base)
    conn_cls = http.client.HTTPSConnection if u.scheme == "https" else http.client.HTTPConnection
    conn = conn_cls(u.hostname, u.port, timeout=timeout)
    h = {"Accept-Encoding": "gzip", "User-Agent": "perf-budget/1"}
    h.update(headers or {})
    t0 = time.perf_counter()
    try:
        conn.request("GET", path, headers=h)
        r = conn.getresponse()
        t1 = time.perf_counter()
        body = r.read()
        t2 = time.perf_counter()
        return r.status, {k.lower(): v for k, v in r.getheaders()}, len(body), (t1 - t0) * 1e3, (t2 - t0) * 1e3
    except Exception as e:  # a reset or timeout is an error, not a crash of the suite
        return 0, {"error": repr(e)}, 0, (time.perf_counter() - t0) * 1e3, (time.perf_counter() - t0) * 1e3
    finally:
        conn.close()


def pct(xs, p):
    xs = sorted(xs)
    if not xs:
        return 0.0
    k = (len(xs) - 1) * p / 100
    lo, hi = int(k), min(int(k) + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (k - lo)


def max_age(cc: str) -> int:
    m = re.search(r"max-age=(\d+)", cc or "")
    return int(m.group(1)) if m else -1


def assets_of(base: str, html_paths) -> list:
    """Same-origin scripts and stylesheets the pages reference."""
    out = []
    for p in html_paths:
        st, _, _, _, _ = request(base, p)
        if st != 200:
            continue
        u = urllib.parse.urlsplit(base)
        conn = http.client.HTTPConnection(u.hostname, u.port, timeout=20) if u.scheme == "http" \
            else http.client.HTTPSConnection(u.hostname, u.port, timeout=20)
        conn.request("GET", p, headers={"Accept-Encoding": "identity"})
        html = conn.getresponse().read().decode("utf-8", "replace")
        conn.close()
        out += re.findall(r'<script[^>]+src="(/[^"]+)"', html)
        out += re.findall(r'<link[^>]+rel="stylesheet"[^>]+href="(/[^"]+)"', html)
    return list(dict.fromkeys(out))


# --- 1. caching contract and weight -------------------------------------------------------------

def check_contract(base, pages, assets, findings, report):
    for p in pages + assets:
        st, h, n, ttfb, _ = request(base, p)
        if st != 200:
            continue
        ctype, cc, enc = h.get("content-type", ""), h.get("cache-control", ""), h.get("content-encoding", "")
        st_hdr = h.get("server-timing", "")
        m = re.search(r'db;dur=([\d.]+);desc="(\d+) quer', st_hdr)
        q, qms = (int(m.group(2)), float(m.group(1))) if m else (0, 0.0)
        report.setdefault("routes", {})[p] = {"type": ctype.split(";")[0], "cache_control": cc,
                                              "etag": bool(h.get("etag")), "encoding": enc, "kb": round(n / 1024, 1),
                                              "queries": q, "db_ms": qms}
        # Warm by now (the crowd ran first): a page that still talks to the database this much
        # on every view is missing a cache.
        if q > BUDGET["queries"]:
            findings.append(("db-queries", p, f"{q} SQL statements on a warm request > {BUDGET['queries']}"))
        if qms > BUDGET["db_ms"]:
            findings.append(("db-time", p, f"{qms:.0f} ms in the database on a warm request > {BUDGET['db_ms']}"))
        if not cc:
            findings.append(("no-cache-policy", p, "200 without Cache-Control"))
        if p in LANDING_API:
            if "no-store" in cc or max_age(cc) <= 0:
                findings.append(("uncacheable-read", p, f"asked on every first visit but sent '{cc}'"))
            if p in PER_VISITOR and "private" not in cc:
                findings.append(("shared-per-visitor", p, f"per-visitor answer marked '{cc}', must be private"))
        if COMPRESSIBLE.search(ctype) and n > 1400 and enc not in ("gzip", "br"):
            findings.append(("uncompressed", p, f"{n} bytes of {ctype} sent without compression"))
        if "text/html" in ctype:
            if n / 1024 > BUDGET["html_kb"]:
                findings.append(("html-weight", p, f"{n/1024:.0f} kB compressed > {BUDGET['html_kb']} kB"))
            etag = h.get("etag")
            if not etag:
                findings.append(("no-etag", p, "HTML without an ETag cannot be revalidated"))
            else:
                st2, _, n2, _, _ = request(base, p, {"If-None-Match": etag})
                if st2 != 304:
                    findings.append(("no-304", p, f"own ETag answered {st2} ({n2} bytes) instead of 304"))
        if "javascript" in ctype:
            if n / 1024 > BUDGET["js_kb"]:
                findings.append(("js-weight", p, f"{n/1024:.0f} kB compressed > {BUDGET['js_kb']} kB"))
            if re.search(r"\.[0-9a-f]{8,}\.js", p) and (max_age(cc) < 31536000 or "immutable" not in cc):
                findings.append(("hashed-not-immutable", p, f"fingerprinted script cached as '{cc}'"))


# --- 2. a crowd of first-time users -------------------------------------------------------------

def check_crowd(base, pages, findings, report):
    cold = {}
    for p in pages:  # the very first request each page sees on this server
        st, _, _, ttfb, _ = request(base, p)
        cold[p] = round(ttfb)
        if ttfb > BUDGET["cold_ttfb_ms"]:
            findings.append(("cold-render", p, f"first request took {ttfb:.0f} ms > {BUDGET['cold_ttfb_ms']} ms"))
    report["cold_ttfb_ms"] = cold

    jobs = [p for _ in range(ROUNDS) for _ in range(CONCURRENCY) for p in pages]
    lat = {p: [] for p in pages}
    errors = []
    lock = threading.Lock()

    def one(p):
        st, h, _, ttfb, _ = request(base, p)
        with lock:
            if st == 200 or st == 304:
                lat[p].append(ttfb)
            else:
                errors.append((p, st, h.get("error", "")))

    t0 = time.perf_counter()
    with ThreadPoolExecutor(CONCURRENCY) as ex:
        list(ex.map(one, jobs))
    wall = time.perf_counter() - t0
    crowd = {}
    for p, xs in lat.items():
        crowd[p] = {"p50": round(pct(xs, 50)), "p95": round(pct(xs, 95)), "n": len(xs)}
        cap = BUDGET["api_p95_ms" if p.startswith("/api/") else "html_p95_ms"]
        if xs and pct(xs, 95) > cap:
            findings.append(("slow-under-load", p,
                             f"p95 {pct(xs, 95):.0f} ms > {cap} ms with {CONCURRENCY} concurrent visitors"))
    report["crowd"] = {"concurrency": CONCURRENCY, "requests": len(jobs), "seconds": round(wall, 1),
                       "rps": round(len(jobs) / wall, 1), "pages": crowd, "errors": len(errors)}
    if len(errors) > BUDGET["errors"]:
        sample = ", ".join(f"{p}={st}" for p, st, _ in errors[:5])
        findings.append(("errors-under-load", "*", f"{len(errors)} failed of {len(jobs)} ({sample})"))


# --- 3. Core Web Vitals in a browser ------------------------------------------------------------

VITALS_INIT = r"""
window.__pv = {lcp: 0, cls: 0, fcp: 0, lt: [], shifts: []};
try {
  new PerformanceObserver(l => { for (const e of l.getEntries()) __pv.lcp = e.renderTime || e.loadTime || e.startTime; })
    .observe({type: 'largest-contentful-paint', buffered: true});
  // Each shift keeps what moved, so a CLS failure names the element instead of a bare number.
  const who = n => !n ? '?' : n.nodeType !== 1 ? 'text in ' + who(n.parentElement)
    : n.tagName.toLowerCase() + (n.id ? '#' + n.id : '') + (typeof n.className === 'string' && n.className ? '.' + n.className.trim().split(/\s+/).slice(0, 2).join('.') : '');
  new PerformanceObserver(l => { for (const e of l.getEntries()) if (!e.hadRecentInput) {
    __pv.cls += e.value;
    __pv.shifts.push({v: +e.value.toFixed(4), t: Math.round(e.startTime), src: (e.sources || []).slice(0, 4).map(s =>
      who(s.node) + ' ' + [s.previousRect, s.currentRect].map(r => [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)].join(',')).join(' -> ')),
      // What sat above each moved element when it moved: the element that pushed it.
      above: (e.sources || []).slice(0, 4).map(s => { const out = []; let n = s.node;
        n = n && n.nodeType !== 1 ? n.parentElement : n;
        for (let sib = n && n.previousElementSibling; sib && out.length < 3; sib = sib.previousElementSibling) {
          const r = sib.getBoundingClientRect(); out.push(who(sib) + ' h=' + Math.round(r.height) + ' y=' + Math.round(r.y));
        } return who(n) + ' <- ' + (out.join(', ') || 'first child'); })});
  } }).observe({type: 'layout-shift', buffered: true});
  new PerformanceObserver(l => { for (const e of l.getEntries()) __pv.lt.push([e.startTime, e.duration]); })
    .observe({type: 'longtask', buffered: true});
  new PerformanceObserver(l => { for (const e of l.getEntries()) if (e.name === 'first-contentful-paint') __pv.fcp = e.startTime; })
    .observe({type: 'paint', buffered: true});
} catch (e) {}
"""

READ_VITALS = r"""
() => {
  const v = window.__pv || {lcp: 0, cls: 0, fcp: 0, lt: [], shifts: []};
  // Total Blocking Time: the part of every long task past 50 ms, after first paint.
  const tbt = v.lt.filter(([s]) => s >= v.fcp).reduce((a, [, d]) => a + Math.max(0, d - 50), 0);
  const res = performance.getEntriesByType('resource');
  const nav = performance.getEntriesByType('navigation')[0] || {};
  const sum = rs => rs.reduce((a, r) => a + (r.transferSize || 0), 0) + (nav.transferSize || 0);
  // The critical path: what had to arrive before the load event. Media deliberately fetched
  // after load (the hero video) is reported in the settled total but not budgeted here.
  const atLoad = res.filter(r => !nav.loadEventEnd || r.responseEnd <= nav.loadEventEnd);
  const big = atLoad.filter(r => r.transferSize > 50000).map(r => [r.name.replace(location.origin, ''), Math.round(r.transferSize / 1024)]);
  return {lcp: Math.round(v.lcp), fcp: Math.round(v.fcp), cls: +v.cls.toFixed(3), tbt: Math.round(tbt),
          kb: Math.round(sum(atLoad) / 1024), kb_settled: Math.round(sum(res) / 1024),
          ttfb: Math.round(nav.responseStart || 0), big,
          shifts: (v.shifts || []).sort((a, b) => b.v - a.v).slice(0, 5),
          urls: res.map(r => r.name.replace(location.origin, ''))};
}
"""

PROFILES = {
    # Lighthouse's mobile profile: Moto G Power class phone on slow 4G.
    "phone": {"viewport": {"width": 390, "height": 844}, "is_mobile": True, "has_touch": True,
              "device_scale_factor": 1, "cpu": 4,
              "net": {"offline": False, "latency": 150, "downloadThroughput": 1638400 / 8,
                      "uploadThroughput": 750000 / 8}},
    "desktop": {"viewport": {"width": 1366, "height": 900}, "is_mobile": False, "has_touch": False,
                "device_scale_factor": 1, "cpu": 1, "net": None},
}


async def measure(browser, prof, base, p):
    """One cold load of `p` under `prof`: its vitals, or {"error": ...}."""
    ctx = await browser.new_context(viewport=prof["viewport"], is_mobile=prof["is_mobile"],
                                    has_touch=prof["has_touch"],
                                    device_scale_factor=prof["device_scale_factor"])
    await ctx.add_init_script("try{localStorage.setItem('guaq.consent','denied')}catch(e){}")
    await ctx.add_init_script(VITALS_INIT)
    await ctx.route("**/*", qa_audit.local_only(base))
    page = await ctx.new_page()
    cdp = await ctx.new_cdp_session(page)
    if prof["cpu"] > 1:
        await cdp.send("Emulation.setCPUThrottlingRate", {"rate": prof["cpu"]})
    if prof["net"]:
        await cdp.send("Network.enable")
        await cdp.send("Network.emulateNetworkConditions", prof["net"])
    try:
        await page.goto(base + p, wait_until="load", timeout=60000)
        # Let late layout shifts and long tasks land; LCP is final at the first input,
        # which a real visitor makes within a few seconds.
        await page.wait_for_timeout(2500)
        v = await page.evaluate(READ_VITALS)
    except Exception as e:
        v = {"error": repr(e)[:200]}
    await ctx.close()
    return v


TIMED = ("lcp", "tbt")   # these vary with whatever else the runner is doing


async def measure_steady(browser, prof, base, p):
    """A timing over budget is read twice more and judged on the median of three: one busy moment on a
    shared runner is not a slower page. Budgets are unchanged, and a page that is slow stays slow."""
    v = await measure(browser, prof, base, p)
    if "error" in v or all(v[k] <= BUDGET[k + "_ms"] for k in TIMED):
        return v
    runs = [v] + [await measure(browser, prof, base, p) for _ in range(2)]
    good = [r for r in runs if "error" not in r]
    for k in TIMED:
        v[k] = sorted(r[k] for r in good)[len(good) // 2]
    return v


async def vitals(base, pages, findings, report):
    from playwright.async_api import async_playwright
    out = {}
    async with async_playwright() as pw:
        browser = await qa_audit.launch(pw)
        for name, prof in PROFILES.items():
            for p in pages:
                v = await measure_steady(browser, prof, base, p)
                if "error" in v:
                    out[f"{name} {p}"] = v
                    findings.append(("vitals-error", f"{name} {p}", v["error"]))
                    continue
                urls = v.pop("urls", [])
                v["api"] = sorted({u.split("?")[0] for u in urls if u.startswith("/api/")})
                out[f"{name} {p}"] = v
                # The signed-in app keeps the landing view hidden in the DOM; it must not pay
                # for the landing's media.
                if p == APP and any(re.search(r"\.(mp4|webm)(\?|$)", u) for u in urls):
                    findings.append(("hidden-media", f"{name} {p}", "the app view downloaded the landing hero video"))
                for key, budget, label in (("lcp", "lcp_ms", "LCP ms"), ("cls", "cls", "CLS"),
                                           ("tbt", "tbt_ms", "TBT ms"), ("kb", "page_kb", "kB transferred")):
                    if v[key] > BUDGET[budget]:
                        extra = f"; biggest: {v['big'][:3]}" if key == "kb" else ""
                        if key == "cls":
                            extra = "; largest shifts: " + " | ".join(
                                f"{s['v']} at {s['t']}ms: {'; '.join(s['src'])}"
                                + (f" (above: {' / '.join(s['above'])})" if s.get("above") else "")
                                for s in v.get("shifts", [])[:3])
                        findings.append((f"vitals-{key}", f"{name} {p}", f"{label} {v[key]} > {BUDGET[budget]}{extra}"))
        await browser.close()
    report["vitals"] = out


def main():
    findings, report = [], {"budget": BUDGET}
    t0 = time.time()
    with qa_audit.Server() as srv:
        base = srv.base
        pages = PAGES + [p for p in DB_PAGES if qa_audit.status(base + p) == 200]
        assets = assets_of(base, ["/", APP] + [p for p in ("/map",) if p in pages])
        api = [a for a in LANDING_API if qa_audit.status(base + a) == 200]
        check_crowd(base, pages + api, findings, report)  # first: the cold numbers are only cold once
        check_contract(base, pages + api, assets, findings, report)
        if not os.environ.get("PERF_SKIP_VITALS"):
            asyncio.run(vitals(base, ["/", APP] + [p for p in ("/jobs", "/index", "/blogs") if p in pages],
                               findings, report))
    report["findings"] = [{"kind": k, "where": w, "detail": d} for k, w, d in findings]

    c = report["crowd"]
    print(f"perf: {c['requests']} requests from {c['concurrency']} concurrent first-time visitors in "
          f"{c['seconds']}s ({c['rps']} req/s), {c['errors']} errors")
    for p, s in c["pages"].items():
        print(f"  {p:<18} cold {report['cold_ttfb_ms'].get(p, 0):>5} ms   p50 {s['p50']:>4} ms   p95 {s['p95']:>4} ms")
    for k, v in report.get("vitals", {}).items():
        if "error" not in v:
            print(f"  {k:<26} LCP {v['lcp']:>5} ms  FCP {v['fcp']:>5} ms  CLS {v['cls']:<5}  TBT {v['tbt']:>4} ms"
                  f"  {v['kb']:>5} kB at load, {v['kb_settled']:>5} kB settled")
    for k, w, d in findings:
        print(f"  FAIL {k:<20} {w}  {d}")
    print(f"perf: {len(findings)} over budget in {time.time() - t0:.0f}s")
    if os.environ.get("PERF_JSON"):
        Path(os.environ["PERF_JSON"]).write_text(json.dumps(report, indent=1))
    sys.exit(1 if findings else 0)


if __name__ == "__main__":
    main()
