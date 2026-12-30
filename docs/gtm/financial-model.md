---
type: note
title: "financial model"
---

> Part of the GTM pack, issue #228. Index: [README](README.md).

# Financial model: structure, inputs and what is already known

A model is only as honest as its inputs. This file fixes the structure and lists every input
with its source. Build it as a spreadsheet from this layout; keep this file as the assumptions
page so the data room has one place to see where each number came from.

## Known from the system `[LEDGER]`
| Input | Value | Source |
|---|---|---|
| Registered users | 216 | users table, 2026-10-15 |
| Signups last 7 / 30 days | 84 / 160 | users.created_at |
| Paid plans | 14 (10 pro, 4 ultimate) | users.plan_tier (webhook-written) |
| Free-to-paid conversion (to date) | 6.5% of registered | 14 / 216, immature cohort |
| Headline plan prices | USD 19 and 79 per month (pro, ultimate) at the headline, six currency bands (founder-confirmed monthly) | docs/billing.md |
| Live postings / boards | 753,788 / 14,129 | metrics ledger 2026-12-09 (the other rows in this table are from 2026-10-15) |

Do not annualise a 7-day signup count; treat it as a trend to watch, not a base rate.

## Inputs only the founder can supply
Cash on hand and monthly burn; salaries and headcount plan; infrastructure and data costs
(edge host, Cloudflare, Clerk, Resend, PostHog, Sentry, Axiom, data agreements);
payment-provider fees and tax; refund and chargeback rates; B2B price points and packaging;
sales cycle and pilot conversion assumptions; legal and compliance budget (counsel, DDQ,
insurance); marketing budget by channel.

## Structure (monthly, 36 months, three scenarios)
1. **Users**: signups by channel (SEO, marketplaces and MCP, referrals, outbound) -> activation
   (onboarding completed 172 of 216, 80%) -> paid by tier -> churn by cohort.
2. **B2C revenue**: tier x currency band x users, net of provider fees and tax; localised
   price bands are not FX-derived, so model each band on its own.
3. **B2B revenue**: pilots -> paid seats and data feeds; ACV by segment; sales cycle in
   months; pilot to paid conversion; expansion by universe.
4. **Costs**: people, infrastructure, data licences (SmartRecruiters and others as agreements
   land), compliance, sales and marketing, G&A.
5. **Cash and runway**: months of runway at each scenario; the raise as an input.
6. **Sensitivities**: conversion rate, B2B ACV, pilot conversion, data-licence cost per vendor,
   churn. Show break-even months for each.

## Scenario guide
| | Base | Slow | Fast |
|---|---|---|---|
| B2C paid conversion | `[FOUNDER]` | lower | higher |
| First paid B2B logo (month) | `[FOUNDER]` | later | earlier |
| B2B price per logo | see [pricing-strategy.md](pricing-strategy.md); model base INR 18 lakh | INR 10 lakh | INR 30 lakh |
| Data-licence cost | one agreement | several | none required |

## Unit economics to compute (ledger + billing export)
CAC per channel (needs spend and attribution), payback, gross margin per plan after provider
fees, support cost per user, B2B gross margin including data-licence cost.

## Known gaps
No revenue or churn export is in the repo (billing provider is the source of truth); no
attribution table for acquisition channels; organisation seats are provisioned by hand, so
B2B revenue today is not self-serve.
