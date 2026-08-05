import asyncio
import os
import subprocess
import time
from pathlib import Path
from playwright.async_api import async_playwright

ARTIFACTS_DIR = Path("C:/Users/buddywhitman/.gemini/antigravity/brain/7bd5ecd1-4661-4416-93a2-cebabee5fb3f")

async def run_ui_audit():
    print("=" * 70)
    print("RUNNING HEADLESS E2E BROWSER UI/UX AUDIT & SCREENSHOT CAPTURE")
    print("=" * 70)

    # Start dashboard locally on port 8099
    proc = subprocess.Popen(["python", "scraper/dashboard.py", "--port", "8099"])
    time.sleep(2.5)

    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            page = await browser.new_page(viewport={"width": 1280, "height": 800})

            # 1. Audit Main Dashboard Feed
            await page.goto("http://localhost:8099", wait_until="networkidle")
            await page.screenshot(path=str(ARTIFACTS_DIR / "ui_audit_main_dashboard.png"))
            print("  [OK] Main Dashboard Feed screenshot captured.")

            # 2. Test Institutional PE Pitch Deck Modal
            await page.click("button:has-text('Institutional PE & Quant Deck')")
            await page.wait_for_selector("#pe-modal")
            await page.screenshot(path=str(ARTIFACTS_DIR / "ui_audit_pe_pitch_deck.png"))
            print("  [OK] Institutional PE Pitch Deck Modal screenshot captured.")
            await page.click("button:has-text('Close Deck')")

            # 3. Test Profile Settings Modal
            await page.click("button:has-text('Profile & Settings')")
            await page.wait_for_selector("#settings-modal")
            await page.screenshot(path=str(ARTIFACTS_DIR / "ui_audit_profile_settings.png"))
            print("  [OK] User Profile Settings Modal screenshot captured.")
            await page.click("button:has-text('Save & Close')")

            # 4. Test Cold DM & Referral Contact Modal
            await page.click("button:has-text('Cold DM & Referrals')")
            await page.wait_for_selector("#ref-modal")
            await page.screenshot(path=str(ARTIFACTS_DIR / "ui_audit_cold_dm_referrals.png"))
            print("  [OK] Cold DM & Referral Contact Modal screenshot captured.")
            await page.click("button:has-text('Close')")

            # 5. Audit Admin Portal
            await page.goto("http://localhost:8099/admin", wait_until="networkidle")
            await page.screenshot(path=str(ARTIFACTS_DIR / "ui_audit_admin_portal.png"))
            print("  [OK] Admin Market Intel & User Controls Portal screenshot captured.")

            await browser.close()
            print("\n" + "=" * 70)
            print("[OK] HEADLESS E2E UI/UX AUDIT COMPLETED SUCCESSFULLY!")
            print("=" * 70)

    finally:
        proc.terminate()

if __name__ == "__main__":
    asyncio.run(run_ui_audit())
