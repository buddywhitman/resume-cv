# Public markets: narration script

Hook: Earnings tell you what a company did. Hiring tells you what it plans to do, weeks earlier. But only if the data is honest about what it covers.


## 1. Is hiring speeding up or slowing down?

This is the public markets workspace in Employed. Hiring data moves over weeks, not hours. So this is not a trading tick. It is a slow signal about what companies plan to do. The overview starts with the honest part. A line states how many employers were observed today, and what share of career boards read cleanly. Days below your threshold are interpolated, not measured.

The same-store hiring index is the core measure. Each day's change is measured only over employers read on both days, then chained, starting at one hundred. Adding new employers to the index never shows up as hiring. Dashed lines mark days when our own tagging changed. Pick a function, a country, a city, a seniority or a skill, and the index follows.

Countries that moved most this week, and roles posted per week by the employer's own posted date, whole weeks only. The current week is marked as still in progress. India is among the movers, and is shown with the same rules as the United States.

Vendor share of wallet counts employers that use any product in a category, such as data platforms. It is a competitive number, not a customer size. Market structure and technologies employers hire for follow, counted in distinct employers.


## 2. One company, one question

For one company, type a ticker or name and press Analyse. The company view applies the same same-store rule to its own postings, so you see its hiring path, where it hires, and what it asks for.


## 3. Build a watchlist

Watchlists hold your tickers and employers with their same-store change. Add names by ticker. Click a row to compare. If the list is empty, it offers the tickers with the most open roles to start from.


## 4. Compare peers and hiring before earnings

Compare puts up to eight tickers or employers on one axis. Index mode rebases each to one hundred at the start of the window, so a four hundred role employer and a forty thousand role employer compare on growth, not size. Choose a window from fourteen to one hundred eighty days.

Below the chart, a mix table shows where each company hires now. A posting lifecycle card shows how long postings stayed open, how often a closed role reappears within thirty days, and how old today's open roles are. Another card lines up hiring before earnings dates.


## 5. Find the movers

Movers shows the largest same-store changes between two daily snapshots. Group by employer, ticker, sector, industry, market cap band, employee band, or funding stage. Choose one day up to thirty days.

Moves that come from a careers board we added or repaired are left out unless you ask for them. Where one slips through, the row says so, for example a board that is failing. That is why the page offers an include coverage changes switch, and why you should read it.


## 6. Sector and industry hiring

Sectors groups every employer we can classify by sector or industry, with same-store change. Listed issuers carry the sector from their index constituent list. Other employers get one only when the name or role mix makes it plain, and those are counted separately as inferred. A switch limits the page to sourced classifications.


## 7. Skills and vendors

Skills and vendors shows which skills and vendors employers ask for more, or less, often. Every figure is a share of all skill mentions on the same employers on both days, so a re-read that adds mentions everywhere cancels out. Vendor share is share of hiring demand inside a category, not share of revenue.

Emerging, declining, and new this window. The skill explorer plots up to eight skills over time, and vendor share compares products in a category.


## 8. Everything else you can do

Role explorer lists every live role behind any figure, with every tag, filterable and sortable. Each number can be traced to postings.

Geography shows where a market, an employer or a ticker is hiring, and which locations appeared or disappeared in the window.

Visa and labour shows where employers state that they sponsor, state that they do not, or say nothing. Stated and inferred are never mixed.

News shows recent headlines for any ticker or employer, fetched at most every few hours and cached.

Settings choose the page the workspace opens on, the window lengths, and which cards are shown. Everything follows your account on every device.

Every card collapses and expands, so a page can be as short as your meeting needs.

Every screen has a help guide that explains what it measures. Take the tour replays a short walkthrough.

Dark mode follows your system.


## 9. The same data by API, datasets and Claude

Every view here is an A P I endpoint with the same parameters. Daily point-in-time Parquet panels load into pandas, polars, DuckDB or Snowflake, so a backtest never sees a figure that was revised later. The same data is available inside Claude and ChatGPT through M C P.

The quick start shows curl, the Python client, the command line, and DuckDB. Your plan sets how much history each call returns.


## 10. What is stated, what is inferred, what is not covered

Five honest limits. First, hiring moves over weeks. It is not intraday, and it is not a forecast of earnings. Second, the daily panel is about eighty days deep, so trends are short. Third, coverage is a share of employer boards, and the overview states it. Fourth, Indian coverage is thinner than United States coverage. India shows about fifty thousand live postings against about two hundred fifty thousand in the United States, because fewer Indian employers publish on boards we can read. Fifth, sectors, headquarters and visa are shown as stated or sourced, and anything inferred is labelled. This is data, not investment advice.


## On a phone

On a phone the same workspace fits the screen. Tables stack into labelled rows, and nothing needs sideways scrolling.

The menu is a drawer. Open it, and pick any section.

Filters open as a sheet from the top bar.


## Closing

Open the overview, add your tickers, and read the coverage line first. Ask for a demo seat at jobs dot g u a q a i dot me.
