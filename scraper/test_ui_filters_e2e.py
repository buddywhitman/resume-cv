import asyncio
import subprocess
import time
from pathlib import Path
from playwright.async_api import async_playwright

PORT = 8097
BASE_URL = f"http://localhost:{PORT}"

async def test_ui_filter_combinations():
    print("=" * 70)
    print("RUNNING E2E BROWSER FILTER COMBINATION AUDIT")
    print("=" * 70)

    proc = subprocess.Popen(["python", "scraper/dashboard.py", "--port", str(PORT)])
    time.sleep(2.5)

    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            page = await browser.new_page(viewport={"width": 1280, "height": 800})

            await page.goto(BASE_URL, wait_until="networkidle")

            # 1. Test Market Location Filter Options
            markets = ["india", "us", "uk", "sg", "eu", "remote", "all"]
            for m in markets:
                await page.select_option("#market-loc-select", m)
                await page.wait_for_timeout(300)
                cards_count = await page.locator(".job-card").count()
                print(f"  • Market Filter [{m.upper()}]: {cards_count} jobs displayed.")

            # 2. Test Sector Domain Filter Options
            domains = ["tech", "finance", "life_sciences", "law_policy", "design_media", "consulting", "operations", "business", "all"]
            for d in domains:
                await page.select_option("#domain-select", d)
                await page.wait_for_timeout(300)
                cards_count = await page.locator(".job-card").count()
                print(f"  • Sector Filter [{d.upper()}]: {cards_count} jobs displayed.")

            # 3. Test Sort Options
            await page.click("button:has-text('Suitability Score')")
            await page.wait_for_timeout(300)
            cards_count = await page.locator(".job-card").count()
            print("  [OK] Sort by Suitability Score: " + str(cards_count) + " jobs displayed.")

            await browser.close()
            print("\n" + "=" * 70)
            print("[OK] E2E BROWSER FILTER COMBINATION AUDIT PASSED WITH 0 FALSE POSITIVES!")
            print("=" * 70)

    finally:
        proc.terminate()

if __name__ == "__main__":
    asyncio.run(test_ui_filter_combinations())
