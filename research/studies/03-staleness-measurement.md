---
type: note
title: "03 staleness measurement"
---

# Study 3: How long do filled jobs stay up?

**Working title:** How Long Do Filled Jobs Stay Up? Posting Liveness Across Employer ATSs and Aggregators
**Kind:** measurement study · **Status:** instrumented; collecting from the first sweep
**Earliest publishable data:** ≥ 8 weeks of ledger entries after the first scheduled sweep.

## Problem

"Ghost" and stale postings waste applicants' time, and platforms say little about how common they
are. The employer's own careers site is the source of truth for whether a role is open. Employed
checks it directly (docs/liveness.md), which makes a measurement possible that listing-side data
cannot give: for postings we track, how long after first sight does the employer take them down,
and how much of what other channels show is already gone?

## Research questions

| id | question | measure |
|---|---|---|
| R1 | How long does a posting stay up on the employer's ATS? | Kaplan–Meier survival of postings from first sight to closure, by ATS vendor, sector, region, seniority |
| R2 | What share of postings reachable through aggregator-style channels are already closed on the employer's site? | closed share among aggregator rows at sweep time, by aggregator and age |
| R3 | Are there employers that leave closed roles up? | per-employer share of stored rows the employer's own page marks closed (after the board has stopped listing them) |
| R4 | How precise are the closure rules? | precision and the wrong-close rate from a hand-audited random sample of closures, per rule |
| R5 | Does clicking drive discovery of closures? | share of closures found at the Apply click vs by the sweep vs by the board diff |

## Data

* `job_liveness` (state, reason, http status, timestamps) and `jobs.closed_at/closed_reason`, plus
  first-seen (`scraped_at`) and `last_seen_at`.
* The research ledger's `liveness_sweep` entries (counts and reasons per sweep, runner, code hash).
* Rows the board diff retired (`closed_reason = 'board_diff'`), which gives R1 for the 90%+ of rows on
  boards that scrape cleanly.
* `scripts/research/liveness_study.py` writes the aggregates (no row text) to `results/`.

## Method notes that matter

* **Censoring.** A posting still open at the study end is right-censored; use survival estimators, not
  mean age at closure.
* **Detection delay.** A closure is observed at the next check, not when it happened. Report the
  sweep/scrape cadence per row as the resolution, and use interval-censored estimators for R1.
* **Sampling frame.** Only employers on verified ATS boards; say so. It excludes employers with no ATS
  and boards we cannot read. Report coverage.
* **Closure rule precision (R4).** 'Closed' on an ATS API 404/410 is near-definitive; wording and
  redirect rules require two sightings 6 hours apart. Audit at least 300 closures stratified by rule and
  vendor by opening the page by hand; report precision with a Wilson interval per rule. The
  duplicate-row trap in ARCHITECTURE.md §7 applies: deduplicate by URL before sampling.
* **Unknown is not closed.** 403, 429, 5xx, timeouts and robots refusals never count (the rule that
  keeps throttling from reading as dead employers). Report the unknown share per vendor.

## Threats

* Catalogue bias toward ATS-using employers; findings do not generalise to all postings.
* Rule wording drift (employers change closed-page text); rules are versioned via `code_hash`.
* Aggregators change their own behaviour; R2 is a snapshot, dated.
* Survivorship: rows we retire stop being re-checked; keep closed rows in a separate series.

## Ethics and conduct

Only data collected under the post-2026-11-16 crawling conduct is in scope (see `../ethics.md`).
Probes use the identified `EmployedBot` User-Agent, obey robots.txt and Crawl-delay, and make at most two
concurrent requests per host.

## Status log

| date | event |
|---|---|
| 2026-11-27 | liveness sweep, click check and `job_liveness` shipped (PR #311) |
| 2026-12-01 | ledger logging of every sweep; study plan; exporter script |
