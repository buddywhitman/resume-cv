---
type: note
title: "marketing drafts"
---

> Part of the GTM pack, issue #227. Index: [README](README.md). Figures: [metrics-ledger-2026-12-09.md](metrics-ledger-2026-12-09.md) (counts) and [metrics-ledger-2026-11-15.md](metrics-ledger-2026-11-15.md) (skills, datasets, size bands). **Drafts only: nothing here is published.** Blogs publish through `docs/blogging.md`.

# Marketing drafts: landing-page blocks and blog outlines

Rules: every number is `[LEDGER]` and dated; say "86 days of history" near any claim of coverage; never say "market share", "alpha" or "predicts". Firm-size cuts (market-cap and employee bands, founding year) exist for listed issuers only; funding stage does not exist.

## Landing-page copy blocks (for a B2B page; one block per segment)

**Hero.** Hiring data from the employer's own careers page, with the caveats printed on it.
Sub: 753,788 live roles read daily from 14,129 employer boards, mapped to 699 tickers, delivered by API and as daily Parquet. We tell you which points to trust and which are our own reading changes. `[LEDGER 2026-12-09]`

**Trust strip.** Same-store indices, so a new board never looks like a hiring surge. Point-in-time columns (`asof_ts`, `knowledge_ts`). A dated restatement log. Stated visa sponsorship is never mixed with inferred.

**Economists and statistical agencies.** A daily, employer-sourced vacancy signal by sector, country and city. No aggregator duplicates. Use it beside your survey series; use the chained index, not raw counts. History is 86 days and grows daily.

**Workforce and economic-development agencies.** See which employers in your region are opening roles, in which functions and skills, and who they compete with for talent. Ask for a coverage report for your region first.

**Universities and training providers.** Which skills are emerging or fading in your graduates' fields and cities? Skills are ranked by share of all skill mentions, so a change in how we read postings cannot fake a trend. Example: among data-platform tools in the last 30 days, Databricks appeared in 39.3% of mentions, Snowflake 33.2%, BigQuery 12.4%. That is demand in postings, not adoption.

**Quants.** Daily Hive-partitioned Parquet, six datasets, sha256 catalog, pandas/DuckDB/Spark-ready. `ticker_features` carries `knowledge_ts`. 85 days of features across 330 symbols today.

**Funds, PE, VC, banks.** Compare up to eight employers, see hiring before each earnings report next to the price move, and track how long roles stay open. Coverage tier shown per ticker.

**Strategy and competitive intelligence.** Where competitors are expanding, which technologies they hire for, which vendor is mentioned most in your category.

**Calls to action.** "Get a coverage report for your names (free)." "Start a 30-day API trial." `[FOUNDER: contact route, trial terms, pricing]`

**FAQ lines.** How far back? Since 2026-09-06. Is it scraped? Public career-site endpoints; source-by-source rights review in progress, DDQ available. `[STATUS: SmartRecruiters agreement pending]`. Can I get S3? `[STATUS: rolling out: R2 is enabled, the mirror is not yet configured on our host; files download over the API today.]`

## Blog outlines (3 to 5; each needs a fresh ledger read before drafting)

1. **"Which data platform do employers actually ask for? A 30-day read of 12,598 mentions."**
   Audience: universities, strategy teams, VCs. Outline: why postings are a demand signal not an install base; how share-of-mentions and same-store work; the Databricks / Snowflake / BigQuery / ClickHouse table; what a tagging break is and why we start the base after it; limits. Data: `skill_trends category=data_platform`. Call to action: trial.

2. **"The day our reader doubled a board: how we keep a data change from looking like hiring."**
   Audience: quants, alt-data buyers. Outline: the NVDA 2026-09-25 case and the coverage-step rule; first-seen board exclusion; the Cushman & Wakefield repair (11 to 2,006 roles) that briefly read as Real Estate +54%; `knowledge_ts` and restatements. Data: [coverage-and-cases](coverage-and-cases-2026-10-16.md), handoff notes. Call to action: coverage report.

3. **"Nowcasting the labour market with employer-board postings: what 86 days can and cannot tell you."**
   Audience: economists, central-bank and statistical-agency researchers. Outline: how this differs from aggregator vacancy counts; sector and city series; why seasonal adjustment needs a longer panel; how to read `roles_ex_coverage`; request for pilots. Data: `market_breakdown`, `/v1/intel/sectors`.

4. **"Designing a curriculum from demand: emerging and declining skills by field."**
   Audience: universities, accreditation bodies, online-learning providers. Outline: how to read emerging/declining lists on small bases; combine with `new_grad` roles; examples from the current list (good clinical practice, HVAC design, Snowpark, ClickHouse up; LinkedIn Ads, Fusion 360 down) flagged as 30-day moves; a worksheet. Call to action: academic pilot.

5. **"Hiring before earnings: nine events, no conclusion, and why we publish them anyway."**
   Audience: funds, banks. Outline: the event-study method (hiring change the day before a report vs the median of other tickers); the AMD flat-index bug we found and fixed; why no significance is claimed with this few reports; how a buyer would run their own on the Parquet. Re-read after NVDA reports (2026-11-17) before drafting.

6. **"Do mega-caps hire differently from small caps? Hiring change by market-cap band."** Audience: funds, banks, economists. Outline: the cap and employee bands, listed issuers only; `sectors(level=cap_band)` and `movers group=cap_band` over 30 days; why raw counts are replaced by same-store change; limits (960 sized entities, 3 micro-cap rows, so micro and nano are not usable yet). Do not mention funding stage: not available.
