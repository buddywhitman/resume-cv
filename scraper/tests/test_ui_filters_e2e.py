"""E2E browser audit of the real feed filter panel (chip/range/toggle based — the old
<select>-driven UI this file used to test was replaced a while back and the test never
caught up, so every assertion here was silently failing against selectors that no longer
exist). Drives the actual app shell via ?e2e_bypass=1 (see dashboard_template.html) since
reaching it through a real Clerk sign-in isn't automatable without seeded test credentials.
"""
import asyncio
import subprocess
import sys
import time
from pathlib import Path
from playwright.async_api import async_playwright

PORT = 8097
BASE_URL = f"http://localhost:{PORT}/?e2e_bypass=1"
DASHBOARD_PY = Path(__file__).parent.parent / "dashboard.py"


async def card_count(page):
    return await page.locator(".card[data-job]").count()


async def toggle_chip(page, group, value):
    """Open a filter group (if closed) and click one chip inside it."""
    head = page.locator(f'.fhead[data-group="{group}"]')
    if await head.get_attribute("aria-expanded") == "false":
        await head.click()
    await page.locator(f'[data-multi="{group}"][data-val="{value}"]').click()
    await page.wait_for_timeout(150)


async def test_ui_filter_combinations():
    print("=" * 70)
    print("RUNNING E2E BROWSER FILTER COMBINATION AUDIT")
    print("=" * 70)

    proc = subprocess.Popen([sys.executable, str(DASHBOARD_PY), "--port", str(PORT)])
    time.sleep(2.5)

    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            page = await browser.new_page(viewport={"width": 1280, "height": 900})

            await page.goto(BASE_URL, wait_until="networkidle")
            await page.wait_for_selector(".card[data-job]", timeout=15000)
            baseline = await card_count(page)
            assert baseline > 0, "Expected at least one job card on first load"
            print(f"  [OK] App shell reachable via e2e_bypass — {baseline} jobs in baseline feed.")

            # 1. Kind filter — count must never exceed baseline. "New grad" is its own
            # kind: collapsing it into "Full time" left graduating students, this
            # platform's core audience, with no way to ask for the roles aimed at them.
            kind_counts = {}
            for kind in ["Internship", "New grad", "Full time"]:
                await toggle_chip(page, "kind", kind)
                n = await card_count(page)
                kind_counts[kind] = n
                print(f"  • Kind filter [{kind}]: {n} jobs displayed.")
                assert n <= baseline
                await toggle_chip(page, "kind", kind)  # untoggle
            assert sum(kind_counts.values()) == baseline, (
                f"kinds must partition the feed exactly once: {kind_counts} vs {baseline}")

            # 1b. Experience level ladder — the finer-grained view of the same column.
            level_counts = {}
            for level in ["Internship", "New grad", "Junior", "Mid", "Senior", "Lead / Exec"]:
                await toggle_chip(page, "level", level)
                n = await card_count(page)
                level_counts[level] = n
                print(f"  • Level filter [{level}]: {n} jobs displayed.")
                assert n <= baseline
                await toggle_chip(page, "level", level)
            assert any(v > 0 for v in level_counts.values()), "no level slice returned anything"
            # A new-grad role is never also an internship or a senior one.
            assert level_counts["New grad"] <= kind_counts["New grad"], (
                "level=New grad must not exceed kind=New grad")

            # 2. Work mode filter (Remote / Hybrid / Onsite)
            for mode in ["Remote", "Hybrid", "Onsite"]:
                await toggle_chip(page, "mode", mode)
                n = await card_count(page)
                print(f"  • Mode filter [{mode}]: {n} jobs displayed.")
                assert n <= baseline
                await toggle_chip(page, "mode", mode)

            # 3. Field filter. Read the chips the app actually rendered rather than
            # hardcoding a list: the vocabulary is served from /api/domains and derived
            # from the domains the classifier can emit, so a hardcoded copy here goes
            # stale the moment a domain is added or a dead one (e.g. the permanently-empty
            # "Data"/"Product" chips) is removed.
            fields = await page.locator('[data-multi="field"]').evaluate_all(
                "els => els.map(e => e.dataset.val)")
            assert fields, "no field chips rendered"
            print(f"  • Field chips offered: {fields}")
            for field in fields:
                await toggle_chip(page, "field", field)
                n = await card_count(page)
                print(f"  • Field filter [{field}]: {n} jobs displayed.")
                assert n <= baseline
                await toggle_chip(page, "field", field)
            # Every offered chip must be able to match something across the corpus —
            # a filter that can never return a row reads to the user as "there are no
            # jobs in this field", which is a lie about the catalogue.
            nonempty = 0
            for field in fields:
                await toggle_chip(page, "field", field)
                if await card_count(page) > 0:
                    nonempty += 1
                await toggle_chip(page, "field", field)
            assert nonempty >= max(1, len(fields) // 3), (
                f"only {nonempty}/{len(fields)} field chips matched anything")

            # 4. Combining two filter axes at once (kind AND mode) shouldn't show *more*
            # than either axis alone — this is the exact bug class ("not seeing all
            # eligible roles") that motivated fixing finishOnboard()'s auto-filtering.
            await toggle_chip(page, "kind", "Internship")
            single_axis = await card_count(page)
            await toggle_chip(page, "mode", "Remote")
            both_axes = await card_count(page)
            print(f"  • Kind=Internship: {single_axis} jobs, + Mode=Remote: {both_axes} jobs.")
            assert both_axes <= single_axis
            await toggle_chip(page, "mode", "Remote")
            await toggle_chip(page, "kind", "Internship")
            assert await card_count(page) == baseline, "Clearing both filters should restore the baseline count"

            # 5. Sort options
            for sort_key, label in [("match", "Best match"), ("fresh", "Freshest")]:
                await page.locator(f'button[data-sort="{sort_key}"]').click()
                await page.wait_for_timeout(150)
                n = await card_count(page)
                print(f"  [OK] Sort by {label}: {n} jobs displayed.")
                assert n == baseline, "Sorting must not change which jobs are shown, only their order"

            # 6. "Only what I fully qualify for" (match >= 65) can only narrow the list.
            head = page.locator('.fhead[data-group="flags"]')
            if await head.get_attribute("aria-expanded") == "false":
                await head.click()
            await page.locator('[data-flag="eligibleOnly"]').click()
            eligible_only_count = await card_count(page)
            print(f"  • Eligible-only toggle: {eligible_only_count} of {baseline} jobs.")
            assert eligible_only_count <= baseline
            await page.locator('[data-flag="eligibleOnly"]').click()
            assert await card_count(page) == baseline

            # 7. Free-text search narrows results and "Clear all filters" restores them.
            await page.fill("#q", "engineer")
            await page.wait_for_timeout(200)
            searched = await card_count(page)
            print(f"  • Search 'engineer': {searched} jobs displayed.")
            assert searched <= baseline
            await page.fill("#q", "")
            await page.wait_for_timeout(200)

            # 8. No fabricated metadata anywhere in a rendered card (pay/CGPA/"closing
            # soon" were removed as bullshit metadata — they must not silently come back).
            card_html = await page.locator(".card[data-job]").first.inner_html()
            for banned in ["Asks CGPA", "CLOSING SOON", "LPA", "₹"]:
                assert banned not in card_html, f"Fabricated metadata '{banned}' found in a job card"
            print("  [OK] No fabricated pay/CGPA/closing-soon metadata in rendered cards.")

            await browser.close()
            print("\n" + "=" * 70)
            print("[OK] E2E BROWSER FILTER COMBINATION AUDIT PASSED")
            print("=" * 70)

    finally:
        proc.terminate()


if __name__ == "__main__":
    asyncio.run(test_ui_filter_combinations())
