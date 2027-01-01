"""A demo link in a real browser (demo_links.py): it opens on its view, asks only its own data route,
survives a reload, and leaves the browser's own Employed session and storage alone."""
import asyncio
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
import psycopg2  # noqa: E402
from playwright.async_api import async_playwright  # noqa: E402

import demo_links  # noqa: E402
import qa_audit  # noqa: E402
from server_wait import wait_listening  # noqa: E402

PORT = int(os.getenv("DEMO_E2E_PORT", "8178"))
BASE = f"http://127.0.0.1:{PORT}"
LABEL = "Example University"


async def check(token, investor) -> list:
    fails, asked, errors = [], [], []

    def ok(cond, msg):
        print(f"  {'PASS' if cond else 'FAIL'}  {msg}")
        if not cond:
            fails.append(msg)

    async with async_playwright() as pw:
        browser = await qa_audit.launch(pw)
        for name, size in (("desktop", {"width": 1366, "height": 900}), ("phone", {"width": 390, "height": 844})):
            print(f"-- {name} --")
            ctx = await browser.new_context(viewport=size)
            await ctx.route("**/*", qa_audit.local_only(BASE))
            page = await ctx.new_page()
            page.on("request", lambda r: asked.append(r))
            page.on("pageerror", lambda e: errors.append(str(e)))
            # Someone who uses Employed on this browser.
            await page.goto(BASE + "/privacy-policy", wait_until="domcontentloaded")
            await page.evaluate("localStorage.setItem('guaq.hadSession','1'); localStorage.setItem('guaq.ia.density','compact')")
            before = await page.evaluate("JSON.stringify(Object.entries(localStorage).filter(e => !e[0].startsWith('demo:')).sort())")
            asked.clear()
            await page.goto(f"{BASE}/demo/{token}", wait_until="domcontentloaded")
            await page.wait_for_selector("#iaDemo", timeout=30000)
            ok(LABEL in await page.locator("#iaDemo").inner_text(), "says who it was prepared for")
            await page.wait_for_function("document.querySelector('#intelScreen').innerText.length > 300 "
                                         "&& !document.querySelector('#intelScreen .ia-skel')", timeout=60000)
            ok(page.url.startswith(BASE + "/demo/workspace?") and "#intel/edu_home" in page.url, f"opens its view ({page.url[-60:]})")
            api = [r for r in asked if "/api/" in r.url]
            own = [r for r in api if "/demo/api/" in r.url]
            live = [r.url for r in api if "/demo/api/" not in r.url and any(x in r.url for x in ("/api/intel", "/api/edu", "/api/user", "/api/help"))]
            ok(own and not live, f"asks only the demo's data route ({len(own)} requests, live: {live[:2]})")
            cookies = []
            for r in api:
                if "/demo/api/" not in r.url and "demo_key" in ((await r.all_headers()).get("cookie") or ""):
                    cookies.append(r.url)
            ok(not cookies, "its cookie never goes to the live API")
            after = await page.evaluate("""() => { const real = Object.getPrototypeOf(window.localStorage) === Storage.prototype;
              const f = document.createElement('iframe'); f.src = '/privacy-policy'; document.body.appendChild(f);
              const s = f.contentWindow.localStorage;
              return [real, JSON.stringify(Object.entries(s).filter(e => !e[0].startsWith('demo:')).sort())]; }""")
            ok(not after[0] and after[1] == before, "leaves the browser's own Employed storage as it was")
            await page.reload(wait_until="domcontentloaded")
            await page.wait_for_selector("#iaDemo", timeout=30000)
            ok("/demo/workspace" in page.url, "a reload stays in the demo")
            body = await page.evaluate("fetch('/api/intel/memo', {method: 'POST', body: '{}'}).then(r => r.json())")
            ok(body.get("error") == "read_only_demo", "a write is refused as a read-only demo")
            # A list of companies went in a POST, which a demo refuses: its first page said "read_only_demo".
            await ctx.clear_cookies()
            got = []
            page.on("response", lambda r: got.append((r.status, r.request.method, r.url)) if "/intel/lm_" in r.url else None)
            await page.goto(f"{BASE}/demo/{investor}", wait_until="domcontentloaded")
            await page.wait_for_selector("#iaDemo", timeout=30000)
            await page.wait_for_function("document.querySelector('[data-itab]') && !document.querySelector('#intelScreen .ia-skel')", timeout=60000)
            await page.wait_for_timeout(1500)
            text = await page.locator("#intelScreen").inner_text()
            lists = [x for x in got if "companies_nl=" in x[2]]
            ok(lists and all(x[:2] == (200, "GET") for x in lists) and "read_only_demo" not in text and "Retry" not in text,
               f"an investor's link opens on its companies ({[x[:2] for x in lists]})")
            if os.getenv("SHOTS_DIR"):
                await page.wait_for_timeout(2500)
                await page.screenshot(path=os.path.join(os.environ["SHOTS_DIR"], f"demo-{name}.png"))
            await ctx.close()
        ok(not errors, f"no script errors {errors[:3]}")
        await browser.close()
    return fails


def main() -> int:
    env = dict(os.environ, ENABLE_DEV_BYPASS="false", PUBLIC_BASE_URL=BASE)
    env.pop("APP_CHANNEL", None)
    proc = subprocess.Popen([sys.executable, str(HERE.parent / "dashboard.py"), "--port", str(PORT)], env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    conn = psycopg2.connect(os.environ["DATABASE_URL"])
    try:
        wait_listening(PORT, proc, timeout=180)
        fails = asyncio.run(check(demo_links.create(conn, LABEL, "university", "#intel/edu_home?f.region=country:us"),
                                  demo_links.create(conn, LABEL, "private_markets", "#intel/vc_home",
                                                    demo_links.settings_from("private_markets", "Stripe\nAirbnb, Inc."))))
    finally:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM demo_links WHERE label = %s", (LABEL,))
        conn.commit()
        conn.close()
        proc.terminate()
        proc.wait(timeout=20)
    print("\nFAILED: " + "; ".join(fails) if fails else "\nall passed")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
