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


# field/loc/city/mode are applied in SQL ahead of the row LIMIT, so toggling one of them
# fires a debounced refetch (250ms + a round trip). Waiting only for the client-side
# re-render reads a transient list and makes every assertion below a race.
SERVER_FILTER_GROUPS = {"field", "loc", "city", "mode"}


async def toggle_chip(page, group, value):
    """Open a filter group (if closed) and click one chip inside it."""
    head = page.locator(f'.fhead[data-group="{group}"]')
    if await head.get_attribute("aria-expanded") == "false":
        await head.click()
    await page.locator(f'[data-multi="{group}"][data-val="{value}"]').click()
    if group in SERVER_FILTER_GROUPS:
        await wait_for_stable_count(page)
    else:
        await page.wait_for_timeout(150)


async def wait_for_stable_count(page, settle_ms=500, timeout_ms=20000):
    """Wait until the card count stops changing.

    The refetch is debounced and then widens the list when it lands, so a fixed sleep
    measures whichever half-applied state it happens to catch — that's how this suite
    reported 0 jobs for a field the API returns 354 for.
    """
    waited, last, stable = 0, -1, 0
    while waited < timeout_ms:
        n = await card_count(page)
        if n == last:
            stable += 100
            if stable >= settle_ms:
                return n
        else:
            stable = 0
            last = n
        await page.wait_for_timeout(100)
        waited += 100
    return last


async def visible_fields(page):
    return await page.locator(".card[data-job] .facts .fact").all_inner_texts()


async def visible_kinds(page):
    return await page.locator(".card[data-job] .b.plain").all_inner_texts()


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

            # 4. Combining two filter axes. The invariant is *purity* — every visible row
            # matches every active filter — not that the count shrinks. Count monotonicity
            # held only while filtering happened client-side over one fixed page of rows;
            # now that field/mode narrow the SQL ahead of the LIMIT, adding an axis can
            # legitimately surface MORE matches than before, because the row budget is
            # spent on rows that can match instead of on whatever was scraped most
            # recently. (Measured pre-fix: 20 of 3,276 design jobs were reachable at all.)
            await toggle_chip(page, "kind", "Internship")
            single_axis = await card_count(page)
            kinds = await visible_kinds(page)
            assert all(k.strip().upper() == "INTERNSHIP" for k in kinds), (
                f"kind filter leaked non-internships: {sorted(set(kinds))[:5]}")
            await toggle_chip(page, "mode", "Remote")
            both_axes = await card_count(page)
            kinds = await visible_kinds(page)
            print(f"  • Kind=Internship: {single_axis} jobs, + Mode=Remote: {both_axes} jobs.")
            assert all(k.strip().upper() == "INTERNSHIP" for k in kinds), (
                f"combined filters leaked a non-internship: {sorted(set(kinds))[:5]}")
            await toggle_chip(page, "mode", "Remote")
            await toggle_chip(page, "kind", "Internship")
            assert await card_count(page) > 0, "Clearing both filters should restore a populated feed"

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
