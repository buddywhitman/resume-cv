"""Browser E2E for the universities workspace: the placement list is saved and moves a personal list in one
step, blanks say why, and the Board of Studies note is one A4 page.

Run: python tests/test_university_workspace_e2e.py            (spawns dashboard.py on a scratch port)
     TEST_BASE_URL=http://127.0.0.1:8181 python tests/test_university_workspace_e2e.py
"""
import asyncio
import os
import re
import subprocess
import sys
from pathlib import Path

from playwright.async_api import async_playwright

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from server_wait import wait_listening

PORT = 8105
BASE = os.environ.get("TEST_BASE_URL") or f"http://localhost:{PORT}"
DASHBOARD = Path(__file__).parent.parent / "dashboard.py"
PROGRAMMES = [{"id": "cse-ug", "name": "B.Tech Computer Science", "source": "document", "document": "cse.pdf", "level": "ug", "catalogue_id": "cse",
               "skills": ["python", "sql"], "functions": ["engineering"], "categories": ["engineering/software"],
               "courses": [{"code": "CS1", "title": "Programming and Databases", "skills": ["python", "sql"]}]},
              {"id": "nursing-ug", "name": "B.Sc Nursing", "source": "catalogue", "level": "ug", "catalogue_id": "nursing_prog", "skills": ["patient care"],
               "functions": ["healthcare"], "categories": ["healthcare/nursing"], "courses": []}]
FIVE = ["edu_home", "edu_insights", "edu_curriculum", "edu_outreach", "edu_report"]
# Every tab id the workspace ever had -> the tab it now belongs to.
OLD = {"edu_home": "Overview", "edu_skills": "Curriculum", "edu_concepts": "Curriculum", "edu_catalogue": "Programmes", "edu_curriculum": "Curriculum",
       "edu_programmes": "Programmes", "edu_insights": "Programmes", "edu_compare": "Programmes", "edu_outreach": "Employers", "edu_report": "Reports"}
SETTLED = """() => { const s = document.querySelector('#intelScreen > section:not([hidden])');
    return s && s.innerText.length > 40 && ![...s.querySelectorAll('.ia-skel,.intel-wait')].some(e => e.getClientRects().length); }"""


async def open_tab(ctx, tab, errors):
    page = await ctx.new_page()
    page.on("pageerror", lambda e: errors.append(str(e)))
    await page.add_init_script("localStorage.setItem('guaq.ia.wizskip','1');")
    await page.goto(f"{BASE}/?e2e_bypass=1&view=intel#intel/{tab}", wait_until="domcontentloaded")
    return page


async def check(browser, width):
    errors = []
    ctx = await browser.new_context(viewport={"width": width, "height": 844 if width < 600 else 900}, service_workers="block")
    saved = ["Zz Saved One", "Zz Saved Two"]
    r = await ctx.request.post(f"{BASE}/api/intel/settings", data={"clerk_id": "dev_admin", "settings": {
        "persona": "edu", "tours_done": ["edu"], "edu_programmes": PROGRAMMES, "persona_prefs": {"edu": {"outreach": saved, "regions": ["country:india"]}}}})
    assert r.ok, await r.text()
    page = await open_tab(ctx, "edu_outreach", errors)
    await page.wait_for_selector("#eoTbl table .eoadd, #eoTbl table .eoed", timeout=60000)

    # The personal list moves in one step and is then empty.
    await page.click("#eoMv")
    await page.wait_for_function("!document.querySelector('#eoMv')")
    d = await (await ctx.request.get(f"{BASE}/api/edu/employers?clerk_id=dev_admin")).json()
    assert set(saved) <= {x["company"] for x in d["rows"]}, d["rows"]
    s = (await (await ctx.request.get(f"{BASE}/api/intel/settings?clerk_id=dev_admin")).json())["settings"]
    assert s["persona_prefs"]["edu"].get("outreach") == [], s["persona_prefs"]

    # A stage, a date and a contact are saved, shown, and survive a reload.
    await page.fill("#eoQ", "zz saved one")
    await page.wait_for_function("document.querySelectorAll('#eoTbl tbody tr').length === 1")
    await page.click("#eoTbl .eoed")
    await page.wait_for_selector("#eduEd.ia-on")
    await page.select_option("#eduEd [name=stage]", "Meeting booked")
    await page.fill("#eduEd [name=next_step_on]", "2026-01-05")
    await page.fill("#eduEd [name=contact]", "Typed by the office")
    await page.wait_for_timeout(300)
    box = await page.evaluate("(() => { const r = document.getElementById('eduEd').getBoundingClientRect(); return [r.left, r.right, innerWidth]; })()")
    assert box[1] <= box[2] + 1 and (width > 700 or box[0] <= 1), box
    await page.click("#eduEd [type=submit]")
    await page.wait_for_function("!document.querySelector('#eduEd.ia-on')")
    text = await page.text_content("#eoTbl tbody tr")
    assert "Meeting booked" in text and "overdue" in text, text
    assert await page.evaluate("document.activeElement.classList.contains('eoed')"), "focus did not return to the row"
    why = await page.locator("#eoTbl .ia-why").first.get_attribute("data-tip")
    assert why and len(why) > 8, why
    await page.reload()
    await page.wait_for_selector("#eoTbl table", timeout=60000)
    await page.fill("#eoQ", "zz saved one")
    await page.wait_for_selector("#eoTbl .eoed")
    d = await (await ctx.request.get(f"{BASE}/api/edu/employers?clerk_id=dev_admin")).json()
    row = next(x for x in d["rows"] if x["company"] == "Zz Saved One")
    assert (row["stage"], row["next_step_on"], row["contact"]) == ("Meeting booked", "2026-01-05", "Typed by the office"), row
    assert await page.evaluate("document.documentElement.scrollWidth - innerWidth") <= 0
    for n in saved:
        await ctx.request.post(f"{BASE}/api/edu/employers", data={"clerk_id": "dev_admin", "company": n, "remove": True})
    await page.close()

    # One A4 page, with a decision to sign and no claim about placements.
    page = await open_tab(ctx, "edu_report", errors)
    await page.wait_for_selector("#erNotes button[data-i]", timeout=60000)
    async with page.expect_popup() as pop:
        await page.click("#erNotes button[data-i='0']")
    note = await pop.value
    await note.wait_for_selector(".sign", timeout=60000)
    pdf = await note.pdf(format="A4")
    assert len(re.findall(rb"/Type\s*/Page[^s]", pdf)) == 1, "the note is longer than one page"
    body = await note.inner_text("body")
    assert "Decision" in body.title() and "does not show that adding a skill raises placements" in body
    assert not errors, errors
    await ctx.close()


async def tabs(browser, width):
    """Five tabs that share one programme, and every link made before them."""
    errors, reads = [], []
    ctx = await browser.new_context(viewport={"width": width, "height": 844 if width < 600 else 900}, service_workers="block")
    r = await ctx.request.post(f"{BASE}/api/intel/settings", data={"clerk_id": "dev_admin", "settings": {
        "persona": "edu", "tours_done": ["edu"], "edu_programmes": PROGRAMMES}})
    assert r.ok, await r.text()
    page = await open_tab(ctx, "edu_home?f.region=country:india", errors)
    page.on("request", lambda q: reads.append(q.url) if "/api/intel/" in q.url and "/settings" not in q.url else None)
    await page.wait_for_selector("#ehP .ia-pfgo", timeout=60000)
    await page.wait_for_function(SETTLED)
    names = await page.evaluate("[...document.querySelectorAll('#iaNav .ia-sgrp:not(.ia-side-more) [data-itab]')].map(b => b.dataset.itab)")
    assert names == FIVE, names

    # Choose a programme once; every tab answers for it, within the card limits, and a return asks for nothing.
    await page.locator("#ehP .ia-pfgo", has_text="Computer Science").first.click()
    await page.wait_for_selector("#eiK .ia-kpi", timeout=60000)
    for tab in FIVE:
        await page.evaluate("t => iaShow(t)", tab)
        await page.wait_for_function(SETTLED, timeout=60000)
        got = await page.evaluate("""() => { const s = document.querySelector('#intelScreen > section:not([hidden])');
            const open = e => { for (let d = e.parentElement; d; d = d.parentElement) if (d.tagName === 'DETAILS' && !d.open) return false; return true; };
            const cards = [...s.querySelectorAll('.ia-card:not(.ia-ccedit)')].filter(c => c.getClientRects().length && open(c));
            return { cards: cards.length, kpis: s.querySelectorAll('.ia-kpis').length, kpi: s.querySelectorAll('.ia-kpi').length,
                     chip: [...document.querySelectorAll('#iaFChips [data-k=prog]')].map(c => c.textContent), over: document.documentElement.scrollWidth - innerWidth }; }""")
        assert got["cards"] <= 5 and got["kpis"] <= 1 and got["kpi"] <= 4, (tab, got)
        assert len(got["chip"]) == 1 and "Computer Science" in got["chip"][0], (tab, got)
        assert "f.prog=cse-ug" in page.url and got["over"] <= 0, (tab, page.url, got)
    before = len(reads)
    for tab in FIVE:
        await page.evaluate("t => iaShow(t)", tab)
        await page.wait_for_function(SETTLED, timeout=60000)
    assert len(reads) == before, f"returning to a tab asked again: {reads[before:]}"

    # Back restores the tab and the height it was left at.
    await page.evaluate("iaShow('edu_insights')")
    await page.wait_for_function(SETTLED)
    await page.evaluate("window.scrollTo(0, 420)")
    y = await page.evaluate("scrollY")
    await page.evaluate("iaShow('edu_outreach')")
    await page.wait_for_function(SETTLED)
    await page.go_back()
    await page.wait_for_function("y => IA.tab === 'edu_insights' && Math.abs(scrollY - y) < 3", arg=y, timeout=10000)

    # A copied address: the same tab, filters and programme for someone who has not saved it.
    url = page.url
    other = await browser.new_context(viewport={"width": width, "height": 900}, service_workers="block")
    await other.request.post(f"{BASE}/api/intel/settings", data={"clerk_id": "dev_admin", "settings": {"persona": "edu", "tours_done": ["edu"]}})
    seat = await other.new_page()
    await seat.add_init_script("localStorage.setItem('guaq.ia.wizskip','1');")
    await seat.goto(url, wait_until="domcontentloaded")
    await seat.wait_for_selector("#eiK .ia-kpi", timeout=60000)
    await seat.wait_for_function("[...document.querySelectorAll('#iaFChips button')].some(b => /Computer Science/.test(b.textContent)) && [...document.querySelectorAll('#iaFChips button')].some(b => /India/.test(b.textContent))")
    assert "edu_insights" in seat.url

    # Every old link opens, under the right tab, with its filters and programme.
    for old, parent in OLD.items():
        await seat.goto("about:blank")
        await seat.goto(f"{BASE}/?e2e_bypass=1&view=intel#intel/{old}?f.region=country:india&t.prog=c:cse", wait_until="domcontentloaded")
        await seat.wait_for_function("t => window.IA && IA.tab === t && document.querySelector(`#intelScreen > section[data-itab='${t}']`) && !document.querySelector(`#intelScreen > section[data-itab='${t}']`).hidden", arg=old, timeout=60000)
        got = await seat.evaluate("""() => ({ on: [...document.querySelectorAll('#iaNav [aria-current=true]')].map(b => b.textContent), region: IA.f.region, prog: IA.f.prog })""")
        assert got == {"on": [parent], "region": ["country:india"], "prog": ["c:cse"]}, (old, got)
    await other.close()
    errors = [e for e in errors if "localStorage" not in e]
    assert not errors, errors
    await ctx.close()


async def main():
    proc = None
    if not os.environ.get("TEST_BASE_URL"):
        env = dict(os.environ, ENABLE_DEV_BYPASS="true")
        proc = subprocess.Popen([sys.executable, str(DASHBOARD), "--port", str(PORT)], env=env)
        wait_listening(PORT, proc)
    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            for width in (1440, 390):
                await tabs(browser, width)
                await check(browser, width)
                print(f"universities workspace OK at {width}px")
            await browser.close()
    finally:
        if proc:
            proc.terminate()


if __name__ == "__main__":
    asyncio.run(main())
