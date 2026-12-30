---
type: note
title: "segment pitches"
---

> Part of the GTM pack, issues #227 and #228. Index: [README](README.md). Figures: [metrics-ledger-2026-12-09.md](metrics-ledger-2026-12-09.md) (counts) and [metrics-ledger-2026-11-15.md](metrics-ledger-2026-11-15.md) (skills, datasets, size bands). Leads: [leads/](leads/README.md).

# Segment pitches

One block per buyer segment: the question they ask, what answers it today, a sample call, and the tier that fits. Every endpoint below exists in `scraper/dashboard.py` (`INTEL_API_DOCS`) or `docs/datasets.md`. Entity keys: `T:NVDA` ticker, `S:Financials` sector, `I:Semiconductors` industry, `C:Name` employer, `P:Parent`; append `|sourced` to drop inferred sectors.

## What is live and what is not (say this in every segment)
- **Live:** `/v1/intel/*` (every workspace view over an org API key), `/v1/datasets` (six daily Hive Parquet panels with a sha256 catalog), sectors and industries (sourced plus labelled inferred), Skills & vendors, Data & API tab, earnings event study, posting lifecycle, Python client, CLI and stdio MCP tool.
- **Live since #274:** firm-size taxonomy for listed issuers: market-cap bands (mega, large, mid, small, micro, nano), employee bands and founding year (`M:<band>`, `E:<band>` keys; `sectors(level=cap_band|employee_band)`; `movers group=cap_band`), and `hiring_intel` on the hosted MCP.
- **Not available:** startup funding stage and valuation (no licensed source; private employers carry NULL, never a guess), company age for most private employers, S3 delivery until the R2 mirror is configured on the edge node (R2 is enabled on the Cloudflare account; `R2_*` are not yet set on the box), visa structural-break statistics (due after 2026-11-26).
- **Limits to state first:** panel history is 86 days (since 2026-09-06), not years; coverage differs by employer and by source; time open is a lower bound; stated visa only, never inferred; skills are share of mentions in postings, not headcount or adoption.
- **Pricing:** see [pricing-strategy.md](pricing-strategy.md). Do not quote competitor prices.

---

## 1. Economic researchers, central banks, statistical agencies
**Question:** is hiring accelerating or slowing, in which sectors, countries and cities, before official labour statistics say so? Which skills are rising by geography?
**Use cases**
- Labour-market nowcasting: same-store open-role index by sector, country and city as a high-frequency covariate.
- Skills demand by geography: skill share-of-mentions by country or city.
- Cross-checking vacancy surveys (JOLTS-type series) with employer-board postings that carry no aggregator duplication.
**Answers it:** `/v1/intel/series` (`dim=country|city|function|seniority|skill`), `/v1/intel/sectors`, `/v1/intel/geography`, `/v1/intel/movers`; datasets `market_breakdown` (market totals, raw and `roles_ex_coverage`) and `company_breakdown`.
**Sample**
```python
from guaq_client import Guaq
g = Guaq()
g.intel("series", entity="S:Health Care", days=60, dim="country", key="GB")
g.intel("geography", level="city", days=30)
```
**Method note to include:** use `roles_ex_coverage` or the chained index, not raw counts, because raw counts move when our reader gains a board. **Limit:** 86 days cannot support seasonal adjustment; offer a pilot that grows with the panel. **Tier:** Research (or Team) for the API and Parquet; the 30-day trial for evaluation.

## 2. Government workforce and economic-development agencies
**Question:** which employers are expanding in my region, which sectors and skills are growing, where are local skills gaps, who competes for the same talent?
**Use cases:** regional employer tracking for investment attraction, sector growth monitoring, skills-gap evidence for training funding, competitor and talent-competitor maps.
**Answers it:** `/v1/intel/movers` (group by company, sector, industry), `/v1/intel/geography`, `/v1/intel/skill_trends`, `/v1/intel/company` (profile, talent competitors, posting flow), `/v1/intel/roles` (the live postings behind any view).
**Sample:** `g.intel("movers", group="industry", days=30, entity="S:Information Technology")`; `g.intel("skill_trends", days=30, entity="S:Information Technology")`.
**Limits:** strongest coverage in the US, UK, Europe and India; check the target region before a pilot and send a coverage report. **Tier:** team; procurement may need a pilot under a lower threshold, `[FOUNDER: public-sector pricing and invoicing in INR / USD / GBP]`.

## 3. Higher-education institutions (curriculum design)
**Question:** which skills are emerging and declining in the fields and regions our graduates enter; which tools should a course teach?
**Use cases:** annual curriculum review evidence, programme proposals, employer-demand sections of accreditation reports, career-services employability briefings.
**Answers it:** `/v1/intel/skill_trends` (emerging, declining, new skills by share of all mentions), with `category=` for vendor share inside a category (data platform, BI, AI/ML, language, EDA, observability and others), `/v1/intel/skills`, `/v1/intel/facets` for roles by function and seniority; `role_type=new_grad` and `seniority` filters on `/v1/jobs` for entry-level demand.
**Sample**
```python
g.intel("skill_trends", days=30, category="data_platform")   # Databricks vs Snowflake vs BigQuery share of mentions
g.intel("skill_trends", days=30, entity="S:Industrials", limit=30)
```
**Worked example (2026-11-15 ledger):** among data-platform mentions in the last 30 days, Databricks 39.3%, Snowflake 33.2%, BigQuery 12.4%, ClickHouse 4.2% (up 1.0 point). That is a teaching-priority input, not an adoption census. **Limits:** postings mention tools wanted, not tools used; a 30-day window is short; small-base skills swing. **Tier:** trial to evaluate, team for institution-wide use; `[FOUNDER: academic pricing]`.

## 4. Quants, systematic funds
**Question:** is there a clean, point-in-time hiring feature per ticker that I can join to my price panel?
**Answers it:** datasets `ticker_features` (chained same-store index, 7d and 28d change, coverage events, `knowledge_ts`), `company_daily`, `entity_map` (security master as of each day); `/v1/intel/series`, `/v1/intel/tickers`.
**Sample:** `guaq datasets ticker_features --download ./employed --since 2026-10-01`, then read with `pandas.read_parquet`/DuckDB over the Hive layout; verify the sha256 in `_catalog.json`.
**Limits:** 85 days of features and 330 exported symbols (US and NSE tickers); the first backtest is a pipeline check on 10 priced names and is not evidence. Rows backfilled before today carry `backfilled: true`. Lead with the restatement log. **Tier:** team or enterprise (datasets).

## 5. Hedge funds (fundamental) and family offices
**Question:** is this company hiring ahead of or behind its peers, where, and in what functions? What happened before the last earnings report?
**Answers it:** `/v1/intel/compare` (up to eight entities with function mix), `/v1/intel/earnings` (hiring before each report next to the price move; descriptive, 9 events in the snapshot), `/v1/intel/lifecycle`, `/v1/intel/movers`, watchlist surge alerts in the workspace.
**Sample:** `g.intel("compare", entity="T:NVDA,T:AMD,T:AVGO", days=60, dim="function")`.
**Limits:** coverage tier per ticker ([coverage report](coverage-and-cases-2026-10-16.md), to refresh); lifecycle is not time to fill. **Tier:** team.

## 6. Venture capital
**Question:** which startups are hiring fast, in what functions, and which vendors do funded companies adopt?
**Answers it:** `/v1/intel/company`, `/v1/intel/movers` (group=company), `/v1/intel/skill_trends?category=`, `/v1/intel/technologies`. Funding stage is not available (no licensed source: Crunchbase, PitchBook or Dealroom would be needed); private startups are found by name (`C:`) or sector, and size cuts exist only for listed issuers. Say this plainly to VCs. **Tier:** team.

## 7. Private equity and growth diligence
**Question:** how is a target's headcount plan, geography and seniority mix moving compared with competitors; what is a portfolio company's hiring doing?
**Answers it:** `/v1/intel/entity`, `compare`, `geography`, `lifecycle`, `company` (talent competitors, posting flow), `P:Parent` rollups for groups. Datasets `company_breakdown` for a diligence workbook. **Limits:** private companies appear only if they run a public board we read. **Tier:** team.

## 8. Investment banks (research, sector coverage, M&A)
**Question:** sector-level hiring colour for coverage notes, competitor comparison for pitch books.
**Answers it:** `/v1/intel/sectors`, `compare`, `skill_trends`, `earnings`; `Data & API` tab for repeatable pulls. **Procurement:** expect the FISD DDQ ([ddq-answer-bank.md](ddq-answer-bank.md)); several answers are open by design. **Tier:** team or enterprise.

## 9. HFT and market-making firms
**Question:** does anything here lead price at horizons I trade? Honest answer: unlikely at intraday horizons; the data is daily with a daily knowledge time. Position it as a slow-moving fundamental covariate and for talent-market intelligence (who is hiring FPGA, low-latency, quant roles: `skill_trends`, `/v1/jobs` filters). Do not chase this segment for the revenue; a few sourcing contacts are enough. **Tier:** team.

## 10. Corporate strategy and competitive intelligence
**Question:** where are competitors expanding, what technologies do they hire for, which vendor is winning in my category?
**Answers it:** `/v1/intel/compare`, `company`, `technologies`, `vendors`, `skill_trends?category=`, `lifecycle`. Vendor teams use share-of-mentions by category as a competitive read. **Limit:** mentions in postings are demand signals, not installed base. **Tier:** team.

---

## Tier fit at a glance
Price ranges for each tier are in [pricing-strategy.md](pricing-strategy.md): Research US$6k to 12k, Team US$18k to 30k, Enterprise from US$48k (recommendation, not approved).

| Segment | Start with | Typical landing |
|---|---|---|
| Economic researchers, statistical agencies | trial (30-day API) | team |
| Government workforce / econ-dev | trial, regional coverage report | team |
| Higher education | trial | team, academic price `[FOUNDER]` |
| Quants, systematic funds | trial plus sample Parquet | team / enterprise |
| Fundamental funds, family offices, VC, PE, banks | trial plus coverage report | team |
| HFT | none (low priority) | team |
| Corporate strategy / CI | trial | team |
