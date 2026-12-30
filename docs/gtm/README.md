---
type: note
title: "README"
---

> Index of the go-to-market and fundraising material. Parent: [CLAUDE.md](../../CLAUDE.md). Issues: #227 (high-finance buyers), #228 (seed round).

# Go-to-market and fundraising pack

**Rule for every file here: no number is typed by hand.** A figure comes from the
[metrics ledger](metrics-ledger-2026-10-16.md) (regenerate with
`scraper/scripts/audits/metrics_ledger.py`), from a cited public source with the date it was
read, or it is a placeholder marked `[FOUNDER: ...]` / `[TO VERIFY: ...]`.

## Status legend
| Marker | Meaning |
|---|---|
| `[LEDGER]` | Value comes from the metrics ledger; refresh before sending. |
| `[FOUNDER: x]` | Only the founder can supply x (entity, pricing, bios, terms, references). |
| `[TO VERIFY: x]` | Public fact to confirm on the day it is used. |
| `[STATUS: x]` | A live situation that will change; shown as it stands. |

## Current status of open compliance items (shown as-is in every asset)
- `[STATUS: SmartRecruiters data-sharing agreement requested; response pending]`. Until it is
  signed, SmartRecruiters-sourced postings are disclosed as "access under negotiation" and are
  excluded from any institutional coverage figure. See [ats-terms-review.md](ats-terms-review.md).
- `[STATUS: Workday customer-hosted career sites: counsel opinion pending]`.
- `[STATUS: identifying User-Agent and robots.txt / Crawl-delay checks: decision pending]`.
- `[STATUS: terms review of HiringThing, SuccessFactors, Phenom, Oracle: not started]`.

## Contents
| File | For | State |
|---|---|---|
| [metrics-ledger-2026-12-09.md](metrics-ledger-2026-12-09.md) (counts) and [metrics-ledger-2026-11-15.md](metrics-ledger-2026-11-15.md) (skills, datasets, size bands) | everyone, B2B assets | counts generated from production 2026-12-09; the 2026-11-15 ledger still carries datasets, sectors, skills, size bands and entitlements |
| [metrics-ledger-2026-10-16.md](metrics-ledger-2026-10-16.md) | older assets | superseded for B2B; B2C cohort tables still cite it |
| [segment-pitches.md](segment-pitches.md) | #227 | ten buyer segments: use cases, endpoints, sample calls, tier fit |
| [pricing-strategy.md](pricing-strategy.md) | #227, #228 | B2B tier ladder, design-partner terms, reconciliation with the model |
| [pricing-evidence.md](pricing-evidence.md) | #227, #228 | sourced comparable prices with evidence grades |
| [marketing-drafts.md](marketing-drafts.md) | #227 | landing-page blocks and blog outlines (unpublished) |
| [leads/](leads/README.md) | #227 | public-source target lists per segment |
| [high-finance-research.md](high-finance-research.md) | #227 | research with sources |
| [ats-terms-review.md](ats-terms-review.md) | #227, #228 | inventory for counsel |
| [decks/buyer-deck.md](decks/buyer-deck.md) | funds, PE, research | slide-by-slide draft |
| [decks/seed-deck.md](decks/seed-deck.md) | investors | slide-by-slide draft |
| [outreach.md](outreach.md) | #227 | personas, sequences, objections, FAQ |
| [ddq-answer-bank.md](ddq-answer-bank.md) | #227, #228 | FISD-based answers with status |
| [investor-targets.md](investor-targets.md) | #228 | research lanes and process |
| [financial-model.md](financial-model.md) | #228 | model structure and inputs |
| [data-room.md](data-room.md) | #228 | checklist with owner and state |
| [comparables-and-deck-lessons.md](comparables-and-deck-lessons.md) | #228 | comparable raises, deck lessons applied |
| [round-recommendation.md](round-recommendation.md) | #228 | sizing, instrument, milestones, risks (supersedes first-pass) |
| [india-fundraising-and-structure.md](india-fundraising-and-structure.md) | #228 | instruments, tax, DPDP, questions for counsel |
| [fund-contacts.md](fund-contacts.md) | #228, #227 | named investing people and platforms, with sources |
| [coverage-and-cases-2026-10-16.md](coverage-and-cases-2026-10-16.md) | #227 | coverage tiers, worked cases, cohorts |
| [accelerators/](accelerators/README.md) | #228 | accelerator applications: claims reconciliation, market sizing, projections model, answer bank |

## Founder inputs already established
| Input | Value | Source |
|---|---|---|
| Legal entity | Guaq AI Private Limited | stated on the site's own pages (dashboard.py) |
| Billing | monthly, USD 19 and 79 at the headline, six bands | founder, 2026-10-16; docs/billing.md |
| SmartRecruiters | data-sharing agreement requested, pending | founder, 2026-10-16 |
| Contacts on the site | hello@, support@, privacy@ guaqai.me | dashboard.py |
| Public web footprint | none found for "Guaq AI" in a web search on 2026-10-16 | web search |

| Jurisdiction | India (Guaq AI Private Limited) | founder, 2026-10-16 |
| Launch | closed beta until 2026-10-05; live production since; channels: social media and university word of mouth | founder, 2026-10-16 |
| Incorporated | March 2026 | founder, 2026-10-16 |
| Costs today | domain about INR 15,000 a year; hosted on a founder's spare laptop; no salaries | founder, 2026-10-16 |
| Services revenue | under INR 1 lakh a month over 12 months; few retainers renewing | founder, 2026-10-16 |
| GST | not registered | founder, 2026-10-16 |
| Prior funding | none | founder, 2026-10-16 |
| B2B | not advertised; no inbound interest expressed | founder, 2026-10-16 |

Still unknown and needed: registered address, founders' names, bios and pay expectations,
cap table and any vesting, DPIIT status, billing export (MRR), references, and whether any
services client is in finance or hiring. Round sizing is in
[round-recommendation.md](round-recommendation.md).

## How to turn a draft into a sendable asset
1. Run the ledger; paste the dated figures into the `[LEDGER]` slots.
2. Resolve every `[FOUNDER: ...]`; remove or reword any slide whose claim is not yet true.
3. Re-read each `[TO VERIFY: ...]` against its source and add the date.
4. Have counsel read the compliance slides and the DDQ answers before they leave the building.

- [outreach-packs/](outreach-packs/README.md): one outreach pack per lead segment (sequences, call scripts, objections, offer, tailored openers). Drafts only, nothing sent.
- Public B2B page: `/hiring-intelligence` (`scraper/b2b_pages.py`); figures come from `FACTS` there and must match the ledger.
- [../compliance/](../compliance/README.md): crawling-conduct audit, PII inventory, DPDP gap analysis, sub-processors, DDQ closure (2026-11-16).
- [outreach-plan-2026-11-17.md](outreach-plan-2026-11-17.md): phased send order per lead category, gates and exit criteria. Drafts only.
- [outreach-batch-2026-12-03.md](outreach-batch-2026-12-03.md): phase 1 touch-1 drafts and routes, awaiting approval.
- [leads/expansion/batches.md](leads/expansion/batches.md): India and multi-segment expansion, routes and send days.
- [leads/expansion/crm.csv](leads/expansion/crm.csv): one row per route with touch, dates, outcome and do-not-contact flag. Follow-ups: `outreach_email.py --touch 2|3|4` (days 5, 12, 21; stop on any reply).
- [leads/universities/](leads/universities/README.md): university scale-up 2026-12-06: MAHE and Amity maps, 151-route lookalike list, NAAC/NIRF angle, schedule. Drafts only.
