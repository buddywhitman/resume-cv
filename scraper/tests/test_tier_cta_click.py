"""Clicking the header's tier CTA (#tierCta) opens the plans sheet (#shPay) on every plan:
the same sheet the Profile tab's upgrade buttons open, not a second checkout flow. Paying
users used to get a full-viewport confetti burst instead, which stalled the page on slower
machines (2026-12-11) and gave a Pro user no way to Ultimate or billing from the header. The paid path is exercised live (real browser, real click,
real DOM). The free path's own branch (`state.planTier` is closed over the app's IIFE
and not reachable from outside it) is pinned as a static source assertion instead -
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

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from server_wait import wait_listening

PORT = 8095
BASE_URL = f"http://localhost:{PORT}/feed?e2e_bypass=1"
SCRAPER_DIR = Path(__file__).parent.parent
DASHBOARD_PY = SCRAPER_DIR / "dashboard.py"
TPL = (SCRAPER_DIR / "dashboard_template.html").read_text(encoding="utf-8")


class TestTierCtaFreeBranchIsWired(unittest.TestCase):
    def test_free_click_opens_the_same_sheet_profiles_upgrade_buttons_use(self):
        i = TPL.index('case "tierCta":')
        block = TPL[i:TPL.index("break;", i)]
        self.assertNotIn("confettiRain()", block)
        # Every upgrade button opens the plans sheet through openPaywall(trigger), which
        # renders fresh pricing and records paywall_shown with the trigger.
        self.assertIn('openPaywall("tier_cta")', block)
        i = TPL.index("function openPaywall(")
        body = TPL[i:TPL.index("\n}", i)]
        self.assertIn("renderPricing()", body)
        self.assertIn('$("shPay")', body)
        self.assertIn('classList.add("on")', body)


async def test_tier_cta_click_paid_path():
    proc = subprocess.Popen([sys.executable, str(DASHBOARD_PY), "--port", str(PORT)])
    wait_listening(PORT, proc)
    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            page = await browser.new_page(viewport={"width": 1500, "height": 900})
            await page.goto(BASE_URL, wait_until="networkidle")

            # dev_admin (e2e_bypass) is seeded on a paid tier -> the plans sheet, no confetti.
            await page.click("#tierCta")
            await page.wait_for_timeout(300)
            pieces = await page.evaluate("document.querySelectorAll('.confetti-piece').length")
            assert pieces == 0, "a paid click must not spawn confetti"
            sheet_open = await page.evaluate(
                "document.getElementById('shPay').classList.contains('on')")
            assert sheet_open, "a paid click opens the plans sheet"
            print("  [OK] Paid click opened the plans sheet, no confetti.")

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
