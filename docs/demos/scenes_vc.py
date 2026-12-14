"""Private markets (VC, PE, angels): portfolio board, peers, deal screener, thesis map, threat radar."""
from acts import *
from engine import Step

PORTFOLIO = "Databricks, Snowflake, Canva, Notion, Ramp"


def paste_portfolio(pg):
    click(pg, pg.locator("#view-org summary", has_text="Paste or upload").first, 800)
    ta = pg.locator("#view-org textarea:visible").first
    click(pg, ta, 300)
    pg.keyboard.type(PORTFOLIO, delay=35)
    pg.wait_for_timeout(500)
    click(pg, vis(pg, "Match these names"), 3000)


def add_keywords(pg):
    box = pg.locator("#view-org input[placeholder*='vector']:visible").first
    for kw in ("vector database", "llm inference"):
        click(pg, box, 300)
        pg.keyboard.type(kw, delay=50)
        pg.keyboard.press("Enter")
        pg.wait_for_timeout(700)
    pg.keyboard.press("Escape")
    pg.wait_for_timeout(500)


STEPS = [
    Step("open", prep=open_home("vc")),
    Step("portfolio", chapter="1. For partners and LPs: what changed at the portfolio", stories=("P3", "P5", "P11"),
         say="This is the private markets workspace in Employed. The question it answers is one a partner asks every week. How is each portfolio company hiring, compared with its competitors? "
             "Each chapter follows one role, starting with the partner preparing for a board meeting. Open the portfolio board. Paste or upload a list of names. Large or small, private or listed.",
         cap="Portfolio board", show=tryit(paste_portfolio),
         cut="How is each portfolio company hiring, against its competitors?", cutcap="Portfolio board"),
    Step("portfolio2", say="Each name is matched to the employers we read, and you see how it was matched. Names we do not read yet can be requested, so a gap becomes a ticket, not a silent blank. "
         "Then each company shows how it is hiring against its peers, what it asks for, and who competes for its talent. A platform head sees which functions each company is hiring, and an L P can monitor a fund the same way. Where a growth window reaches back before the daily panel was complete, the tile says so instead of showing a number.",
         cap="Matched, requested, benchmarked", show=tryit(lambda pg: scroll(pg, 600, pause=30))),
    Step("portfolio3", say="Switch to table view for a dense board, or download everything as C S V for the next partner meeting.", cap="Table view and CSV export",
         show=tryit(lambda pg: click(pg, vis(pg, "Table view"), 2500))),
    Step("peers", prep=tab("Peer benchmark"), chapter="2. For diligence and operating partners: one company against its peers", stories=("P4", "P7", "P8"),
         say="For a deal team in diligence, or an operating partner setting hiring targets, peer benchmark sets one company against its peers on size, momentum, seniority and focus. Peers are suggested from who competes for the same talent and sector, and you can edit the list. "
             "Pick a company from the portfolio, or type any employer name.", cap="One company against its peers",
         show=tryit(lambda pg: (type_in(pg, "#view-org input[type=text]:visible", "Databricks"), pg.keyboard.press("Enter"), click(pg, vis(pg, "Benchmark"), 8000))),
         cut="Benchmark any company against its real talent competitors.", cutcap="Peer benchmark"),
    Step("screener", prep=tab("Deal screener"), chapter="3. For associates: source deals before the round", stories=("P1",),
         say="For an associate, the deal screener ranks companies without a listing by same-store hiring momentum. Hiring accelerates before a raise, so this is a sourcing list. "
             "Show only companies with no listing on record, or those with funding on record. Set a minimum of open roles. Rank by thirty day growth, open roles, or new roles.",
         cap="Private companies ranked by hiring momentum",
         cut="Find private companies that are suddenly hiring.", cutcap="Deal screener"),
    Step("screener2", say="Each row shows stage, sector, function focus and size where we have them. Add a promising company to your portfolio board, or to a watch list, in one click. "
         "Funding fields are shown only where a record exists. Empty means unknown.", cap="Stage, sector, function focus",
         show=tryit(lambda pg: (click(pg, vis(pg, "Funding on record"), 4000), scroll(pg, 400)))),
    Step("thesis", prep=tab("Thesis map"), chapter="4. For associates: map a thesis", stories=("P2",),
         say="The thesis memo needs the leaders on a theme. The thesis map starts from it. Enter the skills or technologies it is about, for example vector database and L L M inference. "
             "Companies are plotted by how many roles they have on the theme, and what share of their hiring it is. The top right are the companies betting hardest.",
         cap="Thesis map", show=tryit(add_keywords),
         cut="Map a thesis: who is betting hardest on a technology?", cutcap="Thesis map"),
    Step("thesis2", say="Press Map it. Browse skills by category if you need ideas, and save the keywords as your thesis, so the radar can reuse them.",
         cap="Scale against focus", show=tryit(lambda pg: (click(pg, vis(pg, "Map it"), 12000), scroll(pg, 500), pg.wait_for_timeout(1500), pg.mouse.wheel(0, -2000), click(pg, vis(pg, "Save as my thesis"), 1500)))),
    Step("radar", prep=tab("Threat radar"), chapter="5. For corporate development, platform and credit: watch for threats", stories=("P6", "P9", "P10"),
         say="For corporate development watching entrants, or a venture-debt analyst watching for freezes, the threat radar uses your thesis keywords and portfolio. It shows who is newly hiring for your core technology, which employers are shrinking, and which competitors overlap your portfolio's skills. "
             "A new entrant is a company whose first matching role appeared in the last thirty days. Shrinking means same-store roles fell by thirty percent or more on a base of at least twenty.",
         cap="Entrants, contraction, overlap", show=tryit(lambda pg: click(pg, vis(pg, "Scan"), 10000)),
         cut="Who just started hiring for your core technology?", cutcap="Threat radar"),
] + tail_steps(6, "Portfolio board",
    "Four honest limits. First, a company is only as visible as its careers page. Names we do not read yet are flagged and can be requested. "
    "Second, funding stage and size appear only where a record exists. Third, the daily panel is about eighty days deep, so momentum is a short view. "
    "And fourth, hiring is a signal about intent. It is not a valuation, and it is not advice.")

SCENE = dict(
    desktop=STEPS, mobile=mobile_steps("vc", ["Portfolio board"]),
    meta=dict(title="Private markets", lines=["See what your portfolio, and its", "competitors, are hiring for."],
              hook="Your portfolio companies, a competitor and a breakout all show up first in hiring. But most funds only learn it at the next board meeting.",
              cut_hook="See hiring across your portfolio and its competitors.",
              cta="Paste your portfolio, set your thesis, and let the radar watch it. Ask for a demo seat at jobs dot g u a q a i dot me.",
              cut_cta="Paste your portfolio. Set your thesis. jobs dot g u a q a i dot me.",
              cta_lines=["Paste your portfolio.", "Set your thesis."], cta_cap="jobs.guaqai.me"))
