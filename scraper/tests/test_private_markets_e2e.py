"""Browser E2E for the private-markets workspace (vc_*), against canned API answers.

The numbers are invented and served by page.route, so the suite needs no data in the database and
checks only what the page does with an answer.

Run: python tests/test_private_markets_e2e.py          (spawns dashboard.py on a scratch port)
     TEST_BASE_URL=http://127.0.0.1:8183 python tests/test_private_markets_e2e.py
"""
import asyncio
import json
import os
import subprocess
import sys
import urllib.parse
from pathlib import Path

from playwright.async_api import async_playwright

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from server_wait import wait_listening

PORT = 8097
BASE = os.environ.get("TEST_BASE_URL") or f"http://localhost:{PORT}"
DASHBOARD = Path(__file__).parent.parent / "dashboard.py"
PHONE, DESK = (390, 844), (1440, 900)


def screener(n):
    return {"as_of": "2026-12-25T00:00:00Z", "filters": {}, "total": 9000, "method": "test",
            "excluded": {"flagged_new_board": 4, "thin_base": 7, "unobserved": 2}, "ranked": n,
            "rows": [{"company": f"Company {i + 1}", "roles": 500 - i, "new_30d": 9, "growth_30d": (n - i) / n,
                      "growth_flag": None, "sector": None, "funding_stage": None, "listed": "unknown",
                      "focus": {"function": "engineering", "share": 0.5}} for i in range(n)]}


async def open_tab(browser, size, tab, answers, settings=None, query="", scheme="light"):
    """A page on `tab` whose /api/intel/<sub> reads are answered from `answers` (sub -> dict or
    function of the query); everything else goes to the real server. Batching is off: each card asks alone."""
    ctx = await browser.new_context(viewport={"width": size[0], "height": size[1]}, color_scheme=scheme)
    page = await ctx.new_page()
    page.calls = []
    st = {"persona": "vc", "tours_done": ["vc"], "watchlists": [], "saved_views": [], "hidden_cards": [], **(settings or {})}

    async def intel(route):
        u = urllib.parse.urlparse(route.request.url)
        sub, qs = u.path.rsplit("/", 1)[1], urllib.parse.parse_qs(u.query)
        body = json.loads(route.request.post_data) if route.request.method == "POST" else None
        if sub == "batch":
            return await route.fulfill(status=404, json={})
        page.calls.append((sub, qs, body))
        if sub == "settings":
            if body:
                st.update(body["settings"])
            return await route.fulfill(json={"settings": st, "role": "analyst", "audience": "private_markets",
                                             "persona": "vc", "locked": True})
        a = answers.get(sub)
        if a is None:
            return await route.fulfill(json={"rows": [], "results": []})
        if callable(a):
            a = a(qs, body)
        status = a.pop("_status", 200) if isinstance(a, dict) else 200
        await route.fulfill(status=status, json=a)
    await page.route("**/api/intel/**", intel)
    await page.add_init_script("localStorage.setItem('guaq.ia.wizskip','1')")
    await page.goto(f"{BASE}/?e2e_bypass=1&view=intel#intel/{tab}{query}", wait_until="domcontentloaded")
    await page.wait_for_selector(f"#intelScreen > section[data-itab='{tab}']:not([hidden]) .ia-head", timeout=60000)
    return page


VISIBLE = """s => [...document.querySelectorAll(s + ' tbody tr')].filter(r => r.getClientRects().length).length"""


async def t_long_tables_fold(browser):
    for size in (PHONE, DESK):
        page = await open_tab(browser, size, "vc_screener", {"lm_screener": screener(120)})
        await page.wait_for_selector("#vsTbl tbody tr")
        assert await page.evaluate(VISIBLE, "#vsTbl") == 15, size
        btn = page.locator("#vsTbl .ia-showall-btn")
        assert (await btn.inner_text()).strip() == "Show all 120"
        await btn.click()
        assert await page.evaluate(VISIBLE, "#vsTbl") == 120, size
        assert await page.evaluate("document.documentElement.scrollWidth <= innerWidth"), size
        # The company heads its own row (on a phone, its own card) and the actions close it.
        first, last = await page.evaluate("""() => { const t = document.querySelector('#vsTbl tbody tr').children;
            return [t[0].innerText.trim(), !!t[t.length - 1].querySelector('button')]; }""")
        assert first.startswith("Company 1") and last, (first, last)
        await page.context.close()
    # 16 to 18 rows get no button, so none of them may be hidden.
    page = await open_tab(browser, DESK, "vc_screener", {"lm_screener": screener(17)})
    await page.wait_for_selector("#vsTbl tbody tr")
    assert await page.evaluate(VISIBLE, "#vsTbl") == 17
    await page.context.close()


async def t_screener_link_reproduces_the_view(browser):
    a = {"lm_screener": screener(30), "lm_resolve": lambda q, b: {"results": [
        {"input": n, "status": "matched", "value": n, "label": n[2:].title(), "matched_names": ["Company 7", "Company 7 Ltd"]}
        for n in b["companies"]]}}
    page = await open_tab(browser, DESK, "vc_screener", a)
    await page.wait_for_selector("#vsTbl tbody tr")
    await page.select_option("#vsL", "listed")
    await page.select_option("#vsMin", "50")
    await page.select_option("#vsSort", "roles")
    await page.fill("#vsQ", "globex")
    await page.wait_for_function("location.hash.includes('t.q=globex')")
    link = (await page.evaluate("location.hash")).split("?", 1)[1]
    assert "v=1" in link, link                 # says "no filters", so the reader's own do not apply
    await page.context.close()
    # Someone else opens it: their saved filter must not apply, every setting must.
    other = {"persona_prefs": {"vc": {"regions": ["country:india"], "portfolio": ["N:company 7"]}}}
    page = await open_tab(browser, DESK, "vc_screener", a, settings=other, query="?" + link)
    await page.wait_for_selector("#vsTbl tbody tr")
    q = [c[1] for c in page.calls if c[0] == "lm_screener"][-1]
    got = {k: q.get(k) for k in ("listed", "min_roles", "sort", "q", "country")}
    assert got == {"listed": ["listed"], "min_roles": ["50"], "sort": ["roles"], "q": ["globex"], "country": None}, got
    assert await page.input_value("#vsQ") == "globex"
    # An employer saved under its group name reads "In portfolio", and only it.
    await page.click("#vsTbl .ia-showall-btn")
    assert await page.evaluate("[...document.querySelectorAll('.vspf')].filter(b => b.disabled).map(b => b.dataset.n)") == ["Company 7"]
    # The Add button still works after the table was redrawn.
    await page.click("#vsTbl .vspf[data-n='Company 9']")
    await page.wait_for_function("document.querySelector(\"#vsTbl .vspf[data-n='Company 9']\").disabled")
    note = await page.inner_text("#vsNote")
    assert note.startswith("Ranked 30 companies."), note
    await page.select_option("#vsSort", "growth")
    await page.wait_for_function("document.querySelector('#vsNote').innerText.includes('Not ranked')")
    assert "4 new board, 7 small base, 2 not read" in await page.inner_text("#vsNote")
    await page.context.close()


async def t_radar_posts_the_portfolio_and_draws_three_lists(browser):
    radar = {"theme": {"keywords": ["vllm"], "source": "kw"}, "keywords": [{"keyword": "vllm", "roles": 3}],
             "growth_basis": {"scope": "whole_company", "label": "whole company"}, "entrants_blank": None,
             "entrants": [{"company": "Newcomer", "value": "Newcomer", "matching_roles": 3, "basis": "tag",
                           "first_seen": "2026-12-19", "roles": 40}], "contracting": [], "overlap": []}
    names = ["Acme, Inc."] + [f"Company {i}" for i in range(499)]
    page = await open_tab(browser, DESK, "vc_radar", {"lm_radar": radar},
                          settings={"persona_prefs": {"vc": {"portfolio": names, "thesis": ["vllm"]}}})
    await page.wait_for_selector("#vrL0 tbody tr")
    body = [c[2] for c in page.calls if c[0] == "lm_radar"][-1]
    assert body["companies"] == names and body["params"]["min_matches"] == "2", body["params"]
    heads = await page.evaluate("[...document.querySelectorAll('#vrOut .sec-h')].map(e => e.innerText)")
    assert heads == ["New entrants", "Contracting", "Same skills as your portfolio"], heads
    assert "By tag" in await page.inner_text("#vrL0")
    await page.select_option("#vrMin", "1")
    await page.wait_for_function("location.hash.includes('t.min=1')")
    await page.wait_for_selector("#vrL0 tbody tr")
    assert [c[2] for c in page.calls if c[0] == "lm_radar"][-1]["params"]["min_matches"] == "1"
    await page.context.close()


def record(q, _body):
    """lm_company for any name: a record, or the postings behind one of its numbers."""
    name = q["company"][0]
    if "postings" in q:
        n = 7 if q["postings"][0] == "closed" else 3
        return {"company": name, "value": name, "postings": {"set": q["postings"][0], "total": n, "open": 0 if n == 7 else 3,
                "closed": n if n == 7 else 0, "rows": [{"id": i, "title": f"Role {i}", "location": "Austin", "url": "https://x.test/" + str(i),
                "first_seen": "2026-11-01", "last_seen": "2026-12-20", "open": n != 7, "function": "engineering", "days_open": 9} for i in range(n)]}}
    ch = {"change": 0.1, "flag": None, "before": 40, "after": 44, "since": "2026-11-25", "as_of": "2026-12-25"}
    return {"company": name, "value": name, "spellings": [name], "roles": 3, "listed": "unknown", "hq": None, "home": None,
            "reading_since": "2026-09-13", "last_read": "2026-12-25", "change_30d": ch, "change_90d": dict(ch, change=None, flag="plan_window"),
            "days_open": {"median": None, "closed": 40, "withheld": "rotates"}, "source_marks": [],
            "line": [{"d": f"2026-12-{d:02d}", "level": None if d == 12 else 40 + d, "index": 100 + d} for d in range(1, 26)],
            "events": [{"type": "mass_removal", "date": "2026-12-20", "confidence": "high", "magnitude": -30,
                        "basis": {"closed_7d": 9, "opened_7d": 1, "open_roles_start": 30},
                        "postings": {"set": "closed", "from": "2026-12-14", "to": "2026-12-20", "n": 9}}],
            "mix_shift": {"shifts": []}, "stuck": {"withheld": "rotates"}, "peers": [], "benchmarks": [], "product": None, "method": ""}


async def t_any_company_opens_its_record_and_back_returns(browser):
    for size in (DESK, PHONE):
        page = await open_tab(browser, size, "vc_screener", {"lm_screener": screener(60), "lm_company": record})
        await page.wait_for_selector("#vsTbl tbody tr")
        await page.click("#vsTbl .ia-showall-btn")
        link = page.locator("#vsTbl .ia-colink[data-co='Company 40']")
        await link.scroll_into_view_if_needed()
        y = await page.evaluate("scrollY")
        assert y > 200, y
        await link.focus()
        await page.keyboard.press("Enter")
        await page.wait_for_selector("#iaPeek.ia-on .ia-rec")
        text = await page.inner_text("#iaPeek")
        assert "its feed rotates postings" in text and "Not shown" in text, "a rotating feed hides days open and reposts"
        assert "layoff" not in text.lower()
        # the number clicked was 9, the list holds 7: it says so
        await page.click("#iaPeek .ia-evs .ia-numlink")
        await page.wait_for_selector("#iaPeek .ia-posts li")
        assert await page.locator("#iaPeek .ia-posts li").count() == 7
        assert "The figure was 9 when it was counted" in await page.inner_text("#iaPeek")
        await page.go_back()
        await page.wait_for_selector("#iaPeek .ia-rec")
        await page.go_back()
        await page.wait_for_function("!document.querySelector('#iaPeek').classList.contains('ia-on')")
        assert abs(await page.evaluate("scrollY") - y) < 4, "the page behind moved"
        assert await page.evaluate(VISIBLE, "#vsTbl") == 60, "the page behind was redrawn"
        assert await page.evaluate("document.activeElement.dataset.co") == "Company 40", "focus did not come back"
        # Escape closes it too, and the open-roles number matches its list exactly
        await page.keyboard.press("Enter")
        await page.wait_for_selector("#iaPeek.ia-on .ia-rec")
        await page.click("#iaPeek .ia-kpis .ia-numlink >> nth=0")
        await page.wait_for_selector("#iaPeek .ia-posts li")
        assert "The figure was" not in await page.inner_text("#iaPeek")
        await page.keyboard.press("Escape")
        await page.wait_for_function("!document.querySelector('#iaPeek').classList.contains('ia-on') && !location.hash.includes('t.co')")
        assert await page.evaluate("document.documentElement.scrollWidth <= innerWidth"), size
        await page.context.close()
    # a pasted link opens the page and the drawer
    page = await open_tab(browser, DESK, "vc_screener", {"lm_screener": screener(3), "lm_company": record}, query="?v=1&t.co=Company%202")
    await page.wait_for_selector("#iaPeek.ia-on .ia-rec")
    await page.click("#iaPeek .ia-pk-full")
    await page.wait_for_selector("section[data-itab='vc_company']:not([hidden]) .ia-rec")
    await page.context.close()


def changes(events, **kw):
    return {"as_of": "2026-12-25", "days": 7, "names": 80, "counts": {"matched": 78, "suggested": 1, "not_covered": 1},
            "companies": {"matched": 78, "read": 61, "measured": 50, "up": 20, "down": 25, "flat": 5, "with_event_14d": 3},
            "roles": 1200, "growth_30d": None, "growth_30d_flag": "plan_window", "events": events, "events_blank": None,
            "last_event": None, "movers": {"up": [], "down": []}, "unread": [], "method": "", **kw}


async def t_this_week_opens_on_changes(browser):
    wk = [{"d": f"2026-12-{d:02d}", "v": 80 - d} for d in range(1, 9)]
    ev = [{"company": "Freezeworks", "value": "Freezeworks", "date": "2026-12-22", "type": "freeze", "group": "question", "confidence": "medium",
           "magnitude": -100, "basis": {"opened_7d": 0, "prior_weekly_opened": 9, "open_roles": 79}, "weekly": wk,
           "postings": {"set": "opened", "from": "2026-11-18", "to": "2026-12-22", "n": None}},
          {"company": "Cutback", "value": "Cutback", "date": "2026-12-21", "type": "mass_removal", "group": "question", "confidence": "high",
           "magnitude": -43, "basis": {"closed_7d": 33, "opened_7d": 4, "open_roles_start": 76}, "weekly": wk,
           "postings": {"set": "closed", "from": "2026-12-15", "to": "2026-12-21", "n": 33}}]
    pf = {"persona_prefs": {"vc": {"portfolio": ["Freezeworks", "Cutback"]}}}
    page = await open_tab(browser, DESK, "vc_home", {"lm_changes": changes(ev), "lm_company": record}, settings=pf)
    await page.wait_for_selector(".ia-chg li")
    assert await page.evaluate("document.querySelector('.ia-chg').getBoundingClientRect().bottom <= innerHeight"), "changes are below the fold"
    text = await page.inner_text("#vwOut")
    for t in ("0 roles opened in 7 days, against 9 a week", "33 of 76 postings gone in 7 days, 4 opened", "High confidence", "22 Dec", "1 name needs a look"):
        assert t in text, t
    assert "layoff" not in text.lower()
    await page.click(".ia-chg li:nth-child(2) .ia-numlink")
    await page.wait_for_selector("#iaPeek .ia-posts li")
    q = [c[1] for c in page.calls if c[0] == "lm_company"][-1]
    assert (q["postings"], q["from"], q["to"]) == (["closed"], ["2026-12-15"], ["2026-12-21"]), q
    await page.context.close()
    # A quiet week is an answer, with the last thing that did happen.
    page = await open_tab(browser, PHONE, "vc_home", {"lm_changes": changes([], last_event=dict(ev[0], date="2026-12-09"))}, settings=pf)
    await page.wait_for_selector("#vwOut .ia-empty")
    text = await page.inner_text("#vwOut .ia-empty")
    assert "No changes in 7 days across 61 companies read" in text and "Freezeworks" in text and "9 Dec" in text, text
    assert await page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    await page.context.close()


async def t_a_full_memo_prints_on_one_page(browser):
    """The longest memo the page allows, in the site shell, printed at 100%."""
    import re
    import memos
    from tests.test_memos import memo
    long = "Senior Principal Regional Operations And Transformation Programme Manager"
    post = {"title": long, "url": "https://x.test/1", "location": "San Francisco Bay Area, California", "first_seen": "2026-12-01", "days_open": 90}
    m = memo(newest={"total": 40, "rows": [post] * 6}, leadership={"total": 20, "rows": [post] * 6},
             stuck={"withheld": None, "over_60d": 9, "rows": [post] * 5}, days_open={"median": 40, "closed": 80, "withheld": None},
             mix_shift={"shifts": [{"key": f"function {i}", "share_now": 20, "shift_pp": 1.0} for i in range(6)]},
             events=memo()["snapshot"]["events"] * 4,
             peers=[{"company": "A Fairly Long Company Name Holdings", "roles": 900, "growth_30d": 0.1, "growth_flag": None, "peer_source": "talent_overlap", "shared_skill_city_pairs": 400}] * 5)
    m["spec"]["note"] = "A note that uses all the room it is given. " * 9
    page = await browser.new_page()
    await page.set_content(f"<style>{memos.CSS}</style><main>{memos.render(m)[2]}</main>")
    pdf = await page.pdf(prefer_css_page_size=True)
    assert len(re.findall(rb"/Type\s*/Page\b", pdf)) == 1
    await page.close()


async def t_coverage_requests_go_in_batches(browser):
    names = [f"Nobody {i}" for i in range(230)]
    port = {"as_of": "", "companies": [], "aggregate": None, "counts": {"not_covered": 230}, "paging": {},
            "resolution": [{"input": n, "status": "not_covered", "candidates": []} for n in names]}
    a = {"lm_portfolio": port, "lm_resolve": {"results": port["resolution"]}, "coverage-status": {"requests": []},
         "coverage-request": lambda q, b: {"recorded": 95, "repeated": 0, "stored": min(95, len(b["names"])), "names": b["names"]}}
    page = await open_tab(browser, DESK, "vc_companies", a, settings={"persona_prefs": {"vc": {"portfolio": names}}})
    await page.click("#vhLook .vhOpen")            # "230 not covered yet" opens Manage companies
    await page.click("#vhReqAll")
    await page.wait_for_function("document.body.innerText.includes('Coverage requested for 220 companies of 230')")
    assert [len(c[2]["names"]) for c in page.calls if c[0] == "coverage-request"] == [100, 100, 30]
    await page.context.close()


async def t_help_pages_never_scroll_sideways(browser):
    page = await browser.new_page(viewport={"width": 390, "height": 844})
    for slug in ("", "/investors", "/universities", "/government", "/markets"):
        await page.goto(f"{BASE}/help{slug}", wait_until="domcontentloaded")
        assert await page.evaluate("document.documentElement.scrollWidth") <= 390, slug
    await page.close()


async def main():
    proc = None
    if not os.environ.get("TEST_BASE_URL"):
        env = dict(os.environ, ENABLE_DEV_BYPASS="true")
        env.setdefault("ADMIN_EMAIL", "e2e-owner@test.local")
        env.setdefault("ADMIN_PASSWORD", "e2e-test-password")
        proc = subprocess.Popen([sys.executable, str(DASHBOARD), "--port", str(PORT)], env=env)
        wait_listening(PORT, proc)
    only = sys.argv[1:]
    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            for name, fn in list(globals().items()):
                if name.startswith("t_") and (not only or any(o in name for o in only)):
                    await fn(browser)
                    print("  [OK]", name[2:].replace("_", " "))
            await browser.close()
    finally:
        if proc:
            proc.terminate()
            proc.wait(timeout=15)
    print("private markets e2e: all passed")


if __name__ == "__main__":
    asyncio.run(main())
