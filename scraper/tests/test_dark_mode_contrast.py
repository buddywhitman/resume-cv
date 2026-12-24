"""The referral pitch section's three step cards (.trio.plain .card) sit inside a
section with a fixed lime background (color:var(--ink), correctly dark against lime),
but the cards themselves swap to var(--surface), which DOES flip dark in dark mode -
without overriding the inherited ink text color, the cards rendered near-black text on
a near-black background (docs/landing.png). Real browser only: computed color is a
cascade/inheritance result no static template assertion can verify.
"""
import asyncio
import os
import subprocess
import sys
import time
from pathlib import Path

from playwright.async_api import async_playwright

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from server_wait import wait_listening

PORT = 8093
BASE_URL = f"http://localhost:{PORT}/"
DASHBOARD_PY = Path(__file__).parent.parent / "dashboard.py"


async def test_dark_mode_contrast():
    proc = subprocess.Popen([sys.executable, str(DASHBOARD_PY), "--port", str(PORT)])
    wait_listening(PORT, proc)
    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            page = await browser.new_page(viewport={"width": 1440, "height": 900})
            await page.goto(BASE_URL, wait_until="networkidle")

            await page.evaluate("document.documentElement.setAttribute('data-theme', 'dark')")
            await page.wait_for_timeout(150)

            colors = await page.evaluate("""() => {
                const card = document.querySelector('.trio .card');
                const h3 = card.querySelector('h3');
                function toRgb(s) {
                    const m = s.match(/\\d+/g).map(Number);
                    return m;
                }
                return {
                    bg: toRgb(getComputedStyle(card).backgroundColor),
                    text: toRgb(getComputedStyle(h3).color),
                };
            }""")

            def luminance(rgb):
                def chan(c):
                    c = c / 255
                    return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
                r, g, b = [chan(c) for c in rgb]
                return 0.2126 * r + 0.7152 * g + 0.0722 * b

            l_bg = luminance(colors["bg"])
            l_text = luminance(colors["text"])
            lighter, darker = max(l_bg, l_text), min(l_bg, l_text)
            contrast = (lighter + 0.05) / (darker + 0.05)
            print(f"  dark-mode card bg={colors['bg']} text={colors['text']} contrast={contrast:.2f}:1")
            # WCAG AA for normal text is 4.5:1; this was ~1.05:1 before the fix
            # (near-identical near-black-on-near-black).
            assert contrast >= 4.5, f"contrast {contrast:.2f}:1 fails WCAG AA (need >= 4.5:1)"
            print("  [OK] Dark-mode referral card text meets WCAG AA contrast.")

            await page.close()
            await browser.close()
        print("\n[OK] DARK MODE CONTRAST VERIFIED")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()


if __name__ == "__main__":
    asyncio.run(test_dark_mode_contrast())
