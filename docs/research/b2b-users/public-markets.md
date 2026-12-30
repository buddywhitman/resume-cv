---
type: note
title: "public markets"
---

# Public markets: funds, research, quants, compliance

Sources: knowledge base (wealth and trading: equity research analysts and PMS fund managers use it; Head of Research or CIO decides; CIO or COO signs; compliance asks where every source comes from; "three months of history is too short to test"), alternative-data due diligence guidance (compliance.md: explain every source, scraping draws extra scrutiny, MNPI). Neudata via Business Insider: funds spent about $2.8 billion on alternative data in 2025, web-scraped data about 15% of it. Story ids M1 onward.

Rule: every market view says how many employers were observed and what share of boards was read cleanly that day. Same-store measures exclude boards new to the panel.

## The roles

| Role | Judged on | Pain | Wants first |
| --- | --- | --- | --- |
| Fundamental analyst (long/short, long-only) | Calls that beat consensus | Guidance and channel checks lag | Hiring before earnings for names they cover |
| Sector PM | Sector returns | Rotations seen late | Sector hiring index, movers |
| Quant researcher | Signals that survive backtests | Short history, survivorship, look-ahead | Point-in-time panels, IC and event studies |
| Data strategist (alt-data sourcing) | Datasets adopted | Vetting cost | Coverage, provenance, DDQ answers |
| Compliance | No MNPI, documented diligence | Scraped data risk | Provenance page, robots policy, no logins |
| Sell-side analyst | Notes that get read | Differentiation | Charts for notes |
| Credit analyst | Avoiding defaults | Distress signals late | Freezes and cuts |
| Corporate IR and strategy | Peer positioning | Competitors' plans opaque | Peer hiring compare |
| ESG and stewardship | Engagement outcomes | Offshoring and layoffs disclosed late | Location and function shifts |
| Indian PMS and wealth research | Returns vs benchmark | Thin Nifty coverage elsewhere | NSE issuer coverage, rupee view |

| Id | Story | Done when |
| --- | --- | --- |
| M1 | As a fundamental analyst, I want my watchlist's hiring change this week, so that I know which names to dig into. | Overview opens on watchlist movers, then the market index. |
| M2 | As an analyst, I want one company's hiring mix, lifecycle and hiring before earnings, so that the model's opex and growth assumptions are tested. | Company analysis with earnings-window card. |
| M3 | As a sector PM, I want sectors' same-store indices and the largest movers, so that rotation calls start early. | Sectors and Movers. |
| M4 | As a quant, I want point-in-time daily panels with coverage flags, plus information coefficient and event-study results, so that I can judge the signal myself. | Data and API panels; signals page with IC and event study. |
| M5 | As a data strategist, I want coverage of my universe (which tickers matched, how many boards), so that the trial is scoped honestly. | Coverage line and ticker coverage table. |
| M6 | As compliance, I want a provenance and DDQ pack, so that onboarding passes. | Methods and provenance page; DDQ answers document. |
| M7 | As a credit analyst, I want alerts on hiring freezes at issuers, so that reviews start before ratings move. | Watchlist alerts on decline. |
| M8 | As corporate IR, I want our company compared with peers on hiring, so that the board sees positioning. | Compare peers. |
| M9 | As ESG, I want shifts in where and what companies hire (offshoring, function cuts), so that engagement has evidence. | Geography and mix shift for a company. |
| M10 | As a vendor-share analyst, I want technology vendors' share of employer demand, so that software coverage has a demand read. | Skills and vendors: vendor share. |

## How they buy

Analyst trial, Head of Research, then compliance review on sources. Honest position from the knowledge base: design partner now, signal vendor once 18 to 24 months of history exist.

## Flows

| Flow | Role | Screens | Stories |
| --- | --- | --- | --- |
| Morning check | Analyst | Overview (watchlist movers) → Company | M1, M2 |
| Rotation | PM | Sectors → Movers | M3 |
| Signal test | Quant | Data and API → signals | M4 |
| Trial scoping | Data strategist | Coverage → Watchlist | M5 |
| Onboarding | Compliance | Provenance page | M6 |
| Peer positioning | IR | Compare | M8 |

## Gaps

| Need | Today | Build |
| --- | --- | --- |
| Watchlist first (M1) | Market index first | Watchlist movers card on top when a watchlist exists |
| Provenance pack (M6) | docs/compliance audits with open gaps (robots and UA claims not fully backed) | Close the gaps first, then publish; never claim more than the code does |
| Earnings-window card (M2) | "Hiring before earnings reports" card exists | Keep; put it in the company flow |
