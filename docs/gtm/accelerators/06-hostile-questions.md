---
type: note
title: "06 hostile questions"
---

> Part of the accelerator-application pack (issue #228). Index: [README](README.md).

# Hard questions and the answers that survive diligence

Each answer is built so that a reviewer who checks it finds the same number. Where the honest
answer is "not yet", it says so and states what closes the gap.

| # | Question | Answer | Evidence / what closes it |
|---|---|---|---|
| 1 | Your deck said 30 payers and INR 11,000 MRR. The processor shows fewer. | The first deck rounded up a founder-reported count. The processor record is 12 organic paying students (14 with two internal accounts) and about INR 3,000 MRR at list price. We corrected the deck. | [00](00-claims-reconciliation.md), [01](01-traction-evidence.md). Offer a screen-share of the Dodo dashboard. |
| 2 | Are any payers friends, family or team? | Launch-week payers came through the founders' network; `[FOUNDER: how many of the 12]`. Two internal accounts are excluded from every figure. | Founders to review the 12 against contacts before submission. |
| 3 | 12 customers is not traction. | Agreed: it is proof of willingness to pay at INR 199 with no spend and no sales. The plan is built on the institutional product, which has no revenue yet. | [04](04-financial-projections.md): B2C is 0.5% of year-3 ARR. |
| 4 | Conversion collapsed after launch week. | Launch-week network converted at about 9%; the 227 accounts since 19 October have produced one payer. Those cohorts are weeks old and tenure to purchase is unmeasured. We will report cohort conversion at 30 and 60 days. | Build a cohort table from `users.created_at` and Dodo (one SQL query). |
| 5 | Why would a fund pay for this? | It is point-in-time posting data rolled to tickers, with stated coverage; hiring leads revenue and capex. A back-test pipeline exists but the sample is too short to claim signal. | `scraper/scripts/audits/hiring_backtest.py`; the earnings event study is open (issue #78 item 3). Do not claim alpha. |
| 6 | No institution has bought. | True. Conversations have started `[FOUNDER: count, stage, no names]`. The first quote will replace the INR 18 lakh assumption. | [03](03-business-model-and-unit-economics.md) |
| 7 | Do you have the right to read these job boards? | We read employers' public career pages and vendor endpoints. We reviewed the terms of six of the ten vendors we read: three document public read access (Greenhouse, Lever, Ashby), JazzHR is permissive in practice, two (SmartRecruiters and Workday, together about half of live roles) are unresolved, and four (HiringThing, SuccessFactors, Phenom, Oracle) are not yet reviewed. SmartRecruiters has been approached for an agreement. Until it is signed, those roles are marked "access under negotiation" and are excluded from institutional coverage figures. | [ats-terms-review.md](../ats-terms-review.md). Ship an identifying User-Agent and a robots.txt check so the answer is a logged fact. |
| 8 | Why not copy this with an LLM and a browser? | The cost is not the crawl, it is the verification and history: board verification, employer attribution, eligibility inference kept separate from stated fact, daily snapshots. A copier starts with no history and no cross-ATS employer mapping (issue #195 repaired 36,772 mislabelled rows). | docs/data-quality.md |
| 9 | Naukri or LinkedIn will add eligibility filters. | They can, but their revenue is employer-paid and eligibility filters reduce employer reach. Not a certainty; it is a structural reason. | Competition row in the seed deck. |
| 10 | Your market slide shows INR 3,200 crore. | We replaced it. The serviceable pool is INR 70 crore for students and INR 13.5 crore for Indian funds, inside a global institutional pool of US$50m to US$85m. | [02](02-market-sizing.md) |
| 11 | Your students-to-revenue maths needs 90,000 sign-ups a month. | It does, and that is why the plan does not rely on it. Organic channels give about 250 a month. | [02](02-market-sizing.md) |
| 12 | Founders pay themselves from the cheque? | Yes: two founders, the company's only employees, at INR 60,000 each a month from the funding month in the base case. `[FOUNDER: confirm pay]`. | [04](04-financial-projections.md) |
| 13 | You say zero burn, yet you moved to a cluster. | Infrastructure cost after the move is an input we are replacing with the actual invoice. `[FOUNDER: monthly bill]`. The model carries INR 30,000 a month plus 3% of revenue. | [03](03-business-model-and-unit-economics.md) |
| 14 | Concentration risk: two founders, no staff? | Yes. The first hires in the plan are one engineer and one growth role in month 5, a sales hire in month 9. | [04](04-financial-projections.md) |
| 15 | Data protection? | We process personal data of students (profiles, resumes) under the DPDP Act 2023 and Rules 2025; privacy@guaqai.me exists; a notice and consent flow, a retention policy and a grievance officer are on the compliance list. `[FOUNDER: status of each]`. | [india-fundraising-and-structure.md](../india-fundraising-and-structure.md) |
| 16 | Relatives provide CA and legal services. | Acceptable at zero revenue; the plan moves to an independent CA and counsel (INR 15,000 a month) before the round closes so the cap table, DPIIT and GST work are arm's-length. | [round-recommendation.md](../round-recommendation.md) |
| 17 | Any commission or referral deals? | `[FOUNDER: list; each must be written down and disclosed in the data room]`. | data-room.md |
| 18 | Email bounces at 9.5% | A deliverability issue (101 bounces on 1,064 sends from the e-mail provider's webhook log) that we will clean up before any outreach campaign. | [01](01-traction-evidence.md) |
| 19 | What if SmartRecruiters says no? | The consumer feed can keep linking to the employer's own page (we never copy an apply flow); the institutional product drops those boards and states reduced coverage. The slow case already carries INR 2 lakh a month of data licences. | [04](04-financial-projections.md) |
| 20 | What would make you stop? | Month 12 with no paid institution and flat sign-ups: we would cut the plan to the founders-only cost base, which is covered by the services income plus the unspent cheque. | [04](04-financial-projections.md) slow case |
