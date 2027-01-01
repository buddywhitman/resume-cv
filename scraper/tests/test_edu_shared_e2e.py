"""Browser E2E for shared programmes: two people of one university in two browsers, on the real server and
database. What one saves the other sees; a clash shows both sides; a proposal is accepted; an admin sets who may
change what; a personal list is shared and kept.

Run: python tests/test_edu_shared_e2e.py          (needs DATABASE_URL; the server runs in this process)
"""
import asyncio
import http.server
import os
import sys
import threading
import uuid
from pathlib import Path
from unittest import mock

from playwright.async_api import async_playwright

sys.path.insert(0, str(Path(__file__).parent.parent))
os.environ["ENABLE_DEV_BYPASS"] = "true"          # serves ?e2e_bypass=1; who is asking comes from the header below

import campus_seats  # noqa: E402
import dashboard  # noqa: E402
import intel  # noqa: E402

TAG = uuid.uuid4().hex[:8]
PAGES = []
SHOTS = os.environ.get("SHOTS_DIR")
SEATS = {"admin": "org_admin", "head": "analyst", "prof": "analyst", "guest": "viewer"}
OWN = [{"id": "ece-ug", "name": "B.Tech Electronics", "source": "document", "document": "ece.pdf", "level": "ug", "skills": ["verilog", "matlab"]}]


def clerk(who):
    return f"user_e_{who}_{TAG}"


def database(fn):
    conn = dashboard.db_pool.getconn()
    try:
        with conn.cursor() as cur:
            out = fn(cur)
        conn.commit()
        return out
    finally:
        dashboard.db_pool.putconn(conn)


def seed(cur):
    cur.execute("INSERT INTO organizations (org_key, name, tier, audience, seats_limit) VALUES (%s, 'Test University', 'team', 'university', 9) RETURNING id", (f"org_e_{TAG}",))
    oid = cur.fetchone()[0]
    for who, role in SEATS.items():
        cur.execute("INSERT INTO organization_members (org_id, email, clerk_id, role) VALUES (%s, %s, %s, %s)", (oid, f"{who}.{TAG}@x.test", clerk(who), role))
        cur.execute("INSERT INTO users (clerk_id, email, name) VALUES (%s, %s, 'T')", (clerk(who), f"{who}.{TAG}@x.test"))


def add_cohort(cur):
    cur.execute("SELECT id FROM organizations WHERE org_key = %s", (f"org_e_{TAG}",))
    c = campus_seats.create_cohort(cur, "Batch of 2027", branches=["cse", "ece"], org_id=cur.fetchone()[0], created_by=TAG)
    for i in range(7):
        cur.execute("INSERT INTO campus_seats (cohort_id, clerk_id, branch) VALUES (%s, %s, %s)", (c["id"], f"student_{i}_{TAG}", "cse" if i else "ece"))
    return c["id"]


def link_off(cur):
    cur.execute("SELECT link_off FROM campus_cohorts WHERE created_by = %s", (TAG,))
    return cur.fetchone()[0]


def clean(cur):
    cur.execute("DELETE FROM campus_cohorts WHERE created_by = %s", (TAG,))
    cur.execute("DELETE FROM organizations WHERE org_key = %s", (f"org_e_{TAG}",))
    cur.execute("DELETE FROM intel_user_settings WHERE clerk_id LIKE %s", (f"%{TAG}",))
    cur.execute("DELETE FROM users WHERE clerk_id LIKE %s", (f"%{TAG}",))


def published(cur):
    cur.execute("""SELECT v.body->'skills' FROM edu_programmes p JOIN organizations o ON o.id = p.org_id AND o.org_key = %s
                   JOIN edu_programme_versions v ON v.org_id = p.org_id AND v.programme_id = p.id AND v.version = p.version""", (f"org_e_{TAG}",))
    return cur.fetchone()[0]


async def person(browser, base, who, errors, width=1280, scheme="light"):
    ctx = await browser.new_context(viewport={"width": width, "height": 900}, color_scheme=scheme, service_workers="block", extra_http_headers={"X-Test-User": clerk(who)})
    page = await ctx.new_page()
    PAGES.append(page)
    page.set_default_timeout(15000)
    page.on("pageerror", lambda e: errors.append(f"{who}: {e}"))
    await page.add_init_script("localStorage.setItem('guaq.ia.wizskip','1');localStorage.setItem('guaq.theme','%s');" % scheme)
    await page.goto(f"{base}/?e2e_bypass=1&view=intel#intel/edu_catalogue", wait_until="domcontentloaded")
    await page.wait_for_selector("#ecMine .ia-prow, #ecMine .ia-empty", timeout=20000)
    return page


async def shot(page, name):
    if SHOTS:
        await page.screenshot(path=f"{SHOTS}/{name}.png", full_page=True)


async def card(page, name):
    c = page.locator("#ecMine .ia-prow", has=page.locator("h4", has_text=name))
    await c.wait_for(timeout=20000)
    return c


async def add_skill(page, name, skill):
    box = (await card(page, name)).locator(".mpAdd")
    await box.fill(skill)
    await box.press("Enter")


async def reopen(page):
    await page.reload(wait_until="domcontentloaded")
    await page.wait_for_selector("#ecMine .ia-prow, #ecMine .ia-empty", timeout=20000)


async def main():
    dashboard.init_db_schema()
    dashboard.start_feed_index()
    database(clean)
    database(seed)
    conn = dashboard.db_pool.getconn()
    for who in SEATS:
        intel.save_settings(conn, clerk(who), {"persona": "edu", "tours_done": ["edu"], "edu_programmes": OWN if who == "head" else []})
    dashboard.db_pool.putconn(conn)
    errors = []
    with mock.patch.object(dashboard.DashboardHandler, "resolve_clerk_id", lambda self, _c=None: self.headers.get("X-Test-User", "")), \
            mock.patch.object(dashboard, "verified_email_for", lambda cur, clerk_id: ""):
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), dashboard.DashboardHandler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{srv.server_port}"
        try:
            async with async_playwright() as p:
                browser = await p.chromium.launch()

                # A personal list is offered for sharing, and reaches the others once it is shared.
                head = await person(browser, base, "head", errors)
                assert "Only you" in await (await card(head, "Electronics")).inner_text()
                guest = await person(browser, base, "guest", errors)
                assert await guest.locator("#ecMine .ia-prow").count() == 0
                await shot(head, "1-only-you")
                await head.click("#ecShare")
                await head.wait_for_function("!document.querySelector('#ecShare')")
                assert "Last changed by you" in await (await card(head, "Electronics")).inner_text()
                await reopen(guest)
                seen = await card(guest, "Electronics")
                text = await seen.inner_text()
                assert "Last changed by head" in text and "verilog" in text and "reads this list" in text, text
                assert await seen.locator("input,select,.mpRm,.mpSkRm").count() == 0, "a viewer is offered something to change"

                # A click on a card is not a click on a job: it used to swap the address for "/".
                await head.click("#ecMine .ia-prow h4")
                assert head.url.count("#intel/edu_catalogue") == 1, head.url

                # Nothing in it says which jobs it leads to: that can be put right after it was saved.
                assert "no demand figures yet" in await (await card(head, "Electronics")).inner_text()
                await head.fill("#ecMine .mpMatch input", "electronics")
                await head.locator("#ecMine .mpMatch li[role=option]").first.click()
                await head.wait_for_selector("#ecMine .mpSpec")
                await head.wait_for_function("!document.querySelector('#ecMine .ia-note, #ecMine .mpMatch')")

                # An admin makes a department and says who may change what.
                admin = await person(browser, base, "admin", errors)
                await admin.click("#ecSeats summary")
                await admin.fill("#tmUf input", "Engineering")
                await admin.click("#tmUf button")
                await admin.wait_for_selector("#ecSeats .ia-chip >> text=Engineering")
                await admin.locator(".tmSeat", has_text="prof.").locator(".tmDesk").select_option("faculty")
                await admin.wait_for_function("""[...document.querySelectorAll('.tmSeat')].some(x => x.innerText.includes('prof.') && x.querySelector('.tmDesk').value === 'faculty')""")
                await (await card(admin, "Electronics")).locator(".mpUnit").select_option(label="Engineering")
                await admin.wait_for_function("document.querySelector('#ecMine .mpUnit').selectedOptions[0].text === 'Engineering'")
                await shot(admin, "2-admin")

                # The head's page still holds the version before that. Their edit is refused and both sides are shown.
                await add_skill(admin, "Electronics", "embedded c")
                await admin.wait_for_selector("#ecMine .mpSkRm[data-s='embedded c']")
                await add_skill(head, "Electronics", "pcb design")
                await head.wait_for_selector("#eduClash.ia-on")
                text = await head.inner_text("#eduClash")
                assert "Saved by admin" in text and "embedded c" in text and "pcb design" in text, text
                await head.wait_for_timeout(300)
                await shot(head, "3-clash")
                # Leaving the field must not send the edit again behind the panel, over the colleague's.
                assert database(published) == ["verilog", "matlab", "embedded c"]
                await head.click("#eduClashK")
                await head.wait_for_selector("#ecMine .mpSkRm[data-s='embedded c']")
                assert await head.locator("#ecMine .mpSkRm[data-s='pcb design']").count() == 0
                await add_skill(head, "Electronics", "pcb design")
                await head.wait_for_selector("#ecMine .mpSkRm[data-s='pcb design']")
                # and the other choice
                await add_skill(admin, "Electronics", "vhdl")
                await admin.wait_for_selector("#eduClash.ia-on")
                await admin.click("#eduClashM")
                await admin.wait_for_selector("#ecMine .mpSkRm[data-s='vhdl']")
                assert await admin.locator("#ecMine .mpSkRm[data-s='pcb design']").count() == 0

                # Faculty propose, twice, and it stays one proposal; the head accepts it.
                prof = await person(browser, base, "prof", errors)
                assert await prof.locator("#ecMine .mpRm").count() == 0
                await add_skill(prof, "Electronics", "rust")
                await prof.wait_for_selector("#ecMine >> text=waiting for approval")
                await add_skill(prof, "Electronics", "zephyr")
                await prof.wait_for_selector("#ecMine .mpSkRm[data-s='zephyr']")
                assert await prof.locator("#ecTeam [data-p]").count() == 1
                await reopen(head)
                text = await head.inner_text("#ecTeam [data-p]")
                assert "Adds: rust, zephyr" in text and "From prof" in text, text
                await shot(head, "4-proposal")
                await head.click("#ecTeam .tmYes")
                await head.wait_for_selector("#ecMine .mpSkRm[data-s='zephyr']")
                assert await head.locator("#ecTeam [data-p]").count() == 0
                # Other tabs read the same list, a syllabus change goes the same way from there, and the personal copy is kept.
                await head.click("#ecMine .mpGo")
                await head.wait_for_selector("#iaFChips [data-k=prog] >> text=B.Tech Electronics")
                await prof.evaluate("location.hash = '#intel/edu_curriculum?f.prog=ece-ug'")
                await prof.reload(wait_until="domcontentloaded")
                await prof.wait_for_selector("#ccSave >> text=Propose this change", state="attached", timeout=20000)
                await prof.click("#ccEdit summary")
                assert "zephyr" in await prof.input_value("#ccTxt")
                await prof.fill("#ccTxt", "verilog, rust")
                await prof.click("#ccSave")
                await prof.wait_for_selector("text=Sent for approval: B.Tech Electronics")
                assert "zephyr" in database(published)
                r = await head.request.get(f"{base}/api/intel/settings")
                assert [x["id"] for x in (await r.json())["settings"]["edu_programmes"]] == ["ece-ug"]

                # The cohort is on Reports only once there is one; a viewer reads it, an admin closes the link.
                await head.evaluate("location.hash = '#intel/edu_report'")
                await head.reload(wait_until="domcontentloaded")
                await head.wait_for_selector("#erNotes button[data-i]", timeout=20000)
                assert await head.locator("#erCo").count() == 0
                database(add_cohort)
                for who, width in (("guest", 390), ("admin", 1280)):
                    page = await person(browser, base, who, errors, width)
                    await page.evaluate("location.hash = '#intel/edu_report'")
                    await page.reload(wait_until="domcontentloaded")
                    await page.wait_for_selector("#erCoB table", timeout=20000)
                    text = await page.inner_text("#erCo")
                    await page.wait_for_selector("#erBody .eduRep", timeout=30000)
                    assert "of 300 seats" in text and "Fewer than 5" in text and "roles in India by branch" in text, text
                    assert await page.locator("#erCoL, #erCoT").count() == (2 if who == "admin" else 0)
                    assert await page.evaluate("document.documentElement.scrollWidth - innerWidth") <= 0
                    await shot(page, f"6-cohort-{who}")
                await page.select_option("#erCoT", label="B.Tech Electronics")
                await page.wait_for_selector("#erCoT option >> text=Replace with", state="attached")
                await page.uncheck("#erCoL")
                await page.wait_for_selector("text=The report link is closed")
                assert database(link_off) is True

                for width, scheme in ((390, "dark"), (390, "light"), (1440, "dark")):
                    page = await person(browser, base, "admin", errors, width, scheme)
                    await page.evaluate("document.querySelector('#ecSeats').open = true")
                    over = await page.evaluate("document.documentElement.scrollWidth - innerWidth")
                    assert over <= 0, f"{width} {scheme}: overflows by {over}px"
                    same = "['#ecPk input', '#ecPl input'].map(q => getComputedStyle(document.querySelector(q)).backgroundColor)"
                    await page.wait_for_selector("#ecPk input")
                    a, b = await page.evaluate(same)
                    assert a == b, f"{scheme}: the programme picker is {a}, the place picker {b}"
                    await shot(page, f"5-{width}-{scheme}")
                await browser.close()
        except Exception:
            for n, page in enumerate(PAGES):          # what each person was looking at
                if page.is_closed():
                    continue
                print(n, page.url, await page.evaluate("""() => [...document.querySelectorAll('.ia-on,.toast.show,[role=dialog],[aria-modal=true]')]
                    .filter(e => e.getClientRects().length).map(e => (e.id || e.className) + ': ' + e.innerText.slice(0, 160))"""))
            raise
        finally:
            srv.shutdown()
            database(clean)
    assert not errors, errors
    print("SHARED PROGRAMMES E2E: PASSED")


if __name__ == "__main__":
    asyncio.run(main())
