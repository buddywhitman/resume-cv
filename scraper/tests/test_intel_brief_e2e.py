"""Browser E2E for the Brief (#871), on answers stubbed at the network so it needs no panel.

Checks what a reader relies on: paste names and read, a quiet week that says so, names not measured with
the reason, a chip that narrows the list, the postings behind a number and how they add up, Back returning
to the same place, a shared link that opens the same view for a colleague while a private one says it is
private, no sideways scroll, and every control reachable by keyboard.

Run: python tests/test_intel_brief_e2e.py
"""
import asyncio
import json
import os
import subprocess
import sys
import urllib.parse
from pathlib import Path

from playwright.async_api import Error, async_playwright

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from server_wait import wait_listening

PORT = int(os.environ.get("BRIEF_E2E_PORT", "8163"))
BASE = f"http://localhost:{PORT}"
SIZES = ((1440, "light"), (390, "dark"), (1440, "dark"), (390, "light"))
SEC = "section[data-itab='brief']"
SHARED = []          # the organisation's lists: one store for every browser session of this test
SHOTS = Path(os.environ.get("SHOT_DIR") or Path(__file__).parent / "_shots")


def change(before, after, opened, closed, mark=None, text=None):
    pct = None if mark else round(100 * (after - before) / before, 1)
    return {"before": before, "after": after, "net": after - before, "opened": opened, "closed": closed, "chg_pct": pct, "mark": mark, "mark_text": text}


def row(i, key):
    c = change(400, 412, 20, 8) if i else change(400, 240, 6, 166)
    t = key[2:] if key.startswith("T:") else None
    return {"key": key, "ticker": t, "name": f"Demo {t} Holdings Limited" if t else key, "sector": "Industrials" if i % 2 else "Technology", "open_roles": c["after"], "change": c,
            "chg_pct": c["chg_pct"], "mark": None, "z": -4.1 if not i else 0.4, "q": 0.001 if not i else 0.7, "unusual": not i, "openings_stopped": False,
            "stopped_q": None, "spark": [100, 101, None, 99, 103, 100, 98, 60 if not i else 101], "untested": not t}


def brief(q):
    keys = [k for k in q["entity"].split("\n") if k]
    quiet = "T:QUIET" in keys
    off = [{"key": k, "name": k, "mark": "unknown", "why": "No employer we read has this name."} for k in keys if k.startswith("Nobody")]
    rows = [row(i + quiet, k) for i, k in enumerate(k for k in keys if not k.startswith("Nobody"))]
    return {"as_of": "2026-12-30", "days": int(q.get("days", 7)), "names": len(keys), "rows": rows, "not_measured": off,
            "numbers": {"open_roles": sum(r["open_roles"] for r in rows), "change": {"before": 4000, "after": 3900, "net": -100, "employers": 12, "of": 13, "chg_pct": -2.5}, "measured": len(rows), "unusual": 0 if quiet else 1, "tested": len(rows)},
            "quiet": quiet, "events_days": 28, "reports_available": True, "headlines": [],
            "events": [] if quiet else [{"type": "mass_removal", "date": "2026-12-28", "magnitude": -0.4, "q": 0.001, "key": keys[0], "name": rows[0]["name"], "basis": {"before": 400, "after": 240, "opened": 6, "closed": 166}}],
            "reports": [{"symbol": "ZZ000", "report_date": "2027-01-04", "days_to_report": 5}]}


def roles(q):
    key, state, off = q["entity"].strip("\n"), q.get("state", "opened"), int(q.get("offset") or 0)
    n = {"opened": 6, "closed": 166, "open": 240}[state]
    rs = [{"id": i, "title": f"{state} role {i}", "company": "Demo Subsidiary", "url": f"https://example.com/{i}", "location": "Pune, India", "level": "mid", "first_seen": "2026-12-01", "last_seen": "2026-12-23",
           "open": state != "closed", "closed_on": "2026-12-27" if state == "closed" else None, "reason": "gone from the employer's board" if state == "closed" else None} for i in range(off, min(n, off + int(q.get("limit", 25))))]
    return {"key": key, "name": "Demo Holdings", "ticker": key[2:], "as_of": "2026-12-30", "days": 7, "state": state, "change": change(400, 240, 6, 166), "counts": {"opened": 6, "closed": 166, "ours": 0, "open": 240},
            "tie": {"net": -160, "listed": -160, "gap": 0, "text": "6 opened less 166 closed is 160 fewer, the change shown."}, "total": n, "offset": off, "has_more": off + len(rs) < n, "roles": rs,
            "reads": [{"date": "2026-12-30", "complete": 3, "partial": 1, "employers": 4}], "employers": [{"company": "Demo Subsidiary", "from": "2026-12-23", "to": "2026-12-30", "compared": True, "before": 400, "after": 240}]}


async def stub(ctx, who):
    """who: the reader's own settings, kept for one browser session."""
    def answer(name, q):
        return brief(q) if name == "brief" else roles(q)

    async def one(route):
        u = urllib.parse.urlsplit(route.request.url)
        await route.fulfill(content_type="application/json", body=json.dumps(answer(u.path.rsplit("/", 1)[1], dict(urllib.parse.parse_qsl(u.query)))))

    async def batch(route):
        rs = urllib.parse.parse_qs(urllib.parse.urlsplit(route.request.url).query).get("r", [])
        items = {r: {"status": 200, "cache": "hit", "data": answer(r.partition("?")[0], dict(urllib.parse.parse_qsl(r.partition("?")[2])))} for r in rs if r.startswith("brief")}
        if len(items) != len(rs):
            try:
                up = await route.fetch()
                body = await up.json()
                body["items"].update(items)
                return await route.fulfill(response=up, body=json.dumps(body))
            except Error:
                return                                 # the page closed while another card was still loading
        await route.fulfill(content_type="application/json", body=json.dumps({"items": items, "_role": "analyst"}))

    async def settings(route):
        if route.request.method == "POST":
            who["settings"].update(json.loads(route.request.post_data)["settings"])
        await route.fulfill(content_type="application/json", body=json.dumps({"settings": who["settings"], "_role": "analyst"}))

    async def lists(route):
        if route.request.method == "POST":
            b = json.loads(route.request.post_data)
            if b.get("remove"):
                SHARED[:] = [x for x in SHARED if x["id"] != b["id"]]
                return await route.fulfill(content_type="application/json", body=json.dumps({"removed": True}))
            SHARED[:] = [x for x in SHARED if x["id"] != b.get("id")]
            SHARED.append({"id": str(b.get("id") or len(SHARED) + 7), "name": b["name"], "entities": b["entities"], "shared": True})
            return await route.fulfill(content_type="application/json", body=json.dumps({"list": SHARED[-1]}))
        await route.fulfill(content_type="application/json", body=json.dumps({"lists": SHARED, "can_write": True, "shared": True}))
    routes = {"**/api/intel/brief?**": one, "**/api/intel/brief_roles?**": one, "**/api/intel/batch?**": batch, "**/api/intel/settings**": settings, "**/api/markets/lists**": lists}
    for k, f in routes.items():
        await ctx.route(k, f)
    return routes


async def session(browser, width, theme):
    ctx = await browser.new_context(viewport={"width": width, "height": 844})
    await ctx.add_init_script(f"localStorage.setItem('guaq.ia.wizskip','1');localStorage.setItem('guaq.theme','{theme}');localStorage.setItem('guaq.dashboard_theme','{theme}')")
    who = {"settings": {"persona": "quant", "watchlists": [{"id": "default", "name": "My watchlist", "entities": []}]}}
    routes = await stub(ctx, who)
    page = await ctx.new_page()
    page.errors = []
    page.on("pageerror", lambda e: page.errors.append(str(e)))
    return ctx, page, routes


async def open_url(page, url, until):
    await page.goto(url, wait_until="domcontentloaded")
    await page.reload(wait_until="domcontentloaded")          # an address that differs after the # alone loads nothing
    await page.wait_for_selector(until, timeout=20000)


async def close(ctx, page, routes):
    assert not page.errors, page.errors
    for k in routes:                                   # CI's Playwright has no unroute_all
        await ctx.unroute(k)
    await ctx.close()


async def focusable(page, scope):
    return await page.evaluate("""s => [...document.querySelectorAll(s + " button, " + s + " select, " + s + " input, " + s + " textarea, " + s + " a[href]")]
        .filter(e => e.offsetParent && !e.disabled && !e.closest('details:not([open])')).filter(e => { e.focus(); return document.activeElement !== e || e.tabIndex < 0; }).map(e => e.outerHTML.slice(0, 90))""", scope)


async def main():
    env = {**os.environ, "ENABLE_DEV_BYPASS": "true", "ADMIN_EMAIL": "e2e-owner@test.local", "ADMIN_PASSWORD": "e2e-test-password"}
    proc = subprocess.Popen([sys.executable, str(Path(__file__).parent.parent / "dashboard.py"), "--port", str(PORT)], env=env)
    SHOTS.mkdir(exist_ok=True)
    try:
        wait_listening(PORT, proc)
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            for width, theme in SIZES:
                SHARED.clear()
                ctx, page, routes = await session(browser, width, theme)
                wide = "document.documentElement.scrollWidth"
                await open_url(page, f"{BASE}/?e2e_bypass=1&view=intel", "#bfP")          # the workspace opens here, on the paste box
                assert not await focusable(page, SEC)
                await page.screenshot(path=str(SHOTS / f"brief_empty_{width}_{theme}.png"))
                await page.click(".bf-paste [type=submit]")
                assert await page.inner_text("#bfM"), "an empty list is refused without a word"
                names = "\n".join([f"T:ZZ{i:03d}" for i in range(24)] + ["Acme, Inc", "Nobody Known"])
                await page.fill("#bfP", names)
                await page.click(".bf-paste [type=submit]")
                await page.wait_for_selector("#bfT .sc-open", timeout=20000)
                if width < 640:
                    assert await page.locator("#bfT .sc-open").count() == 20
                    await page.click("#bfAll")
                assert await page.locator("#bfT .sc-open").count() == 25                      # a comma stays inside a name
                line = await page.inner_text("#bfLine")
                assert "1 of 25 tested names is unusual this week. 1 was not measured." in line, line
                assert "Nobody Known" in await page.inner_text("#bfOff") and "No employer we read has this name." in await page.inner_text("#bfOff")
                assert "160 of 400 roles gone in a week" in await page.inner_text("#bfEv")
                assert "in 5 days" in await page.inner_text("#bfRep")
                assert await page.evaluate(wide) <= width, f"sideways scroll at {width}"
                await page.screenshot(path=str(SHOTS / f"brief_{width}_{theme}.png"), full_page=True)
                assert not (missed := await focusable(page, SEC)), missed

                # A chip narrows the list, stands in the address, and comes off again.
                await page.locator("#bfT .bf-c").first.click()
                await page.wait_for_function("document.querySelectorAll('#bfT .sc-open').length === 1")
                assert "t.chips=" in await page.evaluate("location.hash")

                # The postings behind a number, in the state of the number that was pressed.
                shut = page.locator("#bfT .ia-ev").filter(has_text="166").first
                await shut.scroll_into_view_if_needed()
                before = await page.evaluate("scrollY")
                await shut.click()
                await page.wait_for_selector("#iaEvB .ia-ev-l li")
                body = await page.inner_text("#iaEvB")
                assert "6 opened less 166 closed is 160 fewer" in body and "gone from the employer's board" in body, body[:600]
                assert await page.get_attribute("#iaEvB [data-s='closed']", "aria-pressed") == "true"
                assert not (missed := await focusable(page, "#iaEvB")), missed
                await page.wait_for_timeout(300)
                await page.screenshot(path=str(SHOTS / f"brief_drawer_{width}_{theme}.png"))
                await page.click("#iaEvM")
                await page.wait_for_function("document.querySelectorAll('#iaEvB .ia-ev-l > li').length === 50")
                depth = await page.evaluate("history.length")
                await page.click("#iaEvB [data-s='opened']")
                await page.wait_for_function("document.querySelectorAll('#iaEvB .ia-ev-l > li').length === 6")
                assert await page.evaluate("history.length") == depth, "switching the state added a step to Back"
                assert await page.evaluate(wide) <= width
                await page.go_back()
                await page.wait_for_function("!document.body.classList.contains('ia-evon')")
                assert await page.locator("#bfT .sc-open").count() == 1, "Back lost the filter"
                assert abs(await page.evaluate("scrollY") - before) < 4, "Back lost the place"

                # The same names for a colleague: private until shared, then the same view.
                private = await page.evaluate("location.href")
                other, there, r2 = await session(browser, width, theme)
                await open_url(there, private.replace("default.", "default.x"), "#bfPriv")
                assert "This list is private" in await there.inner_text("#bfPriv")
                await page.click("#bfS")
                await page.wait_for_function("location.hash.includes('t.list=s_')")
                await page.wait_for_selector("#bfT .sc-open")
                await page.locator("#bfT .bf-c").first.click()
                await page.click("#bfW [data-v='28']")
                await page.wait_for_function("location.hash.includes('t.days=28') && document.querySelectorAll('#bfT .sc-open').length === 1")
                link = await page.evaluate("location.href")
                assert "ZZ" not in link and "Acme" not in link, "the address names the reader's list"
                await open_url(there, link, "#bfT .sc-open")
                same = "[document.querySelector('#bfLine').textContent, document.querySelector('#bfT').innerText, document.querySelector('#bfW [aria-pressed=true]').textContent]"
                assert await there.evaluate(same) == await page.evaluate(same)
                await close(other, there, r2)

                # A quiet week says so.
                await page.click("#bfE")
                await page.fill("#bfP", "T:QUIET\nT:ZZ001")
                await page.click(".bf-paste [type=submit]")
                await page.wait_for_function("document.querySelector('#bfLine').textContent.includes('A quiet week.')")

                # A name joins the comparison and replaces nothing.
                await page.evaluate("IA.compare = ['T:KEEP']")
                await page.locator("#bfT .sc-open").first.click()
                await page.click("#bfCmp")
                await page.wait_for_function("location.hash.startsWith('#intel/compare')")
                assert "T:KEEP" in await page.evaluate("IA.compare") and len(await page.evaluate("IA.compare")) == 2
                await close(ctx, page, routes)
                print(f"[OK] Brief at {width}px, {theme}")
            await browser.close()
    finally:
        proc.terminate()
        proc.wait(timeout=15)


if __name__ == "__main__":
    asyncio.run(main())
