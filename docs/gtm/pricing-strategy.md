---
type: note
title: "pricing strategy"
---

> **Status: approved by the founder on 2026-11-16 (ladder, ranges, 30-day trial).** Tier entitlements and the 30-day trial clock are enforced in code (`scraper/organizations.py`, `scraper/api_keys.py`; tests in `scraper/tests/test_org_trial_and_tiers.py`). Billing stays manual by invoice. Public page: `/hiring-intelligence`.
>
> Part of the GTM pack, issues #227 and #228. Index: [README](README.md). Evidence: [pricing-evidence.md](pricing-evidence.md) (every figure there has a URL, a read date and an evidence grade). Entitlements: [metrics-ledger-2026-11-15.md](metrics-ledger-2026-11-15.md). **A recommendation for the founder to approve; no price here has been quoted to anyone.**

# B2B pricing strategy

## What the evidence does and does not support
- Published list prices are only found at the low end: Coresignal's API is $49 to $5,000 a month and Revelio's self-serve Terminal starts at $1,250 a month. Enterprise data from Revelio, LinkUp, Lightcast and most others is quote-only.
- Public procurement records give real education prices: Lightcast is $13,905 a year for a state-level seat at one college and $30,050 a year for a two-product bundle at another, with about 3% annual escalators, approved one year at a time.
- Alternative-data buyers: a 2020 Neudata survey reported by Institutional Investor puts most datasets at $25,000 to $150,000 a year (third-party, old). Eagle Alpha says job-postings data is usually sold with 7 to 10 years of history at about $40,000 to $100,000 (vendor-stated).
- Design-partner discounts of 30% to 50% for 12 to 24 months are generic startup advice, not alt-data evidence.
- **Not found:** LinkUp, Thinknum, Textkernel, Burning Glass prices; any state workforce agency or central-bank award; Revelio university reseller prices. Do not put a competitor price in any asset.

## Our position
We have 86 days of history against buyers' 3 to 10 year norms, a pending data-rights position on about 15% of live postings (SmartRecruiters, 115,112 of 753,788, 2026-12-09 ledger), and no B2B reference customer. We have what the others have not published: same-store series with flags, reviewed ticker mapping, sector and size cuts, skills and vendor share, Parquet delivery with sha256 catalog, and an API. **Price below the quoted range for mature vendors, charge for the pilot, and re-price as history and rights improve.** Do not discount to zero: a free product trains buyers to treat it as a sample, and funds report needing long trials only if the vendor is serious.

## Recommended structure (USD a year; INR at about 85 per US$, `[TO VERIFY]` the day of quote)
| Tier | Who | Entitlements (enforced in code) | Recommended price |
|---|---|---|---|
| Trial | any organisation | 2 seats, 500 calls a day, 30 days of history, no datasets | free; the organisation works for 30 days from creation, then its seats stop (data kept); an operator can extend it (`/api/admin/orgs/extend-trial`) |
| Research | universities, statistical agencies, government workforce bodies, non-profit research | `research` tier in code, same entitlements as team: 5 seats, 20,000 calls a day, full history, datasets | US$6,000 to US$12,000 (INR 5 to 10 lakh) |
| Team | funds, family offices, VC, PE, banks, corporate strategy | same entitlements | US$18,000 to US$30,000 (INR 15 to 25 lakh); model base of INR 18 lakh sits at the bottom |
| Enterprise | multi-desk firms, quants needing S3, procurement-heavy buyers | 25 seats, unlimited calls, datasets, S3 delivery when live, DDQ and security support | from US$48,000, quoted; do not publish |
Anchors: Research sits between a state-level Lightcast seat ($13.9k) and below its bundle ($30k), because we cover less (no occupation taxonomy, short history); Team sits at the bottom of the $25k to $150k per-dataset range; Enterprise starts where one Eagle Alpha-class dataset price starts, justified by delivery and compliance work, not by data volume.

## Design-partner and pilot terms
- **First five logos only:** 40% off list for 12 months, price for the second year locked at the Team list less 20%, in return for a named reference, a written success test agreed before start, and feedback calls. Pilot length `[FOUNDER]`; funds report needing long trials, so offer six months with a paid pilot fee of about US$3,000 credited to the annual contract.
- **Research buyers:** the standard 30-day trial; an operator may extend it to 90 days on request. The paid step is the Research tier.
- Success tests per segment are in [segment-pitches.md](segment-pitches.md).

## Rules for moving prices
1. **Re-price on history:** raise list by about 25% when the panel reaches six months of history and again at twelve, if the SmartRecruiters agreement is signed and the Workday opinion is in. Existing customers keep their price for the term, with a 3% annual escalator (the evidence from public contracts).
2. **If data rights worsen** (a vendor refuses): exclude that source from the contract, say so in the coverage report and do not discount silently.
3. **No per-ticker or per-field metering** at this stage: three tiers are enough to sell and to explain in a DDQ.
4. Quote enterprise only after a coverage report for the buyer's universe.
5. Review after the first two real quotes: replace the model's INR 18 lakh with the quoted price, as the accelerator pack already says ([accelerators/02-market-sizing.md](accelerators/02-market-sizing.md)).

## Reconciliation with the existing material
- **Financial model and accelerator pack:** base case INR 18 lakh (about US$21k) per logo sits inside the Team range; the INR 10 lakh slow case is a design-partner price; the INR 30 lakh fast case is the top of Team. Year-3 US$20k to US$40k per logo (claims reconciliation) is a Team to low-Enterprise mix. No change to the model's numbers is needed.
- **Seed deck slide 16 (100 funds at US$324,000):** stays withdrawn; it is above every published comparable.
- **B2C ladder** (Pro INR 199, Ultimate INR 799 a month) is unrelated to this ladder and unchanged.

## Operational gaps before the first invoice
- **Availability target:** the founder offers 99.95% in Enterprise agreements, but the audit measured at most about 99.2% for the last 30 days (one home-LAN node, a six-hour outage on 2026-11-05, no external probe). Quote a lower target or start an external probe first; see [../compliance/ddq-closure-2026-11-16.md](../compliance/ddq-closure-2026-11-16.md).
- B2B checkout does not exist: organisations are provisioned by hand (`organizations.py`); invoices, tax treatment and GST registration (founder reports not registered) need counsel and an accountant `[TO VERIFY]`.
- Sales-ready compliance: the FISD answers in [ddq-answer-bank.md](ddq-answer-bank.md) still have open items (robots, User-Agent, terms review); enterprise and bank buyers will not close without them.
- S3 delivery is "rolling out": R2 is enabled on the account but not configured on the host as of 2026-11-16. Do not sell it as live in the Enterprise tier until a customer read-only token has been tested end to end.
- Keys for a real team organisation on production have not been tested against `/v1/datasets`; do that before a paid pilot.

## Decisions for the founder
1. ~~Approve the ladder~~ Approved 2026-11-16.
2. ~~Trial length~~ 30 days, time-boxed in code.
3. Number of design-partner slots and pilot length: still `[FOUNDER]` (doc proposes five and six months).
4. Public-sector rates: the Research tier covers them unless you set another.
5. Currency: quote in USD to funds and banks, INR to Indian buyers `[FOUNDER]`.
