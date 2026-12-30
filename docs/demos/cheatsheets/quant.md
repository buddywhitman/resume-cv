---
type: note
title: "quant"
---

# Live demo cheat sheet: Public markets

**Open with:** Hiring is a slow signal on what companies plan to do.

**Time:** about 12 minutes live. Seat: the demo seat for this audience (staff can open it with `.agent/e2e-open.py quant`).

## Click path
1. Overview: read the coverage line FIRST, then the same-store index. 90 s.
2. Analyse a ticker they hold. 60 s.
3. Compare: two or three peers, index mode, then the 'hiring before earnings' card. 2 min.
4. Movers: group by ticker; point out a flagged board artefact and the include-coverage-changes switch. 90 s.
5. Skills & vendors and Sectors: sourced vs inferred classification. 90 s.
6. Data & API: point-in-time Parquet panels for backtests. 60 s.

## Likely questions, honest answers
- 'Is this a trading signal?' Hiring moves over weeks, not hours.
- 'India coverage?' Thinner than the US; fewer Indian employers publish on boards we can read. State the live counts from the overview.
- 'Revisions?' Panels are point in time, so backtests do not see later revisions.

## Ask them for
A basket of tickers and the horizon (weeks) they care about.

## Say plainly (every time)
- Figures come from live postings on employers' own career pages. Stated and sourced are labelled; anything inferred says so.
- The daily panel is about eighty days deep. Trends are short; do not promise more.
- Demo seat only. Never show a customer's data or name another customer.

## Close
Ask for one real input (below), run it live, offer a demo seat and the API/MCP path (Data & API tab).
