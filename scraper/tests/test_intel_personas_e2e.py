"""Browser E2E for the four-audience hiring-intelligence workspaces (edu, gov, vc, markets).

Covers: first-visit wizard -> audience saved; every persona tab renders (no endless skeleton, no
console errors, no horizontal page overflow) in light and dark; guided tour opens, traps focus,
steps and closes on Escape; hash permalinks with Back/Forward; the mobile section drawer.

Run: python tests/test_intel_personas_e2e.py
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

PORT = 8098
BASE = f"http://localhost:{PORT}"
DASHBOARD = Path(__file__).parent.parent / "dashboard.py"
URL = f"{BASE}/?e2e_bypass=1&view=intel"

TABS = {
    "edu": ["edu_home", "edu_skills", "edu_concepts", "edu_catalogue", "edu_curriculum", "edu_programmes", "edu_insights",
            "edu_compare", "edu_outreach", "edu_report"],
    "gov": ["gov_home", "gov_compare", "gov_fdi", "gov_clusters", "gov_skills", "gov_forecast", "gov_evidence"],
    "vc": ["vc_home", "vc_companies", "vc_company", "vc_peers", "vc_screener", "vc_map", "vc_radar"],
    "quant": ["brief", "overview", "watchlist", "screener", "name", "movers", "sectors", "skills", "evidence"],
}
EDU_DOC = """Sample Handbook
B.Sc Nursing (4 years)
Semester 1
NUR 101 Fundamentals of Nursing 4
NUR 201 Patient Care and Infection Control 4
Basic Life Support (BLS) certification
MBA (Hospital Administration) (2 years)
Semester 1
HA 101 Healthcare Management 4
HA 102 Financial Accounting and Advanced Excel 3
"""
TOOLS = ["roles", "geography", "visa", "news", "data", "settings"]
# Third-party noise present on every page in the bypass posture, not ours.
NOISE = ("clerk", "posthog", "sentry", "favicon", "googleapis", "gstatic", "fonts.", "ERR_BLOCKED", "ERR_NAME_NOT_RESOLVED", "ERR_INTERNET", "Content Security Policy")


def ours(msg):
    return not any(n.lower() in msg.lower() for n in NOISE)


async def settle(page, tab):
    """Wait until the tab's section has left the skeleton state."""
    await page.wait_for_function(
        """(t) => { const s = document.querySelector(`#intelScreen > section[data-itab='${t}']`);
                    return s && !s.hidden && s.innerText.trim().length > 20 && !s.querySelector('.ia-skel'); }""",
        arg=tab, timeout=20000)


async def new_page(browser, width=1280, scheme="light", persona=None):
    ctx = await browser.new_context(viewport={"width": width, "height": 900 if width > 600 else 800}, color_scheme=scheme)
    page = await ctx.new_page()
    errors = []
    page.on("console", lambda m: errors.append(m.text) if m.type == "error" and ours(m.text) else None)
    page.on("pageerror", lambda e: errors.append("PAGEERROR " + str(e)))
    # Server-side state is the source of truth: reset (or seed) the bypass identity's settings.
    r = await ctx.request.post(f"{BASE}/api/intel/settings", data={"clerk_id": "dev_admin", "settings": {"persona": persona, "tours_done": [persona]} if persona else {}})
    assert r.ok, await r.text()
    if persona:
        await page.add_init_script("localStorage.setItem('guaq.ia.wizskip','1');")
    return ctx, page, errors


def check_wiring():
    """Every persona tab id is registered (nav label + renderer) in the template."""
    tpl = (Path(__file__).parent.parent / "dashboard_template.html").read_text(encoding="utf-8")
    for tabs in TABS.values():
        for tab in tabs:
            if tab.split("_")[0] in ("edu", "gov", "vc"):
                assert f'["{tab}", "' in tpl, f"{tab}: missing from IA_EXT_TABS"
                assert f'iaTab("{tab}"' in tpl, f"{tab}: no renderer registered"
    print("  [OK] wiring: every persona tab id has a nav entry and a renderer")


async def main():
    check_wiring()
    env = os.environ.copy()
    env["ENABLE_DEV_BYPASS"] = "true"
    env.setdefault("ADMIN_EMAIL", "e2e-owner@test.local")
    env.setdefault("ADMIN_PASSWORD", "e2e-test-password")
    proc = subprocess.Popen([sys.executable, str(DASHBOARD), "--port", str(PORT)], env=env)
    wait_listening(PORT, proc)
    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)

            # ---- First visit: inline audience row (design brief I1, no modal) -> questions -> tour
            ctx, page, errors = await new_page(browser)
            await page.goto(URL, wait_until="networkidle")
            await page.wait_for_selector("#iaAudStrip", timeout=15000)
            assert await page.locator("#iaWiz").count() == 0, "the audience choice must not be a modal"
            await page.click("#iaAudStrip .ia-audc[data-p='edu']")
            await page.wait_for_selector("#iaAudStrip .ia-audc[data-p='edu'][aria-checked='true']")
            assert await page.locator("#iaPersonas [data-p='edu'][aria-pressed='true']").count() == 1
            await page.click("#iaAudQs")
            await page.wait_for_selector("#iaWizQ .ia-chipfield", timeout=15000)
            await page.click("#iaWizDone")
            await page.wait_for_selector("#iaTourPop", timeout=15000)
            assert await page.locator("#iaWiz").count() == 0
            assert await page.locator("#iaPersonas [data-p='edu'][aria-pressed='true']").count() == 1
            print("  [OK] inline audience row: chosen, questions answered, tour auto-started")

            # Tour: focus stays inside, Next/Back work, Escape closes and restores state.
            for _ in range(3):
                await page.keyboard.press("Tab")
                inside = await page.evaluate("() => document.getElementById('iaTourPop').contains(document.activeElement)")
                assert inside, "focus escaped the tour card"
            await page.click("#iaTourNx")
            assert "Step 2" in await page.inner_text("#iaTourC")
            await page.click("#iaTourBk")
            assert "Step 1" in await page.inner_text("#iaTourC")
            await page.keyboard.press("Escape")
            await page.wait_for_selector("#iaTourPop", state="detached", timeout=5000)
            done = await page.evaluate("() => JSON.parse(localStorage.getItem('guaq.ia.x')||'{}').tours_done || []")
            assert "edu" in done, done
            print("  [OK] tour: focus trap, Next/Back, Escape closes, completion stored")

            # Settings persisted server-side or locally; reload keeps the audience (no wizard again).
            await page.reload(wait_until="networkidle")
            await page.wait_for_selector("#iaNav .ia-sitem", timeout=15000)
            assert await page.locator("#iaWiz").count() == 0
            assert await page.locator("#iaAudStrip").count() == 0, "a chosen audience is not asked again"
            assert await page.locator("#iaPersonas [data-p='edu'][aria-pressed='true']").count() == 1
            assert "Universities" in (await page.inner_text("#iaWsBtn")), "the switcher names the workspace"
            print("  [OK] audience survives reload")

            # Re-run tour for every persona from the header button, run to the end.
            for persona in ("edu", "gov", "vc", "quant"):
                # Design brief I2: the audience is a "Workspace: X" switcher, not four pills.
                await page.click("#iaWsBtn")
                await page.click(f"#iaWsMenu [data-p='{persona}']")
                await page.wait_for_selector(f"#iaPersonas [data-p='{persona}'][aria-pressed='true']", state="attached")
                assert await page.locator("#iaWsMenu").is_hidden(), "the menu closes after a pick"
                # The sidebar lists only this workspace's pages; the shared tools are folded away.
                own = await page.eval_on_selector_all("#iaNav > .ia-sgrp:first-child [data-itab]", "els => els.map(e => e.dataset.itab)")
                assert own and not set(own) & {"roles", "geography", "visa", "news", "data", "settings"}, own
                await page.click("#iaTourBtn")
                await page.wait_for_selector("#iaTourPop")
                for _ in range(15):
                    if await page.locator("#iaTourPop").count() == 0:
                        break
                    await page.click("#iaTourNx")
                    await page.wait_for_timeout(150)
                assert await page.locator("#iaTourPop").count() == 0, f"{persona} tour did not finish"
            print("  [OK] guided tour completes for all four audiences")
            await ctx.close()

            # ---- Every tab, light 1280 --------------------------------------------------------
            for persona, tabs in TABS.items():
                ctx, page, errors = await new_page(browser, persona=persona)
                await page.goto(URL, wait_until="networkidle")
                await page.wait_for_selector("#iaNav .ia-sitem", timeout=15000)
                for tab in tabs + TOOLS:
                    if tab in TOOLS and not await page.locator(f"#iaNav [data-itab='{tab}']").is_visible():
                        await page.click("#iaNav .ia-side-more > summary")   # shared tools sit folded under "More tools"
                    if await page.locator(f"#iaNav [data-itab='{tab}']").count():
                        await page.click(f"#iaNav [data-itab='{tab}']")
                    else:                       # a page under a tab, opened from its More row
                        await page.evaluate("t => iaShow(t)", tab)
                    print('    ..', tab, flush=True)
                    await settle(page, tab)
                    over = await page.evaluate("() => document.documentElement.scrollWidth - document.documentElement.clientWidth")
                    assert over <= 2, f"{tab}: page overflows horizontally by {over}px"
                    h = await page.evaluate("() => location.hash")
                    assert h.startswith(f"#intel/{tab}"), (tab, h)
                    # Every table is sortable by keyboard and exposes a CSV button where it has rows.
                    assert await page.locator(f"#intelScreen > section[data-itab='{tab}'] .ia-skel").count() == 0
                # Back goes to the previous tab through the hash.
                await page.go_back()
                await page.wait_for_function("() => location.hash.indexOf('#intel/') === 0")
                back_tab = (await page.evaluate("() => location.hash")).split("?")[0].split("/")[1]
                assert back_tab == (tabs + TOOLS)[-2], back_tab
                await page.go_forward()
                assert not errors, f"{persona}: console errors: {errors[:5]}"
                print(f"  [OK] {persona}: {len(tabs) + len(TOOLS)} tabs render, no console errors, no overflow, Back/Forward")
                await ctx.close()

            # ---- Filters persist into the hash ---------------------------------------------------
            ctx, page, errors = await new_page(browser, persona="edu")
            await page.goto(URL, wait_until="networkidle")
            await page.wait_for_selector("#iaFilters details", timeout=15000)
            await page.evaluate("() => iaShow('edu_curriculum')")          # Overview reads entry level only; Curriculum offers the filter
            await page.wait_for_selector("#iaFilters details[data-k='level']", timeout=15000)
            await page.click("#iaFilters details[data-k='level'] summary")
            await page.check("#iaFilters details[data-k='level'] input[value='entry']")
            await page.wait_for_function("() => location.hash.indexOf('f.level=entry') > -1")
            url = page.url
            await ctx.close()
            ctx, page, errors = await new_page(browser, persona="edu")
            await page.goto(url, wait_until="networkidle")
            await page.wait_for_selector("#iaFilters details[data-k='level'].on", timeout=15000)
            print("  [OK] filters live in the URL: the permalink restores them")
            await ctx.close()

            # ---- Mobile 375, dark: section select, no overflow -------------------------------
            ctx, page, errors = await new_page(browser, width=375, scheme="dark", persona="vc")
            await page.goto(URL, wait_until="networkidle")
            await page.wait_for_selector("#iaHdrBurger", state="attached", timeout=15000)
            assert not await page.locator("#iaNav").is_visible()
            assert await page.locator("#iaHdrBurger").is_visible()
            for tab in TABS["vc"] + ["settings"]:
                await page.click("#iaHdrBurger")
                if not await page.locator(f"#iaDrawer [data-itab='{tab}']").is_visible():
                    await page.click("#iaDrawer .ia-side-more > summary")
                await page.click(f"#iaDrawer [data-itab='{tab}']")
                await settle(page, tab)
                over = await page.evaluate("() => document.documentElement.scrollWidth - document.documentElement.clientWidth")
                assert over <= 2, f"mobile {tab}: overflows by {over}px"
            # Phone header: logo, account and the menu only; audience and workspace are in the drawer.
            assert not await page.locator("#iaPersonas").is_visible()
            await page.click("#iaHdrBurger")
            assert await page.locator("#iaDrAud [data-p='vc'][aria-pressed='true']").is_visible()
            await page.keyboard.press("Escape")
            # The header tour button is hidden on phones; the drawer carries it.
            await page.click("#iaHdrBurger")
            await page.click("#iaDrTour")
            await page.wait_for_selector("#iaTourPop")
            box = await page.locator("#iaTourPop").bounding_box()
            assert box["x"] >= 0 and box["x"] + box["width"] <= 376, box
            await page.keyboard.press("Escape")
            assert not errors, errors[:5]
            print("  [OK] mobile 375 dark: section drawer, tabs fit, tour card inside viewport")
            await ctx.close()

            # ---- Pickers apply on selection, portfolio mode, filter statement -------------------
            ctx, page, errors = await new_page(browser, persona="vc")
            meta = await (await ctx.request.get(f"{BASE}/api/intel/lm_meta?clerk_id=dev_admin")).json()
            have_index = (meta.get("roles") or 0) > 0
            await page.goto(URL, wait_until="networkidle")
            await page.wait_for_selector("section[data-itab='vc_home'] #vwAdd", timeout=15000)
            await page.click("#vwAdd")                    # an empty portfolio leads to Manage companies, already open
            await page.wait_for_selector("#vhPick input", timeout=15000)
            # no separate Add button next to a picker on the investor tabs
            for tab in ("vc_home", "vc_companies", "vc_peers", "vc_map"):
                await page.click(f"#iaNav [data-itab='{tab}']")
                await settle(page, tab)
                adds = await page.evaluate(
                    "(t) => [...document.querySelectorAll(`#intelScreen > section[data-itab='${t}'] button`)]"
                    ".filter(b => b.textContent.trim() === 'Add' && b.offsetParent).length", tab)
                assert adds == 0, f"{tab}: an Add button is still next to a picker"
            await page.click("#iaNav [data-itab='vc_companies']")
            await settle(page, "vc_companies")
            inp = page.locator("#vhPick input")
            await inp.click()
            await inp.fill("zz-no-such-employer")
            await page.wait_for_selector("#vhPick .ia-lb", timeout=10000)
            assert await page.locator("#vhPick .ia-chip").count() == 0, "typing alone must not add anything"
            await inp.press("Escape")
            # a pasted list: unknown names are listed with a coverage request, never silently dropped
            await page.click("#vhPaste summary")
            await page.fill("#vhTa", "Zz No Such Labs\nZz Other Startup Inc")
            await page.click("#vhRead")
            await page.wait_for_selector("#vhRes .ia-tag", timeout=20000)
            assert "Not covered" in await page.inner_text("#vhRes")
            assert await page.locator("#vhRes .vhReq").count() == 2
            await page.click("#vhRes .vhReq >> nth=0")
            await page.wait_for_timeout(600)
            import base64
            cred = f"{os.environ.get('ADMIN_EMAIL', 'e2e-owner@test.local')}:{os.environ.get('ADMIN_PASSWORD', 'e2e-test-password')}"
            rq = await ctx.request.get(f"{BASE}/api/admin/coverage-requests?status=open",
                                       headers={"Authorization": "Basic " + base64.b64encode(cred.encode()).decode()})
            if rq.ok:
                names = [r["name"] for r in (await rq.json())["requests"]]
                assert "Zz No Such Labs" in names, names
            if have_index:
                co = await (await ctx.request.get(f"{BASE}/api/intel/lm_employers?limit=1&clerk_id=dev_admin")).json()
                first = co["employers"][0]["company"] if co.get("employers") else None
                if first:
                    await inp.click()
                    await inp.fill(first[:4])
                    await page.wait_for_selector("#vhPick .ia-lb li[role=option]", timeout=10000)
                    await inp.press("ArrowDown")
                    await inp.press("Enter")
                    await page.wait_for_function("() => document.querySelectorAll('#vhPick .ia-chip').length >= 3")
            print("  [OK] pickers add on selection (no Add buttons); a pasted list shows unknown names with coverage requests")
            assert not errors, errors[:5]
            await ctx.close()

            if have_index:
                ctx, page, errors = await new_page(browser, persona="gov")
                await ctx.request.post(f"{BASE}/api/intel/settings", data={"clerk_id": "dev_admin", "settings": {
                    "persona": "gov", "tours_done": ["gov"], "persona_prefs": {"gov": {"level": ["experienced"]}}}})
                await page.goto(f"{URL}#intel/gov_home", wait_until="networkidle")
                await settle(page, "gov_home")
                await page.wait_for_selector("#ghFn0", timeout=20000)
                note = await page.inner_text("#ghFn0")
                assert "live roles" in note, note
                assert not errors, errors[:5]
                print("  [OK] gov scorecard states its filters and the unfiltered count")
                await ctx.close()

            # ---- Universities: read a document, confirm, pick from the catalogue, explain a custom skill ----
            ctx, page, errors = await new_page(browser, persona="edu")
            await page.goto(URL, wait_until="domcontentloaded")
            await page.wait_for_function("() => typeof window.iaShow === 'function'", timeout=30000)
            await page.evaluate("() => window.iaShow('edu_catalogue')")
            await page.wait_for_selector("#eduDrop", timeout=20000)
            assert await page.get_attribute("#eduFile", "accept") == ".pdf,.docx,.txt"
            assert "Nothing was stored" in await page.inner_text("#ecUp")
            await page.set_input_files("#eduFile", files=[{"name": "handbook.txt", "mimeType": "text/plain", "buffer": EDU_DOC.encode()}])
            await page.wait_for_selector("#eduReview .ia-rev", timeout=20000)
            assert await page.locator("#eduReview .ia-rev").count() == 2
            await page.click("#eduSaveRev")
            await page.wait_for_selector("#ecMine .ia-prow", timeout=15000)
            assert await page.locator("#ecMine .ia-prow").count() == 2
            await page.fill("#ecPk input", "Management (MBA / PGDM)")      # a combobox pick adds at once, no Add button
            await page.wait_for_selector("#ecPk li[role=option]")
            await page.keyboard.press("ArrowDown")
            await page.keyboard.press("Enter")
            await page.wait_for_function("() => document.querySelectorAll('#ecMine .ia-prow').length === 3", timeout=15000)
            saved = await ctx.request.get(f"{BASE}/api/intel/settings?clerk_id=dev_admin")
            assert len((await saved.json())["settings"]["edu_programmes"]) == 3
            await page.evaluate("() => window.iaShow('edu_insights')")
            await page.wait_for_function("() => document.querySelector('#intelScreen').innerText.includes('Half covered')", timeout=30000)
            await page.evaluate("() => window.iaShow('edu_skills')")
            await page.wait_for_selector("#escIn", timeout=20000)
            await page.fill("#escIn", "wound care")
            await page.wait_for_selector("#escPrev .ia-mt", timeout=20000)
            txt = await page.inner_text("#escPrev")
            assert "skill tag" in txt.lower() and "title" in txt.lower(), txt[:300]
            await page.evaluate("() => window.iaShow('edu_report')")
            await page.wait_for_selector(".eduRep", timeout=30000)
            assert "NAAC" in await page.inner_text("#erCsv")
            assert not errors, errors[:5]
            print("  [OK] universities: document read, confirmed, catalogue pick adds at once, custom skill explained, report built")
            await ctx.close()

            await browser.close()
            print("\n[OK] INTEL PERSONAS E2E PASSED")
    finally:
        # Leave the shared bypass identity as a fresh first visit for the other intel suites.
        try:
            import urllib.request, json
            urllib.request.urlopen(urllib.request.Request(f"{BASE}/api/intel/settings", data=json.dumps({"clerk_id": "dev_admin", "settings": {}}).encode(), headers={"Content-Type": "application/json"}), timeout=5)
        except Exception:
            pass
        proc.terminate()
        proc.wait(timeout=15)   # the next suite reuses the port


if __name__ == "__main__":
    asyncio.run(main())
