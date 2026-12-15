"""Every page, at phone, tablet, laptop and wide-desktop widths, in light and dark: does anything
scroll sideways or get cut off, is all text readable against what is behind it, is any text too
small, does any text run into other text, is any tap target too small on a phone, and does the
phone header fold into a menu? Menus and the filters drawer are opened and audited too.

Pages: a fixed list (public pages and the signed-in app views), the database pages when the
server has data (CI seeds it), and one URL per family from /sitemap.xml, so a new public page is
covered without anyone adding it here. Third-party scripts are blocked: the page must survive
an ad blocker or a failed CDN anyway, and it keeps the run fast and repeatable.

A finding fails the suite unless tests/qa_known.json lists it with a reason. That file only
shrinks: fix the page, then remove the entry.

    python tests/test_site_qa_e2e.py                    # spawns dashboard.py
    TEST_BASE_URL=https://beta... python tests/test_site_qa_e2e.py
    QA_SHOTS=/tmp/qa python tests/test_site_qa_e2e.py   # also save a screenshot per page/width/theme
    QA_PAGES=/,/index python tests/test_site_qa_e2e.py  # only these pages
"""
import asyncio
import json
import os
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from playwright.async_api import async_playwright  # noqa: E402

import qa_audit  # noqa: E402

KNOWN = Path(__file__).resolve().parent / "qa_known.json"


def known_rules():
    try:
        return json.loads(KNOWN.read_text())
    except FileNotFoundError:
        return []


def allowed(f, rules):
    for r in rules:
        if r.get("kind") == f["kind"] and re.search(r.get("sel", ".*"), f.get("sel", "")) \
                and re.search(r.get("page", ".*"), f["page"]):
            return True
    return False


async def sweep_viewport(browser, base, vp, paths, shots):
    ctx = await browser.new_context(viewport={"width": vp["width"], "height": vp["height"]},
                                    is_mobile=vp["mobile"], has_touch=vp["mobile"], device_scale_factor=1)
    await ctx.route("**/*", qa_audit.local_only(base))
    await ctx.add_init_script(f"""(() => {{ try {{ localStorage.setItem('guaq.consent','denied'); }} catch(e) {{}}
        document.addEventListener('DOMContentLoaded', () => {{ const s=document.createElement('style');
        s.textContent={json.dumps(qa_audit.QUIET_CSS)}; document.head.appendChild(s); }}); }})()""")
    page = await ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)[:200]))
    findings = []
    for path in paths:
        errors.clear()
        try:
            resp = await page.goto(base + path, wait_until="domcontentloaded", timeout=30000)
            await page.wait_for_load_state("load", timeout=15000)
        except Exception as e:
            findings.append({"page": path, "vp": vp["name"], "theme": "-", "kind": "load-failed", "sel": "", "detail": str(e)[:160]})
            continue
        if resp is not None and resp.status >= 400:
            findings.append({"page": path, "vp": vp["name"], "theme": "-", "kind": "http-error", "sel": "", "detail": resp.status})
            continue
        await page.wait_for_timeout(250)
        for theme in qa_audit.THEMES:
            await qa_audit.set_theme(page, theme)
            for f in await qa_audit.audit(page):
                f.update(page=path, vp=vp["name"], theme=theme)
                findings.append(f)
            if shots:
                name = re.sub(r"[^a-z0-9]+", "_", path.lower()).strip("_") or "home"
                await page.screenshot(path=str(Path(shots) / f"{name}__{vp['name']}__{theme}.png"))
        for state, sel in qa_audit.STATES:
            # The visible=true engine, not Locator.filter(visible=): CI pins Playwright 1.40.
            loc = page.locator(f"{sel} >> visible=true").first
            try:
                if not await loc.count():
                    continue
                await loc.click(timeout=3000)
                await page.wait_for_timeout(200)
            except Exception:
                continue
            for theme in qa_audit.THEMES:
                await qa_audit.set_theme(page, theme)
                for f in await qa_audit.audit(page):
                    f.update(page=f"{path} [{state}]", vp=vp["name"], theme=theme)
                    findings.append(f)
                if shots:
                    name = re.sub(r"[^a-z0-9]+", "_", path.lower()).strip("_") or "home"
                    await page.screenshot(path=str(Path(shots) / f"{name}__{state}__{vp['name']}__{theme}.png"))
            try:
                await page.keyboard.press("Escape")
                if await loc.is_visible() and (await loc.get_attribute("aria-expanded")) == "true":
                    await loc.click(timeout=2000)
            except Exception:
                pass
        for e in dict.fromkeys(errors):
            findings.append({"page": path, "vp": vp["name"], "theme": "-", "kind": "script-error", "sel": "", "detail": e})
    await ctx.close()
    return findings


def summarise(findings):
    """One line per distinct problem: the same element failing on several pages, widths or themes
    is one fix, so it is one line with where it happens."""
    groups = {}
    for f in findings:
        key = (f["kind"], f.get("sel", ""), f.get("detail", "") if f["kind"] in ("script-error", "load-failed", "http-error") else "")
        g = groups.setdefault(key, {"f": f, "where": set()})
        g["where"].add(f"{f['page']} @{f['vp']} {f['theme']}")
    return groups


async def run():
    shots = os.environ.get("QA_SHOTS")
    if shots:
        Path(shots).mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    with qa_audit.Server() as srv:
        base = srv.base
        paths = [p for p in os.environ.get("QA_PAGES", "").split(",") if p] or qa_audit.pages(base)
        print(f"site QA: {len(paths)} pages x {len(qa_audit.VIEWPORTS)} widths x {len(qa_audit.THEMES)} themes on {base}")
        async with async_playwright() as pw:
            browser = await qa_audit.launch(pw)
            results = await asyncio.gather(*(sweep_viewport(browser, base, vp, paths, shots) for vp in qa_audit.VIEWPORTS))
            await browser.close()
    findings = [f for r in results for f in r]
    rules = known_rules()
    bad = [f for f in findings if not allowed(f, rules)]
    groups = summarise(bad)
    for (kind, sel, _), g in sorted(groups.items(), key=lambda kv: (kv[0][0], kv[0][1])):
        f = g["f"]
        extra = {k: v for k, v in f.items() if k not in ("page", "vp", "theme", "kind", "sel")}
        where = sorted(g["where"])
        print(f"  {kind:13} {sel or '-'}  {json.dumps(extra, ensure_ascii=False)}  [{len(where)}x: {', '.join(where[:4])}{' ...' if len(where) > 4 else ''}]")
    print(f"site QA: {len(groups)} distinct problems ({len(bad)} findings, {len(findings) - len(bad)} known) in {time.time() - t0:.0f}s")
    if os.environ.get("QA_JSON"):
        Path(os.environ["QA_JSON"]).write_text(json.dumps(bad, indent=1))
    return 1 if groups else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(run()))
