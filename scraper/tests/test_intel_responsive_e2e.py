"""Browser E2E for the responsive intel workspace: collapsible cards, one page scrollbar, full width,
labelled/stacked tables, the mobile drawer and bottom sheets, light and dark.

Run: python tests/test_intel_responsive_e2e.py            (spawns dashboard.py on a scratch port)
     TEST_BASE_URL=http://127.0.0.1:8113 python tests/test_intel_responsive_e2e.py
Screenshots go to $SHOT_DIR (default: tests/_shots, git-ignored by the caller).
"""
import asyncio
import os
import subprocess
import sys
import time
from pathlib import Path

from playwright.async_api import async_playwright

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from server_wait import wait_listening

PORT = 8099
BASE = os.environ.get("TEST_BASE_URL") or f"http://localhost:{PORT}"
DASHBOARD = Path(__file__).parent.parent / "dashboard.py"
URL = f"{BASE}/?e2e_bypass=1&view=intel"
SHOTS = Path(os.environ.get("SHOT_DIR") or Path(__file__).parent / "_shots")
NOISE = ("clerk", "posthog", "sentry", "favicon", "googleapis", "gstatic", "fonts.", "ERR_BLOCKED", "ERR_NAME_NOT_RESOLVED", "ERR_INTERNET", "Content Security Policy", "status of 503")
DESKTOP_TABS = {"quant": ["brief", "overview", "roles", "compare"], "vc": ["vc_home", "vc_companies", "vc_peers"], "gov": ["gov_home"], "edu": ["edu_home", "edu_catalogue", "edu_curriculum", "edu_programmes", "edu_insights", "edu_compare", "edu_report"]}

SCAN = """() => {
  const bad = [];
  document.querySelectorAll('#view-org *').forEach(e => {
    if (!e.offsetParent && getComputedStyle(e).position !== 'fixed') return;
    const cs = getComputedStyle(e);
    if (e.tagName === 'SELECT' || e.tagName === 'TEXTAREA' || e.tagName === 'INPUT') return;
    if ((cs.overflowY === 'auto' || cs.overflowY === 'scroll') && e.scrollHeight > e.clientHeight + 1 && cs.visibility !== 'hidden') {
      const r = e.getBoundingClientRect();
      if (r.width > 0 && r.height > 0) bad.push((e.id || e.className || e.tagName).toString().slice(0, 60) + ' ' + e.scrollHeight + '>' + e.clientHeight);
    }
  });
  return { bad, over: document.documentElement.scrollWidth - document.documentElement.clientWidth,
           shell: document.getElementById('intelScreen').getBoundingClientRect().width, vw: window.innerWidth };
}"""


def ours(msg):
    return not any(n.lower() in msg.lower() for n in NOISE)


async def settle(page, tab):
    try:
        await page.wait_for_function(
            """(t) => { const s = document.querySelector(`#intelScreen > section[data-itab='${t}']`);
                        // A collapsed card does not load until opened, so only cards with a box count.
                    const w = s ? [...s.querySelectorAll('.intel-wait')].filter(e => e.getClientRects().length) : [];
                    if (w[0]) w[0].scrollIntoView({behavior: 'instant', block: 'center'});  // lazy cards load near the viewport; smooth scroll never arrives when restarted each poll
                    return s && !s.hidden && s.innerText.trim().length > 20 && !s.querySelector('.ia-skel') && !w.length; }""",
            arg=tab, timeout=60000, polling=250)
    except Exception:
        # CI-only hang: say which tab never settled and what it showed.
        state = await page.evaluate("""(t) => { const s = document.querySelector(`#intelScreen > section[data-itab='${t}']`);
            return s ? [s.hidden, !!s.querySelector('.ia-skel'), s.querySelectorAll('.intel-wait').length, s.innerText.slice(0, 300)] : null; }""", tab)
        cards = await page.evaluate("""() => [[...document.querySelectorAll('.intel-wait')].map(e => {
            const h = e.closest('[id]'), r = e.getBoundingClientRect();
            return [h && h.id, e.getClientRects().length, Math.round(r.top), window.innerHeight]; }),
            window.IA && [IA.persona, IA._legacy, IA.q.length, JSON.stringify(IA.stats)]]""")
        raise AssertionError(f"tab {tab} never settled: [hidden, skeleton, waiting cards, text] = {state}\n"
                             f"waiting [id, boxes, top, viewport] and IA = {cards}\npending requests = {page.pending}")
    await page.wait_for_timeout(400)


async def new_page(browser, width, scheme, persona, height=None):
    ctx = await browser.new_context(viewport={"width": width, "height": height or (900 if width > 600 else 800)}, color_scheme=scheme)
    page = await ctx.new_page()
    errors = []
    page.pending = []  # unanswered intel reads, printed if a tab never settles
    page.on("request", lambda q: page.pending.append(q.url.split("/api/")[1][:120]) if "/api/intel/" in q.url else None)
    for ev in ("requestfinished", "requestfailed"):
        page.on(ev, lambda q: page.pending.remove(q.url.split("/api/")[1][:120]) if "/api/intel/" in q.url and q.url.split("/api/")[1][:120] in page.pending else None)
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" and ours(m.text) else None)
    page.on("pageerror", lambda e: errors.append("PAGEERROR " + str(e)))
    r = await ctx.request.post(f"{BASE}/api/intel/settings", data={"clerk_id": "dev_admin", "settings": {"persona": persona, "tours_done": [persona]}})
    assert r.ok, await r.text()
    await page.add_init_script("localStorage.setItem('guaq.ia.wizskip','1');localStorage.setItem('guaq.dashboard_theme','%s');localStorage.setItem('guaq.theme','%s');" % (scheme, scheme))
    await page.goto(URL, wait_until="domcontentloaded")
    await page.wait_for_selector("#iaNav .ia-sitem", state="attached", timeout=60000)
    return ctx, page, errors


async def go(page, tab, mobile=False):
    root = "#iaDrawer" if mobile else "#iaNav"
    if not await page.locator(f"{root} [data-itab='{tab}']").count():      # a page under a tab: reached from its More row or a link
        await page.evaluate("t => iaShow(t)", tab)
        await settle(page, tab)
        return
    if mobile:
        await page.click("#iaHdrBurger")
    if not await page.locator(f"{root} [data-itab='{tab}']").is_visible():
        await page.click(f"{root} .ia-side-more > summary")   # shared tools sit folded under "More tools"
    await page.click(f"{root} [data-itab='{tab}']")
    await settle(page, tab)


async def main():
    SHOTS.mkdir(parents=True, exist_ok=True)
    proc = None
    if not os.environ.get("TEST_BASE_URL"):
        env = os.environ.copy()
        env["ENABLE_DEV_BYPASS"] = "true"
        env.setdefault("ADMIN_EMAIL", "e2e-owner@test.local")
        env.setdefault("ADMIN_PASSWORD", "e2e-test-password")
        proc = subprocess.Popen([sys.executable, str(DASHBOARD), "--port", str(PORT)], env=env)
        wait_listening(PORT, proc)
    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)

            # ---- Desktop: full width, no inner vertical scrollbar, no page overflow --------------
            for width in (1280, 1440, 1920):
                for persona, tabs in DESKTOP_TABS.items():
                    ctx, page, errors = await new_page(browser, width, "light", persona)
                    for tab in tabs:
                        await go(page, tab)
                        r = await page.evaluate(SCAN)
                        assert not r["bad"], f"{width} {tab}: inner vertical scrollbar(s) {r['bad'][:4]}"
                        assert r["over"] <= 1, f"{width} {tab}: page overflows by {r['over']}px"
                        assert r["shell"] >= r["vw"] - 4, f"{width} {tab}: workspace is {r['shell']}px of {r['vw']}px (not full width)"
                    assert not errors, errors[:4]
                    await ctx.close()
                print(f"  [OK] desktop {width}: full width, no inner vertical scrollbar, no horizontal overflow")

            # ---- Collapsible cards: toggle, keyboard, persistence, collapse all ------------------
            ctx, page, errors = await new_page(browser, 1440, "light", "quant")
            await go(page, "overview")
            btn = page.locator("#intelScreen > section[data-itab='overview'] .ia-cc-btn").first
            assert await btn.get_attribute("aria-expanded") == "true"
            card = page.locator("#intelScreen > section[data-itab='overview'] .ia-cc").first
            await btn.focus()
            await page.keyboard.press("Enter")
            assert await btn.get_attribute("aria-expanded") == "false"
            assert await card.get_attribute("data-cc") == "0"
            hidden = await card.evaluate("c => [...c.children].filter(k => !k.classList.contains('ia-cardhead')).every(k => getComputedStyle(k).display === 'none')")
            assert hidden, "collapsed card still shows its body"
            await page.reload(wait_until="domcontentloaded")
            await page.wait_for_selector("#iaNav .ia-sitem", state="attached", timeout=60000)
            await settle(page, "overview")
            assert await page.locator("#intelScreen > section[data-itab='overview'] .ia-cc-btn").first.get_attribute("aria-expanded") == "false", "collapse state not remembered"
            await page.locator("#intelScreen > section[data-itab='overview'] .ia-cc-btn").first.click()
            assert await page.locator("#intelScreen > section[data-itab='overview'] .ia-cc-btn").first.get_attribute("aria-expanded") == "true"
            # Clicking the header text toggles too.
            await page.locator("#intelScreen > section[data-itab='overview'] .ia-cc > .ia-cardhead .sec-h").first.click()
            assert await card.get_attribute("data-cc") == "0"
            await card.locator(".ia-cc-btn").click()
            if await page.locator("#intelScreen > section[data-itab='overview'] .ia-ccbar").count():
                await page.click("#intelScreen > section[data-itab='overview'] .ia-ccbar [data-all='0']")
                n_open = await page.locator("#intelScreen > section[data-itab='overview'] .ia-cc[data-cc='1']").count()
                assert n_open == 0, "Collapse all left cards open"
                await page.click("#intelScreen > section[data-itab='overview'] .ia-ccbar [data-all='1']")
            # Long tables show the first rows and a Show all button.
            await go(page, "roles")
            await page.wait_for_selector("#iaRlTable tbody tr", timeout=30000)
            await page.screenshot(path=str(SHOTS / "desktop_1440_light_roles.png"), full_page=False)
            await go(page, "overview")
            await page.screenshot(path=str(SHOTS / "desktop_1440_light_overview.png"), full_page=False)
            print("  [OK] collapsible cards: button + header toggle, aria-expanded, remembered, collapse/expand all")
            assert not errors, errors[:4]
            await ctx.close()

            ctx, page, errors = await new_page(browser, 1440, "dark", "vc")
            await go(page, "vc_home")
            r = await page.evaluate(SCAN)
            assert not r["bad"] and r["over"] <= 1, r
            await page.screenshot(path=str(SHOTS / "desktop_1440_dark_vc_home.png"), full_page=False)
            await go(page, "roles")
            await page.screenshot(path=str(SHOTS / "desktop_1440_dark_roles.png"), full_page=False)
            await ctx.close()
            print("  [OK] dark 1440: no inner scrollbar, screenshots saved")

            # ---- Mobile 375 and 430: drawer, sheets, stacked tables, no overflow -------------------
            for scheme in ("light", "dark"):
                for width in (375, 430):
                    ctx, page, errors = await new_page(browser, width, scheme, "vc")
                    assert not await page.locator("#iaNav").is_visible()
                    assert await page.locator("#iaNavSel").count() == 0, "the tab dropdown is gone"
                    burger = page.locator("#iaHdrBurger")
                    assert await burger.is_visible()
                    bb = await burger.bounding_box()
                    assert bb["width"] >= 44 and bb["height"] >= 44, bb
                    assert await burger.get_attribute("aria-expanded") == "false"
                    # Drawer: opens, focus moves in and is trapped, Esc closes and returns focus.
                    await burger.click()
                    await page.wait_for_selector("#iaDrawer.ia-on")
                    assert await burger.get_attribute("aria-expanded") == "true"
                    await page.wait_for_timeout(300)
                    for _ in range(25):
                        await page.keyboard.press("Tab")
                        assert await page.evaluate("() => document.getElementById('iaDrawer').contains(document.activeElement)"), "focus left the drawer"
                    items = await page.locator("#iaDrawer .ia-sitem").evaluate_all("els => els.map(e => e.getBoundingClientRect().height)")
                    assert items and min(items) >= 44, items
                    await page.keyboard.press("Escape")
                    await page.wait_for_function("() => !document.getElementById('iaDrawer').classList.contains('ia-on')")
                    assert await page.evaluate("() => document.activeElement && document.activeElement.id") == "iaHdrBurger", "focus did not return to the menu button"
                    # Backdrop closes it as well.
                    await burger.click()
                    await page.wait_for_selector("#iaDrawer.ia-on")
                    await page.mouse.click(360 if width == 375 else 415, 400)
                    await page.wait_for_function("() => !document.getElementById('iaDrawer').classList.contains('ia-on')")
                    for tab in ("vc_home", "vc_companies", "vc_company", "vc_peers", "vc_screener", "vc_map", "vc_radar", "roles", "settings"):
                        await go(page, tab, mobile=True)
                        assert (await page.inner_text("#iaCurTab")).strip(), "current tab missing from the top bar"
                        r = await page.evaluate(SCAN)
                        assert r["over"] <= 1, f"{width} {scheme} {tab}: page overflows by {r['over']}px"
                    # Role explorer: chips row + filter sheet with Apply and Reset.
                    await go(page, "roles", mobile=True)
                    assert await page.locator("#iaRlChips .ia-chip").count() >= 1
                    await page.click("#iaRlOpen")
                    await page.wait_for_selector("#iaRlForm.ia-on")
                    assert await page.locator("#iaRlApply").is_visible() and await page.locator("#iaRlReset2").is_visible()
                    await page.fill("#iaRlForm [data-f='q']", "engineer")
                    await page.wait_for_function("() => !document.getElementById('iaRlN').hidden")
                    if width == 375:
                        await page.screenshot(path=str(SHOTS / f"mobile_375_{scheme}_roles_sheet.png"))
                    await page.click("#iaRlApply")
                    await page.wait_for_function("() => !document.getElementById('iaRlForm').classList.contains('ia-on')")
                    assert await page.locator("#iaRlChips [data-clear='q']").count() == 1
                    await page.click("#iaRlChips [data-clear='q']")
                    assert await page.locator("#iaRlChips [data-clear='q']").count() == 0
                    if width == 375:
                        await page.screenshot(path=str(SHOTS / f"mobile_375_{scheme}_roles.png"))
                    # Global filters sheet.
                    await go(page, "vc_companies", mobile=True)
                    await page.click("#iaFiltBtn")
                    await page.wait_for_selector("#iaFilters.ia-on")
                    await page.keyboard.press("Escape")
                    await page.wait_for_function("() => !document.getElementById('iaFilters').classList.contains('ia-on')")
                    # Tables stack: no horizontal scroll inside the card, rows are labelled.
                    await go(page, "vc_screener", mobile=True)
                    # Data rows only: on a thin database the screener can hold just a colspan placeholder row.
                    lab = await page.evaluate("""() => { const t = document.querySelector('#intelScreen section:not([hidden]) table.ia-table');
                        if (!t) return [0, 0];
                        const rows = [...t.querySelectorAll('tbody tr')].filter(r => ![...r.children].some(c => c.getAttribute('colspan')));
                        return [rows.length, [...t.querySelectorAll('tbody td[data-label]')].length]; }""")
                    assert lab[0] == 0 or lab[1] > 0, "table cells are not labelled for the stacked layout"
                    # Stacked tables hide their header, so a sort control stands in for it.
                    if lab[0] > 1:
                        assert await page.locator("#intelScreen section:not([hidden]) .ia-sortbar .ia-sortsel").first.is_visible(), "no sort control on the stacked table"
                    if width == 375:
                        await go(page, "vc_home", mobile=True)
                        await page.screenshot(path=str(SHOTS / f"mobile_375_{scheme}_vc_home.png"))
                        await page.click("#iaHdrBurger")
                        await page.wait_for_selector("#iaDrawer.ia-on")
                        await page.wait_for_timeout(300)
                        await page.screenshot(path=str(SHOTS / f"mobile_375_{scheme}_drawer.png"))
                    assert not errors, errors[:4]
                    await ctx.close()
                print(f"  [OK] mobile {scheme}: drawer (trap, Esc, backdrop, 44px), tabs, role chips + sheet, no overflow")
            # Universities on a phone: same drawer, sheets and stacked tables, no overflow, light and dark.
            for scheme in ("light", "dark"):
                ctx, page, errors = await new_page(browser, 375, scheme, "edu")
                for tab in ("edu_home", "edu_skills", "edu_concepts", "edu_catalogue", "edu_curriculum", "edu_programmes", "edu_insights", "edu_compare", "edu_report"):
                    await go(page, tab, mobile=True)
                    r = await page.evaluate(SCAN)
                    assert r["over"] <= 1, f"edu {tab} {scheme}: page overflows by {r['over']}px"
                    assert (await page.inner_text("#iaCurTab")).strip()
                    # A local filter box, when the tab has one, opens as the shared bottom sheet.
                    btn = page.locator(f"#intelScreen > section[data-itab='{tab}'] .ia-filtbtn")
                    if await btn.count() and await btn.first.is_visible():
                        await btn.first.click()
                        await page.wait_for_selector(".ia-filtbox.ia-on", timeout=5000)
                        await page.keyboard.press("Escape")
                        await page.wait_for_function("() => !document.querySelector('.ia-filtbox.ia-on')")
                assert not errors, errors[:4]
                await ctx.close()
            print("  [OK] universities tabs on a phone: drawer, sheets, no overflow")
            await browser.close()
        print("INTEL RESPONSIVE E2E PASSED")
    finally:
        if proc:
            proc.terminate()
            proc.wait(timeout=15)   # the next suite reuses the port


if __name__ == "__main__":
    asyncio.run(main())
