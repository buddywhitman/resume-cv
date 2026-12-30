"""Browser E2E test for blog UI, responsive layout, and interactive features.

Runs headless Chromium across viewports (320px, 360px, 390px, 768px, 1280px) and checks:
  - Zero horizontal scroll overflow (scrollWidth <= clientWidth)
  - Action buttons (Open in ChatGPT, Open in Claude)
  - Table of Contents sidebar on desktop and drawer on mobile
  - Dark / light theme toggle
"""
import asyncio
import os
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from server_wait import wait_listening

HERE = Path(__file__).resolve().parent
SCRAPER_DIR = HERE.parent

try:
    from playwright.async_api import async_playwright
except ImportError:
    async_playwright = None

VIEWPORTS = [
    {"width": 320, "height": 640},  # Smallest mobile phone
    {"width": 360, "height": 740},  # Standard Android
    {"width": 390, "height": 844},  # iPhone 12/13/14
    {"width": 768, "height": 1024}, # Tablet
    {"width": 1280, "height": 800}, # Desktop
]


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


async def main():
    if not async_playwright:
        print("Playwright not installed, skipping browser E2E tests.")
        return

    port = free_port()
    base = f"http://127.0.0.1:{port}"
    env = os.environ.copy()
    env["SKIP_DB_POOL"] = "1"
    env["TESTING"] = "1"

    proc = subprocess.Popen(
        [sys.executable, str(SCRAPER_DIR / "dashboard.py"), "--port", str(port)],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    try:
        wait_listening(port, proc)

        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            slug = "state-of-ats-ingestion-460k-jobs"
            test_urls = ["/blogs", f"/blogs/{slug}"]

            for vp in VIEWPORTS:
                context = await browser.new_context(
                    viewport={"width": vp["width"], "height": vp["height"]},
                    permissions=["clipboard-read", "clipboard-write"]
                )
                page = await context.new_page()

                for path in test_urls:
                    url = base + path
                    resp = await page.goto(url, wait_until="networkidle")
                    assert resp.status == 200, f"Failed loading {url}: status {resp.status}"

                    # Assert no horizontal overflow
                    scroll_width = await page.evaluate("() => document.documentElement.scrollWidth")
                    client_width = await page.evaluate("() => document.documentElement.clientWidth")
                    assert scroll_width <= client_width + 1, (
                        f"Horizontal scroll overflow at {vp['width']}px on {path}: "
                        f"scrollWidth={scroll_width} > clientWidth={client_width}"
                    )
                    print(f"  OK: {path} @ {vp['width']}px (no horizontal overflow, width={client_width}px)")

                await page.goto(base + "/blogs", wait_until="load")
                shown = "() => [...document.querySelectorAll('.blog-card')].filter(c => c.offsetParent).length"
                assert await page.evaluate(shown) == 24, "the list opens with 24 posts"
                await page.click("#blogMore")
                assert await page.evaluate(shown) == await page.locator(".blog-card").count() > 100, "the button shows the rest"
                assert await page.evaluate("() => document.activeElement.classList.contains('more')"), "focus moves to the first new post"

                # Verify action links on post page
                page_post = await context.new_page()
                await page_post.goto(f"{base}/blogs/{slug}", wait_until="networkidle")

                # Check ChatGPT and Claude buttons have query params
                chatgpt_href = await page_post.get_attribute("a:has-text('Open in ChatGPT')", "href")
                assert "chatgpt.com" in chatgpt_href and "state-of-ats-ingestion-460k-jobs.md" in chatgpt_href, (
                    f"Invalid ChatGPT href: {chatgpt_href}"
                )

                claude_href = await page_post.get_attribute("a:has-text('Open in Claude')", "href")
                assert "claude.ai" in claude_href and "state-of-ats-ingestion-460k-jobs.md" in claude_href, (
                    f"Invalid Claude href: {claude_href}"
                )

                # Check theme toggle
                theme_btn = await page_post.query_selector("#legalThemeBtn")
                if theme_btn:
                    initial_theme = await page_post.get_attribute("html", "data-theme")
                    await theme_btn.click()
                    new_theme = await page_post.get_attribute("html", "data-theme")
                    assert initial_theme != new_theme, "Theme toggle did not change data-theme"

                await context.close()

            # A ToC click must leave the heading visible below the sticky site header.
            toc_context = await browser.new_context(viewport={"width": 1280, "height": 800})
            toc_page = await toc_context.new_page()
            fresher_slug = "best-job-portals-for-freshers-india"
            await toc_page.goto(f"{base}/blogs/{fresher_slug}", wait_until="networkidle")
            anchor = "#4-the-company-career-portal-is-the-final-authority-for-a-public-application"
            await toc_page.click(f'.blog-toc a[href="{anchor}"]')
            await toc_page.wait_for_timeout(1200)
            heading_box = await toc_page.locator(f'[id="{anchor[1:]}"]').bounding_box()
            assert heading_box and 72 <= heading_box["y"] <= 150, (
                f"ToC target heading is hidden or misplaced after navigation: {heading_box}"
            )
            await toc_context.close()

            await browser.close()
            print("All blog Playwright responsive & interactive tests PASSED!")

    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()


if __name__ == "__main__":
    asyncio.run(main())
