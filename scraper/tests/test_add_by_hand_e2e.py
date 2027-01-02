"""The ops console's "Add by hand" panel in a real browser: check links, read a message, correct it, and take
back what was added. Nothing here needs the network.

Run: python tests/test_add_by_hand_e2e.py          (spawns dashboard.py on a scratch port)
"""
import asyncio
import os
import subprocess
import sys
import time
from pathlib import Path

from playwright.async_api import async_playwright

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, str(Path(__file__).parent.parent))
from server_wait import wait_listening

PORT = 8117
BASE = f"http://localhost:{PORT}"
DASHBOARD = Path(__file__).parent.parent / "dashboard.py"
EMAIL, PASSWORD = "ops@example.test", "by-hand-e2e"
MESSAGE = """Hiring Alert
Razorlabs is hiring for Backend Developer Intern
Location: Bengaluru (Hybrid)
Stipend: INR 30,000 per month
Skills: Python, Django"""
fails = []


def check(name, ok, detail=""):
    print(("ok   " if ok else "FAIL ") + name + (f"   {detail}" if detail and not ok else ""))
    if not ok:
        fails.append(name)


def connect():
    import psycopg2
    return psycopg2.connect(os.environ["DATABASE_URL"])


def stored_role() -> str:
    """One role added the way the console adds it, its page taken as open: the test has no employer to ask."""
    import manual_ingest
    title = f"Backend Developer Intern {int(time.time())}"
    conn = connect()
    try:
        manual_ingest.add_role(conn, {"admin_id": EMAIL, "fields": {
            "title": title, "company": "Razorlabs", "location": "Bengaluru", "text": MESSAGE,
            "url": f"https://careers.razorlabs-e2e.invalid/jobs/backend-{int(time.time())}"}}, probe={"state": "open"})
    finally:
        conn.close()
    return title


def is_live(title: str) -> bool:
    conn = connect()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT is_active FROM jobs WHERE title = %s", (title,))
            return cur.fetchone()[0]
    finally:
        conn.close()


async def run():
    async with async_playwright() as p:
        browser = await p.chromium.launch()
        page = await (await browser.new_context(viewport={"width": 1200, "height": 900})).new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("dialog", lambda d: asyncio.ensure_future(d.accept()))
        await page.goto(f"{BASE}/admin", wait_until="domcontentloaded")
        await page.fill("input[name=email]", EMAIL)
        await page.fill("input[name=password]", PASSWORD)
        await page.keyboard.press("Enter")
        await page.click('nav.views a[href="#ingestion"]', timeout=20000)
        await page.click("#byhand summary")

        await page.fill("#addLinks", "https://job-boards.greenhouse.io/stripe\nhttps://www.linkedin.com/jobs/view/1")
        await page.click("#addCheck")
        await page.wait_for_selector("#addBoards tbody tr:nth-child(2)", timeout=30000)
        said = await page.inner_text("#addBoards")
        check("a board we read is said to be, and not offered again", "already read" in said and not await page.locator("#addBoards [data-on]").count(), said)
        check("a social link is refused", "not usable" in said, said)
        check("nothing to add, nothing to press", await page.locator("#addGo").is_disabled())

        await page.click("[data-add=text]")
        await page.fill("#addText", MESSAGE)
        await page.click("#addReadText")
        await page.wait_for_selector("#addRole", timeout=30000)
        value = lambda k: page.input_value(f"[data-f={k}]")        # noqa: E731
        check("title and employer are read from the message",
              (await value("title"), await value("company"), await value("location")) == ("Backend Developer Intern", "Razorlabs", "Bengaluru"))
        check("the missing link is asked for, and has the cursor",
              "Add the link" in await page.inner_text("#bad-url") and await page.evaluate("document.activeElement.dataset.f") == "url")
        tags = await page.inner_text("#addReview table")
        check("one stated figure is not shown as a range", "INR 30,000 a month" in tags, tags)

        await page.fill("[data-f=url]", "https://careers.razorlabs-e2e.invalid/jobs/backend-1")
        await page.click("#addRole")
        await page.wait_for_function("document.querySelector('#addSay').textContent.includes('does not open a public website')", timeout=30000)
        check("a refusal is said, and what was typed stays", await value("title") == "Backend Developer Intern")

        title = await asyncio.to_thread(stored_role)
        await page.click("[data-add=history]")
        await page.wait_for_selector("#byhand [data-undo]", timeout=15000)
        check("the history names the role", title in await page.inner_text("#addHistory"))
        undo = page.locator("#byhand [data-undo]").first
        await undo.click()
        check("undo asks once more", await undo.inner_text() == "Undo: sure?")
        await undo.click()
        await page.wait_for_function("document.querySelector('#addHistory tbody tr').textContent.includes('undone')", timeout=15000)
        check("the batch is taken back", not await asyncio.to_thread(is_live, title))

        await page.set_viewport_size({"width": 390, "height": 800})
        for tab in ("boards", "text", "form", "history"):
            await page.click(f"[data-add={tab}]")
            await page.wait_for_timeout(150)
            wide = await page.evaluate("document.documentElement.scrollWidth - innerWidth")
            check(f"{tab}: no sideways scroll on a phone", wide <= 0, str(wide))
        check("no script errors", not errors, str(errors))
        await browser.close()


def main():
    env = {**os.environ, "ENABLE_DEV_BYPASS": "true", "ADMIN_EMAIL": EMAIL, "ADMIN_PASSWORD": PASSWORD}
    server = subprocess.Popen([sys.executable, str(DASHBOARD), "--port", str(PORT)], env=env, cwd=str(DASHBOARD.parent),
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        wait_listening(PORT, server)
        asyncio.run(asyncio.wait_for(run(), 150))
    finally:
        server.terminate()
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
