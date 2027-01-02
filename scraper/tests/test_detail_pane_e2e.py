"""The job detail pane, driven in a real browser at phone and desktop widths.

Four reported bugs, all of them one structural mistake and its knock-ons. Below 1300px
the detail pane was a grid row placed AFTER the list (`grid-column:1/-1;position:static`),
so:

  1. "when you click details on any listed role in feed, you go to the absolute bottom of
     all the jobs on mobile view ... the only way out was scrolling up through all the
     roles in the feed, regardless of whether we clicked details on the first role or the
     2nd" - the pane genuinely was below every card, and the code scrolled you to it.
  2. "when you go back from the detailed role view on mobile you go to the landing page
     which then redirects you back to the top of the home page with a couple seconds lag"
     - opening a detail pushed no history entry, so Back skipped the feed entirely and
     landed on the pre-sign-in page, which re-bootstrapped the app.
  6. "there is no option to just exit the details tab" - there was no close control, and
     "expand the list of roles to full viewport ... add a hide/show toggle to the filters
     pane on pc" - the detail column was permanently in the grid holding a placeholder.

The fix makes the pane an overlay sheet below 1300px and a conditional column above it.
These assertions are about *behaviour a user can feel* - scroll position, what Back does,
whether the sheet covers the list - because that is what was broken, and none of it is
visible to a unit test.

    python tests/test_detail_pane_e2e.py
"""
import asyncio
import os
import socket
import subprocess
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
SCRAPER_DIR = os.path.dirname(HERE)

from playwright.async_api import async_playwright

PHONE = {"width": 390, "height": 844}     # iPhone-class, the reported shape
DESKTOP = {"width": 1440, "height": 900}


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


class Checks:
    def __init__(self):
        self.failures = []
        self.passes = 0

    def ok(self, label, cond, detail=""):
        if cond:
            self.passes += 1
            print(f"  PASS  {label}  {detail}")
        else:
            self.failures.append(label)
            print(f"  FAIL  {label}  {detail}")


async def seed_feed(page, base):
    """Reach the authenticated shell with cards on screen.

    ?e2e_bypass=1 is the documented way in - real Clerk sign-in isn't automatable
    without seeded credentials.
    """
    # The detail pane and the long-list scroll live in the list views. On a phone the first view is
    # the card stack, so these tests ask for the table, which is the phone's list.
    vp = page.viewport_size or {"width": 1400}
    if vp["width"] <= 760:
        await page.add_init_script("try{localStorage.setItem('guaq.feedView','table')}catch(e){}")
    await page.goto(base + "/feed?e2e_bypass=1", wait_until="domcontentloaded")
    for _ in range(80):
        n = await page.evaluate("document.querySelectorAll('#list .card').length")
        if n >= 4:
            return n
        await page.wait_for_timeout(250)
    return await page.evaluate("document.querySelectorAll('#list .card').length")


async def run():
    port = free_port()
    base = f"http://127.0.0.1:{port}"
    proc = subprocess.Popen(
        [sys.executable, "dashboard.py", "--port", str(port)],
        cwd=SCRAPER_DIR, env=dict(os.environ, ENABLE_DEV_BYPASS="true"),
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(60):
        try:
            urllib.request.urlopen(base + "/api/domains", timeout=2).read()
            break
        except Exception:
            time.sleep(0.5)

    c = Checks()
    try:
        async with async_playwright() as pw:
            browser = await pw.chromium.launch()

            # ---------------- PHONE ----------------
            print("\n=== phone 390x844 ===")
            page = await browser.new_page(viewport=PHONE)
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))

            async def citizens_only(route):
                res = await route.fetch()
                body = await res.json()
                for job in body.get("jobs") or []:
                    job["citizenship"] = "citizen"
                await route.fulfill(response=res, json=body)
            await page.route("**/api/jobs?*", citizens_only)
            cards = await seed_feed(page, base)
            c.ok("feed renders cards", cards >= 4, f"{cards} cards")

            c.ok("the live strip is gone", await page.evaluate(
                "!document.getElementById('liveStrip')"))
            c.ok("Refresh moved into the tab bar", await page.evaluate(
                "!!document.querySelector('#tabs #refreshBtn')"))
            c.ok("no horizontal overflow", await page.evaluate(
                "document.documentElement.scrollWidth <= window.innerWidth + 1"),
                f"scrollWidth={await page.evaluate('document.documentElement.scrollWidth')}")

            # Open from the SECOND card, scrolled part-way down: the report said the jump
            # happened "regardless of whether we clicked details on the first role or the 2nd".
            # `html{scroll-behavior:smooth}` animates programmatic scrolls, so reading
            # scrollY straight after scrollTo samples the middle of an animation and the
            # measurement is meaningless. Force instant scrolling for the duration of
            # this check, then wait for the value to actually settle.
            await page.evaluate("document.documentElement.style.scrollBehavior='auto'")
            await page.evaluate("window.scrollTo(0, 400)")
            for _ in range(20):
                y1 = await page.evaluate("window.scrollY")
                await page.wait_for_timeout(80)
                if await page.evaluate("window.scrollY") == y1:
                    break
            before_y = await page.evaluate("window.scrollY")
            c.ok("the list is scrollable and we are part-way down it", before_y > 200,
                 f"scrollY={before_y}")
            await page.evaluate(
                "document.querySelectorAll('#list .card')[1]"
                ".querySelector('[data-detail]').click()")
            await page.wait_for_timeout(400)

            c.ok("a job is selected", await page.evaluate(
                "document.querySelector('.shell').classList.contains('has-sel')"))

            geom = await page.evaluate("""(() => {
                const d = document.querySelector('.detail');
                const r = d.getBoundingClientRect();
                const cs = getComputedStyle(d);
                return {pos: cs.position, top: r.top, left: r.left,
                        w: r.width, h: r.height, vw: window.innerWidth,
                        vh: window.innerHeight, scrollY: window.scrollY};
            })()""")
            c.ok("detail is a fixed overlay, not a block after the list",
                 geom["pos"] == "fixed", f"position={geom['pos']}")
            c.ok("detail covers the viewport",
                 geom["top"] <= 1 and geom["left"] <= 1
                 and geom["w"] >= geom["vw"] - 1 and geom["h"] >= geom["vh"] - 1,
                 f"{geom['w']}x{geom['h']} at ({geom['left']},{geom['top']}) "
                 f"vs {geom['vw']}x{geom['vh']}")
            # THE bug: opening details used to scroll the document to the bottom.
            c.ok("opening details does not move the page to the bottom of the feed",
                 geom["scrollY"] <= before_y + 5,
                 f"scrollY {before_y} -> {geom['scrollY']}")
            c.ok("the page behind the sheet is scroll-locked", await page.evaluate(
                "getComputedStyle(document.body).overflow === 'hidden'"))

            # Redundant restatement is gone; extracted facts or an honest empty state
            # are in its place.
            txt = await page.evaluate("document.querySelector('.detail').innerText")
            c.ok("the restated 'What the role is' block is gone",
                 "What the role is" not in txt)
            c.ok("detail shows extracted requirements or says it hasn't read the posting",
                 ("What the posting asks for" in txt
                  or "Skills named in the posting" in txt
                  or "not read this posting" in txt))
            c.ok("the detail says who can apply when the posting does", "Who can apply" in txt and "Citizens only" in txt)
            import re
            src_lines = len(re.findall(r"checked on \S", txt, re.I))
            c.ok("source and age are not repeated twice in the body",
                 src_lines <= 1, f"{src_lines} occurrence(s)")

            # Close control.
            c.ok("a close control exists", await page.evaluate(
                "!!document.querySelector('.detail [data-close-detail]')"))
            await page.evaluate("document.querySelector('.detail [data-close-detail]').click()")
            await page.wait_for_timeout(400)
            after = await page.evaluate(
                "({sel: document.querySelector('.shell').classList.contains('has-sel'),"
                "  y: window.scrollY,"
                "  ov: getComputedStyle(document.body).overflow})")
            c.ok("closing clears the selection", not after["sel"])
            c.ok("closing restores the scroll position",
                 abs(after["y"] - before_y) <= 40, f"{before_y} -> {after['y']}")
            c.ok("scroll lock released", after["ov"] != "hidden")

            # Back must close the sheet, NOT leave the app for the landing page.
            await page.evaluate(
                "document.querySelectorAll('#list .card')[0]"
                ".querySelector('[data-detail]').click()")
            await page.wait_for_timeout(400)
            c.ok("second open still selects", await page.evaluate(
                "document.querySelector('.shell').classList.contains('has-sel')"))
            await page.go_back()
            await page.wait_for_timeout(600)
            back = await page.evaluate("""({
                sel: document.querySelector('.shell')
                     ? document.querySelector('.shell').classList.contains('has-sel') : null,
                appVisible: getComputedStyle(document.getElementById('view-app')).display,
                path: location.pathname
            })""")
            c.ok("Back closes the sheet instead of leaving the feed",
                 back["sel"] is False, f"has-sel={back['sel']}")
            c.ok("Back keeps the app shell (not the landing page)",
                 back["appVisible"] != "none", f"view-app display={back['appVisible']}")
            c.ok("Back stays on /feed", back["path"] == "/feed", back["path"])

            c.ok("no uncaught JS errors on phone", not errors, "; ".join(errors[:3]))
            await page.close()

            # ---------------- DESKTOP ----------------
            print("\n=== desktop 1440x900 ===")
            page = await browser.new_page(viewport=DESKTOP)
            derrors = []
            page.on("pageerror", lambda e: derrors.append(str(e)))
            await seed_feed(page, base)

            cols = await page.evaluate(
                "getComputedStyle(document.querySelector('.shell')).gridTemplateColumns")
            n_cols = len(cols.split())
            c.ok("with nothing selected the list takes the full width (2 columns)",
                 n_cols == 2, f"grid-template-columns: {cols}")
            c.ok("no empty 'Pick a job' column is reserved", await page.evaluate(
                "getComputedStyle(document.querySelector('.detail')).display === 'none'"))

            # Every card keeps an Apply while no pane is open (it was hidden on all of
            # them at this width, so the employer's page was unreachable from the feed).
            visible_apply = ("[...document.querySelectorAll('#list .card [data-apply]')]"
                             ".filter(e => e.offsetParent).length")
            n_cards = await page.evaluate("document.querySelectorAll('#list article.card').length")
            n_apply = await page.evaluate(visible_apply)
            c.ok("every card has a visible Apply with nothing selected", n_cards and n_apply == n_cards,
                 f"{n_apply} of {n_cards} cards")

            await page.evaluate("document.querySelectorAll('#list .card')[0].click()")
            await page.wait_for_timeout(350)
            c.ok("only the open card drops its Apply (the pane has one)",
                 await page.evaluate(visible_apply) == n_cards - 1,
                 f"{await page.evaluate(visible_apply)} of {n_cards}")
            cols_sel = await page.evaluate(
                "getComputedStyle(document.querySelector('.shell')).gridTemplateColumns")
            c.ok("selecting a job opens a third column", len(cols_sel.split()) == 3,
                 f"grid-template-columns: {cols_sel}")
            c.ok("the desktop page is not scroll-locked", await page.evaluate(
                "getComputedStyle(document.body).overflow !== 'hidden'"))

            await page.evaluate("document.querySelector('.detail [data-close-detail]').click()")
            await page.wait_for_timeout(350)
            cols_closed = await page.evaluate(
                "getComputedStyle(document.querySelector('.shell')).gridTemplateColumns")
            c.ok("closing returns the list to full width",
                 len(cols_closed.split()) == 2, f"grid-template-columns: {cols_closed}")

            # Filters hide/show - two one-way controls, not a single symmetric toggle:
            # #filtersHide (on the pane) hides; #filtersCollapse (in the list header) is
            # the only one that can still be clicked once the pane is gone, and brings it
            # back. Which one is visible IS the state - neither relabels itself.
            c.ok("desktop filters-hide control is visible", await page.evaluate(
                "getComputedStyle(document.getElementById('filtersHide')).display "
                "!== 'none'"))
            await page.evaluate("document.getElementById('filtersHide').click()")
            await page.wait_for_timeout(300)
            hidden = await page.evaluate("""({
                cols: getComputedStyle(document.querySelector('.shell')).gridTemplateColumns,
                filters: getComputedStyle(document.getElementById('appFilters')).display,
                collapseVisible: getComputedStyle(document.getElementById('filtersCollapse')).display !== 'none'
            })""")
            c.ok("hiding filters removes the column", hidden["filters"] == "none"
                 and len(hidden["cols"].split()) == 1, f"{hidden['cols']} / {hidden['filters']}")
            c.ok("the bring-back control appears once hidden", hidden["collapseVisible"])
            await page.evaluate("document.getElementById('filtersCollapse').click()")
            await page.wait_for_timeout(300)
            c.ok("showing filters brings the column back", await page.evaluate(
                "getComputedStyle(document.getElementById('appFilters')).display !== 'none'"))

            c.ok("no uncaught JS errors on desktop", not derrors, "; ".join(derrors[:3]))
            await page.close()
            await browser.close()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except Exception:
            proc.kill()

    print(f"\n{c.passes} passed, {len(c.failures)} failed")
    if c.failures:
        print("FAILED:", c.failures)
    return 1 if c.failures else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(run()))
