"""Swiping a role up on a phone, in a real browser: the swipe itself opens the employer's page. A new tab in front
where the browser allows one, cut off from ours; and where it refuses (an iPhone does, at the end of a swipe) the same
tab goes there, and Back returns to the next card. One swipe, no second button, recorded once, never called "applied".

Run: python tests/test_apply_swipe_e2e.py          (spawns dashboard.py on a scratch port)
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

PORT = 8109
BASE = f"http://localhost:{PORT}"
DASHBOARD = Path(__file__).parent.parent / "dashboard.py"
# Headless Chromium keeps every page "visible", so a tab that comes to the front announces itself here.
OPEN = {"front": "{const o = window.open; window.open = (...a) => { const w = o.apply(window, a); document.dispatchEvent(new Event('visibilitychange')); return w; };}", "refused": "window.open = () => null;"}


async def deck(browser, how):
    ctx = await browser.new_context(viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True, service_workers="block")
    await ctx.route(re.compile(r"^https?://(?!localhost)"), lambda r: r.fulfill(status=200, content_type="text/html", body="<p>employer</p>"))
    # /go answers with a redirect to the employer, which a test must not follow: it stands in for their page here.
    await ctx.route("**/go/*", lambda r: r.fulfill(status=200, content_type="text/html", body="<p>employer</p>"))
    page = await ctx.new_page()
    sent = []

    async def post(route):
        if route.request.method == "POST":
            sent.append(route.request.url.split("/api/")[1].split("?")[0])
            await route.fulfill(status=200, content_type="application/json", body='{"success": true, "status": "visited", "history": []}')
        else:
            await route.continue_()
    await page.route("**/api/user/applications*", post)
    await page.route("**/api/apply/claim*", post)
    await page.route("**/api/job/*/live", lambda r: r.fulfill(status=200, content_type="application/json", body='{"state": "open"}'))
    await page.add_init_script(OPEN[how] + "localStorage.setItem('guaq.swipeCoached','1');")
    await page.goto(f"{BASE}/feed?e2e_bypass=1", wait_until="domcontentloaded")
    await page.wait_for_selector("#swipeStage .swipe-card", timeout=60000)
    await page.wait_for_timeout(600)
    return ctx, page, sent


async def swipe_up(page):
    box = await page.locator("#swipeStage .swipe-card").bounding_box()
    x, y = box["x"] + box["width"] / 2, box["y"] + 60
    await page.mouse.move(x, y)
    await page.mouse.down()
    for step in range(1, 9):
        await page.mouse.move(x, y - 18 * step)
    await page.mouse.up()


async def card(page):
    return await page.locator("#swipeStage .swipe-card").get_attribute("data-job")


async def run(browser):
    ctx, page, sent = await deck(browser, "front")
    job = await card(page)
    async with page.expect_popup() as info:
        await swipe_up(page)
    tab = await info.value
    await tab.wait_for_load_state()
    assert await tab.evaluate("window.opener") is None, "the employer's page can reach ours"
    says = await page.inner_text("#toast")
    assert "application page" in says and "You apply there" in says and not re.search("applied|applying", says, re.I), says
    await page.wait_for_function("j => document.querySelector('#swipeStage .swipe-card').dataset.job !== j", arg=job)
    assert sent.count("user/applications") == 1, sent
    await ctx.close()

    ctx, page, sent = await deck(browser, "refused")
    job = await card(page)
    await swipe_up(page)
    await page.wait_for_url(f"**/go/{job}?s=swipe", timeout=8000)        # straight to the employer, nothing to press
    await page.wait_for_selector("text=employer", timeout=8000)
    assert sent.count("user/applications") == 1, sent
    assert len(ctx.pages) == 1
    await page.go_back(wait_until="domcontentloaded")
    await page.wait_for_selector("#swipeStage .swipe-card", timeout=30000)
    assert await card(page) != job, "Back should land on the next card"
    assert await page.locator("#toastOpen").count() == 0
    await ctx.close()


async def main():
    env = {**os.environ, "ENABLE_DEV_BYPASS": "true"}
    proc = subprocess.Popen([sys.executable, str(DASHBOARD), "--port", str(PORT)], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        wait_listening(PORT, proc)
        async with async_playwright() as p:
            browser = await p.chromium.launch()
            await run(browser)
            await browser.close()
        print("APPLY SWIPE E2E: PASSED")
    finally:
        proc.terminate()


if __name__ == "__main__":
    asyncio.run(main())
