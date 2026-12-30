---
type: note
title: "017 eligibility signals and defaults as findings"
---

# 017 - Eligibility Signals That Were Extracted and Discarded

Date: 2026-08-23

## Context

The vision is that a seeker sees every role they are *eligible* for. Eligibility is not
just domain and seniority - it is whether the employer sponsors a visa, whether the degree
matches, whether a clearance is needed, whether it is remote, and which graduating batch
it targets.

`hierarchical_tagger` has produced 15 signals since it was written. `/api/jobs` exposed 6.
Everything below was computed at ingest and thrown away at read time:

`visa_supported`, `relocation_supported`, `education_req`, `clearance_req`,
`employment_type`, `grad_year`, `work_arrangement`.

Visa sponsorship is the sharpest example: this platform's core audience is India → global,
and sponsorship is a hard gate. It was being detected and discarded.

## Three defaults masquerading as findings

The same mistake as location's old `remote` fallback (ADR 016), in three more places. Each
one turns "we don't know" into a confident wrong answer:

| field | old behaviour | effect |
|---|---|---|
| `mode` | substring check on the **location string only** | **99.3% "Onsite", zero Hybrid** across the whole live feed |
| `work_arrangement` | defaulted to `on_site` | same, one layer down |
| `education_req` | defaulted to `high_school` | invented a requirement the employer never stated |
| `visa_supported` | `bool(...)` - no match meant `False` | told every international seeker that **no job sponsors** |

`mode` deserves special mention: it ignored the tagger entirely and looked for the
substrings "remote"/"hybrid" in the location field. Since locations are city names,
virtually nothing matched, so the Work-mode filter was useless in both directions -
"Onsite" returned everything and "Hybrid" returned nothing.

## Decisions

All four now say "unknown" when they don't know:

- `work_arrangement` and `education_req` default to **`unspecified`**.
- `mode` is derived from the stored `work_arrangement` (which reads the description),
  falling back to the location substring check only when the tagger has nothing.
- **`visa_supported` is tri-state**: `True` sponsorship stated, `False` explicitly
  refused, `None` never mentioned. This is the honest shape - "not mentioned" is by far
  the most common case and is not the same as "will not sponsor".

The three new columns (`work_arrangement`, `visa_supported`, `relocation_supported`) are
**persisted at ingest and filtered in SQL**, for the same reason as `location_scope` in
ADR 016: filtering after the row LIMIT starves the filter.

Result on the live feed: `Onsite 1325 / Remote 118 / Hybrid 57`, replacing
`Onsite 1489 / Remote 11 / Hybrid 0`.

## Consequences

- Backfilled rows will under-report the description-derived signals (visa, work
  arrangement, tech stack), because **descriptions are not stored** and the backfill only
  has title + location. They fill in properly as each target is re-scraped - but only from
  sources that pass a description, which today is essentially Greenhouse (ADR 013). Wiring
  descriptions through the remaining scrapers is the highest-value follow-up, because it
  is the input every one of these signals depends on.
- `visa` in the API payload is now nullable. Clients must distinguish `false` from `null`;
  rendering `null` as "does not sponsor" would reintroduce the exact bug.
- Still not surfaced in the UI as filter chips: education, clearance, employment type and
  grad year are in the payload but have no controls yet. The data is now there for them.
