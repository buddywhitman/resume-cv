---
type: note
title: "01 traction evidence"
---

> Part of the accelerator-application pack (issue #228). Index: [README](README.md). Reconciliation: [00](00-claims-reconciliation.md).

# Traction evidence, read on 2026-11-13

Every figure below was read from a system of record on 2026-11-13 and can be re-read with the
commands at the end. Customer names, e-mail addresses and phone numbers were seen during the read
and are **not** recorded here; only aggregates are. Internal accounts (the two founders and the
app-store review account) are separated out everywhere.

## Billing (Dodo Payments, live mode)

Source: `dodo payments list`, `dodo customers list`, `dodo products list`, `dodo refunds list` (Dodo CLI 3.7.4, stored API key, live mode).
Window: 2026-10-06 (first live payment) to 2026-11-13.

| Measure | Value |
|---|---|
| Payment attempts | 35 |
| Succeeded | 24 (21 moved money, 3 were INR 0 reviewer/trial charges) |
| Failed | 6 (2 on 11 Nov, 3 on 7 Nov, 1 on 7 Oct) |
| Processing | 2 (12 and 13 Nov) |
| Abandoned (`requires_payment_method`) | 2 |
| Cancelled | 1 (a founder's test subscription) |
| Money collected, all succeeded charges | INR 4,732.85 |
| Of which internal (one founder test: INR 99.50 + 699.72) | INR 799.22 |
| **Organic money collected** | **about INR 3,934** |
| Distinct customers in Dodo | 17 (3 internal) |
| Subscriptions charged at least once, organic | 14 |
| Refunds | none listed |
| Products | Pro and Ultimate, each monthly, annual and 5-year (6 products created 5 Oct 2026) |

Price points on the 21 charges that moved money (internal ones included): INR 199 (13 charges),
INR 99.50 and 99.88 (a launch-week discount, 5 charges), INR 149.25 (one proration), INR 799
(Ultimate, 1), INR 699.72 (a founder's upgrade test, 1).
Dodo is a merchant of record; refund, chargeback and payout reports are in the Dodo dashboard and
were not available through the CLI [TO VERIFY: export the payout report for the data room].

### First-renewal outcomes (organic, subscriptions first charged 6 to 13 Oct)

| Outcome by 13 Nov | Subscriptions |
|---|---|
| Renewed | 4 |
| Processing | 2 |
| Failed (may be retried by Dodo) | 4 |
| **Total due** | **10** |

First-cycle retention is therefore between 40% (confirmed) and 60% (if both pending charges clear),
and at most 100% minus any failed charge that is not recovered. The model uses 45%, 55% and 65% for
slow, base and fast. Small sample: one cohort, 10 subscriptions.

## Accounts and plans (production database, read-only transaction)

| Measure | Value |
|---|---|
| Accounts (merged duplicates excluded) | 452 (450 members, 2 admins), first created 2026-08-19 |
| Created before 1 Nov | 356 |
| Created since the 5 Oct go-live | 375 (9.6 a day) |
| Created in the last 30 days / 7 days | 246 / 49 |
| Paid plan now | 14 (11 Pro, 3 Ultimate); 2 Ultimate are internal; **12 organic** |
| Price band of every paid account | `in` (India pricing) |
| Accounts with a stored profile (`user_preferences`) | 362 (80%) |
| Accounts with a referral code applied | 3 |
| Suspended | 0 |

Sign-ups by week (Monday): 17 Aug 4, 24 Aug 5, 31 Aug 14, 7 Sep 29, 14 Sep 6, 21 Sep 15, 28 Sep 2,
**5 Oct 108**, 12 Oct 40, 19 Oct 47, 26 Oct 93, 2 Nov 56, 9 Nov 31 (to the 12th).

Paying accounts by the week they signed up: 5 Oct 10, 12 Oct 3, 19 Oct 1, and none from 26 Oct,
2 Nov or 9 Nov. Launch-week users (largely the founders' network) converted at about 9%; the 227
accounts created since 19 Oct have produced one payer so far. That cohort is young, so treat it as
"not yet proven", not as a rate.

## Webhook ledger (what the billing and auth providers sent)

| Event | Count | Latest |
|---|---|---|
| `user.created` (Clerk) | 374 | 12 Nov |
| `session.created` (Clerk) | 461 | 12 Nov |
| `subscription.updated` (Dodo) | 68 | 12 Nov |
| `payment.processing` (Dodo) | 25 | 12 Nov |
| `credit.added` (Dodo) | 23 | 12 Nov |
| `email.sent` / `delivered` / `bounced` (Resend) | 1,064 / 965 / 101 | 12 Nov |

The 101 bounces on 1,064 sends (9.5%) is a deliverability issue worth fixing before a campaign.

## Not measured in this pass
- Clerk-side total users (no secret key in the CLI session), DAU/WAU/MAU, retention curves, traffic
  sources, and the "40% from AI answer engines" claim: PostHog is not installed on this laptop.
  Run the PostHog agent help and export the referrer and active-user reports for the data room.
- Index size and board count: 605,653 postings and 13,416 boards on 2026-10-15 (as of this pass); 753,788 postings and 14,129 boards on 2026-12-09 ([ledger](../metrics-ledger-2026-12-09.md)).
- Infrastructure after the move to a cluster (see the open point in [00](00-claims-reconciliation.md)).

## Reproduce
```
dodo payments list            # one page returns all 35 payments; "list 2" is empty
dodo customers list
# read-only SQL on the edge database (never write from a probe):
ssh buddywhitman@192.168.1.200 'docker exec -i -e PGOPTIONS="-c default_transaction_read_only=on" guaq-ai-postgres-1 psql -U admin job_alerts' < query.sql
```
Queries used: counts of `users` grouped by `plan_tier`, `platform_role`, `price_band`; sign-ups per
ISO week; paying accounts per sign-up week; `webhook_events` grouped by `event_type`.
