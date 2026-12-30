---
type: note
title: "seed deck"
---

> Part of the GTM pack, issue #228. Index: [README](../README.md). Legend and rules there.

# Seed deck (13 slides + appendix)

Audience: seed investors. 10-minute pitch, 20 minutes questions. Facts are `[LEDGER]` or
placeholders; claims about the future are labelled as plans.

---

## 1. Title
**Employed by Guaq AI.** Verified hiring data from employers' own systems: a job-search product
for people and a trusted hiring-intelligence feed for finance and enterprise.
Company: Guaq AI Private Limited (as stated on the site's own pages). `[FOUNDER: name, one-line, contact, date, round]`

## 2. Problem
- People: job search is spam and stale listings; the right role is hidden among duplicates and
  ineligible postings (visa, seniority, location).
- Buyers: hiring data is noisy and hard to audit, so the signal is discounted.

## 3. Insight
Employers publish accurate, current roles on their own applicant-tracking systems. Reading
those directly, verifying each source, and being strict about what is a hiring change produces
data both a candidate and an analyst can trust. One pipeline serves both.

## 4. Product
- **Candidates**: feed filtered by eligibility (visa, seniority, location, domain), tracker,
  email and Telegram alerts, referral contacts, résumé import, MCP and API access for AI agents.
- **Organisations**: workspace of tickers, compare, movers, geography, visa, skills, lifecycle,
  upcoming reports, watchlists and surge alerts; point-in-time export to a feature store.
`[FOUNDER: screenshots chosen from production]`

## 5. Why now
- AI agents are a new distribution channel for job search and research (MCP and marketplaces).
- Buy-side demand for alternative data is established and buyers now demand audit trails.
- Reading structured applicant-tracking data at scale is now cheap enough for a small team.

## 6. Traction `[LEDGER]`
| | |
|---|---|
| Registered users | 675 on 2026-12-09, including 10 @guaqai.me internal addresses (first signup 2026-08-19) |
| Signups, last 7 / 30 days | 114 / 251 |
| Onboarding completed | 490 |
| Paid plans | 16 holding pro or ultimate on 2026-12-09 (7 pro, 9 ultimate; internal share not measured that day); 12 organic payers as last reconciled 2026-11-13, see [claims reconciliation](../accelerators/00-claims-reconciliation.md); billing provider is the source for revenue |
| Weekly signups | 6 to 29 a week in closed beta, then 108 in the week of 2026-10-05 (public launch) and 31 in the week of 2026-10-12 |
| Paid by cohort | 0 of 77 beta signups; 14 of 139 since launch (11 of the 108 in launch week) |
| Live postings | 753,788 across 14,129 boards |
| Tickers mapped | 699 (54.3% of live postings) |
| Point-in-time export | 22,791 rows, 330 symbols, 85 days |
| Bulk Parquet panels | six datasets, about 250 MB, 64 daily partitions on 2026-11-16 (one per panel day), API delivery; S3 mirror rolling out |
| Firm size and sector | 960 listed issuers sized (market cap, employees); 5,354 employers with a sector (867 sourced), 2026-11-15 |
Frame (cohort rows are the 2026-10-16 reading; re-cut before use): closed beta until 2026-10-05, live production since. Launch-week conversion of 11 in 108 (about 10%) is the first live-product read; one week is not a rate. `[FOUNDER: launch channels that drove the 108 (for example which post or listing), revenue and MRR from the billing provider's dashboard; internal and test accounts to subtract (the 2026-12-09 ledger counts 10 @guaqai.me addresses). Add organisation pilots and letters of intent if any.]`

*Notes*: signups slowed after the launch spike, then rose again (114 in the last 7 days against 251 in 30 on 2026-12-09, after 51 / 251 on 2026-11-15); two readings are not a trend. The paid plans are not a conversion rate: see the cohort table in the reconciliation. `[LEDGER 2026-12-09]` (the weekly cohort rows above are from the 2026-10-16 ledger). Do not call it product-market fit; call it early and accelerating, and show the cohort
table once built.

## 7. The data moat (and its honest limits)
- A verified catalogue of employer boards, each proven live before it is kept.
- Reviewed entity and ticker mapping with enforced rejections.
- A correction history: when we are wrong we fix it, date it and publish the size.
- Limits: panel history is about nine weeks; coverage differs by source; some sources need agreements.
`[STATUS: SmartRecruiters data-sharing agreement requested, response pending.]`

## 8. Business model
- **B2C**: free tier; paid plans, monthly, priced in six currency bands (USD 19 and 79 for pro and ultimate at the
  headline, localised by billing country); referral payouts.
- **B2B**: organisation seats and data feeds, three tiers (trial, team, enterprise) with entitlements enforced in code; price recommendation in [pricing-strategy.md](../pricing-strategy.md). `[FOUNDER: approve prices.]`
  Today organisation seats are provisioned by hand; self-serve B2B checkout is not built.
- **Distribution**: SEO and blog, agent marketplaces and MCP, referrals, outbound to funds.

## 9. Go-to-market
1. B2C wedge for volume and proof of data quality.
2. B2B finance: design partners, a pilot programme with success criteria set in advance
   (see the buyer deck), then data-marketplace listings.
3. Developer and agent channel through the MCP server and public API.

## 10. Market `[FOUNDER or TO VERIFY]`
Bottom-up, not top-down: B2C = reachable job seekers per country band x paid conversion x
price; B2B = number of funds and corporate teams that buy hiring data x average contract.
Source every count; do not use a single global figure.

## 11. Competition
Table: Revelio Labs, LinkUp, Coresignal, Lightcast, Thinknum, consumer job boards.
Columns: source of postings, point-in-time, delivery, buyer. Facts per
[high-finance-research.md](../high-finance-research.md) `[TO VERIFY: on the day]`. No
competitor price is shown unless confirmed.

## 12. Team `[FOUNDER]`
Bios, relevant experience, advisors, hiring plan. State the single-operator risk and the
mitigation: documented architecture, ADRs, test suite, handoff files.

## 13. Ask and use of funds `[FOUNDER]`
Recommended frame (see [round-recommendation.md](../round-recommendation.md)): INR 1 to 1.5 crore
from angels and syndicates, plus a seed-fund-scheme grant, priced equity at one price.
Use of funds: founder pay at modest levels with a step-up on milestones, a managed production
host, independent counsel for rights and the round, and a small go-to-market budget.
Round size, instrument, runway, and three milestones the money buys, for example:
(1) 12 weeks of clean history plus a priced universe, (2) first paid B2B logos,
(3) API and marketplace listings. Tie each to a date and a measurable.

---

## Appendix
A. Architecture and data flow (docs/ARCHITECTURE.md). B. Method and data-quality ledger.
C. Restatement log. D. Unit economics `[FOUNDER + ledger]`. E. Cohorts and retention (to be
generated). F. Security and operations. G. Risks and mitigations (data rights, dependencies,
single operator, infrastructure). H. Roadmap (issue #78 items).

## Pitch script (10 minutes)
0:00 problem and insight; 1:30 product demo (90 seconds, scripted); 3:00 traction with the
honest framing; 4:30 moat and limits; 6:00 model and go-to-market; 7:30 ask; 8:30 questions.
