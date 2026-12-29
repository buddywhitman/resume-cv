"""Apply button and the taken-down check, in a real browser (docs/liveness.md).

What must hold:
  * clicking Apply opens the job's real URL in a new tab AT ONCE, as it always did: the click never
    waits on the liveness check (a blank tab while a request is in flight was a regression, caught by
    test_full_ui_e2e);
  * if the server says the role is still open, nothing else happens;
  * if the server says the employer took it down, the card is removed and a message says why.

The liveness endpoint is stubbed in the browser so both answers are exercised without a database
state, and external pages are stubbed so the test never touches the internet.
"""
import asyncio
import os
import re
import subprocess
import sys
import time
from pathlib import Path

from playwright.async_api import async_playwright

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from server_wait import wait_listening

PORT = 8097
BASE_URL = f"http://localhost:{PORT}"
DASHBOARD_PY = Path(__file__).parent.parent / "dashboard.py"
CHROMIUM_FALLBACK = "/opt/pw-browsers/chromium"


async def launch(p):
    try:
        return await p.chromium.launch(headless=True)
    except Exception:
        if os.path.exists(CHROMIUM_FALLBACK):
            return await p.chromium.launch(headless=True, executable_path=CHROMIUM_FALLBACK,
                                           args=["--no-sandbox"])
        raise


async def open_feed(browser, state):
    ctx = await browser.new_context(viewport={"width": 1440, "height": 900})
    # Never reach the real employer sites.
    await ctx.route(re.compile(r"^https?://(?!localhost|127\.0\.0\.1)"),
                    lambda route: route.fulfill(status=200, content_type="text/html", body="<p>stub</p>"))
    page = await ctx.new_page()
    seen = []

    async def live(route):
        seen.append(route.request.url)
        await asyncio.sleep(1.5)   # a slow check: a tab that waits for it would still be blank below
        await route.fulfill(status=200, content_type="application/json", body='{"state": "%s"}' % state)
    await page.route("**/api/job/*/live", live)

    # Apply also records a "visited" application for dev_admin. This test is about the liveness
    # check, and a real write would leave that row behind: the next run of test_full_ui_e2e then
    # finds its saved job filed under Applications instead of Saved (state isolation,
    # .claude/skills/ship-and-verify). Answer the tracking call in the browser instead.
    async def no_tracking(route):
        if route.request.method == "POST":
            await route.fulfill(status=200, content_type="application/json",
                                body='{"success": true, "status": "visited", "history": [], "updated_at": null}')
        else:
            await route.continue_()
    await page.route("**/api/user/applications", no_tracking)
    await page.goto(BASE_URL + "/?e2e_bypass=1", wait_until="networkidle")
    await page.wait_for_selector(".card[data-job]", timeout=20000)
    await page.wait_for_timeout(500)
    return ctx, page, seen


async def run():
    env = os.environ.copy()
    env.setdefault("ENABLE_DEV_BYPASS", "true")
    proc = subprocess.Popen([sys.executable, str(DASHBOARD_PY), "--port", str(PORT)], env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    wait_listening(PORT, proc)
    try:
        async with async_playwright() as p:
            browser = await launch(p)
            for state in ("open", "closed"):
                ctx, page, seen = await open_feed(browser, state)
                card = page.locator(".card[data-job]").first
                job_id = await card.get_attribute("data-job")
                before = await page.locator(".card[data-job]").count()

                # Wide desktop hides the card's Apply; selecting the card puts it in the detail pane.
                await card.click()
                async with page.expect_popup() as info:
                    await page.locator(f'[data-apply="{job_id}"]:visible').first.click()
                popup = await info.value
                # The tab is pointed at the real job at once: not about:blank while a check runs.
                # Asserted immediately, with the check still in flight (it is delayed above).
                # A tab starts with an empty address; it has a second to leave it, and the check takes longer.
                for _ in range(20):
                    if popup.url.startswith("http"):
                        break
                    await page.wait_for_timeout(50)
                assert popup.url.startswith("http"), f"[{state}] Apply opened {popup.url!r}"
                print(f"  [OK] [{state}] Apply opens the real URL immediately: {popup.url[:60]}")

                await page.wait_for_timeout(2500)         # let the delayed background check answer
                assert seen, f"[{state}] the page never asked /api/job/<id>/live"
                after = await page.locator(".card[data-job]").count()
                gone = await page.locator(f'.card[data-job="{job_id}"]').count() == 0
                if state == "open":
                    assert not gone and after == before, "an open role must stay in the feed"
                    print("  [OK] [open] the card stays and nothing is announced.")
                else:
                    assert gone and after == before - 1, "a taken-down role must leave the feed"
                    assert await page.locator("text=has taken this role down").count() > 0, \
                        "the person must be told why the card went"
                    print("  [OK] [closed] the card is removed and the message explains why.")
                await popup.close()
                await ctx.close()
            await browser.close()
        print("PASS test_apply_liveness_ui_e2e")
    finally:
        proc.terminate()
        try:
            proc.wait(10)
        except Exception:
            proc.kill()


if __name__ == "__main__":
    asyncio.run(run())
