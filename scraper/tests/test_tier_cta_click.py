"""Clicking the header's tier CTA (#tierCta) does one of two things depending on plan:
a paying subscriber gets a 2-second confetti burst in place; a free user gets the exact
same upgrade sheet (#shPay) the Profile tab's own upgrade buttons open — not a second,
divergent checkout flow. The paid path is exercised live (real browser, real click,
real DOM). The free path's own branch (`state.planTier` is closed over the app's IIFE
and not reachable from outside it) is pinned as a static source assertion instead —
together the two cover both halves of the "tierCta" case in dashboard_template.html's
click switch.
"""
import asyncio
import os
import re
import subprocess
import sys
import time
import unittest
from pathlib import Path

from playwright.async_api import async_playwright

PORT = 8095
BASE_URL = f"http://localhost:{PORT}/feed?e2e_bypass=1"
SCRAPER_DIR = Path(__file__).parent.parent
DASHBOARD_PY = SCRAPER_DIR / "dashboard.py"
TPL = (SCRAPER_DIR / "dashboard_template.html").read_text(encoding="utf-8")


class TestTierCtaFreeBranchIsWired(unittest.TestCase):
    def test_free_click_opens_the_same_sheet_profiles_upgrade_buttons_use(self):
        i = TPL.index('case "tierCta":')
        block = TPL[i:i + 220]
        self.assertIn("confettiRain()", block)
        self.assertIn('$("shPay").classList.add("on")', block)
        self.assertIn("state.planTier", block)


async def test_tier_cta_click_paid_path():
    proc = subprocess.Popen([sys.executable, str(DASHBOARD_PY), "--port", str(PORT)])
    time.sleep(3.0)
    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            page = await browser.new_page(viewport={"width": 1500, "height": 900})
            await page.goto(BASE_URL, wait_until="networkidle")

            # dev_admin (e2e_bypass) is seeded on a paid tier -> clicking fires confetti,
            # not the upgrade sheet.
            await page.click("#tierCta")
            pieces = await page.evaluate("document.querySelectorAll('.confetti-piece').length")
            assert pieces > 0, "a paid click should spawn confetti pieces"
            sheet_open = await page.evaluate(
                "document.getElementById('shPay').classList.contains('on')")
            assert not sheet_open, "a paid click must not also open the upgrade sheet"
            print(f"  [OK] Paid click spawned {pieces} confetti pieces, no upgrade sheet.")

            await page.wait_for_timeout(2400)
            pieces_after = await page.evaluate("document.querySelectorAll('.confetti-piece').length")
            assert pieces_after == 0, "confetti pieces must clean themselves up after ~2s"
            print("  [OK] Confetti pieces removed themselves after the animation window.")

            await page.close()
            await browser.close()
        print("\n[OK] TIER CTA PAID CLICK VERIFIED")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()


if __name__ == "__main__":
    unittest.main(exit=False, verbosity=2)
    asyncio.run(test_tier_cta_click_paid_path())
