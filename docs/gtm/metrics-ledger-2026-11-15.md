---
type: note
title: "metrics ledger 2026 11 15"
---

> Part of the GTM pack, issues #227 and #228. Index: [README](README.md). Supersedes [metrics-ledger-2026-10-16.md](metrics-ledger-2026-10-16.md) for the B2B assets.

# Metrics ledger, 2026-11-15

Generated 2026-11-15 16:31 UTC by `scraper/scripts/audits/metrics_ledger.py` (read-only, aggregates only, run on the edge node), plus two read-only reads of `datasets.read_catalog`, `company_entities` and `intel.skill_trends` the same day. Every B2B asset in `docs/gtm/` quotes this file. Regenerate before sending anything.

## Data `[LEDGER]`
| Metric | Value | Note |
|---|---|---|
| Live postings | 676,980 | `is_active` rows |
| Employers with a live posting | 21,857 | distinct company strings, not entities |
| Careers boards with a live posting | 13,725 | distinct `target_id` |
| Boards in the catalogue | 14,599 | `target_health` rows; 12,489 had status ok at run time |
| Location scopes with live postings | 175 | |
| Live postings seen in the last 24 h | 590,700 | freshness |
| All postings ever stored | 1,763,622 | includes closed rows |

Largest sources by live postings: Workday 227,111 (417 boards), SmartRecruiters 117,319 (320), JazzHR 83,727 (6,738), Greenhouse 36,077 (369), SuccessFactors 20,865 (87), HiringThing 20,033 (4,128).
`[STATUS: SmartRecruiters data sharing reported approved by the founder on 2026-11-16 (written approval and scope to be filed in the data room; not independently verified). keep SmartRecruiters rows out of any "institutional coverage" claim until the written approval is filed; Workday customer-hosted sites await a counsel opinion.]`

## Panel and tickers `[LEDGER]`
| Metric | Value |
|---|---|
| Panel snapshot days | 63 (2026-09-06 to 2026-11-15) |
| Distinct tickers mapped | 698 (53.5% of live postings by count) |
| Entity rows | 38,304 |
| Point-in-time export (`marketos.features`, `employed_hiring`) | 16,691 rows, 318 symbols, 62 days, latest asof 2026-11-14 |

## Sectors and industries `[LEDGER]`
`company_entities` on 2026-11-15: 5,354 employers carry a sector (867 sourced from GICS, ICB or NSE labels; 4,487 inferred by conservative rules and labelled `inferred:*`), 32,950 carry none. 13 distinct sectors, 169 industries. Sourced and inferred are never mixed: append `|sourced` to an entity key to drop inferred rows.

## Firm size `[LEDGER]` (read 2026-11-16; merged in #274)
`company_entities` rows with a size: 960 with market cap and band, 763 with a founding year, of 38,494 entity rows. Cap bands (rows): mega 120, large 594, mid 187, small 56, micro 3. Employee bands: 10,001+ 704, 5,001-10,000 103, 1,001-5,000 111, 501-1,000 12, 201-500 3. Source: Yahoo Finance quote and employees, Wikidata inception, 707 of 710 mapped symbols on 2026-11-15; refreshed monthly. **Listed issuers only.** Private employers carry NULL: there is no licensed source for startup funding stage or valuation, so funding-stage cuts are NOT available. Company age exists only where Wikidata has a founding year.

## Bulk datasets (`/v1/datasets`) `[LEDGER]`
Catalog read 2026-11-16 01:09 UTC (64 partitions per daily dataset); partitions are one per panel day. `company_daily` and `entity_map` now also carry market_cap_usd, cap_band, employees, employee_band and founded_year.
| Dataset | Rows | Size |
|---|---|---|
| company_breakdown | 25,927,718 | 107.7 MB |
| company_daily | 1,716,065 | 44.3 MB |
| entity_map | 2,420,751 | 59.3 MB |
| market_breakdown | 2,874,200 | 37.8 MB |
| ticker_features | 16,994 | 0.9 MB |
| earnings_events | 9 (one snapshot) | under 0.1 MB |
Total about 250 MB. `[STATUS: founder reported on 2026-11-16 that R2 is enabled on the Cloudflare account. On the box the same day: no R2_* variables in the dashboard or worker containers and the daily datasets run reported mirrored: 0, so the S3 mirror is NOT yet serving. Until R2_* is set in the edge .env, the container is recreated and --backfill has run, say "S3-compatible delivery, rolling out", not "live".]` Files are served by the API from the edge node meanwhile.

## Skills and vendors (read 2026-11-15, window 2026-10-16 to 2026-11-15) `[LEDGER]`
Share of mentions within the `data_platform` vendor category (same-store, base after the last tagging break):
| Vendor | Share then | Share now | Change (points) |
|---|---|---|---|
| Databricks | 40.2% | 39.3% | -0.9 |
| Snowflake | 32.6% | 33.2% | +0.6 |
| BigQuery | 12.5% | 12.4% | -0.1 |
| Redshift | 6.3% | 5.7% | -0.6 |
| ClickHouse | 3.2% | 4.2% | +1.0 |
| Synapse | 3.5% | 3.6% | +0.0 |
Category mentions 11,666 then, 12,598 now. The earlier quote (Databricks 39.4%, Snowflake 33.2%, BigQuery 12.3%) was the 2026-10-14 to 2026-11-12 window; both are short windows, so say "share of mentions in the last 30 days", never "market share".
Emerging in the same window (largest share-of-mentions gains, small bases): good clinical practice, HVAC design, churn reduction, Solidity, technical recruiting, operating model design, Snowpark, static timing analysis, ClickHouse. Declining: LinkedIn Ads, scriptwriting, Fusion 360, terraform_cdk, sheet metal design, New Relic. These are 30-day moves on a panel with weeks of history. Do not call any of them a trend line.

## Organisations
One active organisation on prod (tier team). Count of B2B logos, pilots and letters of intent: `[FOUNDER]`. No B2B revenue is recorded in this ledger.

## B2C context (not a B2B claim)
471 registered users (2 internal), 51 signups in the last 7 days, 251 in 30; plan tiers free 457, pro 9, ultimate 5. Revenue and MRR come from Dodo Payments only; see [accelerators/00-claims-reconciliation.md](accelerators/00-claims-reconciliation.md).

## Entitlements by org tier (code: `scraper/organizations.py` `TIERS`)
| Tier | Seats | API calls/day | Intel history | Bulk export | Parquet datasets |
|---|---|---|---|---|---|
| trial | 2 | 500 | 30 days | no | no (403 with upgrade hint) |
| team | 5 | 20,000 | unlimited | yes | yes |
| enterprise | 25 | unlimited | unlimited | yes | yes |
A `research` tier (same entitlements as team) was added 2026-11-16, and a trial organisation now stops after 30 days. Prices are approved ([pricing-strategy.md](pricing-strategy.md)); B2B checkout is intentionally manual (invoice), seats are provisioned by hand.
