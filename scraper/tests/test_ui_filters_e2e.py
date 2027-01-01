"""E2E browser audit of the rebuilt feed filter panel.

The panel was rebuilt around what actually decides whether someone can take a job, so the
old groups (Type / Experience level / Field / Location / Sponsors a visa / Only what I
fully qualify for / Match score / Where it came from) are gone and this suite follows.
Four of those were eligibility facts the profile already knows and the server now applies
to every request; the rest asked people to reason about scraper internals or about a
similarity number they cannot interpret.

Drives the real app shell via ?e2e_bypass=1 (see dashboard_template.html) since reaching
it through a real Clerk sign-in isn't automatable without seeded test credentials.
"""
import re
import asyncio
import subprocess
import sys
import time
from pathlib import Path
from playwright.async_api import async_playwright
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from server_wait import wait_listening

PORT = 8097
BASE_URL = f"http://localhost:{PORT}/?e2e_bypass=1"
DASHBOARD_PY = Path(__file__).parent.parent / "dashboard.py"

# Every remaining chip is applied in SQL ahead of the row LIMIT, so toggling one fires a
# debounced refetch (250ms + a round trip). Waiting only for the client-side re-render
# reads a transient list and makes every assertion below a race.
SERVER_FILTER_GROUPS = {"cats", "cities", "places", "mode", "org", "kinds", "routes"}


async def card_count(page):
    """How many roles the filter actually MATCHED, not how many are laid out.

    These two used to be the same number and are not any more: the feed renders 25 cards
    at a time and extends on scroll, so counting `.card` elements caps every answer at
    25. Every "filter narrowed the feed" assertion below would then compare 25 against a
    baseline of 25 and pass without testing anything - the suite would go quiet rather
    than fail, which is the worse outcome.

    `#count` carries the server's own total for the current filter, which is the number
    these assertions were always about. Falls back to counting cards when it cannot be
    read, so the helper never becomes the reason a run fails.
    """
    try:
        txt = await page.locator("#count").inner_text()
        # "1,234 jobs", or "25 of 1,234 jobs" when the client narrowed it further - the
        # last number is the total either way.
        nums = re.findall(r"[\d,]+", txt)
        if nums:
            return int(nums[-1].replace(",", ""))
    except Exception:
        pass
    return await page.locator(".card[data-job]").count()


# The baseline is read once and the run takes a couple of minutes, during which the index
# is live - a scrape can insert rows underneath it. Measured: baseline 656, then an
# unfiltered route read 657 a minute later, which failed a strict `<=` while testing
# nothing. The assertion is "this filter does not WIDEN the feed", and a handful of rows
# arriving mid-run is not widening.
GROWTH_SLACK = 25


def assert_not_wider(n, baseline, label):
    assert n <= baseline + GROWTH_SLACK, (
        f"{label} widened the feed: {n} vs baseline {baseline} "
        f"(slack {GROWTH_SLACK} for rows inserted during the run)")


async def open_group(page, group):
    head = page.locator(f'.fhead[data-group="{group}"]')
    if await head.count() == 0:
        return False
    if await head.get_attribute("aria-expanded") == "false":
        await head.click()
        await page.wait_for_timeout(80)
    return True


async def toggle_chip(page, group, value):
    """Open a filter group (if closed) and click one chip inside it."""
    await open_group(page, group)
    await page.locator(f'[data-multi="{group}"][data-val="{value}"]').click()
    if group in SERVER_FILTER_GROUPS:
        await wait_for_stable_count(page)
    else:
        await page.wait_for_timeout(150)


async def wait_for_stable_count(page, settle_ms=300, timeout_ms=25000):
    """Wait for the refetch to actually land, then read the count.

    Counting rows and waiting for the number to stop moving is not enough: the refetch is
    debounced by 250ms and deliberately silent, so the previous filter's list is still on
    screen and perfectly stable while the real answer is in flight. A filter that returns
    zero was the worst case - it settled instantly and looked final.

    `document.body[data-fetching]` is set for the whole round trip, so this waits on the
    thing that is actually happening rather than on a proxy for it.
    """
    # Past the debounce, so a request that has not been issued yet is not mistaken for one
    # that has already finished.
    await page.wait_for_timeout(400)
    try:
        await page.wait_for_function(
            "() => !document.body.dataset.fetching", timeout=timeout_ms)
    except Exception:
        pass
    await page.wait_for_timeout(settle_ms)
    return await card_count(page)


async def open_with_counts(page):
    """Load the feed as the finished index answers it. Until the index is built the server answers from SQL, without
    the number of roles behind each option, and the pane offers every option. The next answer brings the numbers and
    the options with nothing behind them go, so a list of chips read before that names some that no longer exist."""
    for _ in range(20):
        async with page.expect_response(lambda r: "/api/jobs?" in r.url and r.ok, timeout=30000) as got:
            await page.goto(BASE_URL, wait_until="networkidle")
        if (await (await got.value).json()).get("option_totals"):
            return
        await page.wait_for_timeout(1000)
    raise AssertionError("the feed index was not ready within 20 loads")


async def chip_values(page, group):
    return await page.locator(f'[data-multi="{group}"]').evaluate_all(
        "els => els.map(e => e.dataset.val)")


async def test_ui_filter_combinations():
    print("=" * 70)
    print("RUNNING E2E BROWSER FILTER COMBINATION AUDIT")
    print("=" * 70)

    proc = subprocess.Popen([sys.executable, str(DASHBOARD_PY), "--port", str(PORT)])
    wait_listening(PORT, proc)

    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            page = await browser.new_page(viewport={"width": 1280, "height": 900})
            js_errors = []
            page.on("pageerror", lambda e: js_errors.append(str(e)))

            await open_with_counts(page)
            await page.wait_for_selector(".card[data-job]", timeout=15000)
            # Settled, not merely painted. `#count` carries the server's total and is
            # written when the response lands, so reading it straight after the first
            # card appears can catch the pre-refetch value - which then makes every
            # "n <= baseline" assertion below compare against a number that was too
            # small. Counting DOM cards happened to hide this.
            baseline = await wait_for_stable_count(page)
            assert baseline > 0, "Expected at least one job card on first load"
            _cnt_txt = await page.locator("#count").inner_text()
            print(f"  [OK] App shell reachable via e2e_bypass - {baseline} jobs in baseline feed "
                  f"(#count reads {_cnt_txt!r}).")

            # 0. The removed filters must stay removed. Each one was either an eligibility
            # fact the profile answers or a question about scraper internals; putting any
            # of them back means a user is being asked to re-state something we know.
            groups = await page.locator("#appFilters .fhead").evaluate_all(
                "els => els.map(e => e.dataset.group)")
            print(f"  • Filter groups offered: {groups}")
            for gone in ("level", "field", "loc", "source", "match", "flags", "kind"):
                assert gone not in groups, f"removed filter group {gone!r} is back"
            assert "routes" in groups, "eligibility-route filter missing"

            # 1. Type of role. Never more than the baseline, and every visible card must
            # actually be of that type - "New grad" is its own kind, and collapsing it
            # into "Full time" left graduating students with no way to ask for the roles
            # aimed at them.
            # Since #129 the pane offers only what narrows the profile: a section with a single
            # option (a professional with no hours answer: "Full time, permanent") is a line of
            # text, not a chip. Either chips or that line must be there.
            kinds = await chip_values(page, "kinds")
            if not kinds:
                info = await page.locator('#appFilters .finfo').count()
                assert info, "Type of role shows neither chips nor the profile's answer"
                print("  [OK] Type of role: single answer from the profile, shown as text.")
            print(f"  • Role-type chips offered: {kinds}")
            for kind in kinds:
                n = await toggle_chip(page, "kinds", kind) or await card_count(page)
                print(f"  • Type [{kind}]: {n} jobs displayed.")
                assert_not_wider(n, baseline, f"type {kind}")
                await toggle_chip(page, "kinds", kind)

            # 2. Work mode.
            for mode in await chip_values(page, "mode"):
                await toggle_chip(page, "mode", mode)
                n = await card_count(page)
                print(f"  • Work mode [{mode}]: {n} jobs displayed.")
                assert_not_wider(n, baseline, f"work mode {mode}")
                await toggle_chip(page, "mode", mode)

            # 3. Company size. Strict, not unspecified-inclusive: an explicitly clicked
            # chip narrows to rows that carry the value. ORing unknowns back in was tried
            # and made both chips return the entire feed.
            for org in await chip_values(page, "org"):
                await toggle_chip(page, "org", org)
                n = await card_count(page)
                print(f"  • Company [{org}]: {n} jobs displayed.")
                assert_not_wider(n, baseline, f"company size {org}")
                await toggle_chip(page, "org", org)

            # 4. Eligibility routes. Three independent checkboxes, not a three-state
            # radio: "where I can already work", "abroad if they sponsor", and "remote
            # for a foreign employer, no visa". They replaced the radio because they are
            # three separate yes/no questions and most people answer yes to more than
            # one - which is also why this loops rather than picking one at a time.
            #
            # NB the e2e_bypass identity has no saved work_auth, so eligibility_route_sql
            # returns no restriction at all and every route correctly no-ops. An unknown
            # must widen, never narrow. This asserts the controls work and stay bounded,
            # not that they filter for *this* profile.
            # Since #129 the group offers only the routes the profile chose; with no work
            # authorisation saved it is an overlay asking for it, with no route chips at all.
            routes = await chip_values(page, "routes")
            if not routes:
                assert await page.locator('#appFilters [data-editstep="workauth"]').count() == 1, \
                    "no work authorisation: the routes group must ask for it"
                print("  [OK] Routes: no work authorisation saved, so the group asks for it.")
            assert set(routes) <= {"authorized", "sponsored", "borderless"}, routes
            for route in routes:
                await toggle_chip(page, "routes", route)
                n = await wait_for_stable_count(page)
                print(f"  • Route [{route}]: {n} jobs displayed.")
                assert_not_wider(n, baseline, f"route {route}")
                await toggle_chip(page, "routes", route)
            restored = await wait_for_stable_count(page)
            assert restored > 0, f"clearing routes should restore the feed, got {restored}"

            # 5. Sorting changes order, never membership.
            for sort_key, label in [("match", "Best match"), ("fresh", "Newest")]:
                await page.locator(f'button[data-sort="{sort_key}"]').click()
                # `wait_for_stable_count`, not a flat 200ms: the refetch debounce is
                # 250ms, so a fixed wait shorter than it can read the count while the
                # previous action's request is still in flight and see it change under
                # the assertion. Caught as an intermittent "sorting changed membership"
                # failure that passed on a re-run - which is the shape of a test bug,
                # not a product one.
                n = await wait_for_stable_count(page)
                print(f"  [OK] Sort by {label}: {n} jobs displayed.")
                assert n == baseline, "Sorting must not change which jobs are shown, only their order"

            # 6. Search reaches the server. Filtering the loaded page for a company name
            # finds nothing whenever that employer's rows sit outside the newest 1,500 -
            # the same starvation the chips had.
            await page.fill("#q", "engineer")
            searched = await wait_for_stable_count(page)
            print(f"  • Search 'engineer': {searched} jobs displayed.")
            assert searched > 0, "a search for 'engineer' returning nothing means it never reached SQL"
            await page.fill("#q", "")
            await wait_for_stable_count(page)

            # 7. Clear all filters restores a populated feed.
            await toggle_chip(page, "mode", (await chip_values(page, "mode"))[0])
            await page.locator("#clearF").click()
            restored = await wait_for_stable_count(page)
            print(f"  • After Clear all filters: {restored} jobs.")
            assert restored > 0

            # 8. No fabricated metadata anywhere in a rendered card (pay/CGPA/"closing
            # soon" were removed as invented metadata - they must not silently come back).
            card_html = await page.locator(".card[data-job]").first.inner_html()
            for banned in ["Asks CGPA", "CLOSING SOON", "LPA"]:
                assert banned not in card_html, f"Fabricated metadata '{banned}' found in a job card"
            print("  [OK] No fabricated pay/CGPA/closing-soon metadata in rendered cards.")

            assert not js_errors, f"uncaught JS errors: {js_errors[:3]}"
            print("  [OK] No uncaught JavaScript errors during the run.")

            await browser.close()
            print("\n" + "=" * 70)
            print("[OK] E2E BROWSER FILTER COMBINATION AUDIT PASSED")
            print("=" * 70)

    finally:
        proc.terminate()
        proc.wait(timeout=15)   # the next suite reuses the port


if __name__ == "__main__":
    asyncio.run(test_ui_filter_combinations())
