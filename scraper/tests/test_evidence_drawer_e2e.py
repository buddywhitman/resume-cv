"""Browser E2E for the shared evidence drawer: the count in it is the number that was clicked, it has its
own URL, Back and Esc return to the exact place, the keyboard stays inside, and a bar adds a chip.

Run: python tests/test_evidence_drawer_e2e.py            (spawns dashboard.py on a scratch port)
     TEST_BASE_URL=http://127.0.0.1:8181 python tests/test_evidence_drawer_e2e.py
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

PORT = 8104
BASE = os.environ.get("TEST_BASE_URL") or f"http://localhost:{PORT}"
DASHBOARD = Path(__file__).parent.parent / "dashboard.py"
OPEN = "#iaEv.ia-on"


async def check(browser, width):
    ctx = await browser.new_context(viewport={"width": width, "height": 844 if width < 600 else 900}, service_workers="block")
    r = await ctx.request.post(f"{BASE}/api/intel/settings", data={"clerk_id": "dev_admin", "settings": {"persona": "edu", "tours_done": ["edu"]}})
    assert r.ok, await r.text()
    page = await ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    await page.add_init_script("""localStorage.setItem('guaq.ia.wizskip','1');
        localStorage.setItem('guaq.ia.x', JSON.stringify({persona:'edu',tours_done:['edu','gov','vc','quant']}));
        if (!localStorage.getItem('guaq.ia.f.edu')) localStorage.setItem('guaq.ia.f.edu', JSON.stringify({level:['entry']}));""")
    await page.goto(f"{BASE}/?e2e_bypass=1&view=intel#intel/edu_home", wait_until="domcontentloaded")
    await page.wait_for_selector("#ehK .ia-ev", timeout=60000)
    await page.wait_for_selector("#ehNe .ia-ev", timeout=60000)
    await page.wait_for_timeout(600)

    for n, sel in enumerate(("#ehK .ia-ev", "#ehP .ia-ev", "#ehNe td:nth-child(2) .ia-ev")):
        hit = page.locator(sel).first
        await hit.scroll_into_view_if_needed()
        await hit.focus()
        want = int(re.sub(r"\D", "", (await hit.text_content()).split("·")[0]))
        key, y = await hit.get_attribute("data-ev"), await page.evaluate("scrollY")
        await page.keyboard.press("Enter")
        await page.wait_for_selector(f"{OPEN} .ia-ev-l li", timeout=20000)
        got = int(re.sub(r"\D", "", await page.text_content("#iaEvT")))
        assert got == want, f"{width}px {sel}: clicked {want}, drawer says {got}"
        assert "when it loaded" not in await page.text_content("#iaEvN"), "says the number moved when it did not"
        assert re.search(r"[?&]d=", page.url), "the open drawer is not in the URL"
        for _ in range(8):
            await page.keyboard.press("Shift+Tab")
        assert await page.evaluate("document.getElementById('iaEv').contains(document.activeElement)"), "focus left the drawer"
        await page.wait_for_timeout(300)          # the slide-in
        box = await page.evaluate("(() => { const r = document.getElementById('iaEv').getBoundingClientRect(); return [r.left, r.right, innerWidth]; })()")
        assert box[1] <= box[2] + 1 and (width > 700 or box[0] == 0), f"drawer does not fit: {box}"
        if n == 0:
            await page.go_back()
        else:
            await page.keyboard.press("Escape")
        await page.wait_for_function("!document.querySelector('#iaEv.ia-on')")
        await page.wait_for_timeout(120)
        after = await page.evaluate("[scrollY, document.activeElement.getAttribute('data-ev'), location.hash]")
        assert abs(after[0] - y) < 2 and after[1] == key and "d=" not in after[2], f"{sel}: not the same place: {after}"

    # A copied link opens the same drawer; closing it leaves the page, not the site.
    await page.locator("#ehK .ia-ev").first.click()
    await page.wait_for_selector(f"{OPEN} .ia-ev-l li")
    other = await ctx.new_page()
    await other.goto(page.url, wait_until="domcontentloaded")
    await other.wait_for_selector(f"{OPEN} .ia-ev-l li", timeout=60000)
    assert await other.text_content("#iaEvT") == await page.text_content("#iaEvT")
    await other.keyboard.press("Escape")
    await other.wait_for_function("!document.querySelector('#iaEv.ia-on')")
    assert "edu_home" in other.url and "d=" not in other.url
    await other.close()
    await page.keyboard.press("Escape")
    await page.wait_for_function("!document.querySelector('#iaEv.ia-on')")

    # A bar narrows the page with a chip that comes off again.
    before = await page.locator("#iaFChips button").count()
    await page.locator("#ehCt .ia-hbf").first.click()
    await page.wait_for_function("n => document.querySelectorAll('#iaFChips button').length === n + 1", arg=before)
    await page.locator("#iaFChips button[data-k='education']").first.click()
    await page.wait_for_function("n => document.querySelectorAll('#iaFChips button').length === n", arg=before)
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
                await check(browser, width)
                print(f"evidence drawer OK at {width}px")
            await browser.close()
    finally:
        if proc:
            proc.terminate()


if __name__ == "__main__":
    asyncio.run(main())
