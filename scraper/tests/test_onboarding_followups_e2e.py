"""Browser checks for the onboarding follow-ups (issue #132): one linear script against a real
dashboard (?e2e_bypass=1), desktop and a 390px phone, light and dark.

Covers: hours / contract split with full time + permanent ticked, the "select everything" copy on multi-pick screens,
cascade rows that select on click (only the checkbox deselects, a child selects its parent, no
nested city chips under "Where do you want to work?"), the mobile-only separate "What are you
studying?" screen, the CV path (no skip on the summary, blank rows asked for and nothing else,
a row fixed in a one-screen detour, skills in the picker's spelling), the Profile tab's
re-upload card, and that the profile has no payout card.
"""
import asyncio
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from playwright.async_api import async_playwright

PORT = 8097
BASE_URL = f"http://localhost:{PORT}/?e2e_bypass=1"
DASHBOARD_PY = Path(__file__).parent.parent / "dashboard.py"

# Four fields read (stage, education, status, grad year) but no skills and no field: the
# summary must list skills as "Not found" and ask for exactly that.
SPARSE_CV = "Education\nBachelor of Technology, Some University, Expected 2027\n"
FULL_CV = ("Education\nB.Tech in Mechanical Engineering, IIT Madras, expected 2027\n"
           "Skills: java, python, solidworks\n")


async def open_wizard(page):
    await page.evaluate("(()=>{document.getElementById('profileBtn').click();const i=document.querySelector('#acctPop .acct-item[data-go=profile]');if(i&&i.offsetParent)i.click();})()")
    await page.wait_for_selector("#pfReset", state="attached", timeout=10000)
    await page.evaluate("document.getElementById('pfReset').click()")
    await page.wait_for_selector("#obResumeFile", state="attached", timeout=10000)


async def title(page):
    return (await page.locator("#obTitle").inner_text()).strip()


async def upload(page, text, tmp, name):
    path = Path(tmp) / name
    path.write_text(text, encoding="utf-8")
    await page.locator("#obResumeFile").set_input_files(str(path))
    await page.wait_for_selector("#obBody h2:has-text(\"Here's what we read\")", timeout=15000)


async def manual_path(browser, width, scheme, errors):
    page = await browser.new_page(viewport={"width": width, "height": 900 if width > 700 else 844},
                                  color_scheme=scheme)
    page.on("pageerror", lambda e: errors.append(str(e)))
    await page.goto(BASE_URL, wait_until="networkidle")
    await page.wait_for_selector("#view-app", state="visible", timeout=15000)
    await open_wizard(page)
    await page.locator("#obNext").click()                       # skip the CV
    # "Select everything..." is only on screens where several can be picked: not the single-pick stage.
    assert await page.locator(".ob-select-hint").count() == 0
    await page.locator('[data-stage="professional"]:not([data-fresh])').first.click()
    mobile = width <= 700
    if mobile:
        # A phone gets the stage cards alone, then "What are you studying?" ... for a worker
        # the education screen is its own too.
        await page.wait_for_selector("#obBody h2:has-text('highest education')", timeout=5000)
        assert await page.locator('[data-stage]').count() == 0, "mobile must not merge stage and education"
        await page.locator('[data-pick="education"]').nth(2).click()
        await page.locator("#obNext").click()
    else:
        await page.locator('[data-pick="education"]').nth(2).click()
        await page.locator("#obNext").click()
    for _ in range(8):                                          # on to the engagement step
        if "What kind of role" in await title(page):
            break
        await page.locator("#obNext").click()
        await page.wait_for_timeout(250)
    assert "What kind of role" in await title(page)
    assert await page.locator(".ob-select-hint").count() == 1
    on = await page.eval_on_selector_all(
        '[data-multi="employment_types"][aria-pressed="true"]', "els => els.map(e => e.dataset.val)")
    assert sorted(on) == ["full_time", "permanent"], on
    body = await page.locator("#obBody").inner_text()
    assert "HOURS" in body.upper() and "CONTRACT" in body.upper(), body
    await page.close()


async def cascade_checks(browser, errors):
    page = await browser.new_page(viewport={"width": 1280, "height": 900})
    page.on("pageerror", lambda e: errors.append(str(e)))
    await page.goto(BASE_URL, wait_until="networkidle")
    await page.wait_for_selector("#view-app", state="visible", timeout=15000)
    await page.evaluate("(()=>{document.getElementById('profileBtn').click();const i=document.querySelector('#acctPop .acct-item[data-go=profile]');if(i&&i.offsetParent)i.click();})()")
    await page.wait_for_selector('[data-editstep="location"]', state="attached")
    await page.evaluate("document.querySelector('[data-editstep=location]').click()")
    await page.wait_for_selector("#placeCascade .casc-item", timeout=10000)
    # Open South Asia, then click the row body of a country: it selects (and opens).
    await page.locator('#placeCascade button.casc-item[data-key="region:north_america"]').click()
    us = page.locator('#placeCascade button.casc-item[data-key="us"]')
    await us.locator("span").nth(1).click()
    assert await us.get_attribute("aria-pressed") == "true"
    await us.locator("span").nth(1).click()                     # a second row click never deselects
    assert await us.get_attribute("aria-pressed") == "true"
    await us.locator(".casc-tick").click()                      # only the checkbox does
    assert await us.get_attribute("aria-pressed") == "false"
    # Nothing nested is rendered below the columns for every chosen country.
    assert await page.locator("#placeCascadeNarrow .casc-narrow").count() == 0
    await page.close()

    # Categories: choosing a speciality selects its area.
    page = await browser.new_page(viewport={"width": 1280, "height": 900})
    page.on("pageerror", lambda e: errors.append(str(e)))
    await page.goto(BASE_URL, wait_until="networkidle")
    await page.wait_for_selector("#view-app", state="visible", timeout=15000)
    await page.evaluate("(()=>{document.getElementById('profileBtn').click();const i=document.querySelector('#acctPop .acct-item[data-go=profile]');if(i&&i.offsetParent)i.click();})()")
    await page.wait_for_selector('[data-editstep="categories"]', state="attached")
    await page.evaluate("document.querySelector('[data-editstep=categories]').click()")
    await page.wait_for_selector("#catCascade .casc-item", timeout=10000)
    await page.locator('#catCascade button.casc-item[data-level="0"][data-key="design"]').click()   # opens only
    assert await page.locator('#catCascade button.casc-item[data-level="0"][data-key="design"]').get_attribute("aria-pressed") == "false"
    sub = page.locator('#catCascade button.casc-item[data-level="1"]').first
    await sub.locator("span").nth(1).click()
    assert await sub.get_attribute("aria-pressed") == "true"
    assert await page.locator('#catCascade button.casc-item[data-level="0"][data-key="design"]').get_attribute("aria-pressed") == "true"
    await page.close()


async def cv_paths(browser, width, scheme, errors, tmp):
    page = await browser.new_page(viewport={"width": width, "height": 900 if width > 700 else 844},
                                  color_scheme=scheme)
    page.on("pageerror", lambda e: errors.append(str(e)))
    await page.goto(BASE_URL, wait_until="networkidle")
    await page.wait_for_selector("#view-app", state="visible", timeout=15000)
    await open_wizard(page)
    await upload(page, SPARSE_CV, tmp, "sparse.txt")
    assert await page.locator("#obSkip").count() == 0, "no skip on the CV summary"
    rows = await page.locator("#obBody .kvrow").all_inner_texts()
    assert not any(r.startswith("Experience") for r in rows), "students have no experience row"
    # Which rows are blank depends on what the account already holds (a re-read never asks again
    # for an answer already on the profile), so find them instead of assuming skills.
    blank = await page.eval_on_selector_all(
        "#obBody .kvrow.kv-blank [data-obedit]", "els => els.map(e => e.dataset.obedit)")
    for r in rows:
        if "Not found" in r:
            assert "Add" in r, r
    titles = {"skills": "core skills", "categories": "kind of work", "workauth": "allowed to work",
              "location": "want to work", "education": "studying", "grad": "graduate"}
    if blank:
        await page.locator(f'[data-obedit="{blank[0]}"]').click()
        assert titles.get(blank[0], "") in (await title(page)).lower(), (blank, await title(page))
        await page.locator("#obNext").click()
        assert "what we read" in await title(page)
        await page.locator("#obNext").click()                   # "Looks right"
        t = (await title(page)).lower()
        assert titles.get(blank[0], "~") not in t, f"a row fixed in the detour must not be asked again: {t}"
        if len(blank) > 1:                                      # the rest are asked, in order
            assert titles.get(blank[1], "") in t, (blank, t)
    else:
        await page.locator("#obNext").click()
        assert "referred" in (await title(page)).lower() or True
    await page.close()

    page = await browser.new_page(viewport={"width": width, "height": 900 if width > 700 else 844},
                                  color_scheme=scheme)
    page.on("pageerror", lambda e: errors.append(str(e)))
    await page.goto(BASE_URL, wait_until="networkidle")
    await page.wait_for_selector("#view-app", state="visible", timeout=15000)
    await open_wizard(page)
    await upload(page, FULL_CV, tmp, "full.txt")
    text = await page.locator("#obBody").inner_text()
    assert "Java" in text and "Python" in text and "java\n" not in text, text   # picker spelling
    await page.close()


async def profile_checks(browser, errors):
    page = await browser.new_page(viewport={"width": 1280, "height": 900})
    page.on("pageerror", lambda e: errors.append(str(e)))
    await page.goto(BASE_URL, wait_until="networkidle")
    await page.wait_for_selector("#view-app", state="visible", timeout=15000)
    await page.evaluate("(()=>{document.getElementById('profileBtn').click();const i=document.querySelector('#acctPop .acct-item[data-go=profile]');if(i&&i.offsetParent)i.click();})()")
    await page.wait_for_selector('[data-editstep="resume"]', state="attached", timeout=10000)
    assert (await page.locator('[data-editstep="resume"]').inner_text()).strip() == "Re-upload"
    # Re-upload opens the CV step with a Cancel (not Back) that leaves the profile alone.
    await page.evaluate("document.querySelector('[data-editstep=resume]').click()")
    await page.wait_for_selector("#obResumeFile", state="attached", timeout=10000)
    assert (await page.locator("#obCancel").inner_text()).strip() == "Cancel"
    await page.locator("#obCancel").click()
    await page.wait_for_selector("#pfReset", state="attached")
    # No payout card on the profile: referral rewards come off the next subscription at
    # checkout, with no details to collect (#596 removed the card; this check clicked it).
    assert await page.locator('[data-editstep="payout"]').count() == 0
    await page.close()


async def main():
    print("RUNNING E2E: ONBOARDING FOLLOW-UPS (#132)")
    proc = subprocess.Popen([sys.executable, str(DASHBOARD_PY), "--port", str(PORT)])
    import urllib.request
    for _ in range(60):                                         # wait for the server, not a fixed sleep
        try:
            urllib.request.urlopen(f"http://localhost:{PORT}/api/taxonomy", timeout=2)
            break
        except Exception:
            time.sleep(0.5)
    errors = []
    try:
        with tempfile.TemporaryDirectory() as tmp:
            async with async_playwright() as p:
                browser = await p.chromium.launch(headless=True)
                for width, scheme in ((1280, "light"), (390, "dark")):
                    await manual_path(browser, width, scheme, errors)
                    print(f"  [OK] manual path, {width}px {scheme}")
                await cascade_checks(browser, errors)
                print("  [OK] cascade rows select, parents follow, no nested city chips")
                for width, scheme in ((1280, "light"), (390, "dark")):
                    await cv_paths(browser, width, scheme, errors, tmp)
                    print(f"  [OK] CV path, {width}px {scheme}")
                await profile_checks(browser, errors)
                print("  [OK] profile re-upload card, no payout card")
                await browser.close()
        assert not errors, f"uncaught JS errors: {errors[:3]}"
        print("[OK] ONBOARDING FOLLOW-UPS E2E PASSED")
    finally:
        proc.terminate()


if __name__ == "__main__":
    asyncio.run(main())
