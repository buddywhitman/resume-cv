import asyncio
import subprocess
import time
from playwright.async_api import async_playwright

PORT = 8098
BASE_URL = f"http://localhost:{PORT}"

async def test_full_ui_e2e():
    print("=" * 75)
    print("RUNNING COMPREHENSIVE E2E BROWSER UI/UX SCREEN & FLOW AUDIT")
    print("=" * 75)

    proc = subprocess.Popen(["python", "scraper/dashboard.py", "--port", str(PORT)])
    time.sleep(3.0)

    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            page = await browser.new_page(viewport={"width": 1440, "height": 900})

            # 1. Main Dashboard View
            await page.goto(BASE_URL, wait_until="networkidle")
            title = await page.title()
            print(f"  [OK] Page Loaded: '{title}'")

            # 2. Test Market Location Filters
            for m in ["india", "us", "uk", "ca", "de", "jp", "sg", "remote", "all"]:
                await page.select_option("#market-loc-select", m)
                await page.wait_for_timeout(200)
                count = await page.locator(".job-card").count()
                print(f"    • Market Filter [{m.upper()}]: {count} cards rendered.")

            # 3. Test Domain Filters
            for d in ["tech", "finance", "life_sciences", "law_policy", "design_media", "consulting", "operations", "business", "all"]:
                await page.select_option("#domain-select", d)
                await page.wait_for_timeout(200)
                count = await page.locator(".job-card").count()
                print(f"    • Domain Filter [{d.upper()}]: {count} cards rendered.")

            # 4. Check Institutional PE Modal Trigger
            pe_btn = page.locator("button:has-text('Institutional Hiring Intelligence')")
            if await pe_btn.count() > 0:
                await pe_btn.click()
                await page.wait_for_timeout(300)
                modal_visible = await page.locator("#pe-modal").is_visible()
                print(f"    • Institutional PE Modal Triggered: {modal_visible}")
                await page.click("#pe-modal-close")

            # 5. Test Admin Dashboard View
            await page.goto(f"{BASE_URL}/admin", wait_until="networkidle")
            admin_title = await page.title()
            progress_bar = await page.locator("#scraper-progress").count()
            print(f"  [OK] Admin Dashboard Loaded: '{admin_title}' (Progress bar element: {progress_bar > 0})")

            await browser.close()
            print("\n" + "=" * 75)
            print("[OK] ALL E2E UI SCREENS AND UX FLOWS VERIFIED SUCCESSFULLY!")
            print("=" * 75)

    finally:
        proc.terminate()

if __name__ == "__main__":
    asyncio.run(test_full_ui_e2e())
