---
type: note
title: "016 location accuracy and dns precheck"
---

# 016 - Location Classification Accuracy, and Not Timing Out on Domains That Don't Exist

Date: 2026-08-23

## Context

Location is one of the two axes a job seeker filters on, and it had never been audited.
Measured against 46,795 live rows, `classify_market_location_scope` was wrong in both
directions at scale.

### False negatives - a third of the index looked location-free

**32.8% of all jobs (15,334 rows) landed in `remote`.** Most were on-site US roles whose
city simply wasn't on the hardcoded list:

| location | rows |
|---|---|
| `Hawthorne, CA` | 800 |
| `Bastrop, TX` | 622 |
| `Redmond, WA` | 468 |
| `Starbase, TX` | 392 |
| `Cape Canaveral, FL` | 115 |

There were **no US state codes in the matcher at all** - it listed a handful of cities
("san francisco", "austin", "seattle") and nothing else. `Hong Kong`, `CN,Shanghai` and
`RO,Iasi` (all real live values) had no country entry either.

Worse than the miss: the fallback for *unrecognised* was `remote`, and so was the value
for an *empty* location string. So "we could not parse this" and "this job is remote" were
the same answer. Every user filtering for remote work was shown thousands of on-site jobs.

### False positives - bare city names picked the wrong continent

Matching a city anywhere in the string, with dict order as the tiebreak:

| location | classified as |
|---|---|
| `Cambridge, MA` | **uk** |
| `Birmingham, AL` | **uk** |
| `Manchester, NH` | **uk** |
| `Dublin, OH` | **ie** |
| `Sydney, Nova Scotia` | **au** |
| `La Defense, France` | **us** |

The last one because the US pattern contained the bare token `la`.

## Decisions

Rewritten to read a location the way it is actually written, most-specific-signal first,
and to distinguish *unknown* from *remote*.

1. **Explicit country** anywhere in the string, matched against whole comma-separated
   segments only - so `la` in "La Defense" cannot match Louisiana.
2. **US state / Canadian province** qualifier. This is what recovers the large on-site US
   population.
3. **Genuinely remote**, stated as such.
4. **Unambiguous city** - a deliberately conservative list. Cambridge, Birmingham,
   Manchester, Dublin, Sydney, Perth and Ontario are *absent*: they name places in more
   than one country, and guessing is exactly the bug being fixed.
5. **Multi-market** (`2 Locations`, `EMEA`, `APAC`) - real information, neither one
   country nor remote.
6. Otherwise **`unspecified`**, never `remote`.

**Ambiguous two-letter codes are resolved by position.** `CA`, `IN`, `DE`, `GA` and others
are both US states and country codes. Feeds that emit an ISO country put it first
(`CN,Shanghai`, `MY,Penang`, `US,CA,San Jose`); a US address puts the state after the city
(`Hawthorne, CA`). Without this rule every Californian job read as Canadian. US states are
also checked across all tokens *before* provinces, so `Ontario, CA` is Ontario, California
(Canada would be written `Ontario, Canada`).

Also handles the hyphen-primary format Workday feeds use
(`USA-Colorado-Fort Collins-4380 Ziegler Road`) and the missing-comma form
(`San Mateo, CA United States`).

### Result

| bucket | before | after |
|---|---|---|
| `us` | 33.1% | **38.6%** |
| `remote` | 32.8% | **5.4%** |
| `unspecified` | - | 15.8% |

Of the 15.8% unspecified, **14% are genuinely empty location strings from the source**.
Only **1.8% of all rows are non-empty but unparsed** - that is the real residual error
rate, down from a third of the index being misfiled.

## Two domain-classification corrections

Both are word senses the keyword matchers cannot separate, and in both the *earlier* word
in the title is the misleading one - so the position tie-break from ADR 012 actively
picked wrong:

- `IC Designer Analog Mixed-Signal ASICs`, `Analog Layout Designer` → chip design is
  **hardware_engineering**, not visual design. "designer" sits earlier than "asic".
- `Content Moderator` → trust-and-safety **operations**; only the word "content" is
  shared with content design.

## DNS pre-check: don't spend a timeout on a host that doesn't exist

Given ADR 015 (two thirds of `targets.json` points at domains that never existed), the
per-target timeout was being spent overwhelmingly on DNS failures. A resolve check before
scraping costs milliseconds and skips those immediately.

Measured on 80 `playwright_html` targets - the population that is 92% of the target list:

| | wall clock |
|---|---|
| without pre-check | 44.9s |
| with pre-check | **24.6s** |

1.8×, on top of ADR 014's 4.7× from concurrency.

This is deliberately **non-destructive**, unlike the pruner: nothing is deleted, the
failure is recorded in `target_health` as `hostname does not resolve (DNS NXDOMAIN)`, and
a domain that starts resolving is picked up on the next pass with no intervention. It also
returns True on anything other than a definitive NXDOMAIN - a resolver timeout must not be
read as "this employer does not exist", because the cost of a false negative (skipping a
real company for a whole run) is much higher than one wasted timeout.

## Consequences

- `_loc_scope` gained two values, `unspecified` and `multiple`. Anything enumerating
  location scopes needs them; `remote` now means genuinely remote and is ~6× smaller.
- Existing rows needed a full `retag_jobs.py --apply` since the classifier changed.
- Not pursued: auto-detecting the real ATS behind `playwright_html` targets. A static
  fetch of 45 careers pages found **zero** ATS signatures - modern career sites load the
  ATS via JS, so detection would need full rendering of ~4,500 pages. The cost is not
  justified by the evidence available; revisit only if a rendered sample shows a
  meaningful hit rate.
