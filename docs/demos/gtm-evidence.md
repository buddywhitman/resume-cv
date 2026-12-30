---
type: note
title: "gtm evidence"
---

# GTM films: where every figure comes from

The films are built by `gtm.py`. Change a figure there and here together. Rules: no customer or prospect names, no
outcome promises, and every claim is either public research (named on screen) or our own index (dated on screen).

## Public research

| Film | On screen | Source | Limits |
|---|---|---|---|
| Universities | 89% of educators, 48% of graduates | [Cengage Group, 2025 Graduate Employability Report](https://www.cengagegroup.com/news/press-releases/2025/cengage-group-2025-employability-report) | US; an education company's own survey |
| Government | 100% rate skilled labour important | [Area Development, Q1 2026](https://www.areadevelopment.com/Corporate-Consultants-Survey-Results/q1-2026/40th-annual-corporate-22nd-annual-consultants-survey-results.shtml) | Small sample; "important or very important" |
| Government | Survey response 62%, 60%, 42% | [GAO-26-107538](https://files.gao.gov/reports/GAO-26-107538/index.html) | US establishment (payroll) survey, 2015, January 2020, September 2025 |
| Private markets | 22 of 30 startups, one or two reports in eight months | [ESMT Berlin](http://esmt.berlin/knowledge/research-insights/what-information-do-startups-provide-their-venture-capital-investors) | One Berlin fund, no reporting format imposed |
| Sales and marketing | 92% on the day-one shortlist, 59% before first contact | [6sense, 2026 B2B Buyer Experience Report](https://6sense.com/buyer-experience-report-2026) | 4,611 buyers; the publisher sells buyer-intent software |
| Public markets | Postings growth and next-year sales and earnings growth | [Gutiérrez, Lourie, Nekrasov, Shevlin](https://escholarship.org/content/qt24w173zx/qt24w173zx.pdf) | An association in US listed companies |

## Our own index (answers captured 14 December 2026)

| Film | Figure | Endpoint |
|---|---|---|
| Universities | 3,505 roles, 429 employers, skill and employer counts | `lm_unit` for the sample electronics syllabus, entry level, `engineering/hardware` |
| Government | Bengaluru 21,900, London 11,524, Singapore 10,244; experienced and foreign shares | `lm_regions` |
| Government | Employers in peer countries with no roles in India | `lm_fdi?country=india`, `prospects` (sector shown, name withheld) |
| Private markets | Portfolio counts and leading function | `lm_portfolio` |
| Private markets | Snowflake's ten cities | `new_cities_30d`: every live role there was first seen by us within 30 days, employer not new to us, list capped at ten |
| Private markets | Overlapping postings | `lm_peers?company=Databricks`, `overlapping_postings` |
| Public markets | +15.9% raw, +9.6% like for like | `overview.panel.jobs_active` against `series?dim=total`, both rebased to 30 November |
| Public markets | Intel 120.0, NVIDIA 114.9, AMD 93.6 | `series?entity=T:...`, 14 November to 13 December |
| Sales and marketing | 24 employers newly asking for Databricks, 6 to 20 December | `adopters.find`: named in a live role now, in none for the 60 days before 6 December; new boards left out. It can miss a long-time user who had no such role open |
| Sales and marketing | Vendor share, 1,405 employers | `vendors?category=data_platform` |
| Sales and marketing | Mentions 13 November and 13 December | `skill_trends?category=data_platform`, same employers on both days |
| Sales and marketing | MongoDB's ten cities | `lm_peers`, `new_cities_30d`, same rule as Snowflake's |
| Everyone | 781,005 roles and its four cuts | `lm_breakdown` by level and education, `lm_region?country=india`, sum of `new_30d` |

The product views are simplified drawings of real screens, filled with these answers. They are not screenshots.
