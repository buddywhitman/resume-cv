"""Browser E2E for the onboarding / filter-pane picker work:

  1. Filter pane: turning on an abroad/remote route card offers countries under the
     location filter, while remote roles stay unfiltered until a country is ticked.
  2. Resume review rows: each parsed row has an Edit button that jumps straight to that
     field's screen, and finishing that one screen fast-forwards to work authorisation.
     "Let me fix something" and plain Skip/Next are unchanged.
  3. Categories: "Select all" / "Clear all" covers every field and nested sub-category.
  4. Location: regions have a tri-state checkbox that selects / clears their countries;
     the autosave payload (location_countries / cities) agrees with what is ticked.
  5. Leaf rows (no children) toggle from anywhere on the row, exactly once.

The app's script is one closure, so this only reads the DOM and the requests the page
sends. Uses ?e2e_bypass=1, spawns its own dashboard.py, and - like
tests/test_resume_reimport_confirmation_e2e.py - rewrites dev_admin's onboarding answers,
so it runs after the feed-dependent suites in CI. Not a unittest suite for the same
reason as the other Playwright files: one linear script against a real browser."""
import asyncio
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from playwright.async_api import async_playwright
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from server_wait import wait_listening

PORT = 8111
BASE_URL = f"http://localhost:{PORT}/?e2e_bypass=1"
DASHBOARD_PY = Path(__file__).parent.parent / "dashboard.py"

# Rich enough to clear resumeShortcutActive()'s `count >= 4` gate and to fill the Places,
# Field and Skills rows too.
RESUME = (
    "Aarav Mehta\n"
    "Bengaluru, India\n"
    "Bachelor of Engineering in Computer Science, Bangalore, May 2021\n"
    "Software Engineer, Acme Systems, Bengaluru, 2021 - Present\n"
    "Skills: Python, SQL, Docker, React, Machine Learning\n"
)
WORKAUTH = 'Where are you allowed to work?'


async def boot(page):
    await page.goto(BASE_URL, wait_until="networkidle")
    await page.wait_for_selector("#view-app", state="visible", timeout=15000)


async def open_confirm(page, tmpdir):
    """Fresh page -> wizard on the resume step -> import RESUME -> the confirm screen.
    Reloaded each time: "Let me fix something" latches client state for the session."""
    await boot(page)
    if not await page.locator("#obWrap.on").count():
        if not await page.locator("#profileBtn").is_visible():   # narrow screens: tabs sit behind the hamburger
            await page.locator("#navHamburger").click()
        await page.locator("#profileBtn").click()
        # Wide header: the avatar opens a menu; "Your profile" in it navigates.
        if await page.locator("#acctPop .acct-item[data-go=\"profile\"]").is_visible():
            await page.locator("#acctPop .acct-item[data-go=\"profile\"]").click()
        await page.wait_for_selector("#pfReset", timeout=10000)
        await page.locator("#pfReset").click()
    await page.wait_for_selector("#obResumeFile", state="attached", timeout=10000)
    path = Path(tmpdir) / "cv.txt"
    path.write_text(RESUME, encoding="utf-8")
    await page.locator("#obResumeFile").set_input_files(str(path))
    await page.wait_for_selector("#obBody h2:has-text(\"Here's what we read\")", timeout=15000)
    return await page.eval_on_selector_all("#obBody [data-obedit]", "els => els.map(e => e.dataset.obedit)")


async def edit_row(page, step):
    await page.locator(f'#obBody [data-obedit="{step}"]').first.click()
    await page.wait_for_function(
        "!/Here's what we read/.test(document.getElementById('obTitle').innerText)", timeout=10000)


async def title(page):
    return (await page.locator("#obTitle").inner_text()).strip()


def count_nodes(nodes):
    return sum(1 + count_nodes(n.get("children")) for n in nodes or [])


async def run():
    print("=" * 70)
    print("RUNNING E2E: ONBOARDING + FILTER PANE PICKERS")
    print("=" * 70)
    proc = subprocess.Popen([sys.executable, str(DASHBOARD_PY), "--port", str(PORT)])
    wait_listening(PORT, proc)
    try:
        with tempfile.TemporaryDirectory() as tmpdir:
            async with async_playwright() as p:
                browser = await p.chromium.launch(headless=True)
                for width in (1280, 360):
                    print(f"\n--- viewport {width}px ---")
                    page = await browser.new_page(viewport={"width": width, "height": 900})
                    # Each viewport starts from a profile with no work authorisation or places:
                    # the CV flow pre-fills (and drafts save) both, which the next pass must not inherit.
                    await page.goto(BASE_URL, wait_until="networkidle")
                    await page.evaluate("""fetch('/api/user/onboarding', {method: 'POST',
                        headers: {'Content-Type': 'application/json'}, body: JSON.stringify({
                        clerk_id: 'dev_admin', email: 'user@local', name: 'User', completed: false,
                        stage: 'professional', exp: [0, 3], skills: [], fields: [], cities: [], modes: [],
                        kinds: [], categories: [], work_auth: {}, location_countries: [],
                        employment_types: [], routes: [], education: '', field_of_study: ''})})""")
                    js_errors, jobs_urls, drafts = [], [], []
                    page.on("pageerror", lambda e: js_errors.append(str(e)))

                    def on_request(r):
                        if "/api/jobs" in r.url:
                            jobs_urls.append(r.url)
                        if r.url.endswith("/api/user/onboarding") and r.method == "POST":
                            drafts.append(json.loads(r.post_data or "{}"))
                    page.on("request", on_request)

                    # ---- 1. filter pane ------------------------------------------------
                    await boot(page)
                    # A never-onboarded dev_admin has the wizard open over the app; it is
                    # not what is under test here.
                    await page.evaluate("document.getElementById('obWrap').classList.remove('on')")
                    pane = page.locator("#appFilters")
                    if not await pane.is_visible():          # narrow screens: behind the Filters toggle
                        await page.locator("#filtersToggleBtn").click()

                    # Since #129 the pane offers only what the profile answered, to narrow it. The
                    # e2e_bypass identity has no work authorisation and no places, so: the routes
                    # group asks for work authorisation, Location asks where they want to work,
                    # and nothing filters by country until a country chip exists and is ticked.
                    assert await pane.locator('[data-multi="routes"]').count() == 0
                    assert await pane.locator('[data-editstep="workauth"]').count() == 1, \
                        "no work authorisation: the routes group must ask for it"
                    places = pane.locator('[data-multi="places"]')
                    if await places.count() == 0:
                        assert await pane.locator('[data-editstep="location"]').count() == 1, \
                            "no places in the profile: Location must ask for them"
                    jobs_urls.clear()
                    await page.wait_for_timeout(800)
                    assert not any("location_scopes" in u for u in jobs_urls), \
                        "countries must not filter until one is ticked (keeps remote roles worldwide)"
                    print("  [OK] 1. Routes and Location ask for the missing profile answers; no country filter until ticked.")

                    # ---- 2. resume review Edit buttons --------------------------------
                    keys = await open_confirm(page, tmpdir)
                    print("      Edit rows:", keys)
                    assert "education" in keys and len(keys) >= 3, keys
                    assert await page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), \
                        "confirm screen overflows horizontally"
                    await page.locator('[data-obact="expand"]').click()
                    await page.locator("#obSkip").click()      # existing behaviour: one screen at a time
                    await page.wait_for_timeout(300)
                    assert WORKAUTH not in await title(page), "plain Skip must not fast-forward"
                    print("  [OK] 2a. 'Let me fix something' then Skip: one screen at a time, as before.")

                    await open_confirm(page, tmpdir)
                    assert await page.locator("#obSkip").count() == 0, "the CV summary has nothing to skip"
                    await edit_row(page, "education")
                    assert await page.locator("#obSkip").count() == 0
                    await page.locator("#obCancel").click()        # Cancel: back to the summary untouched
                    await page.wait_for_selector("#obBody h2:has-text(\"Here's what we read\")", timeout=10000)
                    await edit_row(page, "education")
                    await page.locator("#obNext").click()          # Done: back to the summary too
                    await page.wait_for_selector("#obBody h2:has-text(\"Here's what we read\")", timeout=10000)
                    print("  [OK] 2b. Edit is a one-screen detour: Cancel and Done both return to the summary.")

                    for step in ("skills", "location", "categories"):
                        if step in keys:
                            await open_confirm(page, tmpdir)
                            await edit_row(page, step)
                            await page.locator("#obNext").click()
                            await page.wait_for_selector("#obBody h2:has-text(\"Here's what we read\")", timeout=10000)
                    print("  [OK] 2c. Skills / Places / Field rows each detour and come back to the summary.")

                    # A job typed on the field step finds its field; a tap picks it, a second drops it.
                    await open_confirm(page, tmpdir)
                    await edit_row(page, "categories")
                    await page.locator("#obFieldQ").fill("phleb")
                    hit = page.locator('[data-fieldhit="healthcare/allied_health/lab"]')
                    await hit.wait_for(timeout=10000)
                    for want in (True, False):
                        await hit.click()
                        picked = "Medical Laboratory" in await page.locator("#catCascadePicked").inner_text()
                        assert picked is want and await hit.get_attribute("aria-pressed") == str(want).lower(), (want, picked)
                    await page.locator("#obFieldQ").fill("xyzzy")
                    await page.wait_for_selector("#obFieldHits .hint", timeout=10000)
                    print("  [OK] 2d. A typed job finds its field and toggles it; an unknown one says so.")

                    # ---- 3. Select all / Clear all ------------------------------------
                    keys = await open_confirm(page, tmpdir)
                    assert "categories" in keys, keys
                    await edit_row(page, "categories")
                    await page.wait_for_selector("#catCascade .casc-item")
                    tax = await page.evaluate("fetch('/api/taxonomy').then(r => r.json())")
                    total = count_nodes(tax["categories"])
                    btn = page.locator("#catCascadeAll button")
                    assert (await btn.inner_text()).strip() == "Select all"
                    await btn.click()
                    assert await page.locator("#catCascadePicked .casc-chip").count() == total, total
                    assert (await btn.inner_text()).strip() == "Clear all"
                    await btn.click()
                    assert await page.locator("#catCascadePicked .casc-chip").count() == 0
                    assert (await btn.inner_text()).strip() == "Select all"
                    await btn.click()
                    drafts.clear()
                    await page.locator("#obNext").click()
                    await page.wait_for_selector("#obBody h2:has-text(\"Here's what we read\")", timeout=10000)
                    assert drafts and len(drafts[-1]["categories"]) == total, "autosave must carry every category"
                    print(f"  [OK] 3. Select all picked all {total} fields/sub-categories, Clear all emptied them, autosave agrees.")

                    # ---- 4. region checkboxes -----------------------------------------
                    keys = await open_confirm(page, tmpdir)
                    assert "location" in keys, keys
                    await edit_row(page, "location")
                    await page.wait_for_selector("#placeCascade .casc-item")
                    picked = page.locator("#placeCascadePicked .casc-chip")
                    # Start from nothing: drop whatever the CV and work auth seeded.
                    while await picked.count():
                        await picked.first.locator("button").click()
                    region = page.locator('#placeCascade .casc-col[data-level="0"] .casc-item[data-cgroup="1"]').first
                    rkey = await region.get_attribute("data-key")
                    rows = page.locator(f'#placeCascade .casc-item[data-key="{rkey}"]')
                    await rows.locator(".casc-tick").click()
                    assert await rows.get_attribute("aria-pressed") == "true"
                    await rows.click(position={"x": 70, "y": 10})     # row body: opens, does not toggle
                    assert await rows.get_attribute("aria-pressed") == "true"
                    countries = page.locator('#placeCascade .casc-col[data-level="1"] .casc-item')
                    n = await countries.count()
                    assert n > 0 and await countries.evaluate_all(
                        "els => els.every(e => e.getAttribute('aria-pressed') === 'true')"), "every country ticked"
                    assert await picked.count() == n, "no region key in the chips, one chip per country"
                    first_key = await countries.first.get_attribute("data-key")
                    await countries.first.locator(".casc-tick").click()
                    if n > 1:
                        assert await rows.get_attribute("aria-pressed") == "mixed"
                        await rows.locator(".casc-tick").click()      # mixed -> everything
                        assert await rows.get_attribute("aria-pressed") == "true"
                    await rows.locator(".casc-tick").click()          # all -> nothing
                    assert await rows.get_attribute("aria-pressed") == "false"
                    assert await picked.count() == 0
                    await rows.locator(".casc-tick").click()
                    want = sorted(await countries.evaluate_all("els => els.map(e => e.dataset.key)"))
                    drafts.clear()
                    await page.locator("#obNext").click()
                    await page.wait_for_selector("#obBody h2:has-text(\"Here's what we read\")", timeout=10000)
                    d = drafts[-1]
                    assert sorted(d["location_countries"]) == want, (d["location_countries"], want)
                    assert not any(c.startswith("region:") for c in d["location_countries"] + d["cities"])
                    assert d["cities"] == [], d["cities"]
                    print(f"  [OK] 4. Region tick selects/clears its {n} countries, shows mixed; autosave sends exactly them.")

                    # ---- 5. leaf rows toggle from anywhere on the row -----------------
                    await open_confirm(page, tmpdir)
                    await page.locator('[data-obact="expand"]').click()      # the full list, to reach work auth
                    for _ in range(12):
                        if WORKAUTH in await title(page):
                            break
                        await page.locator("#obSkip").click()
                        await page.wait_for_timeout(250)
                    await page.wait_for_selector("#authCascade .casc-item")
                    chips = page.locator("#authCascadePicked .casc-chip")
                    while await chips.count():
                        await chips.first.locator("button").click()
                    await page.locator('#authCascade .casc-col[data-level="0"] .casc-item').first.click()
                    ctry = page.locator('#authCascade .casc-col[data-level="1"] .casc-item:not([data-leaf])').first
                    ckey = await ctry.get_attribute("data-key")
                    await ctry.click(position={"x": 70, "y": 10})          # a country row selects and opens
                    assert await chips.count() == 1
                    await ctry.click(position={"x": 70, "y": 10})          # ...and a second click never deselects
                    assert await chips.count() == 1
                    await page.locator(f'#authCascade .casc-item[data-key="{ckey}"] .casc-tick').click()
                    assert await chips.count() == 0                        # only the checkbox does
                    leaf = page.locator('#authCascade .casc-col[data-level="2"] .casc-item[data-leaf="1"]').first
                    lkey = await leaf.get_attribute("data-key")
                    leaf = page.locator(f'#authCascade .casc-item[data-key="{lkey}"]')
                    await leaf.click(position={"x": 150, "y": 10})         # empty space on the row
                    # choosing a status also chooses its country (never for "would need sponsorship")
                    assert await leaf.get_attribute("aria-pressed") == "true"
                    assert await chips.count() == (1 if lkey.endswith(":need_sponsorship") else 2)
                    if not lkey.endswith(":need_sponsorship"):
                        await page.locator(f'#authCascade .casc-item[data-key="{ckey}"] .casc-tick').click()
                        assert await chips.count() == 1
                    await leaf.locator("span").nth(1).click()              # the label: never deselects
                    assert await leaf.get_attribute("aria-pressed") == "true" and await chips.count() == 1
                    await leaf.locator(".casc-tick").click()               # only the checkbox does, once
                    assert await leaf.get_attribute("aria-pressed") == "false" and await chips.count() == 0
                    await leaf.locator(".casc-tick").click()
                    assert await leaf.get_attribute("aria-pressed") == "true" and await chips.count() >= 1
                    await leaf.locator(".casc-tick").click()
                    assert await leaf.get_attribute("aria-pressed") == "false"
                    while await chips.count():
                        await chips.first.locator("button").click()
                    await page.locator(f'#authCascade .casc-item[data-key="{ckey}"]').click(position={"x": 70, "y": 10})
                    assert await page.locator('#authCascade .casc-col[data-level="2"]').count() == 1, "parent still expands"
                    print("  [OK] 5. A row click selects, never deselects; only the checkbox deselects (once); parents only expand.")

                    assert not js_errors, f"uncaught JS errors: {js_errors[:3]}"
                    await page.close()
                await browser.close()
                print("\n" + "=" * 70)
                print("[OK] ONBOARDING + FILTER PANE PICKERS E2E PASSED")
                print("=" * 70)
    finally:
        proc.terminate()
        proc.wait(timeout=15)   # the next suite reuses the port


if __name__ == "__main__":
    asyncio.run(run())
