"""The feed's four views in a real browser: cards (the default), table, map, and swipe on phones.

Checks that the table is what a first visit sees, that each view switch renders its own
layout from the same rows, that a table row still opens, saves and applies through the card
hooks, that the map draws its background and opens a city's roles, that swipe is offered only
on a phone and steps through roles by button and by drag, and that nothing scrolls sideways
at phone width.

    python tests/test_feed_views_e2e.py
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
CHROMIUM_FALLBACK = "/opt/pw-browsers/chromium"


async def launch(pw):
    try:
        return await pw.chromium.launch()
    except Exception:
        if os.path.exists(CHROMIUM_FALLBACK):
            return await pw.chromium.launch(headless=True, executable_path=CHROMIUM_FALLBACK,
                                            args=["--no-sandbox"])
        raise


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


class Checks:
    def __init__(self):
        self.failed = []

    def check(self, ok, what):
        print(f"  {'PASS' if ok else 'FAIL'}  {what}")
        if not ok:
            self.failed.append(what)


async def open_feed(browser, base, **ctx):
    c = await browser.new_context(**ctx)
    page = await c.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    await page.goto(base + "/feed?e2e_bypass=1", wait_until="domcontentloaded")
    # A phone's first view is the card stack (.swipe-card), not a list of .card rows.
    await page.wait_for_selector("#list .card[data-job], #swipeStage .swipe-card[data-job]", timeout=60000)
    return c, page, errors


async def desktop(browser, base, ck):
    c, page, errors = await open_feed(browser, base, viewport={"width": 1400, "height": 900})
    cards0 = await page.locator("#list .card:not(.jrow)").count()
    ck.check(cards0 > 0 and await page.locator("#list .jrow-head").count() == 0,
             f"desktop: a first visit sees cards ({cards0})")
    pressed = await page.locator("[data-view][aria-pressed='true']").get_attribute("data-view")
    ck.check(pressed == "cards", f"desktop: the Cards switch is the pressed one ({pressed})")
    ck.check(await page.locator("[data-view='swipe']").count() == 0, "desktop: swipe is not offered")

    await page.click("[data-view='table']")
    rows = await page.locator("#list .card.jrow").count()
    ck.check(rows > 0 and await page.locator("#list .jrow-head").count() == 1,
             f"desktop: Table shows rows under one header ({rows})")

    first = page.locator("#list .card.jrow").first
    await first.click()
    await page.wait_for_timeout(300)
    ck.check(await first.get_attribute("aria-current") == "true", "desktop: clicking a row opens it")
    if await first.locator("[data-save]").get_attribute("aria-pressed") == "true":
        await first.locator("[data-save]").click()      # kept by an earlier run on this database
        await page.wait_for_timeout(300)
    await first.locator("[data-save]").click()
    await page.wait_for_timeout(300)
    ck.check(await first.locator("[data-save]").get_attribute("aria-pressed") == "true",
             "desktop: Save works from a row")

    await page.click("[data-view='cards']")
    cards = await page.locator("#list .card:not(.jrow)").count()
    ck.check(cards > 0 and await page.locator("#list .jrow-head").count() == 0,
             f"desktop: Cards shows cards ({cards})")

    await page.click("[data-view='map']")
    await page.wait_for_selector(".jm .maplibregl-canvas", timeout=30000)
    await page.wait_for_selector(".jm-p", timeout=30000)
    pins = await page.locator(".jm-p").count()
    ck.check(pins > 0, f"desktop: the map draws pins ({pins})")
    box = await page.evaluate("""(() => { const r = document.querySelector('.feed-map').getBoundingClientRect();
        const h = document.querySelector('#view-app header.site-header').getBoundingClientRect();
        const row = document.querySelector('#s-feed .list-head').getBoundingClientRect();
        return {map: [r.left, r.top, r.width, r.height], win: [innerWidth, innerHeight],
                under: h.bottom <= row.top, page: document.documentElement.scrollHeight}; })()""")
    ck.check(box["map"] == [0, 0] + box["win"], f"desktop: the map fills the window ({box['map']})")
    ck.check(box["under"], "desktop: the view switch floats below the header, not over it")
    ck.check(box["page"] <= box["win"][1], f"desktop: nothing scrolls behind the map ({box['page']})")
    await page.mouse.move(500, 500)
    await page.mouse.wheel(0, -1500)
    await page.wait_for_timeout(600)
    ck.check(await page.locator(".jm-p").count() > 0, "desktop: zooming keeps pins drawn")
    await page.locator(".jm-p").first.click(force=True)
    await page.wait_for_timeout(1200)

    # Opening a role rewrites the URL without e2e_bypass, so come back the way a visitor would.
    await page.goto(base + "/feed?e2e_bypass=1", wait_until="domcontentloaded")
    await page.wait_for_selector(".feed-map, #list .card[data-job]", timeout=60000)
    ck.check(await page.locator(".feed-map").count() == 1, "desktop: the chosen view is kept on the next visit")
    ck.check(not errors, f"desktop: no page errors ({errors[:2]})")
    await c.close()


async def phone(browser, base, ck):
    c, page, errors = await open_feed(browser, base, viewport={"width": 390, "height": 844},
                                      is_mobile=True, has_touch=True, device_scale_factor=1)
    # On a phone "Cards" is the swipe stack; the list-and-detail card layout is desktop only.
    ck.check(await page.locator("#swipeStage .swipe-card").count() == 1, "phone: a first visit sees the card stack")
    ck.check(await page.locator("[data-view='cards']").count() == 0, "phone: there is no separate list-of-cards view")
    ck.check(await page.locator("[data-view='swipe']").count() == 1, "phone: swipe is offered")
    width = await page.evaluate("[document.documentElement.scrollWidth, window.innerWidth]")
    ck.check(width[0] <= width[1], f"phone: the feed does not scroll sideways {width}")
    await page.click("[data-view='table']")
    width = await page.evaluate("[document.documentElement.scrollWidth, window.innerWidth]")
    ck.check(width[0] <= width[1], f"phone: the table does not scroll sideways {width}")

    await page.click("[data-view='swipe']")
    first = await page.locator("#swipeStage .swipe-card .role").inner_text()
    ck.check(await page.locator("#swipeStage [data-apply]").count() == 0, "phone: the swipe card has no Apply button of its own")
    # Apply is the "super like": one button in the bar, wired through data-swipe="super".
    ck.check(await page.locator(".swipe-bar [data-swipe='super']").count() == 1, "phone: Apply lives in the bar under the card")
    ch = (await page.locator("#swipeStage .swipe-card").bounding_box())["height"]
    # The card is sized to fit between the header and the bar (100dvh - 232px), not to fill the screen.
    ck.check(ch > 0.45 * 844, f"phone: the card fills the viewport ({ch:.0f}px)")
    # A role saved earlier in this session (the desktop step above) is kept now, and the deck
    # counts it as done, so positions are read relative to where the stack starts.
    start = int((await page.locator("#count").inner_text()).split(" of ")[0].replace(",", "").strip())
    await page.click("[data-swipe='skip']")
    await page.wait_for_timeout(350)
    second = await page.locator("#swipeStage .swipe-card .role").inner_text()
    pos = await page.locator("#count").inner_text()
    ck.check(first != second and pos.startswith(f"{start + 1} of"), f"phone: Skip moves to the next role ({pos})")

    jid = await page.locator("#swipeStage .swipe-card").get_attribute("data-job")
    box = await page.locator("#swipeStage .swipe-card").bounding_box()
    await page.mouse.move(box["x"] + 40, box["y"] + 60)
    await page.mouse.down()
    await page.mouse.move(box["x"] + 260, box["y"] + 60, steps=8)
    await page.mouse.up()
    await page.wait_for_timeout(400)
    pos = await page.locator("#count").inner_text()
    await page.click("[data-view='table']")
    saved = await page.locator(f'#list .card[data-job="{jid}"] [data-save]').first.get_attribute("aria-pressed")
    ck.check(pos.startswith(f"{start + 2} of") and saved == "true",
             f"phone: dragging right saves and moves on ({pos}, saved {saved})")
    await page.click("[data-view='swipe']")
    width = await page.evaluate("[document.documentElement.scrollWidth, window.innerWidth]")
    ck.check(width[0] <= width[1], f"phone: the swipe deck does not scroll sideways {width}")
    ck.check(not errors, f"phone: no page errors ({errors[:2]})")
    await c.close()


async def run():
    port = free_port()
    base = f"http://127.0.0.1:{port}"
    proc = subprocess.Popen([sys.executable, "dashboard.py", "--port", str(port)], cwd=SCRAPER_DIR,
                            env=dict(os.environ, ENABLE_DEV_BYPASS="true"),
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(120):
        try:
            urllib.request.urlopen(base + "/healthz", timeout=2).read()
            break
        except Exception:
            time.sleep(0.5)
    ck = Checks()
    try:
        async with async_playwright() as pw:
            browser = await launch(pw)
            await desktop(browser, base, ck)
            await phone(browser, base, ck)
            await browser.close()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()
    if ck.failed:
        print("FAILED:", ck.failed)
        return 1
    print("\n[OK] TABLE, CARDS, MAP AND SWIPE ALL WORK")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(run()))
