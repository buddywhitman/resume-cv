---
type: note
title: "metrics ledger 2026 12 09"
---

# Metrics ledger

Generated 2026-12-09 12:44 UTC, read-only, aggregates only.

## Data

| Metric | Value | Note |
|---|---|---|
| Live postings | 753,788 | is_active rows |
| Employers with a live posting | 22,169 | distinct company strings, not entities |
| Careers boards with a live posting | 14,129 | distinct target_id |
| Boards in the catalogue | 15,078 | target_health rows |
| Catalogue boards with status ok | 12,204 | status = 'ok' at run time |
| Location scopes with live postings | 176 | location_scope values |
| Live postings seen in the last 24 h | 489,180 | last_seen_at; a freshness measure |
| All postings ever stored | 2,166,174 | includes closed rows |

## Live postings by source type

| Source | Boards | Live postings |
|---|---|---|
| workday_api | 440 | 266,194 |
| smartrecruiters_api | 329 | 115,112 |
| jazzhr_api | 6,607 | 82,237 |
| greenhouse_api | 441 | 37,952 |
| oracle_api | 23 | 27,483 |
| successfactors_api | 87 | 22,020 |
| hiringthing_html | 4,184 | 19,924 |
| phenom_api | 17 | 19,514 |
| jobsyn_api | 3 | 16,569 |
| ashby_api | 447 | 14,041 |
| nhs_jobs_api | 1 | 10,466 |
| lever_api | 119 | 9,383 |

## Panel and tickers

| Metric | Value | Note |
|---|---|---|
| Panel snapshot days | 86 | company_daily distinct dates |
| Panel first day | 2026-09-06 | history depth is the main buyer concern |
| Panel latest observed day | 2026-12-09 |  |
| Distinct tickers mapped | 699 | reviewed index constituents; 36 rejections enforced |
| Share of live postings mapped to a ticker (%) | 54.3 | by posting count |
| Entity rows | 42,608 | company_entities |

## Users (aggregates; billing is the source of truth for revenue)

| Metric | Value | Note |
|---|---|---|
| Registered users | 675 | all rows in users, includes staff and test accounts |
|   of which @guaqai.me addresses | 10 | internal accounts, to subtract when quoting traction |
| First signup | 2026-08-19 |  |
| Signups, last 7 days | 114 |  |
| Signups, last 30 days | 251 |  |
| Plan tier: free | 659 | plan_tier |
| Plan tier: ultimate | 9 | plan_tier |
| Plan tier: pro | 7 | plan_tier |
| Onboarding completed | 490 | user_preferences.onboarding_completed |
| Email alerts enabled | 0 |  |
| Referrals recorded | 0 |  |
| Referrals that converted to a paid plan | 0 |  |

Revenue, MRR and churn are NOT computed here: they must come from the billing provider's dashboard, because plan_tier is written only by its webhook and an export is the evidence a buyer or investor will ask for.

## Point-in-time export (marketos.features, family employed_hiring)

| Metric | Value | Note |
|---|---|---|
| Rows | 22,791 | symbol x day |
| Symbols | 330 | US and NSE tickers; other exchanges skipped |
| Days | 85 |  |
| Latest asof | 2026-12-09 |  |

