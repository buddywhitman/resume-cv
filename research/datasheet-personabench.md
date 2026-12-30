---
type: note
title: "datasheet personabench"
---

# Datasheet: PersonaBench (draft, after Gebru et al., "Datasheets for Datasets")

Status 2026-12-01: harness exists, **no gold labels yet**. Items that cannot be answered yet say so.

**Motivation.** Measure job feeds per persona on eligibility and interest. Created by the Employed team
for evaluating EvidenceRank. Funding: none specific.

**Composition.** Personas (synthetic grid of 270 plus hand-written), postings (production index snapshot:
identifiers, fingerprints, derived tags), judgments (eligible, grade, annotator class, rubric version).
Counts: personas 270+, judgments **0 so far**. Postings are sampled from verified ATS employer boards,
which skews toward employers that use these ATSs. No individual persons' data in the personas.
Confidential data: none intended; postings' text is third-party content (see ethics.md).

**Collection.** Postings: read from employers' own ATS boards (docs/ingestion.md) under the conduct in
`ethics.md`. Judgments: first pass by an LLM offline, human adjudication (rubric `r1`). Timeframe:
snapshot dates recorded per release. Consent: not applicable to synthetic personas.

**Preprocessing.** Tags derived by the regex tagger and, from Phase 1, the evidence layer (versions in the
ledger). Raw text retained in `job_descriptions`; not part of any release by default.

**Uses.** Intended: evaluating eligibility-aware ranking. Not suitable: inferring anything about real
applicants; judging hiring decisions. Risks: personas encode our taxonomy (15 field roots) and our country
list (8 home countries); results may not generalise outside them.

**Distribution.** Undecided; **[COUNSEL]** on text. Planned: identifiers + labels + code under a permissive
licence, posting text excluded.

**Maintenance.** Versioned by rubric (`r1`, `r2`...) and snapshot date; errata through dated entries.
Contact: to be set before release.
