---
type: note
title: "metrics ledger 2026 10 16"
---

# Metrics ledger (snapshot, regenerate before any use)

Generated 2026-10-15 14:50 UTC, read-only, aggregates only.

## Data

| Metric | Value | Note |
|---|---|---|
| Live postings | 605,653 | is_active rows |
| Employers with a live posting | 21,353 | distinct company strings, not entities |
| Careers boards with a live posting | 13,416 | distinct target_id |
| Boards in the catalogue | 14,388 | target_health rows |
| Catalogue boards with status ok | 12,729 | status = 'ok' at run time |
| Location scopes with live postings | 172 | location_scope values |
| Live postings seen in the last 24 h | 544,466 | last_seen_at; a freshness measure |
| All postings ever stored | 1,237,769 | includes closed rows |

## Live postings by source type

| Source | Boards | Live postings |
|---|---|---|
| workday_api | 322 | 189,480 |
| smartrecruiters_api | 296 | 107,226 |
| jazzhr_api | 6,722 | 85,267 |
| greenhouse_api | 342 | 33,182 |
| hiringthing_html | 4,056 | 20,015 |
| successfactors_api | 86 | 17,469 |
| phenom_api | 14 | 16,260 |
| nhs_jobs_api | 1 | 10,648 |
| oracle_api | 15 | 8,528 |
| lever_api | 69 | 8,142 |
| ashby_api | 134 | 8,051 |
| teaching_vacancies_api | 1 | 5,190 |

## Panel and tickers

| Metric | Value | Note |
|---|---|---|
| Panel snapshot days | 32 | company_daily distinct dates |
| Panel first day | 2026-09-06 | history depth is the main buyer concern |
| Panel latest observed day | 2026-10-15 |  |
| Distinct tickers mapped | 695 | reviewed index constituents; 36 rejections enforced |
| Share of live postings mapped to a ticker (%) | 55.6 | by posting count |
| Entity rows | 26,302 | company_entities |

## Users (aggregates; billing is the source of truth for revenue)

| Metric | Value | Note |
|---|---|---|
| Registered users | 216 | all rows in users, includes staff and test accounts |
|   of which @guaqai.me addresses | 2 | internal accounts, to subtract when quoting traction |
| First signup | 2026-08-19 |  |
| Signups, last 7 days | 84 |  |
| Signups, last 30 days | 160 |  |
| Plan tier: free | 202 | plan_tier |
| Plan tier: pro | 10 | plan_tier |
| Plan tier: ultimate | 4 | plan_tier |
| Onboarding completed | 172 | user_preferences.onboarding_completed |
| Email alerts enabled | 0 |  |
| Referrals recorded | 0 |  |
| Referrals that converted to a paid plan | 0 |  |

Revenue, MRR and churn are NOT computed here: they must come from the billing provider's dashboard, because plan_tier is written only by its webhook and an export is the evidence a buyer or investor will ask for.

## Point-in-time export (marketos.features, family employed_hiring)

| Metric | Value | Note |
|---|---|---|
| Rows | 7,461 | symbol x day |
| Symbols | 300 | US and NSE tickers; other exchanges skipped |
| Days | 31 |  |
| Latest asof | 2026-10-14 |  |

