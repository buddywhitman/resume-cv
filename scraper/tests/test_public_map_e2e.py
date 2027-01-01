"""The public map pages in a browser, on every shape of screen: the map is the whole window and nothing else about
the place shows until the visitor scrolls, by wheel, by key or by the arrow; pinching still zooms.

Run: python tests/test_public_map_e2e.py          (spawns dashboard.py on a scratch port)
"""
import asyncio
import os
import subprocess
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

from playwright.async_api import async_playwright

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from server_wait import wait_listening

PORT = 8110
BASE = f"http://localhost:{PORT}"
SCREENS = [(320, 568), (390, 844), (430, 932), (844, 390), (768, 1024), (1024, 768), (1280, 720), (1440, 900), (1920, 1080), (2560, 1080), (3840, 2160)]
BOX = """() => { const r = q => document.querySelector(q).getBoundingClientRect(), v = [innerWidth, innerHeight];
  const m = r('.mh-stage'), j = r('.mh-stage .jm'), shown = [...document.querySelectorAll('.hub-doc h1,.hub-doc h2,.hub-lede,.hub-stats,.hub-doc .mh-btn,.gm-go,.jm-dock')]
    .filter(e => { const b = e.getBoundingClientRect(); return b.height && b.top < innerHeight && b.bottom > 0; }).map(e => e.className || e.tagName);
  return { v, stage: [m.left, m.top, m.width, m.height], map: [j.width, j.height], shown, over: document.documentElement.scrollWidth - innerWidth }; }"""


async def check(browser, path, w, h):
    phone = w <= 900
    ctx = await browser.new_context(viewport={"width": w, "height": h}, has_touch=phone, service_workers="block")
    page = await ctx.new_page()
    await page.goto(BASE + path, wait_until="domcontentloaded")
    await page.wait_for_selector(".mh-stage .jm", timeout=30000)
    await page.wait_for_timeout(400)
    b, at = await page.evaluate(BOX), f"{path} at {w}x{h}"
    assert [round(x) for x in b["stage"]] == [0, 0, w, h], (at, b)
    assert [round(x) for x in b["map"]] == [w, h], (at, b)
    assert not b["shown"], (at, "shows before scrolling", b["shown"])
    assert b["over"] <= 0, (at, b)
    if os.environ.get("SHOTS_DIR"):
        await page.screenshot(path=f"{os.environ['SHOTS_DIR']}/map-{w}x{h}{path.replace('/', '-')}.png")
    h1 = "document.querySelector('.hub-doc h1').getBoundingClientRect().top < innerHeight * .8"
    if phone:
        await page.locator(".mh-more").tap()
    else:
        await page.mouse.move(w / 2, h / 2)
        await page.mouse.wheel(0, h)
    await page.wait_for_function(h1, timeout=6000)
    assert (await page.evaluate("document.documentElement.scrollWidth - innerWidth")) <= 0, at
    await ctx.close()


async def filters(browser):
    """Signed in, on a wide screen: each filter button in the side panel turns on and asks the server for its
    counts (for a month they had no handler, and nothing noticed)."""
    page = await (await browser.new_context(viewport={"width": 1280, "height": 800}, service_workers="block")).new_page()
    await page.goto(BASE + "/map", wait_until="domcontentloaded")
    await page.wait_for_selector(".mh-stage .jm", timeout=30000)
    await page.evaluate("""() => { document.body.innerHTML = '<div id="t" style="position:fixed;inset:0"></div>';
        JobMap.mount(document.getElementById('t'), {auth: {state: 'free'}, skills: ['C++', 'SQL', 'sql']}); }""")
    await page.click("[data-side-toggle]:visible")
    groups = await page.evaluate("[...document.querySelectorAll('[data-more] [data-f]')].map(b => b.dataset.f)")
    assert groups[:2] == ["skill:c++", "skill:sql"] and len(groups) > 30, groups
    for pick, asked in (("skill:c++", "skill=c%2B%2B"), ("visa:1", "visa=1"), ("field:data", "field=data")):
        async with page.expect_request(lambda r: "/api/map/pins?" in r.url and asked in r.url, timeout=5000):
            await page.click(f"[data-f='{pick}']")
        assert await page.get_attribute(f"[data-f='{pick}']", "aria-pressed") == "true", pick


async def shared_link(browser):
    """Sharing a role copies a tagged link to the map; opening it shows that role first in the list."""
    ctx = await browser.new_context(viewport={"width": 1280, "height": 800}, service_workers="block")
    page = await ctx.new_page()
    await page.goto(BASE + "/map", wait_until="domcontentloaded")
    # A server that has just started answers 503 until its map index is built.
    city = await (await page.wait_for_function(
        "fetch('/api/map/pins').then(r => r.json()).then(d => (d.cities || []).sort((a, b) => b.n - a.n)[0])", timeout=60000, polling=1000)).json_value()
    jobs = (await page.evaluate("k => fetch('/api/map/jobs?co=&k=' + encodeURIComponent(k)).then(r => r.json())", city["k"]))["jobs"]
    last = jobs[-1]
    q = urlencode({"place": city["k"], "co": last["co"], "role": last["id"], "utm_source": "share"})
    await page.goto(f"{BASE}/map?{q}", wait_until="domcontentloaded")
    row = page.locator(".jm-pl .jm-it").first
    await row.wait_for(timeout=30000)
    assert await row.get_attribute("data-role") == str(last["id"]), (await row.inner_html(), last)
    assert "shared" in await row.get_attribute("class")
    await page.evaluate("navigator.share = d => { window.sent = d; return Promise.resolve(); }")
    await row.locator("[data-jmshare]").click()
    sent = await page.evaluate("window.sent.url")
    got = {k: v[0] for k, v in parse_qs(urlsplit(sent).query).items()}
    assert urlsplit(sent).path == "/map" and got["utm_source"] == "share" and got["utm_medium"] == "map", sent
    assert got["place"] == city["k"] and got["role"] == str(last["id"]), sent
    await ctx.close()


async def main():
    env = {**os.environ, "ENABLE_DEV_BYPASS": "true"}
    proc = subprocess.Popen([sys.executable, str(DASHBOARD), "--port", str(PORT)], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        wait_listening(PORT, proc)
        async with async_playwright() as p:
            browser = await p.chromium.launch()
            await filters(browser)
            await shared_link(browser)
            for path in ("/map", "/map/india"):
                for i in range(0, len(SCREENS), 4):
                    await asyncio.gather(*(check(browser, path, *s) for s in SCREENS[i:i + 4]))
            await browser.close()
        print("PUBLIC MAP E2E: PASSED")
    finally:
        proc.terminate()


DASHBOARD = Path(__file__).parent.parent / "dashboard.py"
if __name__ == "__main__":
    asyncio.run(main())
