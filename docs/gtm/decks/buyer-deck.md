---
type: note
title: "buyer deck"
---

> Part of the GTM pack, issue #227. Index: [README](../README.md). Legend and rules there.

# Buyer deck: hiring intelligence for investment teams (13 slides + appendix)

Audience: systematic and fundamental funds, PE and growth diligence teams, research data
buyers. Length: 20 minutes plus questions. One idea per slide. Every number is `[LEDGER]`.

---

## 1. Title
**Employed by Guaq AI: point-in-time hiring data that tells you when it can't be trusted.**
Sub-line: Live job postings read from employers' own applicant-tracking systems, same-store
indices, reviewed ticker mapping, delivered daily.
`[FOUNDER: presenter name, title, contact]`

*Notes*: open with the trust angle, not the size. Buyers have seen big numbers.

## 2. The problem
- Hiring leads revenue and costs: roles opened before they show in results.
- Existing series mix employer boards with aggregators, repeat postings and our own coverage
  changes, so a "hiring surge" is often a vendor adding a source.
- Buyers cannot tell which points to trust, so they discount the whole series.

*Notes*: ask which vendors they use and what they distrust. Do not name competitors unprompted.

## 3. What we do
- Read postings from the employer's own careers board, verified to answer before it is kept.
- Build a daily panel per company: function, seniority, country, city, skills, stated visa.
- Publish **same-store** indices: only employers observed on both days move a series.
- Map to tickers by reviewed identification, never by name similarity.
- Flag what is not hiring: coverage steps, new boards, tagging changes.

## 4. Scale today `[LEDGER]`
| | |
|---|---|
| Live postings | 753,788 |
| Careers boards with live postings | 14,129 |
| Distinct tickers mapped | 699 (54.3% of live postings) |
| Location scopes | 176 |
| Panel | 86 days since 2026-09-06 |
| Bulk Parquet | six datasets, about 244.5 MB, 25.3M breakdown rows |
(Counts: [metrics-ledger-2026-12-09.md](../metrics-ledger-2026-12-09.md); datasets, skills and size bands: [metrics-ledger-2026-11-15.md](../metrics-ledger-2026-11-15.md) (skills, datasets, size bands).)

*Notes*: say the panel depth out loud on this slide. Hiding it costs the deal later.
`[STATUS: access to SmartRecruiters-sourced postings is under negotiation; they are excluded from any figure quoted as institutional coverage.]`

## 5. Why you can trust a point
Show the worked example of one ticker's chart with its flags:
- a coverage step (our reader gained part of a board) is left out of the chain and marked;
- a new careers board is left out on its first day;
- a tagging regime break (mentions per role jumped when full descriptions were read) restarts
  the skill index from that day.
*Notes*: use NVDA, 2026-09-23 to 09-27, as the case: a drop from about 4,000 to about 2,000
open roles that was a read change, caught by the coverage-step rule. Pull the chart at send time.

## 6. Point-in-time and restatements
- Every row has `asof_ts` (the day described) and `knowledge_ts` (when we computed it).
- Backfilled rows carry `backfilled: true`; we never back-date `knowledge_ts`.
- A dated restatement log lists every fix that moved history and by how much.
Show three log entries: the wrong-employer relabelling (36,772 rows, 2026-10-14), the
zero-chain fix, the description re-read regime break.

## 7. Signals you get
Tickers, compare, movers, geography (city resolved from raw location text), visa (stated, not
inferred), skills and vendors (share of all mentions), lifecycle (time open, same-day closes,
re-posts), upcoming reports joined to hiring momentum, watchlist surge alerts.

## 8. Case studies (build 3 from live data before the meeting)
Template per case: what moved, which flags applied, what we know, what we do not know.
`[TO VERIFY: pick cases whose price outcome is already public; do not present a case as a
prediction.]`

## 9. What we have not proven (say it before they ask)
- History is 86 days (since 2026-09-06), not years. We are not claiming alpha.
- The first backtest (10 priced names, 8 to 17 dates) is a pipeline check.
- Time open is a lower bound quantised by scrape cadence; some feeds rotate.
- Coverage differs by employer. Each ticker carries a tier from the coverage report
  ([coverage-and-cases-2026-10-16.md](../coverage-and-cases-2026-10-16.md)): of 414 tickers
  with at least 25 live roles, 1 is tier A, 169 tier B and 244 tier C. Tier C is mostly large
  employers whose roles come from sources whose access terms are still being confirmed.
*Notes*: this slide is the product. Buyers who see it first trust the rest.

## 10. Delivery
Workspace (seats); `/v1/intel/*` REST API (every workspace view, trial orgs capped at 30 days
of history); `/v1/datasets` daily Hive Parquet (company_daily, company_breakdown,
market_breakdown, entity_map, ticker_features, earnings_events) with a sha256 catalog, for team
and enterprise orgs; Python client, CLI and MCP tool; sector and industry rollups (sourced
GICS/ICB/NSE, inferred rows labelled); Skills & vendors (emerging and declining skills, vendor
share of mentions by category); earnings event study; posting lifecycle; watchlist surge alerts.
`[STATUS: S3/R2 mirror not enabled yet (owner action); firm-size taxonomy (market-cap band,
company age, funding stage) coming, not live.]` Segment use cases: [segment-pitches.md](../segment-pitches.md).

## 11. Compliance and provenance
- Public postings only. Nothing behind a login. No candidate personal data.
- Deterministic tagging, no language model in the data path.
- Source-by-source rights review in progress; DDQ answers on the FISD template.
`[STATUS: SmartRecruiters data-sharing agreement requested, response pending.]`
`[STATUS: counsel opinion on customer-hosted Workday career sites pending.]`
`[FOUNDER: MNPI covenant language and governing law, approved by counsel.]`

## 12. Pilot proposal
- Design-partner pilot, `[FOUNDER: 6 or 12 months]`, universe agreed with you.
- Success criteria written before it starts: coverage of your names, agreement with your own
  hiring read on a holdout set, timeliness, and stability of the flags.
- Price `[FOUNDER: pilot fee, conversion terms]`.

## 13. Next step
A 45-minute working session on your universe: we bring a coverage report for 20 of your
names and the flags that apply, you bring the questions.
`[FOUNDER: contact, scheduling link]`

---

## Appendix (hold in reserve)
A. Method: the same-store chain, step rules and thresholds, with code references.
B. Ticker mapping: sources (index constituent lists read on the day), 36 rejections and why.
C. Geography: city resolution rules, employer-context table, unresolved list.
D. Source types and counts `[LEDGER]`.
E. Security and operations: hosting, backups, incident record. `[FOUNDER: facts]`
F. Roadmap: 12-week history, priced universe growth, API, marketplace listings.
G. Team. `[FOUNDER]`
