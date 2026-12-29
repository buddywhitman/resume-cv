"""UX rules a person notices, checked in a real browser at a phone and a desktop width.

Type and hierarchy, on every public page and the signed-in feed:
  * exactly one visible <h1>, and no h2/h3 outside the footer larger than it (a section
    heading that outshouts the page title read as the page's real subject);
  * running text (paragraphs, list items, .sub; 20+ characters) at 13px or more, with a
    line height of at least 1.4, never justified;
  * at most two page-level primary buttons in the first screen (Apply buttons on job
    rows are per-item, not page-level, and do not count).

Steps to the key actions (each a click budget):
  * landing, signed out -> a list of live jobs: 1 click, no sign-up (BL-05);
  * feed -> a job's Apply button: 1 click on a desktop (pinned in the detail pane), 0 on a
    phone (on the card itself), wholly on screen down to a 568px-tall phone;
  * feed -> filters: 1 click; feed -> plans, free user: at most 2 clicks.

Measured first, then fixed (Dec 2026): /index answered a cold start with a blank page, the
landing page's enterprise heading outgrew the h1 on phones, two blocks of running text
were 12px, seeing a single job from the landing page took an account, and the phone Cards
view's Apply row hung 17px below the screen (off it entirely on a 568px phone).

    python tests/test_ux_rules_e2e.py              # spawns its own server
    TEST_BASE_URL=http://127.0.0.1:8050 python tests/test_ux_rules_e2e.py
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

PAGES = ["/", "/jobs", "/pricing", "/for-employers", "/docs", "/index", "/feed?e2e_bypass=1"]
WIDTHS = [(390, 844), (1280, 900)]
SHORT_PHONE = (390, 568)
MIN_BODY_PX = 13   # captions and card text sit at 13; nothing that is read runs smaller
MIN_LINE_HEIGHT = 1.4
MAX_PRIMARY = 2

PROBE = """() => {
  const vis = e => { const r = e.getBoundingClientRect(), cs = getComputedStyle(e);
    return r.width > 0 && r.height > 0 && cs.visibility !== 'hidden' && cs.display !== 'none'
      && !e.closest('[hidden],.sheet:not(.on),[aria-hidden="true"],footer,.foot,.hub-foot,nav'); };
  const px = e => parseFloat(getComputedStyle(e).fontSize);
  const h1 = [...document.querySelectorAll('h1')].filter(vis);
  const h1px = h1.length ? Math.min(...h1.map(px)) : 0;
  const louder = [...document.querySelectorAll('h2,h3')].filter(vis).filter(e => px(e) > h1px + 0.5)
    .map(e => e.tagName + ' ' + px(e) + 'px: ' + e.textContent.trim().slice(0, 40));
  const own = e => [...e.childNodes].filter(n => n.nodeType === 3).map(n => n.textContent).join('').trim();
  const running = [...document.querySelectorAll('p, li, .sub')].filter(vis)
    .filter(e => (e.textContent || '').trim().length >= 20 && (own(e).length >= 12 || e.matches('p,.sub')));
  const small = running.filter(e => px(e) < %(min_px)s - 0.01)
    .map(e => px(e) + 'px ' + (e.className || e.tagName) + ': ' + e.textContent.trim().slice(0, 40));
  const tight = running.filter(e => { const l = parseFloat(getComputedStyle(e).lineHeight);
      return !isNaN(l) && l / px(e) < %(min_lh)s; })
    .map(e => (parseFloat(getComputedStyle(e).lineHeight) / px(e)).toFixed(2) + ' ' + e.textContent.trim().slice(0, 40));
  const justified = running.filter(e => getComputedStyle(e).textAlign === 'justify').length;
  const primary = [...document.querySelectorAll('.btn.primary')].filter(vis)
    .filter(e => !e.closest('[data-job],[data-apply]') && !e.hasAttribute('data-apply'))
    .filter(e => { const r = e.getBoundingClientRect(); return r.top < innerHeight && r.bottom > 0; })
    .map(e => e.textContent.trim().slice(0, 24));
  return { h1: h1.length, louder, small: small.slice(0, 5), tight: tight.slice(0, 5), justified, primary };
}""" % {"min_px": MIN_BODY_PX, "min_lh": MIN_LINE_HEIGHT}

IN_VIEW = """(sel) => [...document.querySelectorAll(sel)].some(e => { const r = e.getBoundingClientRect();
  return e.offsetParent && r.width > 0 && r.top >= 0 && r.top < innerHeight && r.bottom > 0; })"""
# Wholly on screen: a button half below the fold is a button people miss.
FULLY_IN_VIEW = """(sel) => [...document.querySelectorAll(sel)].some(e => { const r = e.getBoundingClientRect();
  return e.offsetParent && r.width > 0 && r.top >= 0 && r.bottom <= innerHeight; })"""
SHOWN = """(sel) => [...document.querySelectorAll(sel)].some(e => !!e.offsetParent && e.getBoundingClientRect().width > 0)"""


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


async def new_page(browser, w, h):
    ctx = await browser.new_context(viewport={"width": w, "height": h})
    await ctx.route("**/*googletagmanager.com/**", lambda r: r.abort())
    await ctx.route("**/*clarity.ms/**", lambda r: r.abort())
    await ctx.add_init_script("try{localStorage.setItem('guaq.consent','denied')}catch(e){}")
    return ctx, await ctx.new_page()


async def open_feed(page, base):
    await page.goto(base + "/feed?e2e_bypass=1", wait_until="domcontentloaded")
    await page.wait_for_function("!!window.__guaqTest", timeout=20000)
    await page.wait_for_function("!document.querySelector('#s-feed .sk')", timeout=30000)
    await page.wait_for_timeout(400)


async def check(base):
    fails = []

    def ok(cond, msg):
        print(f"  {'PASS' if cond else 'FAIL'}  {msg}")
        if not cond:
            fails.append(msg)

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(**({"executable_path": os.environ["PW_CHROMIUM"]}
                                              if os.environ.get("PW_CHROMIUM") else {}))
        for w, h in WIDTHS:
            print(f"\n-- {w}px --")
            for path in PAGES:
                ctx, page = await new_page(browser, w, h)
                if path.startswith("/feed"):
                    await open_feed(page, base)
                else:
                    await page.goto(base + path, wait_until="domcontentloaded")
                    await page.wait_for_timeout(1200)
                r = await page.evaluate(PROBE)
                ok(r["h1"] == 1, f"{w} {path}: one visible h1 (got {r['h1']})")
                ok(not r["louder"], f"{w} {path}: no heading louder than the h1 {r['louder']}")
                ok(not r["small"], f"{w} {path}: running text >= {MIN_BODY_PX}px {r['small']}")
                ok(not r["tight"], f"{w} {path}: line height >= {MIN_LINE_HEIGHT} {r['tight']}")
                ok(r["justified"] == 0, f"{w} {path}: no justified text")
                shown = await page.evaluate(
                    "[...document.querySelectorAll('[hidden]')].filter(e => getComputedStyle(e).display !== 'none' "
                    "&& !e.parentElement.closest('[hidden]') && !e.matches('.hero-fs-close,script,style,template'))"
                    ".map(e => e.tagName + '#' + e.id)")
                ok(not shown, f"{w} {path}: nothing marked hidden is visible {shown}")
                ok(len(r["primary"]) <= MAX_PRIMARY,
                   f"{w} {path}: <= {MAX_PRIMARY} primary buttons in the first screen {r['primary']}")
                await ctx.close()

            # landing -> live jobs, signed out, one click, no account
            ctx, page = await new_page(browser, w, h)
            await page.goto(base + "/", wait_until="domcontentloaded")
            await page.wait_for_timeout(800)
            ok(await page.evaluate(IN_VIEW, 'a[href="/jobs"]'),
               f"{w} landing: a link to live jobs in the first screen")
            link = page.locator('a[href="/jobs"]:visible').first
            if await link.count():
                await link.click()
                await page.wait_for_load_state("domcontentloaded")
                ok(page.url.rstrip("/").endswith("/jobs"), f"{w} landing: one click reaches /jobs ({page.url})")
            await ctx.close()

            # feed -> Apply, filters, plans
            ctx, page = await new_page(browser, w, h)
            await open_feed(page, base)
            if w < 640:
                apply_sel = "[data-swipe='super'], #list [data-apply]"
                ok(await page.evaluate(FULLY_IN_VIEW, apply_sel), f"{w} feed: Apply on screen, no click")
                await page.set_viewport_size({"width": SHORT_PHONE[0], "height": SHORT_PHONE[1]})
                await page.wait_for_timeout(400)
                ok(await page.evaluate(FULLY_IN_VIEW, apply_sel),
                   f"{SHORT_PHONE[0]}x{SHORT_PHONE[1]} feed: Apply still wholly on screen")
                await page.set_viewport_size({"width": w, "height": h})
                await page.wait_for_timeout(300)
            else:
                await page.locator("#list [data-job]").first.click()
                await page.wait_for_timeout(600)
                ok(await page.evaluate(IN_VIEW, ".detail-actions [data-apply]"),
                   f"{w} feed: one click shows Apply without scrolling")
                # The job opens over the whole screen with its own close button; back to
                # the feed before looking for the feed's own controls.
                await page.keyboard.press("Escape")
                await page.wait_for_timeout(400)
            ok(await page.evaluate(IN_VIEW, "#filtersToggleBtn, #filtersHide, #filtersCollapse, .filters-toggle-btn"),
               f"{w} feed: the filters control is in the first screen")
            plans_now = await page.evaluate(IN_VIEW, "#tierCta:not([hidden]), [data-pay]")
            if not plans_now:
                # The avatar menu (1101-1440px, where the header CTA yields to search).
                avatar = page.locator("#profileBtn:visible").first
                if await avatar.count():
                    await avatar.click()
                    await page.wait_for_timeout(400)
                # Scrolling to it is not a click.
                plans_now = await page.evaluate(SHOWN, "#tierCta:not([hidden]), [data-pay], #pfUpgrade, #pfUpgradeBanner")
            ok(plans_now, f"{w} feed: the plans within two clicks")
            await ctx.close()
        # Profile card pairs and the weekly plan (owner, 2026-12-24).
        ctx, page = await new_page(browser, 1280, 900)
        await page.goto(base + "/profile?e2e_bypass=1", wait_until="domcontentloaded")
        await page.wait_for_selector("#pfRows #pfSetup + *, #pfRows > .pf + #pfSetup", timeout=20000)
        await page.wait_for_timeout(1500)
        box = await page.evaluate("""() => { const r = e => e.getBoundingClientRect();
          const setup = document.querySelector('#pfSetup'), abroad = setup.previousElementSibling,
            pair = [...document.querySelectorAll('.pf-stack')];
          return { abroad: abroad.dataset.editstep === 'routes' || abroad.textContent.includes('Working abroad'), sameRow: Math.abs(r(abroad).top - r(setup).top) < 2,
            pairRow: Math.abs(r(pair[0]).top - r(pair[1]).top) < 2, pairHeight: Math.abs(r(pair[0]).height - r(pair[1]).height) < 2,
            fieldWide: r(document.querySelector('#pfRefInput')).width > 200 }; }""")
        ok(box["abroad"] and box["sameRow"], "profile: Redo onboarding sits beside Working abroad")
        ok(box["pairRow"] and box["pairHeight"], "profile: Plan and Referral code are a pair of equal height")
        ok(box["fieldWide"], "profile: the referral code field has room to type")
        await ctx.close()
        # Back lands where you came from: inside the app, and after leaving it for another page.
        ctx, page = await new_page(browser, 1280, 800)
        await open_feed(page, base)
        await page.wait_for_timeout(1500)
        await page.evaluate("window.scrollTo(0, 700)")
        await page.wait_for_timeout(300)
        was = await page.evaluate("Math.round(window.scrollY)")
        await page.evaluate("document.querySelector('.acct-item[data-go=\"profile\"]').click()")
        await page.wait_for_timeout(600)

        async def back_to(y):
            try:
                await page.wait_for_function(f"Math.abs(window.scrollY - {y}) <= 2", timeout=10000)
            except Exception:
                pass
            return await page.evaluate(
                "[Math.round(scrollY), location.pathname, document.body.className, document.documentElement.scrollHeight]")

        await page.go_back()
        now = await back_to(was)
        ok(was > 0 and abs(now[0] - was) <= 2, f"back: the feed returns to where it was ({was} -> {now})")
        # With a job open, Back from another screen must land on the same place, not restart.
        await page.locator("#list [data-job]").first.click()
        await page.wait_for_timeout(500)
        await page.evaluate("window.scrollTo(0, 300)")
        await page.wait_for_timeout(300)
        held = await page.evaluate("Math.round(window.scrollY)")
        await page.evaluate("document.querySelector('.acct-item[data-go=\"profile\"]').click()")
        await page.wait_for_timeout(600)
        ok(await page.evaluate("!document.body.classList.contains('detail-open')"),
           "back: an open job does not lock scrolling on other screens")
        await page.go_back()
        now = await back_to(held)
        ok(abs(now[0] - held) <= 2, f"back: returns beside the open job ({held} -> {now})")
        await page.keyboard.press("Escape")
        await page.wait_for_timeout(500)
        await page.evaluate(f"window.scrollTo(0, {was})")
        await page.wait_for_timeout(1500)   # closing the job may still be putting its own place back
        # Where the reader really is as they leave, which is what Back has to return to.
        left = await page.evaluate("Math.round(window.scrollY)")
        await page.goto(base + "/jobs", wait_until="domcontentloaded")
        await page.wait_for_timeout(600)
        await page.go_back(wait_until="domcontentloaded")
        await page.wait_for_function("!!window.__guaqTest && !document.querySelector('#s-feed .sk')", timeout=20000)
        now = await back_to(left)
        kept = await page.evaluate("[performance.getEntriesByType('navigation')[0].type, location.search]")
        ok(left > 0 and abs(now[0] - left) <= 2,
           f"back: returning from another page lands on the same spot ({left} -> {now} {kept})")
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
        print("\nFAILED:")
        for f in fails:
            print("  -", f)
        return 1
    print("\n[OK] UX RULES")
    return 0


if __name__ == "__main__":
    sys.exit(main())
