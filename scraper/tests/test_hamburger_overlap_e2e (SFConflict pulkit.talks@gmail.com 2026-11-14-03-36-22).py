"""The mobile/tablet app-header menu must open below the header, with its close control
reachable.

When the app header wraps onto a second row (below 1100px, where the search box, theme
toggle and Pro CTA all share one row) the fixed menu panel was positioned from a hard-coded
64px --top-h, so the wrapped header covered the top of the panel and the hamburger close
control. --top-h now tracks the header's real height; this asserts that the open panel
starts at the header's bottom edge and that the hamburger button is the element a real
tap would hit.

    python tests/test_hamburger_overlap_e2e.py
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

VIEWPORTS = [
    {"name": "phone 390x844", "width": 390, "height": 844},
    {"name": "tablet 768x1024", "width": 768, "height": 1024},
]


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


async def check(browser, base, vp):
    page = await browser.new_page(viewport={"width": vp["width"], "height": vp["height"]})
    await page.goto(base + "/feed?e2e_bypass=1", wait_until="domcontentloaded")
    await page.wait_for_selector("#navHamburger", state="visible", timeout=15000)
    await page.click("#navHamburger")
    await page.wait_for_timeout(350)

    header_bottom = await page.evaluate(
        "document.querySelector('#view-app header.site-header').getBoundingClientRect().bottom")
    panel_top = await page.evaluate(
        "document.querySelector('#tabs').getBoundingClientRect().top")
    hit = await page.evaluate("""() => {
        const b = document.getElementById('navHamburger').getBoundingClientRect();
        const el = document.elementFromPoint(b.left + b.width / 2, b.top + b.height / 2);
        return !!el && !!el.closest('#navHamburger');
    }""")
    await page.close()

    ok_panel = abs(panel_top - header_bottom) <= 1
    print(f"  {'PASS' if ok_panel else 'FAIL'}  {vp['name']}: menu opens at header bottom "
          f"(header bottom {header_bottom:.0f}px, panel top {panel_top:.0f}px)")
    print(f"  {'PASS' if hit else 'FAIL'}  {vp['name']}: close control is the element a tap hits")
    return ok_panel and hit


async def run():
    port = free_port()
    base = f"http://127.0.0.1:{port}"
    proc = subprocess.Popen(
        [sys.executable, "dashboard.py", "--port", str(port)],
        cwd=SCRAPER_DIR, env=dict(os.environ, ENABLE_DEV_BYPASS="true"),
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(60):
        try:
            urllib.request.urlopen(base + "/api/domains", timeout=2).read()
            break
        except Exception:
            time.sleep(0.5)
    failures = []
    try:
        async with async_playwright() as pw:
            browser = await pw.chromium.launch()
            for vp in VIEWPORTS:
                if not await check(browser, base, vp):
                    failures.append(vp["name"])
            await browser.close()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()
    if failures:
        print("FAILED:", failures)
        return 1
    print("\n[OK] HAMBURGER MENU OPENS BELOW THE HEADER")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(run()))
