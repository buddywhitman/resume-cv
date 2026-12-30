---
type: note
title: "outreach plan 2026 11 17"
---

> Part of the GTM pack, issue #227. Index: [README](README.md). Packs: [outreach-packs/](outreach-packs/README.md). Leads: [leads/](leads/README.md).

# Outreach plan by lead category (drafted 2026-11-17)

Nothing is sent. Every phase ends at a founder gate. The packs hold the copy; this file holds the order, the gates and the capacity limits.

## Constraints that set the order
- First touches: at most 10 a week while the coverage report is built by hand ([pack rules](outreach-packs/README.md)). 60 priority-A rows at 10 a week is 6 weeks of sending, so order matters.
- Every touch states the 86-day history (since 2026-09-06) and the limits. Never-say list applies.
- One route per organisation, never a named person. Re-read the source URL on the send day.
- `/hiring-intelligence` is now merged (#273). Link it only after the deploy is verified live (see Gate 0).

## Gate 0 (before any send, founder)
1. Verify `https://jobs.guaqai.me/hiring-intelligence` returns 200 after the #273 deploy; then the "do not link it" rule in the pack README can be lifted.
2. Add written SmartRecruiters approval to the data room; update `ddq-answer-bank.md` and `ats-terms-review.md` with the 2026-11-16 statements (#278 carries the DDQ edits).
3. Coverage report: pick manual process or a generator (`scraper/scripts/audits/`); one report must take under 30 minutes or the 10 a week cap drops.
4. Decide sample-Parquet-before-pilot (trial has no datasets).
5. Refresh the metrics ledger (the packs quote 2026-12-09 for counts; skill, dataset and size figures are from 2026-11-15).

## Phases, in send order
| Phase | Category | A rows | Tier | Why this slot | Cadence and note |
|---|---|---|---|---|---|
| 1 (week 1-2) | Higher education | 11 | Research US$6-12k | Fast cycles, trial fits, academic price still `[FOUNDER]` | 10 first touches in week 1, remaining 1 in week 2. Offer curriculum skills one-pager (skills by field). |
| 2 (week 1-3, parallel, low volume) | Hedge funds, quants, HFT: data marketplaces first | 20 (start with the marketplace and alt-data listing rows) | Team / Enterprise | Marketplace listings take weeks to months (Eagle Alpha, Neudata, FactSet), so submit now, once each, no cadence | Submit questionnaires, do not run the 4-touch sequence. HFT is low priority: sourcing contacts only. |
| 3 (week 2-3) | Government workforce / econ-dev | 3 | Research | Few rows, regional coverage report is the offer | Send all 3; build a regional report each. Public-sector invoicing in INR/USD/GBP is `[FOUNDER]`. |
| 4 (week 3-4) | Corporate strategy / CI | 10 | Team | Includes competitors and HR-tech: drop any row that is a direct competitor before touch 1 | Vendor-CI angle uses share of mentions by category. |
| 5 (week 4-5) | PE, VC, banks, family offices | 12 | Team / Enterprise | Procurement and DDQ heavy; DDQ answers must be reviewed by counsel first | Expect a FISD DDQ on first reply. VC: say funding stage is not held. |
| 6 (week 5-6) | Hedge funds, quants (direct, non-marketplace) | remaining of 20 | Team / Enterprise | Needs a coverage report on named tickers and a worked case; history depth (86 days vs 7-10 years) is the main objection, so lead with a pilot | Run the pilot design, not an alpha claim. |
| 7 (week 6+) | Economic research, statistics, central banks | 4 | Research | Formal procurement, free official series cap price, 86 days cannot support seasonal adjustment | Send only the method note and `roles_ex_coverage`; long cycle. |

## Per-phase exit criteria
- Phase done when every A row has had touch 1-4 or replied, and each reply is logged with an outcome tag.
- Move to B rows of a category only if A-row reply rate is at least one reply in ten; otherwise fix the message first.
- Weekly review: replies by objection tag (history, incumbent, free series, procurement, MNPI, rights, price). The top tag decides next week's copy change.

## Next actions (in order)
1. Founder clears Gate 0.
2. Pull the phase-1 pack (`outreach-packs/higher-education.md`), re-verify the 11 rows, build coverage one-pagers.
3. Founder approves the batch; send Tuesday to Thursday.
4. Log in the CRM fields listed in the pack README.
