"""Government (investment promotion, SEZ, state departments): regions, foreign employers, clusters, forecast."""
from acts import *
from engine import Step

STEPS = [
    Step("open", prep=open_home("gov")),
    Step("scorecard", chapter="1. Read one region",
         say="This is the government workspace in Employed. The questions it answers are the ones an investment agency asks. Which sectors are hiring in my region? How experienced is the hiring? And who is coming? "
             "Start with the region scorecard. Choose a region, and here that is India.",
         cap="Region scorecard", show=tryit(lambda pg: pick(pg, 0, "India")),
         cut="Which sectors are hiring in your region, and who is coming?", cutcap="Region scorecard"),
    Step("scorecard2", say="One page shows how much the region hires, how experienced that hiring is, the sectors and functions behind it, the main employers, and how much of it is foreign headquartered. "
         "Each card collapses when you need the page shorter.", cap="Size, experience, sectors, employers, foreign share",
         show=tryit(lambda pg: scroll(pg, 700, pause=30)), focus=None),
    Step("scorecard3", say="Foreign headquarters has two labels. Sourced means a company record says where it is headquartered. Inferred means we judged it from where its postings sit. "
         "The label is always shown, and the two are never mixed.", cap="Sourced vs inferred, always labelled", show=tryit(lambda pg: scroll(pg, 700, pause=30))),
    Step("compare", prep=both(tab("Compare regions"), tryit(lambda pg: add_regions(pg, ["Bengaluru", "New York", "London", "Singapore"])), tryit(lambda pg: click(pg, vis(pg, "Compare", exact=True), 8000))), chapter="2. Benchmark against competing regions",
         say="Now the benchmark. Compare regions sets two to six regions side by side. Here are Bengaluru, New York, London and Singapore. "
             "Bengaluru has about twenty thousand open roles, and sixty-one percent of them ask for experienced people. New York is at fifty-one percent, London forty-eight, Singapore forty-three.",
         cap="Bengaluru, New York, London, Singapore", focus=lambda pg: holder(pg, "Side by side", "Open roles", "Experienced share"), zoom=0,
         facts=["Bengaluru", "Experienced share", "61%"], cut="Compare your region with the ones you compete against.", cutcap="Compare regions"),
    Step("compare2", say="The foreign share depends on the label. Sourced, ninety-two percent in Bengaluru. Inferred, sixty-three percent. Both are shown, so you can see how much rests on judgement. "
         "Download the table as C S V for a briefing note.", cap="Foreign share: sourced and inferred", show=tryit(lambda pg: scroll(pg, 400))),
    Step("compare3", say="Below the table are weekly hiring lines for each city. They start on the third of August, when all four cities were being read at scale. "
         "Weeks in which a board was new to us are left out, so growth in coverage is not read as growth in hiring.", cap="Weekly first-seen roles",
         show=tryit(lambda pg: scroll(pg, 700, pause=30))),
    Step("fdi", prep=both(tab("Foreign employers"), tryit(lambda pg: pick(pg, 0, "India"))), chapter="3. Build an outreach list of foreign employers",
         say="Next, who should the agency call? Foreign employers shows three lists for a region. Foreign employers already hiring there. New entrants, first seen within ninety days. "
             "And prospects, employers hiring in peer regions or the same sector that have no roles in your region yet.",
         cap="Present, new, and prospects", focus=lambda pg: holder(pg, "Foreign employers here"), zoom=0),
    Step("fdi2", say="The first list ranks employers by roles in the region, with new roles in thirty days, sector, and headquarters, labelled sourced or inferred.",
         cap="Foreign employers already here", show=tryit(lambda pg: scroll(pg, 450))),
    Step("fdi3", say="Prospects are the outreach list. These employers hire in peer regions and not in yours. That is where an investment promotion team starts. Export it as C S V.",
         cap="Prospects: hiring elsewhere, not here", show=tryit(lambda pg: scroll(pg, 800, pause=30))),
    Step("cluster", prep=tab("Cluster planner"), chapter="4. Where should the next cluster or SEZ go?",
         say="The cluster planner ranks candidate regions for a sector or skill cluster. Choose countries or cities. Optionally add skills. "
             "Then weight what matters to you. Demand, growth, experienced talent, and room to grow, meaning less saturation.",
         cap="Cluster and SEZ planner", focus=lambda pg: holder(pg, "Candidates are", "Demand (open roles)"), zoom=0,
         cut="Rank regions for a sector cluster, with the weights shown.", cutcap="Cluster planner"),
    Step("cluster2", say="Every score is explained. Each bar shows how much a measure contributed. Measures are normalised across your candidates, so a score is a rank within the list, not an absolute rating. "
         "Change a weight and the ranking changes.", cap="Every score shows its parts", show=tryit(lambda pg: scroll(pg, 600, pause=30))),
    Step("forecast", prep=tab("Demand forecast"), chapter="5. What will demand look like next quarter?",
         say="The demand forecast shows weekly newly seen roles for a country or city, and the next eight weeks. It is labelled a forecast, with an eighty percent interval.",
         cap="Forecast, labelled as a forecast", focus=lambda pg: holder(pg, "First-seen roles per week"), zoom=0,
         cut="Eight-week outlook, labelled as a forecast with its interval.", cutcap="Demand forecast"),
    Step("forecast2", say="The method is written on the page. Holt damped trend smoothing, with the interval taken from one-step residuals. "
         "It assumes the recent pattern continues. Read it as a trend extrapolation, not a prediction. The numbers behind the chart are in a table you can download.",
         cap="Method shown. Not a prediction.", show=tryit(lambda pg: scroll(pg, 500))),
    Step("tools-roles", prep=tab("Role explorer"), chapter="6. Everything else you can do",
         say="Role explorer lists the live roles behind any figure, so each number can be traced to postings.", cap="Role explorer"),
    Step("tools-geo", prep=tab("Geography"), say="Geography shows where roles are, by country and city.", cap="Geography"),
    Step("tools-visa", prep=tab("Visa & labour"),
         say="Visa and labour shows where employers state sponsorship. Stated is shown as stated. Anything inferred is labelled inferred.", cap="Visa and labour"),
    Step("tools-news", prep=tab("News"), say="News gathers hiring-related headlines.", cap="News"),
    Step("tools-settings", prep=tab("Settings"), say="Settings keep your home region and priority sectors, so the workspace opens where you left it.", cap="Settings"),
    Step("collapse", prep=tab("Region scorecard"), say="Every card collapses and expands, so a briefing page can be as short as you need.", cap="Collapsible cards",
         show=both(btn("Collapse all"), wait(2200), btn("Expand all"))),
    Step("help", say="Every screen has a help guide. Take the tour replays a short walkthrough.", cap="Built-in help and tour", show=tryit(help_guide)),
    Step("helpclose", prep=close_help),
    Step("dark", say="Dark mode follows your system.", cap="Dark mode", show=dark),
    Step("light", prep=light),
    Step("api", prep=tab("Data & API"), chapter="7. The same data by API, datasets and Claude",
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
