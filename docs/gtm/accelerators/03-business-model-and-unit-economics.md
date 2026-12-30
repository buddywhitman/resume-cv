---
type: note
title: "03 business model and unit economics"
---

> Part of the accelerator-application pack (issue #228). Index: [README](README.md). Figures from `model/model.py` and [01](01-traction-evidence.md).

# Business model and unit economics

## One crawl, two revenue lines

| | B2C: students | B2B: institutions |
|---|---|---|
| Buyer | an individual job seeker in India | funds, portfolio managers, research desks, later HR-tech and consulting |
| Product | eligibility-matched feed, alerts, API, contacts and outreach drafts | issuer-level hiring series by ticker, function and seniority, movers, geography, visa, vendor and skill momentum; web workspace, REST API, bulk export |
| Price | Pro INR 199 a month, Ultimate INR 799 a month; annual (20% off) and 5-year plans exist in Dodo | seat and data-feed subscriptions, modelled at INR 18 lakh (about US$20k) a year per logo in the base case |
| Who is paid for | the head start | the signal, plus the stated coverage of every series |
| Why it renews | it does not (success ends the subscription) | a seat renews while the fund runs the strategy |
| Role in the plan | distribution, data moat, proof of the matching engine | about 99% of year-3 product revenue |

Source for the structure: seed deck slides 10 and 11; pricing from `dodo products list` and [docs/billing.md](../../billing.md).

## Observed B2C unit economics (organic, 12 payers, 5 weeks)

| Measure | Value | Basis |
|---|---|---|
| Mix of payers | 11 Pro, 1 Ultimate | `users.plan_tier`, internal accounts excluded |
| List ARPPU | INR 249 a month | (11 x 199 + 799) / 12 |
| Realised ARPPU (base) | INR 212 | list x 85%, because launch-week charges were INR 99.50 to 99.88 |
| First-renewal retention | 40% confirmed, up to 60% | [01](01-traction-evidence.md) |
| Expected paid months | 2.2 (base), 1.8 to 2.9 across scenarios | 1 / (1 - monthly retention) |
| LTV net of the provider fee (4%) and variable infrastructure (3%) | INR 437 (base) | unit-economics table below |
| Free-to-paid conversion | 3.4% of accounts that existed on 31 Oct; 0.4% of accounts created since 19 Oct | `users` |
| Acquisition spend to date | INR 0 | founders; all channels organic |

### What the numbers say

- **A paid ad cannot pay for itself at this price.** Maximum affordable CAC at a 3:1 LTV/CAC is INR 112 to 198. No paid channel in India delivers a paying student for that, so B2C stays organic (AI answer engines, SEO pages, Instagram, WhatsApp, assistant connectors) or it moves to a higher-value plan.
- **Success is churn.** The deck says this itself. It is a feature for the student and a limit on LTV.
- **Levers that change the arithmetic, in order of evidence:**
  1. *Annual and 5-year plans* (already created in Dodo) lift cash per payer and remove the monthly UPI mandate failures behind 4 of 10 first-renewal charges. [TO VERIFY: share of mandates failing and whether Dodo retries.]
  2. *College and club licences* (deck slide 13) replace INR 199 consumers with a placement cell paying per cohort. Not modelled: no conversation yet. Needs a pilot with 3 colleges.
  3. *Ultimate upsell* (contacts and drafted outreach): 1 of 12 payers today.
  4. *The assistant connectors* (ChatGPT, Claude, Grok) as a free-to-paid funnel with near-zero CAC: live, effect not measured.

## B2B unit economics (assumption-led until the first quote)

| Measure | Slow | Base | Fast | Basis |
|---|---|---|---|---|
| First paid logo (month from Dec 2026) | 15 | 9 | 6 | founders say conversations have started; no price quoted yet |
| Price per logo per year | INR 10 lakh | INR 18 lakh | INR 30 lakh | 17% to 36% of Revelio's published range |
| New logos a month after the first | 0.10 | 0.25 | 0.50 | one logo a quarter in the base case |
| Annual logo churn | 25% | 15% | 10% | assumption |
| Data licence cost | INR 2 lakh a month from month 10 | INR 1 lakh | none | depends on the SmartRecruiters and Workday outcomes ([ats-terms-review.md](../ats-terms-review.md)) |

Data gross margin on B2B revenue is 80% to 90% in the base case. Costs counted are variable
infrastructure (3% of revenue), the data-licence line above and the payment fee on card revenue only.
The pitch-deck planning note (`fundraising/pitch-decks/index.md`) asks for exactly these KPIs:
data gross margin, point-in-time completeness, NRR, POC-to-contract conversion, sales-cycle length, burn multiple, and milestone gates at months 6, 12 and 18. The table below gives the model's version.

| Gate | Month 6 (May 2027) | Month 12 (Nov 2027) | Month 18 (May 2028) |
|---|---|---|---|
| B2B pilots running | 2 | 4 | 6 |
| Paying B2B logos (base case) | 0 (first paid logo in month 9) | 1.7 | 3.0 |
| Product ARR (base case) | INR 0.26 lakh (B2C only) | INR 31 lakh | INR 57 lakh |
| Evidence for the next round | data rights settled for the two largest ATS vendors; 12+ weeks of history | 100+ paying students; first renewal of an institution | 5 institutional contracts and NRR above 100% to show |

(Gates are targets, not forecasts; the ARR and logo rows are read from `model.py`, base case. The pilot and evidence rows are management targets.)

## Costs and margin structure

| Line | Today | Plan |
|---|---|---|
| People | none paid | founders INR 60,000 each a month from the funding month in the base case; two junior hires in month 5, one B2B sales hire in month 9 |
| Infrastructure | domain about INR 15,000 a year plus a founder's hardware | INR 30,000 a month fixed plus 3% of revenue. **The cluster and managed-service bill is not confirmed**; replace on receipt of the real invoice |
| Payment processing | Dodo merchant of record | 4% placeholder; [TO VERIFY] |
| Compliance and CA | relatives, informal | INR 15,000 a month for a proper CA and counsel |
| Marketing | nil | content and tooling only: 10% of B2C revenue, INR 10,000 floor |

Taxes: not registered for GST. The threshold for services is INR 20 lakh of turnover; services
revenue plus B2C receipts can cross it inside 12 months, after which B2C prices are GST-inclusive
(a 15% net haircut on that line) and B2B invoices add GST on top. [TO VERIFY with the CA, including whether
Dodo as merchant of record changes who charges GST on Indian consumers.]

## Moat, in terms an evaluator can test
1. **Eligibility signals nobody else publishes**: only 0.2% of Indian roles name a graduation batch; the system infers eligibility and keeps stated and inferred separate (docs/classification.md).
2. **Point-in-time history**: every day since 15 Oct is stored as a snapshot; a competitor cannot recreate last month's postings. This is the asset that gets more valuable each week for the fund product.
3. **Verified ingestion**: 14,129 careers boards with live postings (2026-12-09 ledger), each verified live; a wrong employer is treated as worse than a missing row (issue #195 fixed 36,772 rows).
4. **Distribution through assistants**: connectors live in ChatGPT, Claude and Grok.

## Generated unit-economics table

| | Slow | Base | Fast |
|---|---|---|---|
| Realised ARPPU / month (INR) | 199 | 212 | 224 |
| Expected paid months | 1.8 | 2.2 | 2.9 |
| LTV (INR, net of fees) | 337 | 437 | 595 |
| Blended CAC, content + tooling only (INR) | 2,072 | 1,502 | 1,535 |
| Max affordable paid CAC at 3:1 (INR) | 112 | 146 | 198 |
| LTV / CAC | 0.2 | 0.3 | 0.4 |
| CAC payback (months) | 11.2 | 7.6 | 7.4 |

LTV/CAC below 1 on a content-only budget is a finding, not an error: at 14 to 41 new payers a month
the fixed content and tooling spend dominates. It supports the recommendation to keep B2C spend at
the INR 5,000 to 10,000 floor until a cheaper or higher-value channel is proven.
