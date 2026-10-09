"""The Source filter chips (Direct / LinkedIn / Unstop / Other job boards) are the one
group in the filters panel that's inverted from every sibling: everything is selected
by default, and a click EXCLUDES that source rather than narrowing to it. Real browser
only - this is DOM state + the actual /api/jobs request the toggle produces.

/api/taxonomy's real "sources" list depends on live aggregator inventory (see
dashboard.py's SOURCE_PLATFORMS comment - local/test databases rarely have any), so this
intercepts that one response and injects a fixed 4-option list rather than depending on
whatever happens to be in whatever Postgres this runs against.
"""
import asyncio
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from playwright.async_api import async_playwright

PORT = 8094
BASE_URL = f"http://localhost:{PORT}/feed?e2e_bypass=1"
DASHBOARD_PY = Path(__file__).parent.parent / "dashboard.py"

FAKE_SOURCES = [
    {"value": "direct", "label": "Direct from the employer", "count": 8884},
    {"value": "linkedin", "label": "LinkedIn", "count": 1510},
    {"value": "unstop", "label": "Unstop", "count": 1257},
    {"value": "other", "label": "Other job boards", "count": 8},
]


async def test_source_filter_ui():
    proc = subprocess.Popen([sys.executable, str(DASHBOARD_PY), "--port", str(PORT)])
    time.sleep(3.0)
    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            page = await browser.new_page(viewport={"width": 1300, "height": 900})

            async def inject_sources(route):
                resp = await route.fetch()
                body = json.loads(await resp.text())
                body["sources"] = FAKE_SOURCES
                await route.fulfill(response=resp, body=json.dumps(body))

            await page.route("**/api/taxonomy", inject_sources)
            await page.goto(BASE_URL, wait_until="networkidle")

            # Open the Source group.
            await page.click('[data-group="sourcesExcl"]')
            await page.wait_for_timeout(200)
            chips = page.locator('[data-multi="sourcesExcl"]')
            assert await chips.count() == 4, f"expected 4 source chips, got {await chips.count()}"
            for i in range(4):
                pressed = await chips.nth(i).get_attribute("aria-pressed")
                assert pressed == "true", "every source chip must start selected"
            print("  [OK] All 4 source chips start selected (nothing excluded by default).")

            # Click LinkedIn off, capture the resulting /api/jobs request.
            linkedin_chip = page.locator('[data-multi="sourcesExcl"][data-val="linkedin"]')
            async with page.expect_request(lambda r: "/api/jobs" in r.url and "sources_excluded=" in r.url) as req_info:
                await linkedin_chip.click()
            req = await req_info.value
            assert "sources_excluded=linkedin" in req.url, req.url
            pressed = await linkedin_chip.get_attribute("aria-pressed")
            assert pressed == "false", "LinkedIn chip must show deselected after the click"
            other_chip = page.locator('[data-multi="sourcesExcl"][data-val="unstop"]')
            assert await other_chip.get_attribute("aria-pressed") == "true", \
                "excluding one source must not affect the others"
            print("  [OK] Deselecting LinkedIn sent sources_excluded=linkedin and left Unstop selected.")

            # Wait briefly for the first response to settle before re-toggling
            await page.wait_for_timeout(300)

            # Click it back on - the exclusion should disappear from the next request.
            async with page.expect_request(lambda r: "/api/jobs" in r.url and "sources_excluded" not in r.url) as req_info2:
                await linkedin_chip.click()
            req2 = await req_info2.value
            assert "sources_excluded" not in req2.url, req2.url
            assert await linkedin_chip.get_attribute("aria-pressed") == "true"
            print("  [OK] Re-selecting LinkedIn dropped sources_excluded from the request.")

            await page.close()
            await browser.close()
        print("\n[OK] SOURCE FILTER UI VERIFIED")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()


if __name__ == "__main__":
    asyncio.run(test_source_filter_ui())
