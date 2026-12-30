---
type: note
title: "04 financial projections"
---

> Part of the accelerator-application pack (issue #228). Index: [README](README.md). Code: [model/model.py](model/model.py).

# Financial projections: 36 months, three scenarios

**Status: an evidence-anchored plan, not a forecast.** The product has been live for six weeks,
the organic customer base is 12 payers, and no institutional price has been quoted. The model
therefore (a) takes every B2C input from what was measured on 2026-11-13, (b) takes B2B inputs from
published vendor prices and labels them as assumptions, and (c) is built so that an evaluator can change
any input and see the answer. Regenerate everything below with `python model/model.py`;
`python model/model.py --check` asserts that cash equals the cumulative EBITDA plus the cheque, that
the scenarios are ordered, that the payer recursion converges to `new / (1 - retention)`, and that
even the fast case stays below Internshala's FY25 revenue of INR 44.1 crore in year 3.

Month 1 is December 2026. The cheque arrives in month 4 (March 2027) in every run, so the first three
months stay at today's zero burn.

## Input register

| Input | Slow | Base | Fast | Source / grade |
|---|---|---|---|---|
| Sign-ups a month in month 1 | 180 | 180 | 180 | production, last 4 weeks averaged about 180 (A) |
| Sign-up growth a month, halving every 10 / 12 / 14 months | 4% | 8% | 12% | assumption (C); a flat to falling weekly trend since launch week argues for the slow case |
| Sign-up to paid conversion | 1.0% | 2.0% | 3.5% | 0.4% recent, 3.4% launch cohort; ChartMogul 3% to 5% "good" (A/B) |
| Monthly paid retention | 45% | 55% | 65% | 4 of 10 first renewals confirmed, up to 6 of 10 (A) |
| Plan mix | 11 Pro : 1 Ultimate | same | same | production (A) |
| Collected share of list price | 80% | 85% | 90% | launch-week discounts (A) |
| Annual price rise | 0% | 4% | 8% | 8% is the seed deck's own assumption |
| First paid B2B logo (month) | 15 | 9 | 6 | assumption (C): conversations started, no quote |
| New B2B logos a month afterwards | 0.10 | 0.25 | 0.50 | assumption (C) |
| B2B price per logo per year | INR 10 lakh | INR 18 lakh | INR 30 lakh | US$12k / 20k / 34k against US$30k to US$250k published (B) |
| Annual logo churn | 25% | 15% | 10% | assumption (C) |
| Services revenue | INR 60,000 a month, declining 10% a month | same | same | founder: under INR 1 lakh a month, few renewals |
| Founder pay (both, per month, from funding) | INR 80,000 | INR 1,20,000 | INR 1,60,000 | founder wants "competitive monthly pay"; confirm (C) |
| Hires (month: INR a month) | 6: 70k | 5: 70k, 5: 40k, 9: 80k | five roles from month 5 to 12 | assumption (C) |
| Infrastructure | INR 30,000 fixed + 3% of revenue | same | same | **cluster invoice unconfirmed** (C) |
| Compliance, CA, counsel | INR 15,000 a month | same | same | (C) |
| Marketing | 5% of B2C revenue, floor INR 5,000 | 10%, INR 10,000 | 15%, INR 25,000 | organic-first (C) |
| B2B go-to-market | INR 15,000 a month | INR 25,000 | INR 40,000 | (C) |
| Data licences | INR 2 lakh from month 10 | INR 1 lakh | none | depends on ATS agreements (C) |
| Contingency on opex | 10% | 10% | 10% | (C) |
| Payment fee | 4% | 4% | 4% | [TO VERIFY] Dodo schedule for India |

## Results


#### Slow scenario (raise INR 1.5 cr in month 4)

| End of | Signups/mo | Paying (B2C) | B2B logos | ARR (INR cr) | Revenue (INR cr, year) | EBITDA (INR cr, year) | Cash (INR cr) |
|---|---|---|---|---|---|---|---|
| Year 1 (month 12) | 241 | 4 | 0.0 | 0.00 | 0.04 | -0.15 | 1.35 |
| Year 2 (month 24) | 279 | 5 | 1.7 | 0.17 | 0.12 | -0.36 | 0.99 |
| Year 3 (month 36) | 298 | 5 | 2.4 | 0.24 | 0.21 | -0.32 | 0.67 |

EBITDA break-even (sustained): not within 36 months.

#### Base scenario (raise INR 1.5 cr in month 4)

| End of | Signups/mo | Paying (B2C) | B2B logos | ARR (INR cr) | Revenue (INR cr, year) | EBITDA (INR cr, year) | Cash (INR cr) |
|---|---|---|---|---|---|---|---|
| Year 1 (month 12) | 333 | 14 | 1.7 | 0.31 | 0.13 | -0.24 | 1.26 |
| Year 2 (month 24) | 473 | 20 | 4.3 | 0.80 | 0.60 | -0.05 | 1.21 |
| Year 3 (month 36) | 564 | 25 | 6.5 | 1.27 | 1.08 | 0.41 | 1.63 |

EBITDA break-even (sustained): month 20.

#### Fast scenario (raise INR 1.5 cr in month 4)

| End of | Signups/mo | Paying (B2C) | B2B logos | ARR (INR cr) | Revenue (INR cr, year) | EBITDA (INR cr, year) | Cash (INR cr) |
|---|---|---|---|---|---|---|---|
| Year 1 (month 12) | 465 | 41 | 3.9 | 1.18 | 0.48 | 0.02 | 1.52 |
| Year 2 (month 24) | 847 | 79 | 9.3 | 3.02 | 2.25 | 1.42 | 2.93 |
| Year 3 (month 36) | 1,183 | 113 | 14.1 | 4.97 | 4.20 | 3.31 | 6.25 |

EBITDA break-even (sustained): month 8.

#### Unit economics at month 12 (product revenue only)

| | Slow | Base | Fast |
|---|---|---|---|
| Realised ARPPU / month (INR) | 199 | 212 | 224 |
| Expected paid months | 1.8 | 2.2 | 2.9 |
| LTV (INR, net of fees) | 337 | 437 | 595 |
| Blended CAC, content + tooling only (INR) | 2,072 | 1,502 | 1,535 |
| Max affordable paid CAC at 3:1 (INR) | 112 | 146 | 198 |
| LTV / CAC | 0.2 | 0.3 | 0.4 |
| CAC payback (months) | 11.2 | 7.6 | 7.4 |

#### Runway by cheque size (month 4 arrival)

| Cheque | Slow | Base | Fast |
|---|---|---|---|
| INR 1.5 cr (~US$170k) | 36+ months (lowest 0.67 cr, month 36 0.67 cr) | 36+ months (lowest 1.18 cr, month 36 1.63 cr) | 36+ months (lowest 1.43 cr, month 36 6.25 cr) |
| INR 4.4 cr (~US$500k) | 36+ months (lowest 3.57 cr, month 36 3.57 cr) | 36+ months (lowest 4.08 cr, month 36 4.53 cr) | 36+ months (lowest 4.33 cr, month 36 9.15 cr) |
| INR 8.8 cr (~US$1M) | 36+ months (lowest 7.97 cr, month 36 7.97 cr) | 36+ months (lowest 8.48 cr, month 36 8.93 cr) | 36+ months (lowest 8.73 cr, month 36 13.55 cr) |

#### Sensitivity: base-case B2C-only ARR at month 24 (INR lakh)

| Paid conversion vs monthly retention | 0.45 | 0.55 | 0.65 |
|---|---|---|---|
| 1.0% | 0.22 | 0.27 | 0.34 |
| 2.0% | 0.45 | 0.54 | 0.68 |
| 3.5% | 0.78 | 0.95 | 1.20 |

B2C share of base product ARR at month 36: 0.5%.

#### One-at-a-time swing on base total ARR at month 36

| Driver | Worse | Better |
|---|---|---|
| B2B price per logo -/+20% | -19.9% | +19.9% |
| New logos per month -/+20% | -17.7% | +17.7% |
| First paid logo +3 / -3 months | -8.0% | +7.7% |
| Logo churn x1.5 / x0.5 | -8.2% | +9.3% |
| Paid conversion -/+20% | -0.1% | +0.1% |
| B2C retention -/+20% | -0.1% | +0.2% |
| Signup growth -/+20% | -0.1% | +0.1% |

GST sensitivity: if year-2 B2C receipts are GST-inclusive at 18%, base year-2 revenue falls by INR 0.07 lakh (0.1% of revenue). B2B invoices add GST on top and the buyer reclaims it. Registration is compulsory above the INR 20 lakh threshold (services turnover counts).

## How to read the results

1. **The business is B2B.** B2C is 0.5% of base-case product ARR in month 36. Doubling B2C
   conversion changes year-3 ARR by about 0.1%; the one-at-a-time table shows B2B price, new-logo rate, first-logo date and logo churn move the answer.
2. **The cheque is not consumed by the plan.** At INR 1.5 crore the base case never goes below INR 1.18 crore; the slow case ends month 36 with INR 0.67 crore. The company is cheap to run, so a larger cheque buys speed (sales hires, a managed host, data licences, legal), not survival. This is why [round-recommendation.md](../round-recommendation.md) argues for INR 1 to 1.5 crore plus the seed fund scheme, and why a US$500k to US$1M accelerator cheque has to come with a use-of-funds plan that accelerates B2B; see [05](05-application-answers.md).
3. **Break-even in the base case is month 20** (sustained EBITDA of zero or better); the fast case is
   month 8; the slow case does not reach it within 36 months, which is the failure mode to describe honestly.
4. **What would change the picture:** a quoted institutional price; a signed college licence; a measured
   paid-acquisition channel under INR 150 a payer; data-rights outcomes for SmartRecruiters and Workday.
5. **Limits**: month-over-month cohorts are not tracked (a single retention number); B2B logos are
   fractional expected values; there is no corporate tax (losses carry forward), no working-capital
   cycle for B2B invoices (30 to 60 days in India is typical), and no FX (all B2B in INR).
   Round costs (legal, stamp duty, valuation report) are also excluded; see [india-fundraising-and-structure.md](../india-fundraising-and-structure.md).

## Use of funds (base case, INR 1.5 crore, first 24 months after funding)

| Line (months 4 to 27) | INR lakh | Share of spend |
|---|---|---|
| Founders pay (2) | 31.7 | 27% |
| Engineering and growth hires (2) | 27.8 | 24% |
| B2B sales hire | 16.7 | 14% |
| B2B go-to-market | 6.1 | 5% |
| Content and tooling | 2.6 | 2% |
| Compliance, CA, counsel | 4.0 | 3% |
| Data licences | 18.0 | 15% |
| Infrastructure | 9.9 | 8% |
| **Total spend** | **116.8** | 100% |
| Revenue over the same months | 94.1 | |
| Net draw on the cheque | 22.7 of 150.0 | 15% |

Generated from `model.py` (same inputs as above, 10% contingency applied to people, marketing, go-to-market and compliance). The cheque is not exhausted; the unspent balance is the runway, and a larger accelerator cheque would be allocated first to the B2B sales line and the data-rights work, then to engineering.
