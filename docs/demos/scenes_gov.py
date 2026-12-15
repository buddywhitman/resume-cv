"""Government: one chapter per role (docs/research/b2b-users/government.md): agency leadership, sector desks, facilitation, skills missions, workforce boards, planners, researchers."""
from acts import *
from engine import Step

STEPS = [
    Step("open", prep=open_home("gov")),
    Step("scorecard", chapter="1. For an agency's managing director: the talent pitch for one region", stories=("G3", "G5"),
         say="This is the government workspace in Employed. The questions it answers are the ones an investment agency asks. Which sectors are hiring in my region? How experienced is the hiring? And who is coming? "
             "Each chapter follows one role. We start with the managing director preparing a talent pitch. Open the region scorecard and choose a region, here India.",
         cap="Region scorecard", show=tryit(lambda pg: pick(pg, 0, "India")),
         cut="Which sectors are hiring in your region, and who is coming?", cutcap="Region scorecard"),
    Step("scorecard2", say="One page shows how much the region hires, how experienced that hiring is, the sectors and functions behind it, the main employers, and how much of it is foreign headquartered. "
         "Each card collapses when you need the page shorter.", cap="Size, experience, sectors, employers, foreign share",
         show=tryit(lambda pg: scroll(pg, 700, pause=30)), focus=None),
    Step("scorecard3", say="Foreign headquarters has two labels. Sourced means a company record says where it is headquartered. Inferred means we judged it from where its postings sit. "
         "The label is always shown, and the two are never mixed.", cap="Sourced vs inferred, always labelled", show=tryit(lambda pg: scroll(pg, 700, pause=30))),
    Step("cite", prep=tryit(lambda pg: (pg.mouse.wheel(0, -4000), pg.wait_for_timeout(600))), stories=("G5", "G11"),
         say="For a workforce board analyst writing the local plan, every figure has a Cite button. It copies the number as a sentence with its date, its source and a link to the method.",
         cap="Cite any figure", show=tryit(cite_first)),
    Step("compare", prep=both(tab("Compare regions"), tryit(lambda pg: add_regions(pg, ["Bengaluru", "New York", "London", "Singapore"])), tryit(lambda pg: click(pg, vis(pg, "Compare", exact=True), 8000))), chapter="2. For the sector desk and SEZ authorities: benchmark competing regions", stories=("G3", "G9"),
         say="For a sector desk or an S E Z authority, the next question is how the region compares. Compare regions sets two to six regions side by side. Here are Bengaluru, New York, London and Singapore. "
             "Bengaluru has about twenty-two thousand open roles, and sixty percent of them ask for experienced people. New York is at fifty-one percent, London forty-eight, Singapore forty-three.",
         cap="Bengaluru, New York, London, Singapore", focus=lambda pg: holder(pg, "Side by side", "Open roles", "Experienced share"), zoom=0,
         facts=["Bengaluru", "Experienced share", "60%"], cut="Compare your region with the ones you compete against.", cutcap="Compare regions"),
    Step("compare2", say="The foreign share depends on the label. Sourced, ninety-one percent in Bengaluru. Inferred, sixty percent. Both are shown, so you can see how much rests on judgement. "
         "Download the table as C S V for a briefing note.", cap="Foreign share: sourced and inferred", show=tryit(lambda pg: scroll(pg, 400))),
    Step("compare3", say="Below the table are weekly hiring lines for each city. They start in early October, the first week our daily panel read the market at scale. Earlier weeks were our coverage growing, so they are not drawn. "
         "Weeks in which a board was new to us are left out, so growth in coverage is not read as growth in hiring.", cap="Weekly first-seen roles",
         show=tryit(lambda pg: scroll(pg, 700, pause=30))),
    Step("fdi", prep=both(tab("Foreign employers"), tryit(lambda pg: pick(pg, 0, "India"))), chapter="3. For investment facilitation and embassy trade teams: who to call", stories=("G1", "G2", "G4"),
         say="For investment facilitation, or an embassy trade team, the question is who to call. Foreign employers shows three lists for a region. Foreign employers already hiring there. New entrants, first seen within ninety days. "
             "And prospects, employers hiring in peer regions or the same sector that have no roles in your region yet.",
         cap="Present, new, and prospects", focus=lambda pg: holder(pg, "Foreign employers here"), zoom=0),
    Step("fdi2", say="The first list ranks employers by roles in the region, with new roles in thirty days, sector, and headquarters, labelled sourced or inferred.",
         cap="Foreign employers already here", show=tryit(lambda pg: scroll(pg, 450))),
    Step("fdi3", say="Prospects are the outreach list. These employers hire in peer regions and not in yours. That is where an investment promotion team starts. Export it as C S V.",
         cap="Prospects: hiring elsewhere, not here", show=tryit(lambda pg: scroll(pg, 800, pause=30))),
    Step("cluster", prep=tab("Cluster planner"), chapter="4. For skills missions and zone planners: where the next cluster goes", stories=("G6", "G9"),
         say="For a skills mission director deciding where training centres go, the cluster planner ranks candidate regions for a sector or skill cluster. Choose countries or cities. Optionally add skills. "
             "Then weight what matters to you. Demand, growth, experienced talent, and room to grow, meaning less saturation.",
         cap="Cluster and SEZ planner", focus=lambda pg: holder(pg, "Candidates are", "Demand (open roles)"), zoom=0,
         cut="Rank regions for a sector cluster, with the weights shown.", cutcap="Cluster planner"),
    Step("cluster2", say="Every score is explained. Each bar shows how much a measure contributed. Measures are normalised across your candidates, so a score is a rank within the list, not an absolute rating. "
         "Change a weight and the ranking changes.", cap="Every score shows its parts", show=tryit(lambda pg: scroll(pg, 600, pause=30))),
    Step("forecast", prep=tab("Demand forecast"), chapter="5. For workforce boards: what next quarter looks like", stories=("G5", "G11"),
         say="A workforce board wants the near-term outlook. The demand forecast shows weekly newly seen roles for a country or city, and the next eight weeks. It is labelled a forecast, with an eighty percent interval.",
         cap="Forecast, labelled as a forecast", focus=lambda pg: holder(pg, "First-seen roles per week"), zoom=0,
         cut="Eight-week outlook, labelled as a forecast with its interval.", cutcap="Demand forecast"),
    Step("forecast2", say="The method is written on the page. Holt damped trend smoothing, with the interval taken from one-step residuals. "
         "It assumes the recent pattern continues. Read it as a trend extrapolation, not a prediction. The numbers behind the chart are in a table you can download.",
         cap="Method shown. Not a prediction.", show=tryit(lambda pg: scroll(pg, 500))),
    Step("tools-roles", prep=tab("Role explorer"), chapter="6. For labour departments, city planners and researchers", stories=("G7", "G8", "G10"),
         say="Role explorer lists the live roles behind any figure, so each number can be traced to postings.", cap="Role explorer"),
    Step("tools-geo", prep=tab("Geography"), say="For a city planner, geography shows where hiring concentrates, by country and city, so transport and housing plans can follow jobs.", cap="Geography for planners", stories=("G10",)),
    Step("tools-visa", prep=tab("Visa & labour"),
         say="For a labour department building a shortage case, visa and labour shows where employers state sponsorship. Stated is shown as stated, inferred is labelled. Our own sponsorship tagging changed on the ninth of December, so the line starts there rather than showing our change as a policy shift.", cap="Stated sponsorship, by country", stories=("G8",)),
    Step("tools-news", prep=both(tab("News"), news("Accenture")), say="News gathers hiring-related headlines.", cap="News"),
    Step("tools-settings", prep=tab("Settings"), say="Settings keep your home region and priority sectors, so the workspace opens where you left it.", cap="Settings"),
    Step("collapse", prep=tab("Region scorecard"), say="Every card collapses and expands, so a briefing page can be as short as you need.", cap="Collapsible cards",
         show=both(btn("Collapse all"), wait(2200), btn("Expand all"))),
    Step("help", say="Every screen has a help guide. Take the tour replays a short walkthrough.", cap="Built-in help and tour", show=tryit(help_guide)),
    Step("helpclose", prep=close_help),
    Step("dark", say="Dark mode follows your system.", cap="Dark mode", show=dark),
    Step("light", prep=light),
    Step("api", prep=tab("Data & API"), chapter="7. For policy researchers: API, datasets and Claude", stories=("G11", "G12"),
         say="Every view here is also an A P I endpoint with the same parameters. Daily Parquet panels load into pandas, polars or DuckDB. "
             "And the same data is available inside Claude and ChatGPT through M C P, so an analyst can ask for a regional brief in plain words.",
         cap="API, Parquet and MCP", cut="Every view is also an API endpoint and an MCP tool.", cutcap="API and MCP"),
    Step("limits", chapter="8. What is stated, what is inferred, what is not covered",
         say="Four honest limits. Headquarters is sourced or inferred, and always labelled. Forecasts are labelled forecasts, with their interval and method. "
             "The daily panel is about eighty days deep, so trends are short. And coverage differs by country. Employers are read from their own career pages, "
             "so a region where fewer employers publish openly will look smaller than it is.",
         cap="Sourced vs inferred, forecast, history, coverage"),
]

SCENE = dict(
    desktop=STEPS, mobile=mobile_steps("gov", ["Compare regions"]),
    meta=dict(title="Government", lines=["Which sectors are hiring in your region,", "and who is coming next?"],
              hook="Most regional plans start from last year's survey. Which sectors are hiring in your region today, and who is coming next?",
              cut_hook="Which sectors are hiring in your region, and who is coming next?",
              cta="Open your region, compare it with the ones you compete against, and export an outreach list. Ask for a demo seat at jobs dot g u a q a i dot me.",
              cut_cta="Open your region. Export the outreach list. jobs dot g u a q a i dot me.",
              cta_lines=["Open your region.", "Export the outreach list."], cta_cap="jobs.guaqai.me"))
