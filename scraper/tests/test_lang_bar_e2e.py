"""The language-suggestion bar must go away when it is answered, and stay away.

Reported by a French visitor: "the language change dialogue box doesn't go away, even if I
click yes or no on it." maybeSuggestLang() runs twice (on a timer, and again when
/api/pricing brings the edge's country). For a reader both calls agree on, the second built
a second bar over the first; both used id="langYes"/"langNo", so the second call bound the
FIRST bar's buttons and the visible bar had no handlers. On a phone the analytics-consent
banner also covered the bar's buttons. This drives a French browser in Europe/Paris with an
FR edge country, answers the bar both ways, and reloads.

    python tests/test_lang_bar_e2e.py
"""
import asyncio
import json
import os
import socket
import subprocess
import sys
import time
import urllib.request

from playwright.async_api import async_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
SCRAPER_DIR = os.path.dirname(HERE)

CASES = [
    {"name": "desktop, Non", "viewport": {"width": 1280, "height": 800}, "answer": "no", "lang": "en"},
    {"name": "desktop, Oui", "viewport": {"width": 1280, "height": 800}, "answer": "yes", "lang": "fr"},
    {"name": "phone, Non", "viewport": {"width": 390, "height": 844}, "answer": "no", "lang": "en"},
    {"name": "phone, Oui", "viewport": {"width": 390, "height": 844}, "answer": "yes", "lang": "fr"},
]


CHROMIUM_FALLBACK = "/opt/pw-browsers/chromium"   # a preinstalled Chromium when pip's Playwright is newer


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


async def check(browser, base, case):
    ctx = await browser.new_context(viewport=case["viewport"], locale="fr-FR", timezone_id="Europe/Paris")
    page = await ctx.new_page()

    async def pricing(route):
        res = await route.fetch()
        body = await res.json()
        body["country"] = "FR"   # what Cloudflare reports for this visitor
        await route.fulfill(response=res, body=json.dumps(body), content_type="application/json")

    await page.route("**/api/pricing", pricing)
    await page.goto(base + "/", wait_until="domcontentloaded")
    await page.wait_for_timeout(2500)   # past the 1.2s timer and the pricing response
    bars = await page.locator(".lang-bar").count()
    ok = bars == 1
    print(f"  {'PASS' if ok else 'FAIL'}  {case['name']}: exactly one bar shown ({bars})")

    btn = page.locator(".lang-bar button." + ("primary" if case["answer"] == "yes" else "btn:not(.primary)"))
    clicked = True
    try:
        await btn.click(timeout=3000)   # a covered button times out rather than being forced
    except Exception as exc:
        clicked = False
        print(f"  FAIL  {case['name']}: the button cannot be clicked ({str(exc).splitlines()[0]})")
    await page.wait_for_timeout(400)
    after = await page.locator(".lang-bar").count()
    lang = await page.evaluate("document.documentElement.lang")
    gone = clicked and after == 0 and lang == case["lang"]
    print(f"  {'PASS' if gone else 'FAIL'}  {case['name']}: bar closes on click (bars {after}, lang {lang})")

    await page.reload(wait_until="domcontentloaded")
    await page.wait_for_timeout(2500)
    again = await page.locator(".lang-bar").count()
    stays = again == 0
    print(f"  {'PASS' if stays else 'FAIL'}  {case['name']}: not asked again after reload ({again})")
    await ctx.close()
    return ok and gone and stays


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
            browser = await launch(pw)
            for case in CASES:
                if not await check(browser, base, case):
                    failures.append(case["name"])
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
    print("\n[OK] THE LANGUAGE BAR CLOSES WHEN ANSWERED AND STAYS CLOSED")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(run()))
