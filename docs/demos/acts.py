"""Shared actions. Steps per audience live in scenes_<aud>.py;

Steps per audience: what is shown, what is said, what must be on screen. Edit here, then re-record.

Narration rules: plain short sentences, no hype; every number said is in `facts` and is checked against the
screen at record time (record prints '!! not on screen' otherwise). Demo accounts only; no customer names.
"""
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from common import BASE, USERS
from engine import Step

ASSETS = pathlib.Path(__file__).parent / "assets"


# ---------- actions ----------
def glide(pg, loc, steps=30, pause=450):
    loc.scroll_into_view_if_needed(timeout=5000)
    b = loc.bounding_box()
    if b:
        pg.mouse.move(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2, steps=steps)
    pg.wait_for_timeout(pause)


def click(pg, loc, after=700):
    glide(pg, loc)
    loc.click(timeout=8000)
    pg.wait_for_timeout(after)


def vis(pg, text, scope="#view-org", exact=False):
    """First visible button/link/tab whose text matches."""
    pat = re.compile(f"^\\s*{re.escape(text)}\\s*$") if exact else text
    locs = pg.locator(f"{scope} button, {scope} a, {scope} [role=tab], {scope} label", has_text=pat)
    for i in range(locs.count()):
        if locs.nth(i).is_visible():
            return locs.nth(i)
    raise LookupError("no visible control: " + text)


def tab(label):
    def go(pg):
        loc = pg.locator("#view-org .ia-sitem", has_text=re.compile(f"^\\s*{re.escape(label)}\\s*$")).first
        loc.wait_for(state="attached", timeout=90000)
        if not loc.is_visible():            # shared tools sit folded under "More tools"
            click(pg, pg.locator("#view-org .ia-side-more > summary:visible").first, 400)
        click(pg, loc, 600)
    return go


def btn(text, exact=False, after=900):
    return lambda pg: click(pg, vis(pg, text, exact=exact), after)


def type_in(pg, sel, text, delay=55):
    loc = pg.locator(sel).first if isinstance(sel, str) else sel
    click(pg, loc, 300)
    pg.keyboard.press("Control+A")           # a picker can come pre-filled; typing on top gave "DatabricksDatabricks"
    pg.keyboard.type(text, delay=delay)
    pg.wait_for_timeout(600)


def content_select(pg, nth=0):
    """nth visible <select> in the page body, skipping the header's workspace switcher."""
    sels = pg.locator("#view-org select:visible")
    keep = [sels.nth(k) for k in range(sels.count())
            if not sels.nth(k).evaluate("s => /workspace/i.test(s.options[0]?.text || '') || [...s.options].some(o => /^E2E /.test(o.text))")]
    return keep[nth]


def pick(pg, nth, starts=None, index=None):
    for _ in range(30):                     # option lists load after the page (and may need a Retry)
        try:
            sel = content_select(pg, nth)
            if sel.evaluate("s => s.options.length") > 1:
                break
        except Exception:
            pass
        for b in pg.locator("#view-org button", has_text=re.compile(r"^\s*Retry\s*$")).all()[:3]:
            try:
                b.click(timeout=1000)
            except Exception:
                pass
        pg.wait_for_timeout(3000)
    sel = content_select(pg, nth)
    glide(pg, sel)
    if index is not None:
        sel.select_option(index=index)
    else:
        val = sel.evaluate("(s, t) => { const o = [...s.options].find(o => o.text.startsWith(t)); return o ? o.value : null }", starts)
        sel.select_option(val)
    pg.wait_for_timeout(1200)


def scroll(pg, px, step=50, pause=18):
    for _ in range(max(1, abs(px) // step)):
        pg.mouse.wheel(0, step if px > 0 else -step)
        pg.wait_for_timeout(pause)
    pg.wait_for_timeout(500)


def holder(pg, *texts):
    """Smallest visible block containing all texts."""
    loc = pg.locator("#view-org *")
    for t in texts:
        loc = loc.filter(has_text=t)
    return loc.last


def both(*fs):
    def go(pg):
        for f in fs:
            f(pg)
    return go


def open_home(key, settle=1500):
    def go(pg):
        pg.goto(BASE + "/#intel/" + USERS[key][1], wait_until="commit", timeout=120000)
        pg.reload(wait_until="domcontentloaded", timeout=120000)
        pg.wait_for_selector("#view-org", state="visible", timeout=60000)
        try:
            pg.get_by_role("button", name="Decline").click(timeout=3500)
        except Exception:
            pass
        pg.mouse.move(700, 400)
        pg.wait_for_timeout(settle)
    return go


def help_guide(pg):
    click(pg, pg.locator("#view-org").get_by_role("button", name="Help").first, 1500)


def close_help(pg):
    pg.keyboard.press("Escape")
    pg.wait_for_timeout(600)


def dark(pg):
    pg.emulate_media(color_scheme="dark")
    pg.wait_for_timeout(1500)


def light(pg):
    pg.emulate_media(color_scheme="light")
    pg.wait_for_timeout(800)



def upload_syllabus(pg):
    real = ASSETS.parents[2] / ".agent" / "demo-videos" / "assets" / "course-plan.pdf"   # a real course plan, kept out of git
    inp = pg.locator("#view-org input[type=file]").first
    inp.wait_for(state="attached", timeout=90000)
    inp.set_input_files(str(real if real.exists() else ASSETS / "sample-syllabus.txt"), timeout=90000)
    pg.get_by_text("Review what we read").first.wait_for(state="visible", timeout=90000)   # the read result must be on screen
    pg.wait_for_timeout(1500)


def tryit(f):
    """Run an optional action; never fail the recording."""
    def go(pg):
        try:
            f(pg)
        except Exception as e:
            print("   (skipped optional action:", str(e)[:70] + ")")
    return go


def wait(ms):
    return lambda pg: pg.wait_for_timeout(ms)


def mobile_steps(key, tabs):
    """Short phone segment: open the drawer, switch tab, open filters, dark."""
    from engine import Step
    def drawer(pg, label):
        click(pg, pg.locator("#iaHdrBurger").first, 900)
        click(pg, pg.locator("#iaDrawer .ia-sitem", has_text=re.compile(rf"^\s*{re.escape(label)}\s*$")).first, 1500)
    return [
        Step("m-open", prep=open_home(key, 2500)),
        Step("m-home", say="On a phone the same workspace fits the screen. Tables stack into labelled rows, and nothing needs sideways scrolling.",
             cap="Phone layout", chapter="On a phone"),
        Step("m-menu", say="The menu is a drawer. Open it, and pick any section.", cap="Menu drawer", show=lambda pg: drawer(pg, tabs[0])),
        Step("m-filters", say="Filters open as a sheet from the top bar.", cap="Filter sheet",
             show=tryit(lambda pg: click(pg, pg.locator("#iaFiltBtn").first, 1500))),
    ]


def tail_steps(n, back_tab, limits, tabs=()):
    """Shared closing chapters: other tabs montage, collapse, help, dark mode, API/MCP, limits."""
    from engine import Step
    out = [Step("tools-roles", prep=tab("Role explorer"), chapter=f"{n}. Everything else you can do",
                say="Role explorer lists every live role behind any figure, with every tag, filterable and sortable. Each number can be traced to postings.", cap="Role explorer"),
           Step("tools-geo", prep=tab("Geography"), say="Geography shows where a market, an employer or a ticker is hiring, and which locations appeared or disappeared in the window.", cap="Geography"),
           Step("tools-visa", prep=tab("Visa & labour"),
                say="Visa and labour shows where employers state that they sponsor, state that they do not, or say nothing. Stated and inferred are never mixed.", cap="Visa and labour: stated only"),
           Step("tools-news", prep=tab("News"), say="News shows recent headlines for any ticker or employer, fetched at most every few hours and cached.", cap="News")]
    for label, text in tabs:
        out.append(Step("t-" + label[:6], prep=tab(label), say=text, cap=label))
    out += [
        Step("tools-settings", prep=tab("Settings"), say="Settings choose the page the workspace opens on, the window lengths, and which cards are shown. Everything follows your account on every device.", cap="Settings"),
        Step("collapse", prep=tab(back_tab), say="Every card collapses and expands, so a page can be as short as your meeting needs.", cap="Collapsible cards",
             show=both(btn("Collapse all"), wait(2200), btn("Expand all"))),
        Step("help", say="Every screen has a help guide that explains what it measures. Take the tour replays a short walkthrough.", cap="Built-in help and tour", show=tryit(help_guide)),
        Step("helpclose", prep=close_help),
        Step("dark", say="Dark mode follows your system.", cap="Dark mode", show=dark),
        Step("light", prep=light),
        Step("api", prep=tab("Data & API"), chapter=f"{n + 1}. The same data by API, datasets and Claude",
             say="Every view here is an A P I endpoint with the same parameters. Daily point-in-time Parquet panels load into pandas, polars, DuckDB or Snowflake, so a backtest never sees a figure that was revised later. "
                 "The same data is available inside Claude and ChatGPT through M C P.", cap="API, Parquet panels and MCP",
             cut="Every view is also an API endpoint, a dataset and an MCP tool.", cutcap="API, datasets, MCP"),
        Step("api2", say="The quick start shows curl, the Python client, the command line, and DuckDB. Your plan sets how much history each call returns.", cap="curl, Python, CLI, DuckDB",
             show=tryit(lambda pg: scroll(pg, 500))),
        Step("limits", chapter=f"{n + 2}. What is stated, what is inferred, what is not covered", say=limits, cap="Stated vs inferred, and the limits"),
    ]
    return out


def add_regions(pg, names):
    """Compare regions: type each place in the search box and take the first suggestion."""
    for n in names:
        box = pg.locator("#view-org input[placeholder*='country or city']:visible").first
        click(pg, box, 300)
        pg.keyboard.type(n, delay=60)
        pg.wait_for_timeout(1800)
        pg.keyboard.press("ArrowDown")
        pg.keyboard.press("Enter")
        pg.wait_for_timeout(1200)
        try:
            box.fill("")
        except Exception:
            pass


def cite_first(pg):
    """Press Cite on the first figure on screen; the dated citation goes to the clipboard."""
    click(pg, pg.locator("#view-org .ia-cite:visible").first, 1800)


def news(name):
    """Search the News tab: without a company the tab is an empty form."""
    def go(pg):
        box = pg.locator('#view-org input[placeholder^="Ticker"]:visible').first
        box.fill(name)
        box.press("Escape")                  # close the suggestion list over the results
        pg.locator("#view-org button:visible", has_text=re.compile(r"^\s*Show\s*$")).first.click()
        pg.locator("#view-org a[href^='http']:visible").first.wait_for(timeout=45000)
        pg.wait_for_timeout(800)
    return go
