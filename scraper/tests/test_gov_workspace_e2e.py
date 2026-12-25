"""Browser E2E for the Government workspace: one region and its peers across every tab, old links, Back,
citations, saved groups, thin regions, exports, and the prospects table.

The pages come from a real dashboard.py; every /api/intel answer is computed in this process by the real
labour_market endpoints over a synthetic index, so the figures are known and no populated database is needed.

Run: python tests/test_gov_workspace_e2e.py
"""
import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlsplit

from playwright.async_api import async_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
import labour_market as lm  # noqa: E402
import labour_market_gov as gov  # noqa: E402
import test_labour_market_gov as T  # noqa: E402
from server_wait import wait_listening  # noqa: E402
from test_labour_market import build, job  # noqa: E402

PORT = 8099
BASE = f"http://localhost:{PORT}"
URL = f"{BASE}/?e2e_bypass=1&view=intel"
TABS = lm.PERSONA_TABS["gov"]
NOISE = ("clerk", "posthog", "sentry", "favicon", "googleapis", "gstatic", "fonts.", "err_", "content security policy",
         "access is denied for this document")


def fixture():
    """~900 invented roles: Karnataka is a good base, Nashik a thin one, Hosur is across the border."""
    rows, i = [], 0
    ent = {}
    cats = ["engineering/software", "engineering/hardware", "data_ai/data_science", "finance/accounting", "~null~"]
    for e in range(60):
        name = f"Sample {e:02d}"
        ent[name] = {"sector": ["Financials", "Industrials", None][e % 3], "industry": None, "ticker": None, "cap_band": None,
                     "hq": ["india", "us", "de", None][e % 4], "employee_band": None, "funding_stage": None, "listed": False}
        for k in range(8):
            i += 1
            rows.append(job(i, name, loc=["bengaluru, karnataka", "mysuru"][k % 2], rt=["senior", "junior", "mid"][k % 3], yoe=None,
                            cat=cats[(e + k) % 5], skills=["python", "sql"], age_days=100 - k))
        for k in range(3):
            i += 1
            rows.append(job(i, name, loc=["pune", "hyderabad", "chennai"][k], cat=cats[k], age_days=100))
    for e in range(12):
        name = f"Absent {e:02d}"
        ent[name] = dict(ent["Sample 01"], hq="us" if e % 2 else None)
        for k in range(14):
            i += 1
            rows.append(job(i, name, loc=["pune", "hyderabad"][k % 2], rt="senior", yoe=8, age_days=90))
    for k in range(40):
        i += 1
        rows.append(job(i, "Only One" if k < 38 else f"Sample {k:02d}", loc="nashik"))
    for k in range(6):
        i += 1
        rows.append(job(i, f"Sample {k:02d}", loc="hosur"))
    days = {f"Sample {e:02d}": {d: {"bengaluru": 4, "mysuru": 3 if d < T.day(9) else 4} for d in T.ALL} for e in range(60)}
    days["Newcomer"] = {d: ({"bengaluru": 9} if d >= T.day(8) else {"pune": 2}) for d in T.ALL}
    days["Gone"] = {d: ({"bengaluru": 11} if d < T.day(8) else {"pune": 2}) for d in T.ALL}
    return build(rows, ent), days


class Api:
    """/api/intel/* answered by the real endpoints; settings live in memory."""

    def __init__(self):
        self.ctx, self.days = fixture()
        self.settings = {"persona": "gov", "tours_done": ["gov"]}
        self.asked = []

    def one(self, sub, query):
        self.asked.append((sub, query))
        if sub == "settings":
            return {"settings": self.settings, "role": "admin"}
        if sub not in lm.ENDPOINTS:
            return {}
        with mock.patch.object(gov, "load_panel", return_value=T.panel_of(self.days)), \
                mock.patch.object(lm, "well_read_since", return_value=T.START), \
                mock.patch.object(gov, "_boards", return_value=70), \
                mock.patch.object(gov, "_panel_days", return_value={"days": 102, "first": "2026-09-14", "last": "2026-12-24"}), \
                mock.patch.object(lm, "growth_window", return_value=None), \
                mock.patch.object(lm, "salary_table", return_value={"india": [{"currency": "INR", "period": "year", "median": 1200000, "n": 40}]}), \
                mock.patch.object(lm, "get_flow", return_value=self.flow()):
            return lm.ENDPOINTS[sub](self.ctx, T.PanelConn(self.days), query)

    def flow(self):
        weeks = lm.flow_weeks()
        main = [(w, "india", "engineering", "mid", "", "mid", n + i % 3, c, st) for i, w in enumerate(weeks)
                for n, c, st in ((60, "bengaluru", "in-ka"), (20, "mysuru", "in-ka"), (40, "pune", "in-mh"), (30, "hyderabad", "in-ts"), (25, "chennai", "in-tn"))]
        return lm.Flow(weeks, main, [(w, "india", "entry", "python", 40) for w in weeks])

    async def handle(self, route):
        req = route.request
        u = urlsplit(req.url)
        sub = u.path.rsplit("/", 1)[-1]
        if sub == "brief":
            return await route.fulfill(json={"briefs": [], "can_write": True, "slug": "x"})
        if req.method == "POST":
            body = json.loads(req.post_data or "{}")
            import intel
            self.settings = intel.clean_settings(body.get("settings") or {})
            return await route.fulfill(json={"settings": self.settings})
        q = parse_qs(u.query)
        try:
            if sub == "batch":
                items = {}
                for raw in q["r"]:
                    s, _, qs = raw.partition("?")
                    items[raw] = {"status": 200, "data": self.one(s, parse_qs(qs))}
                return await route.fulfill(json={"items": items, "_role": "admin"})
            return await route.fulfill(json=self.one(sub, q))
        except Exception as e:      # a broken endpoint must fail the test, not hang it
            print("  API", sub, repr(e))
            return await route.fulfill(status=500, json={"error": repr(e)})


async def settle(page, tab):
    await page.wait_for_function(
        """t => { const s = document.querySelector(`#intelScreen > section[data-itab='${t}']`);
                  return s && !s.hidden && s.querySelector('.gov-basebtn') && !s.querySelector('.ia-skel'); }""", arg=tab, timeout=20000)


async def new_page(browser, api, width=1280, scheme="light"):
    ctx = await browser.new_context(viewport={"width": width, "height": 900}, color_scheme=scheme, permissions=["clipboard-read", "clipboard-write"])
    page = await ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)) if not any(n in str(e).lower() for n in NOISE) else None)
    page.on("console", lambda m: errors.append(m.text) if m.type in ("error", "warning") and not any(n in m.text.lower() for n in NOISE) else None)
    await page.route("**/api/intel/**", api.handle)
    await page.add_init_script(f"try{{localStorage.setItem('guaq.ia.wizskip','1');localStorage.setItem('guaq.theme','{scheme}');}}catch(e){{}}")
    return ctx, page, errors


async def go(page, h):
    await page.goto("about:blank")
    await page.goto(f"{URL}#intel/{h}", wait_until="domcontentloaded")
    await settle(page, h.split("?")[0])


async def base(page, tab):
    return await page.inner_text(f"section[data-itab='{tab}'] .gov-basebtn")


async def bar(page, k):
    return await page.inner_text(f"#iaFilters details[data-k='{k}'] summary")


async def main():
    env = dict(os.environ, ENABLE_DEV_BYPASS="true")
    env.setdefault("ADMIN_EMAIL", "e2e-owner@test.local")
    env.setdefault("ADMIN_PASSWORD", "e2e-test-password")
    proc = subprocess.Popen([sys.executable, str(Path(HERE).parent / "dashboard.py"), "--port", str(PORT)], env=env)
    wait_listening(PORT, proc)
    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            api = Api()
            ctx, page, errors = await new_page(browser, api)

            # ---- one region across tabs, reload, Back
            await go(page, "gov_home?f.region=state:in-ka")
            assert (await bar(page, "region")) == "Karnataka", await bar(page, "region")
            for tab in TABS:
                await page.click(f"#iaNav [data-itab='{tab}']")
                await settle(page, tab)
                assert "Karnataka" in await base(page, tab), tab
                assert "f.region=state%3Ain-ka" in page.url, page.url
            await page.reload(wait_until="domcontentloaded")
            await settle(page, TABS[-1])
            assert "Karnataka" in await base(page, TABS[-1])
            print("  [OK] the region survives every tab and a reload")

            await go(page, "gov_home?f.region=state:in-ka")
            await page.click("#iaFilters details[data-k='region'] summary")
            await page.fill("#iaFilters details[data-k='region'] input[type=search]", "pune")
            await page.keyboard.press("Tab")
            await page.keyboard.press("Enter")          # by keyboard: search, then the first match
            await page.wait_for_function("() => document.querySelector('#iaFilters details[data-k=\"region\"] summary').textContent === 'Pune'")
            await page.wait_for_function("() => /Pune/.test(document.querySelector(\"section[data-itab='gov_home'] .gov-basebtn\").textContent)")
            peers = await bar(page, "peers")
            assert peers.startswith("vs Bengaluru") and "United States" not in peers, peers
            await page.go_back()
            await settle(page, "gov_home")
            await page.wait_for_function("() => /Karnataka/.test(document.querySelector(\"section[data-itab='gov_home'] .gov-basebtn\").textContent)")
            print("  [OK] choosing a city by keyboard compares it with cities; Back returns to the state")

            # ---- peers: chosen, kept in the URL, sent to the server
            await page.click("#iaFilters details[data-k='peers'] summary")
            await page.fill("#iaFilters details[data-k='peers'] input[type=search]", "chennai")
            await page.check("#iaFilters details[data-k='peers'] input[value='city:chennai']")
            assert "city%3Achennai" in page.url, page.url
            await page.evaluate("() => iaShow('gov_fdi')")
            await settle(page, "gov_fdi")
            sent = [q for s, q in api.asked if s == "lm_fdi"][-1]
            assert "city:chennai" in sent["peers"][0], sent

            # ---- old links
            await go(page, "gov_fdi?t.region=city:pune")
            assert (await bar(page, "region")) == "Pune" and "t.region" not in page.url
            await go(page, "gov_compare?t.regions=state:in-ka,state:in-tn")
            assert (await bar(page, "region")) == "Karnataka" and (await bar(page, "peers")) == "vs Tamil Nadu"
            print("  [OK] peers are in the link and in the request; links from before still open")

            # ---- foreign employers: full counts, real headquarters
            await go(page, "gov_fdi?f.region=state:in-ka&t.v=absent")
            seg = await page.inner_text(".gov-seg button[data-v='absent']")
            assert seg.startswith("13"), seg             # twelve Absent, and Only One in Nashik
            txt = await page.inner_text("#gfT")
            assert "[object Object]" not in txt and "sourced" in txt and "inferred" in txt, txt[:300]
            assert "Absent 00" in txt and "Sample" not in txt
            async with page.expect_download() as dl:
                await page.click("#gfT .ia-csv")
            csv = Path(await (await dl.value).path()).read_text(encoding="utf-8")
            assert "[object Object]" not in csv and "(sourced)" in csv
            head, first = csv.splitlines()[:2]
            for col in ("Region", "Filters", "As of", "Base roles", "Base employers", "Base"):
                assert f'"{col}"' in head, head
            assert '"Karnataka"' in first and '"Good base"' in first, first
            await page.click(".gov-seg button[data-v='arrived']")
            assert "Newcomer" in await page.inner_text("#gfT")
            await page.click(".gov-seg button[data-v='quiet']")
            assert "Gone" in await page.inner_text("#gfT")
            assert "t.v=quiet" in page.url
            print("  [OK] foreign employers: full counts, no [object Object] on screen or in the CSV, arrivals and quiet")

            # ---- citation
            await go(page, "gov_home?f.region=state:in-ka&f.level=experienced")
            await page.hover(".ia-kpi >> nth=0")
            await page.click(".ia-kpi >> nth=0 >> .ia-cite")
            cite = await page.evaluate("() => navigator.clipboard.readText()")
            import datetime as dt
            as_of = dt.datetime.fromtimestamp(api.ctx.ix.loaded_at, dt.timezone.utc)
            for want in ("Karnataka", "Level: Experienced", f"{as_of.day} {as_of:%b %Y}", "not hires or vacancies", "f.level=experienced", "f.region="):
                assert want in cite, (want, cite)
            page_text = await page.inner_text("#intelScreen")
            assert "of the market" not in page_text + cite
            assert await page.locator("#ghFn0").is_visible()
            print("  [OK] a citation carries the region, the filters, the data's date and the view's link")

            # ---- bars filter; shares add up
            await go(page, "gov_home?f.region=state:in-ka")
            shares = [int(x) for x in await page.eval_on_selector_all("#ghFn .n", "e => e.map(x => x.textContent.split('·')[1].replace('%',''))")]
            assert abs(sum(shares) - 100) <= 2, shares
            assert "Not classified" in await page.inner_text("#ghFn")
            await page.click("#ghFn [data-f='finance']")
            await page.wait_for_selector("#ghFn0")
            assert "f.function=finance" in page.url

            # ---- a brief of the view on screen
            await go(page, "gov_home?f.region=state:in-ka&f.level=experienced")
            await page.wait_for_selector("#ghBr form")
            async with page.expect_request("**/api/intel/brief") as rq:
                await page.click("#ghBr form button")
            sent = json.loads((await rq.value).post_data)
            assert sent["action"] == "create" and sent["region"] == ["state:in-ka"] and sent["level"] == ["experienced"], sent
            assert len(sent["peers"]) == 3

            # ---- a thin region shows counts and names only
            await go(page, "gov_home?f.region=city:nashik")
            assert "Thin base" in await base(page, "gov_home")
            for sel in ("#ghFn", "#ghSc", "#ghEm", ".ia-kpis"):
                assert "%" not in await page.inner_text(sel), sel
            assert await page.locator("#ghLn svg").count() == 0
            await page.click(".gov-basebtn")
            await settle(page, "gov_evidence")
            assert "Thin base" in await page.inner_text("#gvG tr.on")
            print("  [OK] bars filter and add up to 100%; a thin region shows no share and no trend")

            # ---- skills: every component follows the filters, and the link reproduces the view
            await go(page, "gov_skills?f.region=state:in-ka")
            before = await page.inner_text("#gsH")
            await page.click("#gsS [data-sk='sql']")
            await page.wait_for_function("() => document.querySelector('#gsCoT').textContent === 'Asked together with sql'")
            await go(page, "gov_skills?f.region=state:in-ka&f.level=entry&f.education=bachelors")
            assert "Mysuru" in before and (await page.inner_text("#gsH")) != before
            assert "Entry-level share" not in await page.inner_text("#gsS")
            assert "Not stated" in await page.inner_text("#gsY") and "Not stated" in await page.inner_text("#gsE")
            for sub in ("lm_breakdown", "lm_skills"):
                last = [q for s, q in api.asked if s == sub][-1]
                assert last["level"] == ["entry"] and last["education"] == ["bachelors"], (sub, last)
            print("  [OK] skills: families by place, asked together, every part follows the filters")

            # ---- a saved group is one region
            await go(page, "gov_home?f.region=state:in-ka")
            await page.click("#iaFilters details[data-k='region'] summary")
            await page.click("[data-combine]")
            await page.fill("#iaFilters details[data-k='region'] input[type=search]", "hosur")
            await page.check("#iaFilters details[data-k='region'] input[value='city:hosur']")
            await page.fill("[data-gn]", "Southern corridor")
            await page.click("[data-use]")
            await page.wait_for_function("() => /Southern corridor/.test(document.querySelector(\"section[data-itab='gov_home'] .gov-basebtn\").textContent)")
            assert "486 roles" in await base(page, "gov_home"), await base(page, "gov_home")      # 480 + 6, once each
            assert api.settings["region_groups"] == [{"name": "Southern corridor", "places": ["state:in-ka", "city:hosur"]}]
            print("  [OK] places taken together count once and are kept as a named group")
            assert not errors, errors[:5]
            await ctx.close()

            # ---- phones, light and dark
            for scheme in ("light", "dark"):
                ctx, page, errors = await new_page(browser, api, width=390, scheme=scheme)
                for tab in TABS:
                    await go(page, f"{tab}?f.region=state:in-ka")
                    over = await page.evaluate("() => document.documentElement.scrollWidth - document.documentElement.clientWidth")
                    assert over <= 1, f"{tab} {scheme}: overflows by {over}px"
                    if tab == "gov_skills":         # one place at a time, with a switcher
                        first = await page.inner_text("#gsH")
                        await page.select_option("#gsPl", index=1)
                        assert (await page.inner_text("#gsH")) != first
                        assert await page.locator("#gsH table").count() == 0
                assert not errors, errors[:5]
                await ctx.close()
            print("  [OK] 390 px: no sideways scroll on any tab, light and dark")
            await browser.close()
    finally:
        proc.terminate()
        proc.wait(timeout=20)
    print("ALL GOVERNMENT WORKSPACE E2E CHECKS PASSED")


if __name__ == "__main__":
    asyncio.run(main())
