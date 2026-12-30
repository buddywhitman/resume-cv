---
type: note
title: "README"
---

# Pluggable career-kb: deterministic résumé tailoring for every job seeker

Status: design, not built. Written 2026-12-15 from the owner's own job-hunt machine (`jobhunt/`, `career-kb/`), which has produced and gated real packets since November 2026.
Scope rule: everything here is regex, dictionaries, tables, set arithmetic and TF-IDF. **No LLM or inference API sits in the loop**, at import, at tailoring or at gating time. A model may help a human write prose, but nothing the system prints on a résumé is produced by one.

## The product in one paragraph
A job seeker connects sources they already have (GitHub, a résumé file, a LinkedIn data export, ORCID). The importer builds a **career-kb**: a small tree of plain YAML files holding every claim about them, each with its source and an evidence grade. For any job posting, a deterministic tailor picks entries and bullets from that KB, renders a one-page résumé, and prints a report of what the posting asked for that the KB cannot prove. Eligibility, outreach and form answers draw on the same KB, so one fact lives in one place and a correction propagates everywhere.

## Why this beats a template or a model
- **Honesty is structural.** A bullet can only come from the KB; a number can only come from the claims ledger; a `U`-graded number is never printed. A model can hallucinate a metric; this cannot.
- **Reproducible.** Same KB + same posting = same page. Diffs are reviewable. Failures are debuggable (the report says why a bullet was or was not chosen).
- **Portable.** The KB is files. It works in git, in a local app, or behind the Employed API.
- **Cheap.** No per-résumé inference cost, so it can ship in the free tier.

## Documents
| Doc | What it settles |
|---|---|
| [01-import-pipeline.md](01-import-pipeline.md) | Fresh import from GitHub, résumé files, LinkedIn export, ORCID; field mapping; dedupe; provenance |
| [02-kb-schema.md](02-kb-schema.md) | Directory layout, entry/bullet/claim schemas, evidence grades, statuses, taxonomy |
| [03-tailoring-engine.md](03-tailoring-engine.md) | Scoring, selection, one-page fit, keyword coverage, gap report, overrides |
| [04-eligibility-and-gates.md](04-eligibility-and-gates.md) | Profile-driven eligibility, packet gates, what must never be automated |
| [05-people-and-outreach.md](05-people-and-outreach.md) | Public-source contact finding, outreach shape and hard limits |
| [06-lessons-learnt.md](06-lessons-learnt.md) | What broke in the owner's machine and the rule each failure produced |
| [07-build-plan.md](07-build-plan.md) | Slices, API/CLI surface, tests, privacy and compliance, risks |

## Relationship to what already exists
- `scraper/resume_parser.py` already extracts text from PDF, DOCX, TeX and LinkedIn ZIP and guesses education, experience years and places for onboarding pre-fill (see `docs/resume_import_feasibility.md`). The importer in 01 extends that from "profile fields" to "claims with provenance".
- `jobhunt/` (tailor, kb_sweep, eligibility, people, forms, tracker) is the reference implementation; the build plan lifts it into a multi-tenant library by removing the owner-specific constants (`config.yaml`) into a per-user profile.
- `docs/ARCHITECTURE.md` rules still apply: completeness with accuracy, a deduction never passes for a fact.
