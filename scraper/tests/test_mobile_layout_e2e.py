"""Mobile layout regression guard.

Reported from a phone: the header read as misaligned — logo, search box and the live
strip all sitting wrong. The cause wasn't the header. Three separate faults compounded:

1. `.shell{grid-template-columns:1fr}` — a grid item's min-width defaults to min-content,
   so the single column grew to 491px inside a 360px viewport and took the whole document
   into horizontal scroll, shifting everything.
2. `.filters-toggle-btn{width:calc(100% - 44px)}` lost the cascade to `.btn.wide{width:100%}`
   (specificity 0,1,0 vs 0,2,0). The file carried a comment saying this was fixed; it
   wasn't.
3. `.live-strip{top:var(--top-h)}` pinned at a hardcoded 64px while the nav wrapped to
   ~98px, so the strip stuck *inside* the header. (The strip itself has since been
   removed — it spent a permanently-pinned row on one number — but the trap is a
   property of anything sticky at a hardcoded offset, so the check now watches the
   filters pane, which still pins itself that way.)

Horizontal overflow is the assertion that catches all three, and it's cheap to check.
Run: python tests/test_mobile_layout_e2e.py
"""
import asyncio
import json
import os
import socket
import subprocess
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
SCRAPER_DIR = os.path.dirname(HERE)

from playwright.async_api import async_playwright

# 360 = small Android, 412 = Pixel-class (the reported device), 768 = tablet, where the
# tabs must still collapse into the hamburger but the search stays inline.
VIEWPORTS = [360, 412, 768]


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


async def run():
    port = free_port()
    base = f"http://127.0.0.1:{port}"
    proc = subprocess.Popen(
        [sys.executable, "dashboard.py", "--port", str(port)],
        cwd=SCRAPER_DIR, env=dict(os.environ, ENABLE_DEV_BYPASS="true"),
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(60):
        try:
            urllib.request.urlopen(base + "/api/domains", timeout=2).read()
            break
        except Exception:
            time.sleep(0.5)

    failures = []
    try:
        async with async_playwright() as pw:
            browser = await pw.chromium.launch()
            for width in VIEWPORTS:
                ctx = await browser.new_context(viewport={"width": width, "height": 800})
                page = await ctx.new_page()
                await page.goto(base + "/?e2e_bypass=1", wait_until="domcontentloaded")
                await page.wait_for_timeout(3000)

                m = await page.evaluate("""() => {
                  const de = document.documentElement;
                  const vw = de.clientWidth;
                  const over = [];
                  document.querySelectorAll('#view-app *').forEach(e => {
                    const b = e.getBoundingClientRect();
                    if (b.width > 0 && b.right > vw + 1) {
                      over.push((e.tagName + '.' + (e.className || e.id)).slice(0, 40));
                    }
                  });
                  const nav = document.querySelector('#view-app .nav');
                  const tabs = document.getElementById('tabs');
                  // The live strip is gone (its one control, Refresh, moved into
                  // the tab bar). The sticky-inside-a-wrapped-nav trap it used to
                  // demonstrate still applies to the two panes that pin themselves
                  // to top:var(--top-h), so the check follows them instead.
                  const filters = document.getElementById('appFilters');
                  return {
                    vw, scrollW: de.scrollWidth,
                    over: [...new Set(over)].slice(0, 6),
                    tabsDisplay: getComputedStyle(tabs).display,
                    navH: Math.round(nav.getBoundingClientRect().height),
                    filtersPos: filters ? getComputedStyle(filters).position : 'static',
                    hamburger: getComputedStyle(
                        document.getElementById('navHamburger')).display,
                  };
                }""")

                def check(cond, msg):
                    if not cond:
                        failures.append(f"[{width}px] {msg}")

                # Without this the whole viewport passes vacuously: if the app shell
                # hasn't rendered, every rect is 0 and nothing can overflow.
                check(m["navH"] > 0,
                      "app shell did not render — the layout assertions below would "
                      "pass on an empty page")
                check(m["scrollW"] <= m["vw"] + 1,
                      f"page scrolls horizontally: scrollWidth={m['scrollW']} vs {m['vw']}")
                check(not m["over"], f"elements overflow the viewport: {m['over']}")
                # Below 900px the tabs live behind the hamburger; above it they're inline.
                check(m["hamburger"] != "none", "hamburger button missing at mobile width")
                check(m["tabsDisplay"] == "none",
                      f"tabs should be collapsed behind the hamburger, got {m['tabsDisplay']}")
                # A wrapped nav must not leave the sticky strip pinned inside the header.
                check(not (m["navH"] > 64 and m["filtersPos"] == "sticky"),
                      f"nav is {m['navH']}px tall but the filters pane is still "
                      f"sticky at top:--top-h(64px) — it will overlap the header")

                await ctx.close()

                # The landing page is the other half of this document and this file
                # never looked at it, because ?e2e_bypass=1 hides it — so "no
                # horizontal overflow" was only ever asserted about the app shell.
                # An enterprise column carrying min-width:320px inside a .wrap(24px)
                # + .card(36px) padding stack had 225px to live in at 360px and took
                # the whole page 13px into horizontal scroll, with this passing.
                lctx = await browser.new_context(viewport={"width": width, "height": 800})
                lpage = await lctx.new_page()
                await lpage.goto(base + "/", wait_until="domcontentloaded")
                await lpage.wait_for_timeout(2000)
                lm = await lpage.evaluate("""() => {
                  const de = document.documentElement, vw = de.clientWidth, over = [];
                  document.querySelectorAll('#view-landing *').forEach(e => {
                    // .band is the scrolling marquee: its rows sit off-screen on
                    // purpose, inside a strip that clips them.
                    if (e.closest('.band')) return;
                    const b = e.getBoundingClientRect();
                    if (b.width > 0 && b.right > vw + 1) {
                      over.push((e.tagName + '.' + (e.className || e.id)).slice(0, 40));
                    }
                  });
                  const hero = document.querySelector('#view-landing .hero');
                  return {vw, scrollW: de.scrollWidth, over: [...new Set(over)].slice(0, 6),
                          heroH: hero ? Math.round(hero.getBoundingClientRect().height) : 0};
                }""")
                check(lm["heroH"] > 0,
                      "landing page did not render — every rect would be 0 and the "
                      "overflow assertions below would pass on an empty page")
                check(lm["scrollW"] <= lm["vw"] + 1,
                      f"landing scrolls horizontally: scrollWidth={lm['scrollW']} "
                      f"vs {lm['vw']}")
                check(not lm["over"],
                      f"landing elements overflow the viewport: {lm['over']}")
                await lctx.close()

                print(f"  [{'OK ' if not failures else '...'}] {width}px  "
                      f"scrollW={m['scrollW']} navH={m['navH']} "
                      f"tabs={m['tabsDisplay']} filters={m['filtersPos']} "
                      f"landingScrollW={lm['scrollW']}")
            await browser.close()
    finally:
        proc.terminate()

    print()
    if failures:
        print("=" * 60)
        for f in failures:
            print("  FAIL", f)
        print("=" * 60)
        return 1
    print("=" * 60)
    print("[OK] MOBILE LAYOUT: no horizontal overflow, nav/tabs/strip correct")
    print("=" * 60)
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(run()))
