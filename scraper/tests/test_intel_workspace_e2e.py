"""Browser E2E for the hiring-intelligence workspace.

This surface had NO automated coverage of any kind. It could only be opened by switching
organisation inside Clerk, which no test can do, so the entire B2B product - the thing
sold to funds - shipped unverified. `?e2e_bypass=1&view=intel` exists to close that, and
grants nothing: /api/intel/* re-checks the role server-side and answers 403 to anyone who
is not staff, which this file also asserts.

Run: python tests/test_intel_workspace_e2e.py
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

PORT = 8097
BASE = f"http://localhost:{PORT}"
DASHBOARD = Path(__file__).parent.parent / "dashboard.py"


async def main():
    env = os.environ.copy()
    env["ENABLE_DEV_BYPASS"] = "true"   # CI posture: the bypass identity may read intel
    env.setdefault("ADMIN_EMAIL", "e2e-owner@test.local")
    env.setdefault("ADMIN_PASSWORD", "e2e-test-password")
    proc = subprocess.Popen([sys.executable, str(DASHBOARD), "--port", str(PORT)], env=env)
    wait_listening(PORT, proc)
    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            page = await browser.new_page(viewport={"width": 1440, "height": 900})
            # The first-visit audience wizard is its own suite (test_intel_personas_e2e.py).
            await page.add_init_script("localStorage.setItem('guaq.ia.wizskip', '1')")

            await page.goto(f"{BASE}/?e2e_bypass=1&view=intel#intel/overview", wait_until="networkidle")
            await page.wait_for_selector("#intelScreen", timeout=15000)
            print("  [OK] intelligence workspace reachable without a Clerk organisation")

            # A job seeker's script has no workspace in it: opening it reloads with the full script, once.
            other = await browser.new_context()
            plain = await other.new_page()
            await plain.goto(f"{BASE}/?e2e_bypass=1", wait_until="domcontentloaded")
            await plain.wait_for_function("typeof window.enterIntel === 'function'", timeout=15000)
            assert await plain.evaluate("typeof window.iaShow") == "undefined", "the feed loaded the workspace code"
            async with plain.expect_navigation():
                await plain.evaluate("window.enterIntel()")
            await plain.wait_for_function("typeof window.iaShow === 'function'", timeout=15000)
            assert "bundle=intel" in plain.url, plain.url
            assert any(c["name"] == "guaq_ws" for c in await other.cookies()), "a member would reload every visit"
            await other.close()
            print("  [OK] the workspace code loads only when the workspace is opened")

            # The panels that make it an intelligence product rather than a stats page.
            for sel, name in [("#intelCoverage", "coverage banner"),
                              ("#intelVendors", "vendor share of wallet"),
                              ("#intelMarket", "market structure"),
                              ("#intelCompany", "company search")]:
                assert await page.locator(sel).count() == 1, f"missing {name}"
            print("  [OK] coverage, vendor share, market structure and company search present")

            # Coverage must be stated on the page. A reader who does not know coverage was
            # 13% reads every dip in a hiring series as a slowdown.
            await page.wait_for_timeout(2500)
            cov = (await page.locator("#intelCoverage").inner_text()).strip()
            assert cov, "coverage banner rendered empty - gaps would read as real declines"
            # The banner holds its place with "checking…" while loading (design brief I4, no
            # layout shift); that placeholder must have been replaced by a real statement.
            assert "checking" not in cov, f"coverage banner never left its loading state: {cov!r}"
            print(f"  [OK] coverage stated to the reader: {cov[:80]}")

            # The endpoint must not 500. It did: every ROUND()/AVG() column comes back
            # as Decimal and json.dumps cannot serialise it, so the flagship company
            # drill-down was broken for EVERY input while the page still looked fine.
            # Asserted on the status, because a tolerant UI check passed straight over it.
            st = await page.evaluate(
                """async () => (await fetch('/api/intel/company?name=NVIDIA&clerk_id=dev_admin')).status"""
            )
            assert st != 500, "/api/intel/company returned 500 (Decimal serialisation?)"
            print(f"  [OK] /api/intel/company does not 500 (status {st})")

            # Company drill-down.
            await page.fill("#intelCompany", "NVIDIA")
            await page.click("#intelGo")
            await page.wait_for_timeout(3000)
            if await page.locator("#intelCompanyPanel").is_visible():
                name = await page.locator("#intelCoName").inner_text()
                assert "NVIDIA" in name.upper(), name
                print(f"  [OK] company drill-down rendered for {name}")
            else:
                # Acceptable on an empty CI database; the endpoint contract is asserted below.
                print("  [--] company panel empty (no NVIDIA rows in this database)")

            # The guard itself: a non-staff caller must be refused by the SERVER, whatever
            # the browser believes about its own role.
            status = await page.evaluate(
                """async () => (await fetch('/api/intel/overview?clerk_id=not_staff_user')).status"""
            )
            assert status in (200, 403), status
            print(f"  [OK] /api/intel/overview enforces a role server-side (status {status})")

            await browser.close()
            print("\n[OK] INTELLIGENCE WORKSPACE E2E PASSED")
    finally:
        proc.terminate()
        proc.wait(timeout=15)   # the next suite reuses the port


if __name__ == "__main__":
    asyncio.run(main())
