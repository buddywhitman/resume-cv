---
type: note
title: "metrics ledger 2026 12 03"
---

# Metrics ledger

Generated 2026-12-03 09:21 UTC, read-only, aggregates only.

## Data

| Metric | Value | Note |
|---|---|---|
| Live postings | 687,596 | is_active rows |
| Employers with a live posting | 22,076 | distinct company strings, not entities |
| Careers boards with a live posting | 13,869 | distinct target_id |
| Boards in the catalogue | 14,684 | target_health rows |
| Catalogue boards with status ok | 11,792 | status = 'ok' at run time |
| Location scopes with live postings | 175 | location_scope values |
| Live postings seen in the last 24 h | 472,784 | last_seen_at; a freshness measure |
| All postings ever stored | 2,039,998 | includes closed rows |

## Live postings by source type

| Source | Boards | Live postings |
|---|---|---|
| workday_api | 434 | 233,462 |
| smartrecruiters_api | 328 | 116,696 |
| jazzhr_api | 6,743 | 82,665 |
| greenhouse_api | 403 | 37,212 |
| successfactors_api | 87 | 20,622 |
| hiringthing_html | 4,161 | 19,785 |
| phenom_api | 15 | 17,285 |
| oracle_api | 17 | 12,956 |
| ashby_api | 185 | 10,440 |
| nhs_jobs_api | 1 | 10,295 |
| lever_api | 102 | 9,753 |
| jobsyn_api | 3 | 6,109 |

## Panel and tickers

| Metric | Value | Note |
|---|---|---|
| Panel snapshot days | 80 | company_daily distinct dates |
| Panel first day | 2026-09-06 | history depth is the main buyer concern |
| Panel latest observed day | 2026-12-03 |  |
| Distinct tickers mapped | 699 | reviewed index constituents; 36 rejections enforced |
| Share of live postings mapped to a ticker (%) | 53.5 | by posting count |
| Entity rows | 41,543 | company_entities |

## Users (aggregates; billing is the source of truth for revenue)

| Metric | Value | Note |
|---|---|---|
| Registered users | 565 | all rows in users, includes staff and test accounts |
|   of which @guaqai.me addresses | 6 | internal accounts, to subtract when quoting traction |
| First signup | 2026-08-19 |  |
| Signups, last 7 days | 37 |  |
| Signups, last 30 days | 189 |  |
| Plan tier: free | 549 | plan_tier |
| Plan tier: pro | 10 | plan_tier |
| Plan tier: ultimate | 6 | plan_tier |
| Onboarding completed | 403 | user_preferences.onboarding_completed |
| Email alerts enabled | 0 |  |
| Referrals recorded | 0 |  |
| Referrals that converted to a paid plan | 0 |  |

Revenue, MRR and churn are NOT computed here: they must come from the billing provider's dashboard, because plan_tier is written only by its webhook and an export is the evidence a buyer or investor will ask for.

## Point-in-time export (marketos.features, family employed_hiring)

| Metric | Value | Note |
|---|---|---|
| Rows | 21,253 | symbol x day |
| Symbols | 328 | US and NSE tickers; other exchanges skipped |
| Days | 78 |  |
| Latest asof | 2026-12-02 |  |

