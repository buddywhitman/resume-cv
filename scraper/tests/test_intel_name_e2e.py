"""Browser E2E for Name and Evidence (#873), on the invented market of panel_fixture.py and the real server.

Checks what a reader relies on: every number on a name opens its postings without typing the name again and the list
has that many, the days nobody read are marked, our own dated changes are on the chart and in the list, the growth
split says it is our proxy with its rule and both counts, a flag when the roles are not the issuer's, old Compare,
Geography and Data links open the matching section, 500 pasted lines each get a verdict, no sideways scroll.

Run: python tests/test_intel_name_e2e.py
"""
import asyncio
import datetime as dt
import os
import re
import subprocess
import sys
import tempfile
import urllib.parse
from pathlib import Path

import psycopg2
from playwright.async_api import TimeoutError as PlaywrightTimeout, async_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
import entities
import market_brief
from panel_fixture import SCHEMA, Market
from server_wait import wait_listening

PORT = int(os.environ.get("NAME_E2E_PORT", "8167"))
BASE = f"http://localhost:{PORT}"
DB = os.environ.get("DATABASE_URL", "postgresql://postgres@localhost:5432/job_alerts")
SIZES = ((1440, "light"), (390, "dark"))
NAME, EVID = "section[data-itab='name']", "section[data-itab='evidence']"
SHOTS = os.environ.get("SHOT_DIR")
CO = "Demo 03 Services"
TODAY = ""          # the fixture's newest day, as the page writes it


def seed(conn):
    """Demo 03: a line with two unread days, and most of its roles at an entity that is not the issuer."""
    m = Market(conn)
    day = m.today
    at = lambda back: dt.datetime.combine(day - dt.timedelta(days=back), dt.time(9), tzinfo=dt.timezone.utc)
    m.run("UPDATE company_entities SET parent = 'demo 03' WHERE raw_company = %s", CO)
    m.run("UPDATE company_daily SET observed = FALSE, read_state = 'failed' WHERE company LIKE 'Demo 03%%' AND snapshot_date BETWEEN %s AND %s", day - dt.timedelta(days=31), day - dt.timedelta(days=30))
    m.run("UPDATE panel_coverage SET read_states = '{\"complete\": 20, \"partial\": 3, \"failed\": 1}', targets_attempted = 24, targets_ok = 20, jobs_active = 9000 WHERE snapshot_date > %s", day - dt.timedelta(days=20))
    n = 0
    for i in range(30):
        again = i < 6
        spans = [(50, 25), (12, None)] if again else [(4 + i % 20, None)]
        for first, closed in spans:
            n += 1
            m.run("INSERT INTO jobs (fingerprint, target_id, company, title, location, location_scope, category_path, tech_stack, url, scraped_at, is_active, last_seen_at, closed_at, closed_reason) "
                  "VALUES (%s, 'fx-3', %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)", f"e{n}", CO, f"Engineer {i}", "Pune, India" if i % 3 else "Austin, TX", "india" if i % 3 else "usa",
                  "engineering/software" if i % 2 else "sales/account", ["sap", "python"] if i % 2 else ["salesforce"], f"https://example.com/e{n}", at(first), closed is None, at(closed or 0), at(closed) if closed else None, None)
    return m


async def ready(page, sel, timeout=30000):
    try:
        await page.wait_for_selector(sel, timeout=timeout)
    except PlaywrightTimeout:
        shown = await page.evaluate("[...document.querySelectorAll('section[data-itab]:not([hidden])')].map(s => s.dataset.itab + ': ' + s.innerText.slice(0, 1200)).join('\\n---\\n')")
        raise AssertionError(f"{sel} never came at {page.url}\nPage errors: {page.errors}\nLast answers: {page.answers[-12:]}\nOn the page: {shown or '(no open section)'}") from None


async def no_sideways(page, label):
    w = await page.evaluate("[document.documentElement.scrollWidth, innerWidth]")
    assert w[0] <= w[1] + 1, f"{label}: page is {w[0]}px wide in {w[1]}px"


async def go(page, path):
    await page.goto(f"{BASE}/?view=intel&e2e_bypass=1{path}", wait_until="domcontentloaded")
    await page.reload(wait_until="domcontentloaded")


async def one(pw, width, theme):
    phone = width < 800
    br = await pw.chromium.launch()
    ctx = await br.new_context(viewport={"width": width, "height": 900}, color_scheme=theme)
    await ctx.add_init_script("try{localStorage.setItem('theme','%s');localStorage.setItem('guaq.consent','no');['edu','gov','vc','quant'].forEach(function(p){localStorage.setItem('guaq.ia.tour.'+p,'1')})}catch(e){}" % theme)
    page = await ctx.new_page()
    errors = page.errors = []
    page.on("pageerror", lambda e: errors.append((getattr(e, "stack", None) or str(e))[:600]))
    page.answers = []       # for ready()'s message when a wait runs out
    page.on("response", lambda r: page.answers.append((r.status, r.url[len(BASE):][:110])) if "/api/intel/" in r.url else None)
    await go(page, "#intel/name?t.n=T%3ADEMO03")
    await ready(page, f"{NAME} #nmL svg")
    text = await page.inner_text(NAME)

    # who is behind it, the proxy with its rule and both counts
    assert "belong to an entity that is not the issuer" in text, text[:600]
    assert re.search(r"our proxy", text, re.I) and f"{market_brief.AGAIN_DAYS} days before" in text
    pair = await page.locator("#nmG .nm-two b").all_inner_texts()
    assert [int(x) for x in pair] == [24, 6], pair

    # two days nobody read are marked, and each dated change of ours is listed with where it is
    assert await page.locator("#nmL .ia-gap").count() == 2
    log = await page.locator("#nmC li").count()
    drawn = await page.locator("#nmL .ia-annot.m-ours").count()
    said = await page.locator("#nmC li", has_text="on the chart").count()
    slant = await page.eval_on_selector_all("#nmL .ia-annot", "a => a.filter(l => !l.getAttribute('x1') || l.getAttribute('x1') !== l.getAttribute('x2')).length")
    assert slant == 0, f"{slant} marks are not upright"
    assert log >= drawn == said > 0, (log, drawn, said)

    # every number opens a list of that many postings, for this name
    cards = page.locator("#nmF .ia-ev, #nmPt .ia-ev, #nmS .ia-ev, #nmG .ia-ev")
    count = await cards.count()
    assert count >= 8, count
    for i in range(0, count, 1 if not phone else 4):
        b = cards.nth(i)
        want = int((await b.inner_text()).replace(",", ""))
        await b.scroll_into_view_if_needed()
        await b.click()
        await ready(page, "#iaEv .bf-tie")
        assert (await page.inner_text("#iaEvT")).strip() == "DEMO03"
        q = urllib.parse.parse_qs(urllib.parse.unquote(page.url.split("d=", 1)[1]))
        assert q["entity"] == ["T:DEMO03"], q
        rows = await page.locator("#iaEv .ia-ev-l > li").count()
        assert rows == min(want, 25), (i, want, rows)
        await page.keyboard.press("Escape")
        await page.wait_for_function("!document.body.classList.contains('ia-evon')")
    await no_sideways(page, "name")
    if SHOTS:
        Path(SHOTS).mkdir(exist_ok=True)
        await page.screenshot(path=f"{SHOTS}/name_{width}_{theme}.png", full_page=True)

    # the sections: the name goes along, and an old link lands on its section
    await page.click(f"{NAME} [data-fam='compare']")
    await page.wait_for_function("document.querySelector('#iaCmpChips').textContent.includes('DEMO03')")
    await page.click("section[data-itab='compare'] [data-fam='geography']")
    await page.wait_for_function("document.querySelector('#iaGeoTitle').textContent.includes('DEMO03')")
    for old, parent in (("compare", "name"), ("geography", "name"), ("data", "evidence")):
        await go(page, f"#intel/{old}")
        await ready(page, f"section[data-itab='{old}']:not([hidden]) .ia-fam [aria-pressed='true']")
        if not phone:
            assert await page.locator(f"#iaNav [data-itab='{parent}'][aria-current='true']").count() == 1, old
            assert await page.locator(f"#iaNav [data-itab='{old}']").count() == 0, old
        await no_sideways(page, old)

    # evidence, and 500 pasted lines
    await go(page, "#intel/evidence")
    await ready(page, f"{EVID} #evS li")
    pv = await page.locator("#evS .nm-pv > li").count()
    assert pv >= 8 and await page.locator("#evS .nm-pv > li code").count() >= pv
    assert "No run recorded yet" in await page.inner_text("#evP2")
    assert await page.locator("#evC li").count() == log, log
    kpi = await page.locator("#evOut .ia-kpi").first.inner_text()
    assert "83.3%" in kpi and TODAY in kpi, (TODAY, kpi)
    names = [s for s in sorted(entities.SYMBOLS)][:499] + ["Nobody Knows Ltd"]
    await page.fill("#evP", "\n".join(names))
    await page.click("#evF button[type=submit]")
    await ready(page, "#evR .ia-table")
    heads = await page.locator("#evR .ia-seg button").all_inner_texts()
    counts = [int(re.sub(r"\D", "", h)) for h in heads]
    assert counts[0] == 500 and sum(counts[1:]) == 500, heads
    await page.locator("#evR .ia-seg button", has_text="Ambiguous").click()
    await no_sideways(page, "evidence")
    if SHOTS:
        await page.screenshot(path=f"{SHOTS}/evidence_{width}_{theme}.png", full_page=True)
    assert not errors, errors
    await br.close()
    print(f"  ok {width} {theme}")


async def main():
    conn = psycopg2.connect(DB)
    m = seed(conn)
    global TODAY
    TODAY = f"{m.today.day} {m.today:%b}"
    env = dict(os.environ, ENABLE_DEV_BYPASS="true", DATABASE_URL=DB + ("&" if "?" in DB else "?") + "options=" + urllib.parse.quote(f"-csearch_path={SCHEMA},public"),
               FEED_INDEX_SNAPSHOT=os.path.join(tempfile.mkdtemp(), "ix"))
    log = tempfile.TemporaryFile()
    srv = subprocess.Popen([sys.executable, "dashboard.py", "--port", str(PORT)], cwd=os.path.dirname(HERE), env=env, stdout=subprocess.DEVNULL, stderr=log)
    try:
        wait_listening(PORT, srv)
        async with async_playwright() as pw:
            await asyncio.gather(*(one(pw, w, t) for w, t in SIZES))
    except BaseException:
        log.seek(0)
        print("Server log:\n" + "\n".join(l for l in log.read().decode(errors="replace").splitlines() if "[INFO]" not in l)[-4000:])
        raise
    finally:
        srv.terminate()
        try:
            srv.wait(10)
        except subprocess.TimeoutExpired:
            srv.kill()
        m.drop()
        conn.close()
    print("PASS name and evidence")


if __name__ == "__main__":
    asyncio.run(main())
