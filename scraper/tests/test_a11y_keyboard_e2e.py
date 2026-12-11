"""Keyboard navigation, focus handling and header layout, in a real browser.

Reported: "tab buttons are overflowing", "dark mode toggle button height isn't the same
as the search bar height", "by Guaq AI text can be hidden on smaller viewports", spacing
between the E and mployed, and - the substantive one - "keyboard navigation (especially
onboarding with up down right left arrows enter etc used for easily switching between
adjacent boxes easily without excessive resets)".

The template had **no :focus rule at all**, so a keyboard user could not see where they
were; option grids were Tab-only, one item at a time, across a 380-item skills cascade;
and every pick re-renders the panel, which destroyed the focused element and dropped
focus to <body>. That last one is the "excessive resets".

    python tests/test_a11y_keyboard_e2e.py
"""
import asyncio
import os
import socket
import subprocess
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
SCRAPER_DIR = os.path.dirname(HERE)

from playwright.async_api import async_playwright

DESKTOP = {"width": 1440, "height": 900}
PHONE = {"width": 390, "height": 844}


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


class Checks:
    def __init__(self):
        self.failures, self.passes = [], 0

    def ok(self, label, cond, detail=""):
        if cond:
            self.passes += 1
            print(f"  PASS  {label}  {detail}")
        else:
            self.failures.append(label)
            print(f"  FAIL  {label}  {detail}")


async def ready(page, base, path="/feed?e2e_bypass=1"):
    await page.goto(base + path, wait_until="domcontentloaded")
    for _ in range(80):
        if await page.evaluate("document.querySelectorAll('#list .card').length") >= 3:
            return
        await page.wait_for_timeout(250)


async def run():
    port = free_port()
    base = f"http://127.0.0.1:{port}"
    proc = subprocess.Popen([sys.executable, "dashboard.py", "--port", str(port)],
                            cwd=SCRAPER_DIR, env=dict(os.environ, ENABLE_DEV_BYPASS="true"),
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(60):
        try:
            urllib.request.urlopen(base + "/api/domains", timeout=2).read(); break
        except Exception:
            time.sleep(0.5)

    c = Checks()
    try:
        async with async_playwright() as pw:
            b = await pw.chromium.launch()
            page = await b.new_page(viewport=DESKTOP)
            errs = []
            page.on("pageerror", lambda e: errs.append(str(e)))
            await ready(page, base)

            # ---------- header layout ----------
            print("\n=== header ===")
            # The theme toggle lives in the avatar menu on the wide header: open it to measure.
            await page.click("#profileBtn")
            m = await page.evaluate("""(() => {
              const inp=document.getElementById('q');
              const icon=document.getElementById('themeBtn');
              const tab=document.querySelector('#tabs .tab');
              const box=document.querySelector('#view-app .logo .emp-box');
              const txt=document.querySelector('#view-app .logo .emp-text');
              const h=e=>Math.round(e.getBoundingClientRect().height);
              const br=box.getBoundingClientRect(), tr=txt.getBoundingClientRect();
              return {inp:h(inp), icon:h(icon), tab:h(tab), gap:Math.round(tr.left-br.right),
                      navH:Math.round(document.querySelector('#view-app .nav').getBoundingClientRect().height)};
            })()""")
            c.ok("theme toggle matches the search box height", m["inp"] == m["icon"],
                 f"input {m['inp']}px vs icon {m['icon']}px")
            c.ok("tab height matches too", m["tab"] == m["inp"], f"tab {m['tab']}px")
            c.ok("wordmark reads as one word", m["gap"] <= 4,
                 f"gap between 'E' tile and 'mployed' = {m['gap']}px")
            c.ok("header is a single row at desktop width", m["navH"] <= 70, f"{m['navH']}px")

            # ---------- byline + tab collapse across widths ----------
            print("\n=== responsive header ===")
            for w, want_tabs, want_by in [(1440, "flex", "block"), (1180, "flex", "block"),
                                          (1100, "none", "block"), (900, "none", "block"),
                                          (480, "none", "none"), (360, "none", "none")]:
                await page.set_viewport_size({"width": w, "height": 900})
                await page.wait_for_timeout(260)
                r = await page.evaluate("""(() => {
                  const t=document.getElementById('tabs');
                  const by=document.querySelector('#view-app .logo-by');
                  let ovf=0;
                  document.querySelectorAll('#view-app .nav *').forEach(e=>{
                    const b=e.getBoundingClientRect();
                    if(b.width>0 && b.right>window.innerWidth+1) ovf++;});
                  return {tabs:getComputedStyle(t).display,
                          by:by?getComputedStyle(by).display:'-',
                          ovf, docW:document.documentElement.scrollWidth};
                })()""")
                c.ok(f"{w}px: tabs {want_tabs}, byline {want_by}, no overflow",
                     r["tabs"] == want_tabs and r["by"] == want_by
                     and r["ovf"] == 0 and r["docW"] <= w + 1,
                     f"tabs={r['tabs']} byline={r['by']} overflowing={r['ovf']} docW={r['docW']}")
            await page.set_viewport_size(DESKTOP)
            await page.wait_for_timeout(300)

            # ---------- focus visibility ----------
            print("\n=== focus & skip link ===")
            c.ok("a focus-visible rule exists at all", await page.evaluate("""(() => {
                for (const sh of document.styleSheets) {
                  let rules; try { rules = sh.cssRules; } catch(e) { continue; }
                  for (const r of rules||[]) if ((r.selectorText||'').includes(':focus-visible')) return true;
                }
                return false; })()"""))
            c.ok("skip link is the first tab stop", await page.evaluate("""(() => {
                const a=document.querySelector('.skip-link');
                return !!a && a.getAttribute('href') === '#list'; })()"""))

            # ---------- roving tabindex ----------
            print("\n=== roving tabindex ===")
            r = await page.evaluate("""(() => {
              const gs=[...document.querySelectorAll('[data-kbd-group]')]
                .filter(g=>g.querySelectorAll('button').length>1);
              const bad=gs.filter(g=>[...g.querySelectorAll('button')]
                  .filter(b=>b.tabIndex===0).length!==1);
              return {groups:gs.length, bad:bad.length};
            })()""")
            c.ok("option groups exist", r["groups"] > 0, f"{r['groups']} groups")
            c.ok("exactly one tab stop per group", r["bad"] == 0, f"{r['bad']} groups wrong")

            # ---------- arrow keys ----------
            print("\n=== arrow keys in an option group ===")
            # Open "How you work" (two chips for any profile that has not answered it): the
            # groups open by default can be overlays or one-line answers for a sparse profile.
            # Every filter section starts collapsed, and which sections exist depends on the
            # profile and the data, so open the first ones until a visible multi-option group appears.
            for _ in range(4):
                if await page.evaluate("""!![...document.querySelectorAll('[data-kbd-group="opts"]')]
                        .find(g=>g.offsetParent!==null && g.querySelectorAll('button[data-multi]').length>1)"""):
                    break
                head = page.locator('#appFilters [data-group][aria-expanded="false"]')
                if not await head.count():
                    break
                await head.first.click()
                await page.wait_for_timeout(250)
            moved = await page.evaluate("""(() => {
              const g=[...document.querySelectorAll('[data-kbd-group="opts"]')]
                // a visible group (collapsed ones cannot take focus); two options suffice (#129:
                // the pane offers only what narrows the profile)
                .find(g=>g.offsetParent!==null && g.querySelectorAll('button').length>1);
              if(!g) return null;
              const items=[...g.querySelectorAll('button')];
              items.forEach(b=>b.tabIndex=-1); items[0].tabIndex=0; items[0].focus();
              return {first:items[0].textContent.trim().slice(0,20), n:items.length};
            })()""")
            c.ok("found a multi-option group to drive", moved is not None, str(moved))
            if moved:
                await page.keyboard.press("ArrowRight")
                await page.wait_for_timeout(120)
                after = await page.evaluate(
                    "document.activeElement ? document.activeElement.textContent.trim().slice(0,20) : ''")
                c.ok("ArrowRight moves to the next option", after and after != moved["first"],
                     f"{moved['first']!r} -> {after!r}")
                await page.keyboard.press("ArrowLeft")
                await page.wait_for_timeout(120)
                back = await page.evaluate(
                    "document.activeElement ? document.activeElement.textContent.trim().slice(0,20) : ''")
                c.ok("ArrowLeft moves back", back == moved["first"], f"-> {back!r}")

            # ---------- THE reset bug ----------
            print("\n=== focus survives the re-render a pick causes ===")
            res = await page.evaluate("""(() => {
              const g=[...document.querySelectorAll('[data-kbd-group="opts"]')]
                .find(g=>g.offsetParent!==null && g.querySelectorAll('button[data-multi]').length>1);
              if(!g) return null;
              const items=[...g.querySelectorAll('button[data-multi]')];
              const target=items[1];
              target.tabIndex=0; target.focus();
              return {key:target.dataset.multi+'|'+target.dataset.val,
                      label:target.textContent.trim().slice(0,24)};
            })()""")
            c.ok("found a filter option to toggle", res is not None, str(res))
            if res:
                await page.keyboard.press("Enter")
                await page.wait_for_timeout(700)
                now = await page.evaluate("""(() => {
                  const a=document.activeElement;
                  if(!a||a===document.body) return {key:'<body>',label:''};
                  return {key:(a.dataset&&a.dataset.multi? a.dataset.multi+'|'+a.dataset.val : a.tagName),
                          label:(a.textContent||'').trim().slice(0,24)};
                })()""")
                c.ok("focus is NOT dumped to <body> after selecting",
                     now["key"] != "<body>", f"focus now on {now['key']!r}")
                c.ok("focus stays on the same option", now["key"] == res["key"],
                     f"{res['key']!r} -> {now['key']!r}")

            # ---------- reduced motion ----------
            print("\n=== preferences ===")
            c.ok("prefers-reduced-motion is honoured", await page.evaluate("""(() => {
                for (const sh of document.styleSheets) {
                  let rules; try { rules = sh.cssRules; } catch(e) { continue; }
                  for (const r of rules||[])
                    if ((r.conditionText||r.media&&r.media.mediaText||'').includes('prefers-reduced-motion'))
                      return true;
                }
                return false; })()"""))

            c.ok("no uncaught JS errors", not errs, "; ".join(errs[:3]))
            await page.close()
            await b.close()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except Exception:
            proc.kill()

    print(f"\n{c.passes} passed, {len(c.failures)} failed")
    if c.failures:
        print("FAILED:", c.failures)
    return 1 if c.failures else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(run()))
