---
type: note
title: "011 ingest time classification and full role coverage"
---

# 011 - Ingest-Time Classification and Full-Role Coverage

Date: 2026-08-22

## Context

The platform's stated goal is to index every live role and show each seeker exactly the
roles they're eligible for. Two structural defects made both halves impossible, and
neither was visible from the outside - the feed looked populated the whole time.

### 1. Nothing on the ingest path ever classified a posting

`hierarchical_tagger.py` exists, works, and extracts domain, seniority, YOE, grad year
and tech stack. Nothing in `scraper.py` ever called it. The only caller was
`patch_tagging.py`, a manual whole-table re-tagging script someone ran once by hand.

So every row inserted after that run landed with the `JobPosting` dataclass defaults -
`industry_domain='tech'`, `role_type='new_grad'`, `yoe_min=0`, `tech_stack=[]` - and
stayed there. Measured against production before the fix:

| scraped | rows | `tech` | `new_grad` | `yoe_min=0` | no tech_stack |
|---|---|---|---|---|---|
| Aug 19–22 | 12,364 | **100%** | ~95% | **100%** | **100%** |
| Aug 5–8 | 28,889 | ~50% | 0% | ~5–10% | ~97% |

The recent third of the catalogue was entirely unclassified; the older rows have real
distributions only because of that one manual run. Since eligibility matching reads
exactly these columns, a registered-nurse posting and a VP role were both being matched
as entry-level software jobs - and the unclassified share grew with every scrape.

This is also the direct cause of the mislabelling noticed in ADR 010's follow-up
("Material Handler" and "Junior Clinical Fellow" showing as Software): those were recent
rows that had never been tagged at all.

### 2. Keyword-driven scrapers only ever *asked upstream* for early-career roles

Workday, Google, Microsoft and Eightfold built their upstream query from
`SCRAPE_ROLE_TYPE`, and every branch produced early-career terms:

```python
if role_type_env in ("internship", "both"): queries.append("intern")
if role_type_env in ("new_grad",  "both"): queries.extend(["graduate", "grad", "sde", "swe"])
```

This is a coverage *ceiling*, not a filter. A senior SRE, a staff nurse or a finance
director at a Workday-hosted employer could never enter the index, because nothing ever
requested them. There was no setting that meant "everything" - the widest option,
`both`, still only unioned intern + new-grad terms. Google's queries additionally
hardcoded the word `software`, so no non-engineering Google role was reachable at all.
The HN scraper went further and explicitly dropped any listing mentioning 3+ years.

## Decisions

**Enrichment moves onto the ingest path.** `JobPosting.enrich()` runs from
`__post_init__`, next to the other data-quality rules, so every posting from every source
is classified as it is created. It is pure regex over text already in hand - no I/O - so
there was never a reason for it to be a separate pass. A tagging exception is caught and
logged rather than allowed to drop an otherwise-valid posting.

`role_type` now carries the tagger's real seniority ladder
(`internship`/`junior`/`mid`/`senior`/`lead_exec`) instead of "internship or new_grad".
An explicit "intern"/"trainee"/"co-op" in the title always wins over the ladder -
mis-filing an internship as mid-level costs a student the roles they are actually
searching for. The level is derived from the title, **not** from
`classified_role_type_ctx`: that contextvar defaults to `"internship"` and is only set
when a source happens to route through `is_eligible()`, so reading it labelled every
directly-constructed posting an internship.

**`SCRAPE_ROLE_TYPE=all` exists and is the default**, implemented once in
`role_search_terms()` and shared by every keyword-driven scraper. It sends a single empty
query - which these APIs treat as "everything" - and lets the ingest-side classifiers
decide what a role is, rather than deciding in advance what may enter the index. Narrow
modes are retained for cheap targeted re-scrapes. All deployment configs
(compose/Dockerfile/systemd/cron) were flipped from `both` to `all`; leaving them pinned
would have silently overridden the new default.

`MAX_JOBS_PER_TARGET` (default 1200) bounds a single target, since "all" mode means one
large Workday tenant could otherwise consume an entire run at the expense of the other
~4,900 targets.

**Domain matchers gained the job titles that actually appear on non-tech career pages.**
Measured on live rows, ~690 postings were falling through to the `tech` default:
`life_sciences` had no clinical titles at all (nurse, physician, surgeon, pharmacist,
therapist…), `operations` had no frontline titles (material handler, packer, forklift,
courier), and `hr_people` was missing payroll/total-rewards/sourcer. Fixed in
`sector_adapters.DOMAIN_MATCHERS`, which `hierarchical_tagger` imports, so both benefit.

`driver` is deliberately matched **only** in multi-word transport senses
(`delivery/truck/cdl/fleet/bus/route driver`) - a bare `\bdriver\b` also matches "Linux
Device Driver Engineer", and 23% of live titles containing "driver" are the tech sense.

Post-change distribution over 37,972 clean titles: life_sciences 174→281, hr_people
274→527, operations 1418→1810, law_policy 527→585, design_media 658→714. Regression
check: 68 of 4,703 unambiguously-tech titles (1.4%) moved out, all genuinely ambiguous
ML-in-finance/ops roles like "Machine Learning Manager, Operations".

**`patch_tagging.py` is replaced by `retag_jobs.py`.** The backfill no longer
re-implements the tagging rules: it constructs a real `JobPosting` and reads the enriched
fields back, so a backfilled row is classified byte-identically to a freshly-scraped one.
The predecessor had its own field mapping and its own hardcoded DSN, which is exactly how
the ingest path and the backfill path were free to drift. A test asserts the two agree.

## Consequences

- Every newly-scraped row is classified on arrival; the manual re-tag step is gone from
  the normal workflow. `retag_jobs.py --apply` is now only needed after a classifier
  change (`--only-untagged` skips rows already classified).
- `role_type` values changed shape. `new_grad` still exists on un-backfilled rows;
  anything reading this column should treat the ladder as the current vocabulary.
- "all" mode will substantially increase ingest volume and run time. `MAX_JOBS_PER_TARGET`
  is the safety valve; the 45s per-target timeout still applies. Expect the first full
  run under this mode to need watching.
- **Not verified end-to-end against Workday.** Workday was in a global maintenance window
  during this work (`/wday/drs/outage` → "Workday is currently unavailable" for every
  tenant, in a real browser too), so the "all" query could not be exercised against a
  live tenant. The change is small and shared, but the first post-maintenance run should
  be checked. Note this also means *nothing currently distinguishes "target is broken"
  from "target has no jobs"* - ~3,100 of 4,962 configured targets produce zero rows and
  there is no per-target health signal to say why. That observability gap is the next
  piece of work and is the main thing standing between this and honest coverage numbers.
