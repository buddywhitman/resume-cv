"""The browser event bus, in a real browser (docs/observability.md, "Product events").

  * without consent, GA4 (dataLayer) and Clarity get nothing: their scripts are not loaded
    and track() does not create them;
  * with consent, the funnel events reach both, once: a double fire within 1.5 s and a
    second checkout_started within 30 s are dropped at the source;
  * the feed reports feed_viewed once per query and job_opened with the rank;
  * the plans sheet reports paywall_shown with its trigger, and closing it without a
    checkout reports paywall_dismissed with the same trigger.

GTM and Clarity are blocked at the network, so nothing leaves the machine; their in-page
stubs (window.dataLayer and clarity.q) are what is inspected.

    python tests/test_analytics_bus_e2e.py            # spawns its own server
    TEST_BASE_URL=http://127.0.0.1:8050 python tests/test_analytics_bus_e2e.py
"""
import asyncio
import os
import socket
import subprocess
import sys
import time
import urllib.request

from playwright.async_api import async_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
SCRAPER_DIR = os.path.dirname(HERE)

# The app runs inside an IIFE; ?e2e_bypass=1 exposes window.__guaqTest (see TRACK_LOG in
# src/app.js) with the events track() let through and the few functions driven here.
T = "window.__guaqTest"


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


async def new_page(browser, consent):
    ctx = await browser.new_context(viewport={"width": 1280, "height": 900})
    await ctx.route("**/*googletagmanager.com/**", lambda r: r.abort())
    await ctx.route("**/*clarity.ms/**", lambda r: r.abort())
    if consent:
        await ctx.add_init_script("try{localStorage.setItem('guaq.consent','granted')}catch(e){}")
    else:
        await ctx.add_init_script("try{localStorage.setItem('guaq.consent','denied')}catch(e){}")
    return ctx, await ctx.new_page()


async def open_feed(page, base):
    await page.goto(base + "/feed?e2e_bypass=1", wait_until="domcontentloaded")
    await page.wait_for_function("!!window.__guaqTest", timeout=20000)
    await page.wait_for_function("!document.querySelector('#list .sk')", timeout=30000)
    # A fresh query, so feed_viewed is not the one fired during load.
    await page.evaluate(f"() => {{ {T}.requery('zz-analytics-probe'); {T}.requery(''); }}")


async def check(base):
    fails = []

    def ok(cond, msg):
        print(f"  {'PASS' if cond else 'FAIL'}  {msg}")
        if not cond:
            fails.append(msg)

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(**({"executable_path": os.environ["PW_CHROMIUM"]}
                                              if os.environ.get("PW_CHROMIUM") else {}))
        # --- no consent -----------------------------------------------------------
        ctx, page = await new_page(browser, consent=False)
        await open_feed(page, base)
        names = await page.evaluate(f"{T}.events.map(e => e[0])")
        ok("feed_viewed" in names, "feed_viewed fires on a new query")
        third = await page.evaluate("""() => ({
            dl: (window.dataLayer || []).filter(x => x && x.event && x.event !== 'gtm.js').length,
            clarity: typeof window.clarity })""")
        ok(third["dl"] == 0 and third["clarity"] == "undefined",
           f"without consent GA4/Clarity get nothing ({third})")
        await ctx.close()

        # --- consent ----------------------------------------------------------------
        ctx, page = await new_page(browser, consent=True)
        await open_feed(page, base)
        got = await page.evaluate("(window.dataLayer || []).map(x => x && x.event).filter(Boolean)")
        ok("feed_viewed" in got, "with consent feed_viewed reaches the dataLayer")
        cq = await page.evaluate("(window.clarity && window.clarity.q || []).map(a => Array.from(a))")
        ok(any(a[:2] == ["event", "feed_viewed"] for a in cq), "with consent Clarity gets the marker")

        n = await page.evaluate("""() => {
            const before = window.dataLayer.filter(x => x.event === 'plan_selected').length;
            window.__guaqTest.track('plan_selected', {tier: 'pro', surface: 'probe'});
            window.__guaqTest.track('plan_selected', {tier: 'pro', surface: 'probe'});
            return window.dataLayer.filter(x => x.event === 'plan_selected').length - before; }""")
        ok(n == 1, f"a double fire inside 1.5 s is one event (got {n})")
        n = await page.evaluate("""() => {
            const before = window.dataLayer.filter(x => x.event === 'checkout_started').length;
            window.__guaqTest.track('checkout_started', {tier: 'pro'});
            window.__guaqTest.track('checkout_started', {tier: 'ultimate'});
            return window.dataLayer.filter(x => x.event === 'checkout_started').length - before; }""")
        ok(n == 1, f"checkout_started is once per 30 s (got {n})")
        bad = await page.evaluate("""() => window.dataLayer.filter(x => x.event && x.event !== 'gtm.js')
            .filter(x => Object.values(x).some(v => v !== null && typeof v === 'object')).length""")
        ok(bad == 0, "GA4 parameters are primitives only")

        # job_opened with rank
        has_card = await page.evaluate(f"{T}.visibleIds().length > 0")
        if has_card:
            await page.evaluate(f"{T}.openJob({T}.visibleIds()[0])")
            jo = await page.evaluate(f"{T}.events.filter(e => e[0] === 'job_opened').map(e => e[1])")
            ok(bool(jo) and jo[0].get("rank") == 1, f"job_opened carries rank 1 ({jo[:1]})")
        else:
            print("  SKIP  job_opened: the feed is empty on this server")

        # paywall shown / dismissed with the trigger
        await page.evaluate(f"{T}.openPaywall('probe')")
        await page.wait_for_timeout(100)
        await page.evaluate("document.getElementById('shPay').classList.remove('on')")
        await page.wait_for_timeout(100)
        pw_ev = await page.evaluate("""window.__guaqTest.events.filter(e => e[0].indexOf('paywall_') === 0)
                                          .map(e => [e[0], e[1].trigger])""")
        ok(["paywall_shown", "probe"] in pw_ev, "paywall_shown carries its trigger")
        ok(["paywall_dismissed", "probe"] in pw_ev, "closing without checkout is paywall_dismissed")

        # identity mirrored to Clarity and GA4 after consent
        await page.evaluate(f"{T}.identify('user_probe', {{plan_tier: 'free', stage: 'student'}})")
        idq = await page.evaluate("""() => ({
            clarity: (window.clarity.q || []).map(a => Array.from(a)).filter(a => a[0] === 'identify' || a[0] === 'set'),
            ga: window.dataLayer.filter(x => x.event === 'identify').map(x => x.user_id) })""")
        ok(["identify", "user_probe"] in [a[:2] for a in idq["clarity"]], "Clarity gets the custom id")
        ok("user_probe" in idq["ga"], "GA4 gets user_id")
        await ctx.close()
        await browser.close()
    return fails


def main():
    base = os.environ.get("TEST_BASE_URL")
    proc = None
    if not base:
        port = free_port()
        base = f"http://127.0.0.1:{port}"
        proc = subprocess.Popen([sys.executable, "dashboard.py", "--port", str(port)], cwd=SCRAPER_DIR,
                                env=dict(os.environ, ENABLE_DEV_BYPASS="true"),
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(120):
            try:
                urllib.request.urlopen(base + "/api/domains", timeout=2).read()
                break
            except Exception:
                time.sleep(0.5)
    try:
        fails = asyncio.run(check(base))
    finally:
        if proc:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except Exception:
                proc.kill()
    if fails:
        print("FAILED:", fails)
        return 1
    print("\n[OK] ANALYTICS EVENT BUS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
