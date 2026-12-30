---
type: note
title: "outreach"
---

> Part of the GTM pack, issue #227. Index: [README](README.md).

# Outreach: personas, sequences, objections, FAQ

Rules: never claim performance; open with a specific observation about their universe; one
ask per message; say the limits (history is weeks) in the second message at the latest.

## Personas and what each cares about
| Persona | Cares about | Lead with | Do not say |
|---|---|---|---|
| Alt-data / data-sourcing lead | provenance, DDQ, point-in-time, price | the DDQ pack and restatement log | "proprietary algorithm" |
| Quant researcher | history depth, schema, join keys, flags | schema, `knowledge_ts`, coverage flags | alpha claims |
| Fundamental analyst / PM | a name-level story and alerts | a case on a name they cover | tool tours |
| PE / growth operations partner | portfolio monitoring, diligence | per-company hiring mix and geography | "AI-powered" |
| COO / head of procurement | risk, vendor onboarding, cost | compliance pack, references | feature lists |
| Economist / statistical-agency researcher | a clean vacancy covariate, method, geography | the same-store index and `roles_ex_coverage` | "predicts the jobs report" |
| Workforce / econ-dev officer | employers and skills in their region | a regional coverage report | national totals |
| University curriculum or careers lead | emerging and declining skills by field | the skills-by-field one-pager | "market share" |

## Sequences (5 touches over about 3 weeks; stop on any reply)
1. **Observation** (day 1): "{Name}, for {a fund holding or sector}, open roles at {company}
   moved {x%} over 30 days on a same-store basis; two of those moves are ours (a new board
   and a read change), which we exclude. Would a coverage report on your top 20 names help?"
   `[TO BUILD: the per-account teaser from public holdings, flagged illustrative]`
2. **Method** (day 4): the one-page method and the restatement log; mention the weeks of history.
3. **Case** (day 9): one worked series with its flags.
4. **Offer** (day 14): the 45-minute working session on their universe.
5. **Close the loop** (day 21): "Not the right time? Tell me who owns this and I'll stop."

Variants: warm-intro request (80 words, forwardable), conference follow-up, reply to
"send me a sample", reply to "what is your price" (`[FOUNDER: pricing]`), reply to "how long
is your history" (answer plainly; offer the pilot design).

## Objection handling
| Objection | Answer |
|---|---|
| "You only have weeks of history." | True. We publish the depth and the restatement log, and a pilot defines success on your own holdout. We are not asking you to underwrite alpha. |
| "Is scraping allowed?" | Postings are public and read from employers' own systems. A source-by-source rights review is in progress and we answer the FISD DDQ in full. `[STATUS: SmartRecruiters data-sharing agreement requested; Workday counsel opinion pending]` |
| "Why not Revelio or LinkUp?" | Different shape: we publish what is not hiring (coverage and tagging flags), map tickers by review, and deliver point-in-time features. We do not claim to replace a vendor you trust. |
| "Coverage of my names?" | We send a coverage report per name before you decide. Some names are thin: we say which. |
| "MNPI?" | Public postings only; covenant language in the order form `[FOUNDER: counsel]`. |
| "What if you change a number?" | We restate with a dated log and never back-date `knowledge_ts`. |
| "Single point of failure?" | `[FOUNDER: team, hosting, backups, DR facts]`. State today's reality. |

## FAQ for the website and data room (draft answers)
- **What is "same-store"?** A change counts only for employers we observed on both days.
- **What does a flag mean?** Coverage step: our reader began or stopped seeing part of a
  board. New board: first day of a source. Tagging break: mentions per role jumped because
  how roles are tagged changed.
- **How do you map tickers?** Reviewed against the employer's board and index constituent
  lists read on the day; 36 rejections are enforced so look-alike names never merge.
- **Is visa data inferred?** Stated and inferred are never mixed in the feed or the panel.
- **How fresh is it?** Daily; a coverage report shows the last read per name.
