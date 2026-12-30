---
type: note
title: "00 claims reconciliation"
---

> Part of the accelerator-application pack (issue #228). Index: [README](README.md). Evidence: [01-traction-evidence.md](01-traction-evidence.md).

# Seed deck claims vs the billing and product record

**Read this before any application is submitted.** The seed deck
(`active/business/guaq/funding/decks/Employed_by_Guaq_AI_Seed_Pitch.pdf`, dated November 2026, 18 slides)
states traction figures labelled "Founder-reported, 31 Oct 2026". On 2026-11-13 the same figures were
checked against Dodo Payments (live mode) and the production `users` table. Several are about
2 to 3 times higher than the records show. Accelerators (YC, Peak XV Surge, a16z speedrun, Accel)
ask for a Stripe/Dodo-style revenue export or a screen-share during diligence, so any figure that
does not reconcile will cost more credibility than the smaller true figure would.

## The reconciliation

| Deck slide | Deck says | Record shows | Source | Verdict |
|---|---|---|---|---|
| 9 | 840 students signed up | 356 accounts created before 1 Nov; 452 by 12 Nov | `users` table; Clerk `user.created` webhooks total 374 | **Overstated 2.4x.** A Clerk-side count could not be pulled (the Clerk CLI had no secret key in this session); if a defined metric supports 840, export it and cite the definition. |
| 9 | 30 paying students | 14 accounts hold a paid plan, 2 of them internal (a founder and the app-review account); **12 organic payers**. Dodo: 14 organic subscriptions have ever been charged | `users.plan_tier`; `dodo payments list` | **Overstated 2.1x to 2.5x.** |
| 9 | ~INR 11,000 monthly recurring revenue | INR 2,988 at list price for the 12 organic payers (11 Pro, 1 Ultimate); INR 4,586 if the 2 internal Ultimate accounts are counted | `users.plan_tier` x list price | **Overstated about 3.7x.** Realised MRR is lower again because several launch-week subscriptions were charged INR 99.50 to 99.88. |
| 9 | 3.6% of sign-ups pay | 12 of 452 = 2.7% overall; 12 of 356 = 3.4% of the accounts that existed on 31 Oct; **1 of the 227 accounts created since 19 Oct** | `users` | The ratio is defensible for the launch cohort; the latest four cohorts have not converted. Say so. |
| 9 | ~28 new students a day | 9.6 a day since launch (375 accounts in 39 days); 8.2 a day over the last 30 days; 7 a day over the last 7 | `users.created_at` | **Overstated about 3x.** Launch week (5 Oct) peaked at about 15 a day. |
| 9 | 40% of visitors from AI answer engines | Not checked | PostHog CLI not installed here; no analytics export read | **Unverified.** Export the PostHog referrer report before using it. |
| 10 | INR 285 average a month; INR 710 per payer over a hunt | List-price mix of the 12 organic payers is INR 249; realised about INR 212; first-renewal success 4 of 10 confirmed, up to 6 of 10 | Dodo, `users` | Replace with INR 212 x 2.2 paid months = **about INR 465 per payer** (see [03](03-business-model-and-unit-economics.md)). |
| 6, 12 | 600,000+ roles from 21,000+ company pages; index grew 416,000 to 612,000 in October | The 2026-10-15 ledger shows 605,653 postings from 13,416 boards | [metrics ledger](../metrics-ledger-2026-10-16.md) | Not re-measured on 2026-11-13; the 2026-12-09 ledger shows 753,788 live postings from 14,129 boards and 22,169 distinct employer strings ([ledger](../metrics-ledger-2026-12-09.md)). Re-run `scraper/scripts/audits/metrics_ledger.py` and quote the boards figure it gives. |
| 15 | 3.2M users and 115,000 payers in Year 3; INR 10.2 cr revenue | Needs about 90,000 sign-ups a month on average; observed is about 250 a month | arithmetic on the above | **Not supportable by organic channels.** See [02](02-market-sizing.md) for the replacement build-up. |
| 16 | 100 fund clients at US$324,000 a year | Published estimates for comparable hiring-data vendors are US$30,000 to US$250,000 (Revelio US$85,000 to US$120,000) | web search 2026-11-13, see [02](02-market-sizing.md) | Above every published comparable. Restate at US$20,000 to US$40,000 a logo for year 3. |

## What is solid and can be said without hedging

- The product is live in production since 5 October 2026 and has taken real payments through Dodo
  Payments in live mode (35 payment attempts, 21 charges that moved money).
- Of the 10 organic subscriptions that reached a first renewal date, at least 4 renewed on the
  first cycle (2 more are still processing, 4 failed and may be retried).
- The three strongest slides need no inflated number: problem (3), the eligibility-matching
  edge (6), and AI-assistant distribution (7). Slide 17 (founders) is a strength.
- Every channel so far is organic and the company has spent nothing on acquisition.

## Recommended edits to the deck (the PDF source is not in the repo; hand these to whoever edits it)

1. Slide 9: replace with 452 sign-ups (12 Nov), 12 paying students, about INR 3,000 MRR at list price,
   2.7% of sign-ups paying, about 8 new sign-ups a day. Add "Dodo Payments live mode, 13 Nov 2026"
   and keep the "Founder-reported" label off numbers a processor can confirm.
2. Slide 10: use the observed mix and INR 465 per payer.
3. Slide 15: use the base case from [04](04-financial-projections.md); keep the 5% / 8% paying-share
   arithmetic only as an illustration of the market ceiling, labelled as such.
4. Slide 16: lower the fund price to the published comparable range.
5. Add one slide that says plainly: B2C is the distribution and the data moat; institutional data is
   the revenue (about 99% of year-3 product revenue in the base case). That reframing is true to
   the numbers and is a stronger story than inflated B2C counts.

## Open points that only the founders can close
- Is 840 a Clerk "sign-up started" or a PostHog "account created" figure? If it is defined and exportable, keep it with the definition.
- Which 30 accounts were counted as payers on 31 Oct? Dodo shows 17 customers in total.
- Are any of the 12 organic payers friends or family of the team? Applications ask; the answer is in [06-hostile-questions.md](06-hostile-questions.md).
- Cluster move: the edge host reached on 2026-11-13 is still a Docker host (it rebooted about 11:44 UTC that day); no Kubernetes control plane was found on it. The cluster described in the request was not located, so infrastructure cost is a placeholder in the model.
