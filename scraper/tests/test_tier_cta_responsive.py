"""The header's subscription CTA (#tierCta) has an explicit, non-obvious visibility
schedule across five breakpoints (see the .tier-cta media queries in
dashboard_template.html): visible on mobile (top-right, above the hamburger), hidden
640-839px, visible 840-1100px (between logo and search bar, since #tabs is already
hidden behind the hamburger there), hidden 1101-1440px, visible above 1440px (between
the profile button and the search bar). A pure CSS/media-query feature like this needs a
real browser to verify - a static template assertion can't evaluate `@media`.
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

PORT = 8096
BASE_URL = f"http://localhost:{PORT}/feed?e2e_bypass=1"
DASHBOARD_PY = Path(__file__).parent.parent / "dashboard.py"

# (viewport width, expected visible)
CASES = [(400, True), (700, False), (900, True), (1200, False), (1500, True)]


async def test_tier_cta_responsive():
    proc = subprocess.Popen([sys.executable, str(DASHBOARD_PY), "--port", str(PORT)])
    wait_listening(PORT, proc)
    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            for width, expect_visible in CASES:
                page = await browser.new_page(viewport={"width": width, "height": 900})
                await page.goto(BASE_URL, wait_until="networkidle")
                btn = page.locator("#tierCta")
                visible = await btn.is_visible()
                assert visible == expect_visible, \
                    f"{width}px: expected visible={expect_visible}, got {visible}"
                if visible:
                    logo_box = await page.locator("#view-app .logo").bounding_box()
                    btn_box = await btn.bounding_box()
                    if width < 640:
                        # Same row as the logo (top row), not down with the wrapped
                        # search bar.
                        assert abs(btn_box["y"] - logo_box["y"]) < 30, \
                            f"{width}px: CTA should share the logo's row, got y={btn_box['y']} vs logo y={logo_box['y']}"
                print(f"  [OK] {width}px -> visible={visible}")
                await page.close()
            await browser.close()
        print("\n[OK] TIER CTA RESPONSIVE SCHEDULE VERIFIED")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()


if __name__ == "__main__":
    asyncio.run(test_tier_cta_responsive())
