"""Browser E2E for the Screen tab (#872), on answers stubbed at the network so it needs no panel.

Checks what a reader relies on: counts and no percent for a small name, the filter named when nothing
matches, the view in the address and in a saved view after a reload, the comparison never replaced,
one short page on a phone, no sideways scroll, and every control reachable by keyboard.

Run: python tests/test_intel_screen_e2e.py
"""
import asyncio
import json
import os
import subprocess
import sys
import urllib.parse
from pathlib import Path

from playwright.async_api import async_playwright

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from server_wait import wait_listening

PORT = int(os.environ.get("SCREEN_E2E_PORT", "8099"))
BASE = f"http://localhost:{PORT}"


def row(i, **kw):
    chg = {"chg_pct": 5.0 - i % 9, "before": 400, "after": 410, "opened": 20, "closed": 10, "mark": None, "mark_text": None}
    small = {"chg_pct": None, "before": 12, "after": 18, "opened": 7, "closed": 1, "mark": "small", "mark_text": "fewer than 30 roles at the start"}
    c = small if kw.get("small") else chg
    return {"ticker": f"ZZ{i:03d}", "name": f"Demo {i} Holdings", "sector": "Industrials", "country": "US", "open_roles": 18 if kw.get("small") else 410 + i,
            "chg_7_pct": c["chg_pct"], "change_7": c, "change_28": c, "mark": c["mark"], "z": None if kw.get("small") else 1.0, "q": 0.02 if i == 0 else 0.6,
            "unusual": i == 0, "openings_stopped": False, "stopped_q": None, "spark": [100, 101, None, 99, 103], "boards": 1, "top_employer_share": 1.0}


def answer(q: dict) -> dict:
    rows = [row(i) for i in range(69)] + [row(99, small=True)]
    relax = []
    if q.get("view") == "stopped":
        rows, relax = [], [{"filter": "view", "value": "stopped", "rows": 70}]
    if q.get("view") == "unusual":
        rows = rows[:1]
    n, page = int(q.get("limit", 50)), int(q.get("page", 1))
    return {"as_of": "2026-12-24", "rows": rows[(page - 1) * n:page * n], "total": len(rows), "page": page, "pages": max(1, -(-len(rows) // n)), "relax": relax,
            "n_tested": 412, "n_flagged": 9, "expected_by_chance": 0.9, "sectors": ["Industrials"], "points": [[r["ticker"], r["chg_7_pct"], r["z"], r["open_roles"], r["sector"], r["unusual"], False] for r in rows if r["z"]],
            "coverage": [{"index": "S&P 500", "as_of": "2026-10-14", "size": 500, "listed": 182, "mapped": 90, "with_roles": 80, "read": 77}]}


async def stub(ctx):
    async def screener(route):
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(route.request.url).query))
        await route.fulfill(content_type="application/json", body=json.dumps(answer(q)))

    async def batch(route):
        # The page groups the cards of one tab into a single request; answer only the screener's.
        rs = urllib.parse.parse_qs(urllib.parse.urlsplit(route.request.url).query).get("r", [])
        items = {r: {"status": 200, "cache": "hit", "data": answer(dict(urllib.parse.parse_qsl(r.partition("?")[2])))} for r in rs if r.startswith("screener")}
        if len(items) != len(rs):
            up = await route.fetch()
            body = await up.json()
            body["items"].update(items)
            return await route.fulfill(response=up, body=json.dumps(body))
        await route.fulfill(content_type="application/json", body=json.dumps({"items": items, "_role": "analyst"}))
    await ctx.route("**/api/intel/screener?**", screener)
    await ctx.route("**/api/intel/batch?**", batch)


async def open_tab(page, state=""):
    await page.goto(f"{BASE}/?e2e_bypass=1&view=intel#intel/screener{state}", wait_until="domcontentloaded")
    await page.reload(wait_until="domcontentloaded")
    await page.wait_for_function("(document.querySelector('#scLine')||{}).textContent", timeout=20000)


async def main():
    env = {**os.environ, "ENABLE_DEV_BYPASS": "true", "ADMIN_EMAIL": "e2e-owner@test.local", "ADMIN_PASSWORD": "e2e-test-password"}
    proc = subprocess.Popen([sys.executable, str(Path(__file__).parent.parent / "dashboard.py"), "--port", str(PORT)], env=env)
    try:
        wait_listening(PORT, proc)
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            for width, theme in ((1440, "light"), (390, "dark")):
                ctx = await browser.new_context(viewport={"width": width, "height": 844})
                await ctx.add_init_script(f"localStorage.setItem('guaq.ia.wizskip','1');localStorage.setItem('guaq.theme','{theme}');localStorage.setItem('guaq.dashboard_theme','{theme}')")
                await stub(ctx)
                page = await ctx.new_page()
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                await open_tab(page)
                line = await page.inner_text("#scLine")
                assert "412 names tested this week, 9 flagged. Expect fewer than one of them to be chance." in line, line
                assert await page.evaluate("document.documentElement.scrollWidth") <= width, f"sideways scroll at {width}"
                rows = page.locator("#scTbl .sc-open")
                assert await rows.count() == (50 if width > 640 else 20)
                if width <= 640:
                    y = await page.evaluate("document.getElementById('scMore').getBoundingClientRect().top + scrollY")
                    assert y < 3000, f"{y}px before Show more"
                    assert not await page.locator("#scPlot svg").count(), "the scatter is drawn on a phone"
                else:
                    assert await page.locator("#scPlot svg circle.pf").count() == 1
                while await page.locator("#scMore").count():
                    n = await rows.count()
                    await page.click("#scMore")
                    await page.wait_for_function(f"document.querySelectorAll('#scTbl .sc-open').length > {n}")
                assert await rows.count() == 70
                small = await page.locator("#scTbl tr, #scTbl li").filter(has_text="ZZ099").inner_text()
                assert "12 to 18" in small and "%" not in small.replace("100%", ""), small
                # Nothing matches: the one filter to drop, and one press drops it.
                await page.click("#scV [data-v='stopped']")
                await page.wait_for_selector("#scRelax")
                assert "Removing Show: Openings stopped gives 70." in await page.inner_text("#scTbl")
                await page.click("#scRelax")
                await page.wait_for_function("document.querySelectorAll('#scTbl .sc-open').length >= 20")
                # The view is in the address, and a reload opens it.
                await page.click("#scV [data-v='unusual']")
                await page.wait_for_function("document.querySelectorAll('#scTbl .sc-open').length === 1")
                assert "t.view=unusual" in await page.evaluate("location.hash")
                await page.reload(wait_until="domcontentloaded")
                await page.wait_for_function("document.querySelectorAll('#scTbl .sc-open').length === 1", timeout=20000)
                # Every control takes focus from the keyboard.
                missed = await page.evaluate("""() => [...document.querySelectorAll("section[data-itab='screener'] button, section[data-itab='screener'] select, section[data-itab='screener'] input")]
                    .filter(e => e.offsetParent && !e.closest('details:not([open])')).filter(e => { e.focus(); return document.activeElement !== e || e.tabIndex < 0; }).map(e => e.outerHTML.slice(0, 80))""")
                assert not missed, missed
                if width > 640:
                    # A saved view keeps the state, on the server, across a reload.
                    if os.environ.get("DATABASE_URL"):
                        await page.evaluate("document.querySelectorAll('.ia-vdd').forEach(d => d.open = true)")
                        await page.evaluate("document.querySelectorAll('.ia-viewbox').forEach(d => d.open = true)")
                        await page.fill(".ia-vname", "e2e unusual")
                        async with page.expect_response(lambda r: "/api/intel/settings" in r.url and r.request.method == "POST") as saved:
                            await page.click(".ia-vsave")
                        kept = (await (await saved.value).json())["settings"]["saved_views"]
                        assert [v["params"]["view"] for v in kept if v["tab"] == "screener" and v["name"] == "e2e unusual"] == ["unusual"], kept
                        await open_tab(page)
                        await page.evaluate("document.querySelectorAll('.ia-vdd,.ia-viewbox').forEach(d => d.open = true)")
                        await page.select_option(".ia-vsel", label="e2e unusual")
                        await page.wait_for_function("document.querySelectorAll('#scTbl .sc-open').length === 1")
                    # Opening a name adds it to the comparison.
                    await page.click("#scTbl .sc-open")
                    await page.wait_for_function("location.hash.startsWith('#intel/compare')")
                    assert "ZZ000" in await page.inner_text("#iaCmpChips")
                assert not errors, errors
                for pattern in ("**/api/intel/screener?**", "**/api/intel/batch?**"):   # CI's Playwright has no unroute_all
                    await ctx.unroute(pattern)
                await ctx.close()
                print(f"[OK] Screen at {width}px, {theme}")
            await browser.close()
    finally:
        proc.terminate()
        proc.wait(timeout=15)


if __name__ == "__main__":
    asyncio.run(main())
