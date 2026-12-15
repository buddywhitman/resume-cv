"""Public markets (funds, quant, research): same-store hiring index, tickers, movers, sectors, skills, datasets."""
from acts import *
from engine import Step


def add_tickers(pg):
    box = pg.locator("#view-org input[placeholder*='ticker']:visible").first
    for t in ("NVDA", "AMD", "INTC"):
        click(pg, box, 300)
        pg.keyboard.type(t, delay=60)
        pg.wait_for_timeout(1500)
        pg.keyboard.press("Enter")
        pg.wait_for_timeout(1500)


STEPS = [
    Step("open", prep=open_home("quant")),
    Step("overview", chapter="1. For data strategists and PMs: is hiring speeding up or slowing down?", stories=("M3", "M5"),
         say="This is the public markets workspace in Employed. Hiring data moves over weeks, not hours. So this is not a trading tick. It is a slow signal about what companies plan to do. "
             "Each chapter follows one role. A data strategist scoping a trial starts with the honest part. A line states how many employers were observed today, and what share of career boards read cleanly. Days below your threshold are interpolated, not measured.",
         cap="A slow signal, with its coverage stated", focus=lambda pg: holder(pg, "Panel coverage"), zoom=0,
         cut="Hiring moves over weeks, not hours. A slow signal on what companies plan.", cutcap="A slow signal, honestly stated",
         facts=["Panel coverage"]),
    Step("index", say="The same-store hiring index is the core measure. Each day's change is measured only over employers read on both days, then chained, starting at one hundred. "
         "Adding new employers to the index never shows up as hiring. Dashed lines mark days when our own tagging changed. Pick a function, a country, a city, a seniority or a skill, and the index follows.",
         cap="Same-store index: coverage growth is not hiring", focus=lambda pg: holder(pg, "Same-store hiring index"), zoom=0),
    Step("movers-ov", say="Countries that moved most this week, and roles posted per week by the employer's own posted date, whole weeks only. "
         "The current week is marked as still in progress. India is among the movers, and is shown with the same rules as the United States.",
         cap="Country movers, weekly postings", show=tryit(lambda pg: scroll(pg, 600, pause=30))),
    Step("vendors", say="Vendor share of wallet counts employers that use any product in a category, such as data platforms. It is a competitive number, not a customer size. Market structure and technologies employers hire for follow, counted in distinct employers.",
         cap="Vendor share, market structure, technologies", show=tryit(lambda pg: scroll(pg, 900, pause=30))),
    Step("company", prep=tryit(lambda pg: (pg.mouse.wheel(0, -3000), pg.wait_for_timeout(800))), chapter="2. For a fundamental analyst: one company before earnings", stories=("M2",),
         say="For a fundamental analyst, type a ticker or name and press Analyse. The company view applies the same same-store rule to its own postings, so you see its hiring path, where it hires, and what it asks for.",
         cap="Analyse a ticker or employer",
         show=tryit(lambda pg: (type_in(pg, "input[placeholder*=NVIDIA]:visible", "NVIDIA"), click(pg, vis(pg, "Analyse"), 10000), scroll(pg, 500, pause=30)))),
    Step("watchlist", prep=tab("Watchlist"), chapter="3. For analysts and credit: a watchlist", stories=("M1", "M7"),
         say="An analyst, or a credit analyst watching issuers for freezes, keeps a watchlist. Watchlists hold your tickers and employers with their same-store change. Add names by ticker. Click a row to compare. If the list is empty, it offers the tickers with the most open roles to start from.",
         cap="Watchlists", show=tryit(add_tickers)),
    Step("compare", prep=tab("Compare"), chapter="4. For analysts and corporate IR: peers and hiring before earnings", stories=("M2", "M8"),
         say="For an analyst, or corporate I R showing the board where the company stands, compare puts up to eight tickers or employers on one axis. Index mode rebases each to one hundred at the start of the window, so a four hundred role employer and a forty thousand role employer compare on growth, not size. "
             "Choose a window from fourteen to one hundred eighty days.", cap="Peers on one axis",
         cut="Compare peers on growth, not size.", cutcap="Peer comparison"),
    Step("compare2", say="Below the chart, a mix table shows where each company hires now. A posting lifecycle card shows how long postings stayed open, how often a closed role reappears within thirty days, and how old today's open roles are. "
         "Another card lines up hiring before earnings dates.", cap="Mix, posting lifecycle, hiring before earnings",
         show=tryit(lambda pg: scroll(pg, 800, pause=30))),
    Step("movers", prep=tab("Movers"), chapter="5. For sector PMs and ESG: find the movers", stories=("M3", "M9"),
         say="For a sector P M, movers shows the largest same-store changes between two daily snapshots. Group by employer, ticker, sector, industry, market cap band, employee band, or funding stage. Choose one day up to thirty days.",
         cap="Largest same-store changes", cut="See who is suddenly hiring more or less.", cutcap="Movers"),
    Step("movers2", say="Moves that come from a careers board we added or repaired are left out unless you ask for them. Where one slips through, the row says so, for example a board that is failing. That is why the page offers an include coverage changes switch, and why you should read it.",
         cap="Coverage artefacts are flagged", show=tryit(lambda pg: scroll(pg, 500))),
    Step("sectors", prep=tab("Sectors"), chapter="6. For sector PMs: sector and industry hiring", stories=("M3",),
         say="Sectors groups every employer we can classify by sector or industry, with same-store change. Listed issuers carry the sector from their index constituent list. "
             "Other employers get one only when the name or role mix makes it plain, and those are counted separately as inferred. A switch limits the page to sourced classifications.",
         cap="Sourced vs inferred sectors"),
    Step("skills", prep=tab("Skills & vendors"), chapter="7. For vendor-share analysts: skills and vendors", stories=("M10",),
         say="For a vendor-share analyst, skills and vendors shows which skills and vendors employers ask for more, or less, often. Every figure is a share of all skill mentions on the same employers on both days, so a re-read that adds mentions everywhere cancels out. "
             "Vendor share is share of hiring demand inside a category, not share of revenue.", cap="Emerging, declining, new skills",
         cut="Which tools employers ask for more, or less.", cutcap="Skills and vendors"),
    Step("skills2", say="Emerging, declining, and new this window. The skill explorer plots up to eight skills over time, and vendor share compares products in a category.",
         cap="Skill explorer, vendor share", show=tryit(lambda pg: scroll(pg, 800, pause=30))),
] + tail_steps(8, "Compare",
    "Five honest limits. First, hiring moves over weeks. It is not intraday, and it is not a forecast of earnings. "
    "Second, the daily panel is about eighty days deep, so trends are short. "
    "Third, coverage is a share of employer boards, and the overview states it. "
    "Fourth, Indian coverage is thinner than United States coverage. India shows about forty-five thousand live postings against about two hundred fifty thousand in the United States, because fewer Indian employers publish on boards we can read. "
    "Fifth, sectors, headquarters and visa are shown as stated or sourced, and anything inferred is labelled. This is data, not investment advice.")

SCENE = dict(
    desktop=STEPS, mobile=mobile_steps("quant", ["Compare"]),
    meta=dict(title="Public markets", lines=["A slow, honest signal on what", "companies plan to do."],
              hook="Earnings tell you what a company did. Hiring tells you what it plans to do, weeks earlier. But only if the data is honest about what it covers.",
              cut_hook="Hiring is a slow signal on what companies plan to do.",
              cta="Open the overview, add your tickers, and read the coverage line first. Ask for a demo seat at jobs dot g u a q a i dot me.",
              cut_cta="Add your tickers. Read the coverage line first. jobs dot g u a q a i dot me.",
              cta_lines=["Add your tickers.", "Read the coverage line first."], cta_cap="jobs.guaqai.me"))
