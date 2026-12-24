"""Broad E2E screen/flow audit against the real current UI (landing page, app shell tabs,
job detail pane, save/apply actions, admin portal). The old version of this file tested a
UI generation or two behind current (<select> dropdowns, a PE modal, an admin progress bar)
that no longer exist, so none of it actually verified anything. Uses ?e2e_bypass=1 to reach
the authenticated app shell without a real Clerk sign-in (see dashboard_template.html).
"""
import asyncio
import os
import subprocess
import sys
import time
from pathlib import Path
from playwright.async_api import async_playwright

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from server_wait import wait_listening

PORT = 8098
BASE_URL = f"http://localhost:{PORT}"
DASHBOARD_PY = Path(__file__).parent.parent / "dashboard.py"
ADMIN_EMAIL = "e2e-admin@test.local"
ADMIN_PASSWORD = "e2e-test-password"


async def test_full_ui_e2e():
    print("=" * 75)
    print("RUNNING COMPREHENSIVE E2E BROWSER UI/UX SCREEN & FLOW AUDIT")
    print("=" * 75)

    env = os.environ.copy()
    env["ADMIN_EMAIL"] = ADMIN_EMAIL
    env["ADMIN_PASSWORD"] = ADMIN_PASSWORD
    proc = subprocess.Popen([sys.executable, str(DASHBOARD_PY), "--port", str(PORT)], env=env)
    wait_listening(PORT, proc)

    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            # No http_credentials any more. Playwright only sends those in ANSWER to a
            # `WWW-Authenticate` challenge, and /admin deliberately no longer issues one
            # - that header is both what raises the browser's native password box and
            # what teaches it to cache a credential it can never be made to forget,
            # which is why "Log out" was impossible for as long as the console existed.
            #
            # So this signs in the way a person does, through the form, which is also
            # the path that actually broke. Basic auth is still accepted for curl and
            # scripts; that is asserted in test_admin_session_and_suspension.py.
            page = await browser.new_page(viewport={"width": 1440, "height": 900})

            # 1. Landing page (unauthenticated)
            await page.goto(BASE_URL, wait_until="networkidle")
            title = await page.title()
            assert "Employed" in title
            print(f"  [OK] Landing page loaded: '{title}'")
            assert await page.locator("text=Sign In").count() > 0
            assert await page.locator(".logo .emp-box", has_text="E").count() > 0
            print("  [OK] Logo renders as the stylized E badge, not clipped/broken.")

            # 2. Reach the app shell (via e2e_bypass - see module docstring)
            await page.goto(BASE_URL + "/?e2e_bypass=1", wait_until="networkidle")
            await page.wait_for_selector(".card[data-job]", timeout=15000)
            # `wait_for_selector` resolves the instant the *first* card attaches to the
            # DOM, which can be well before the render's innerHTML assignment (and any
            # profile-driven refetch on top of it) finishes settling - counting
            # immediately here printed a misleading "1 job cards rendered" that had
            # nothing to do with the actual result set (confirmed via direct API replay:
            # the same request returned 663 rows). A short settle avoids reporting a
            # transient DOM state as the real count.
            await page.wait_for_timeout(500)
            first_card = page.locator(".card[data-job]").first
            job_id = await first_card.get_attribute("data-job")
            print(f"  [OK] App shell reached, {await page.locator('.card[data-job]').count()} job cards rendered.")

            # 3. Tab navigation - Feed / Saved / Referrals / Feedback / Profile all render
            # their own screen without leaving cached/blank content from the previous tab.
            tabs = [("Tracker", "saved", "s-saved"), ("Invite friends", "refer", "s-refer"),
                    ("Community", "feedback", "s-feedback"),
                    ("Settings", "settings", "s-settings"),
                    ("Profile", "profile", "s-profile"),
                    # Notifications live under Profile only (owner, 2026-12-09), not in the header.
                    ("Notifications", "notifications", "s-notifications"),
                    ("Feed", "feed", "s-feed")]
            async def open_profile():
                # Wide header: the avatar opens a menu (profile + settings + theme +
                # language); "Your profile" inside it navigates. Narrow: it navigates itself.
                await page.locator("#profileBtn").click()
                await page.wait_for_timeout(150)
                item = page.locator("#acctPop .acct-item[data-go=\"profile\"]")
                if await item.is_visible():
                    await item.click()
            for tab, go, screen_id in tabs:
                if go in ("notifications", "refer"):
                    # Both are icons in the avatar menu now (owner, 2026-12-11): open it, click the icon.
                    if not await page.locator("#acctPop").is_visible():
                        await page.locator("#profileBtn").click()
                        await page.wait_for_timeout(150)
                    sel = "#referBtn" if go == "refer" else "#notifBtn"
                elif go == "profile":
                    await open_profile()
                    await page.wait_for_timeout(200)
                    assert "on" in (await page.locator(f"#{screen_id}").get_attribute("class") or ""), "Profile did not activate"
                    print("  [OK] Tab 'Profile' -> #s-profile active.")
                    continue
                elif go == "settings":
                    if not await page.locator("#settingsBtn").is_visible():
                        await page.locator("#profileBtn").click()
                        await page.wait_for_timeout(150)
                    sel = "#settingsBtn"
                else:
                    sel = f'.tab[data-go="{go}"]'
                await page.locator(sel).locator("visible=true").first.click()
                await page.wait_for_timeout(200)
                assert "on" in (await page.locator(f"#{screen_id}").get_attribute("class") or ""), f"{tab} tab did not activate its screen"
                print(f"  [OK] Tab '{tab}' -> #{screen_id} active.")

            # 4. Job detail pane.
            # Click the card, which is the desktop interaction: above 1300px the detail
            # pane is a permanently visible side column that follows the selected card,
            # and the card's "Details" button is hidden there precisely because it only
            # repeated this. The button survives below 1300px, where the pane sits under
            # the list and needs scrolling to.
            await first_card.click()
            await page.wait_for_timeout(200)
            detail = page.locator("#detail")
            detail_text = await detail.inner_text()
            # "Live on <source> · confirmed ..." only when re-confirmed in the last 48h; older
            # rows say "Last seen on <source> ..." instead (never a stale "live on").
            import re
            assert re.search(r"live on [^\n]*confirmed|last seen on|via [^\n]*checked", detail_text, re.I)
            apply_link = detail.locator(f'[data-apply="{job_id}"]')
            assert await apply_link.count() == 1
            print("  [OK] Detail pane renders for a selected job with a real apply action.")

            # 5. Save / unsave a job, and confirm the Saved tab reflects it.
            save_btn = first_card.locator("[data-save]")
            await save_btn.click()
            await page.wait_for_timeout(150)
            saved_count_badge = await page.locator('.tab[data-go="saved"] .n').inner_text()
            assert saved_count_badge.strip() == "1", f"Expected Saved count 1, got '{saved_count_badge}'"
            await page.locator('.tab[data-go="saved"]').click()
            try:
                await page.wait_for_selector("#savedList .card[data-app], #savedList .card[data-job]", timeout=8000)
            except Exception:
                pass
            # A saved role is a tracked application now (status "saved"): one app card.
            _n = await page.locator("#savedList .card[data-app], #savedList .card[data-job]").count(); assert _n == 1, f"saved cards {_n}"
            print("  [OK] Save action updates the Saved tab count and list.")
            # Unsave, back on Feed
            if await page.locator('#savedList [data-app-remove]').count():
                await page.locator('#savedList [data-app-remove]').click()
            await page.wait_for_timeout(300)
            # Removing the tracked application can leave the plain bookmark; unsave that too.
            if await page.locator('#savedList [data-save]').count():
                await page.locator('#savedList [data-save]').first.click()
                await page.wait_for_timeout(200)
            await page.locator('.tab[data-go="feed"]').click()

            # 6. "Apply" opens the job's real career-page URL in a new tab - never a dead
            # link (the exact defect class fixed server-side in scraper.py's is_valid_job_url).
            async with page.expect_popup() as popup_info:
                await page.locator(f'[data-apply="{job_id}"]:visible').first.click()
            popup = await popup_info.value
            # Don't wait for the real external site to finish loading - that's the target
            # company's problem, not ours. We only need to know the browser was told to
            # navigate somewhere real.
            assert popup.url.startswith("http"), f"Apply opened a non-http URL: {popup.url}"
            print(f"  [OK] Apply opens a real job URL in a new tab: {popup.url[:70]}...")
            await popup.close()

            # 7. Ops console - real observability, not the old PE-modal/progress-bar UI.
            # Panels are <details> and closed by default (progressive disclosure), so the
            # assertion is on the headline KPIs and the panel set, then on a panel's
            # contents once expanded.
            await page.goto(f"{BASE_URL}/admin", wait_until="networkidle")
            # Unauthenticated, /admin serves the login form - a page, never a 401 with a
            # challenge header.
            assert await page.locator('form[action="/admin/login"]').count() == 1,                 "/admin should serve a login form when signed out"
            await page.fill("#email", ADMIN_EMAIL)
            await page.fill("#password", ADMIN_PASSWORD)
            await page.locator('button[type="submit"]').click()
            await page.wait_for_load_state("networkidle")
            print("  [OK] Ops console sign-in form accepted the admin credentials.")
            admin_title = await page.title()
            await page.wait_for_selector(".kpi .val", timeout=10000)
            kpis = await page.locator(".kpi").count()
            panels = await page.locator("details.panel").count()
            assert kpis >= 4, f"expected headline KPIs, got {kpis}"
            assert panels >= 6, f"expected the observability panels, got {panels}"
            await page.evaluate("document.querySelectorAll('details.panel').forEach(d=>d.open=true)")
            await page.wait_for_timeout(2500)
            bars = await page.locator(".bar").count()
            assert bars > 0, "no distribution bars rendered"
            # A panel that renders zero rows *and* zero bars means the endpoint returned
            # nothing useful - the failure mode this console exists to prevent.
            head_text = await page.locator("#kpis").inner_text()
            assert any(ch.isdigit() for ch in head_text), "KPI cards rendered without numbers"
            print(f"  [OK] Ops console loaded: '{admin_title}' "
                  f"({kpis} KPIs, {panels} panels, {bars} bars)")

            # 7b. Log out actually logs out. This had NO coverage, and the console
            # shipped for its whole life with a Log out button that could not work:
            # HTTP Basic Auth has no session to end, and the button navigated to
            # `https://logout:<ts>@host/admin`, a trick browsers stopped honouring when
            # Chrome began stripping the userinfo component from top-level navigations.
            # It landed straight back on the console, still signed in - reported exactly
            # that way. The test that existed asserted the broken trick was present.
            await page.locator("#adminLogout").click()
            await page.wait_for_load_state("networkidle")
            assert "/admin" not in page.url, f"logout stayed on the console: {page.url}"
            await page.goto(f"{BASE_URL}/admin", wait_until="networkidle")
            assert await page.locator('form[action="/admin/login"]').count() == 1,                 "after logout /admin must ask for credentials again"
            assert await page.locator(".kpi").count() == 0,                 "the console is still reachable after logging out"
            print("  [OK] Ops console logout ends the session; /admin asks again.")

            # 8. Mobile viewport: filters must not overlay the job list, and the nav must
            # collapse into a hamburger menu instead of overflowing. This is exactly the
            # bug class that shipped once already (a CSS cascade-order mistake put the
            # #filters/#appFilters override before the rule it was meant to override, so
            # the sidebar stayed permanently sticky and covered the list on narrow screens).
            await page.set_viewport_size({"width": 390, "height": 844})
            # A phone's first view is the card stack; this section checks the list, so ask for the table.
            await page.evaluate("try{localStorage.setItem('guaq.feedView','table')}catch(e){}")
            await page.goto(BASE_URL + "/?e2e_bypass=1", wait_until="networkidle")
            await page.wait_for_selector(".card[data-job]", timeout=15000)

            assert not await page.locator("#tabs").is_visible(), "Nav tabs should be hidden behind the hamburger on mobile"
            assert await page.locator("#navHamburger").is_visible(), "Hamburger button should be visible on mobile"
            await page.click("#navHamburger")
            assert await page.locator("#tabs").is_visible(), "Hamburger click should reveal the nav tabs"
            print("  [OK] Mobile hamburger menu opens the nav tabs.")
            # force=True: measured CI-only (not reproducible locally) - the panel's own
            # open/close CSS transition briefly has Playwright's actionability check
            # treat the hamburger button as occluded/mid-animation and wait the full 30s
            # timeout for a click that a real user's tap resolves instantly. The prior
            # two asserts already prove this is genuinely the right element in the right
            # state; force bypasses only the occlusion/animation check, not correctness.
            await page.click("#navHamburger", force=True)  # close it again - it overlaps content below while open

            assert not await page.locator("#appFilters").is_visible(), "Filters should be collapsed by default on mobile"
            filters_toggle = page.locator("#filtersToggleBtn")
            assert await filters_toggle.is_visible()
            await filters_toggle.click()
            assert await page.locator("#appFilters").is_visible(), "Filters toggle should reveal the filter panel"
            # On a phone the filters are a full-width pane that slides in from the left (not an inline
            # block that pushes the list down), with a close button; closing it returns to the list.
            await page.wait_for_timeout(500)   # let the slide-in finish before measuring it
            filters_box = await page.locator("#appFilters").bounding_box()
            assert filters_box["x"] >= -1 and filters_box["width"] >= 380, \
                f"Filters should open as a full-width pane on a phone: {filters_box}"
            assert await page.locator("#filtersClose").is_visible(), "The filters pane needs a visible close button"
            await page.click("#filtersClose")
            await page.wait_for_timeout(500)   # slide-out, then the pane leaves the layout
            assert not await page.locator("#appFilters").is_visible(), "Close should hide the filters pane"
            print("  [OK] Mobile filters open as a full-width pane with a close button.")

            await browser.close()
            print("\n" + "=" * 75)
            print("[OK] ALL E2E UI SCREENS AND UX FLOWS VERIFIED SUCCESSFULLY!")
            print("=" * 75)

    finally:
        proc.terminate()
        proc.wait(timeout=15)   # the next suite reuses the port


if __name__ == "__main__":
    asyncio.run(test_full_ui_e2e())
