---
type: note
title: "01 evidencerank"
---

# Study 1: EvidenceRank

**Working title:** EvidenceRank: Eligibility-Constrained Job Ranking with Epistemically Typed Evidence
**Kind:** method paper · **Status:** instruments shipped (Phase 0/1); no result yet
**Blueprint:** `docs/evidencerank.md` and the visual blueprint linked there.

## Problem

Job platforms rank for relevance and treat eligibility as a soft feature, so an applicant sees roles
they cannot take, and miss roles they can. Eligibility facts are mostly *unstated* in postings
(visa sponsorship is explicit on 0.2% of this index), so any system must decide what to do with
silence. A system that guesses and excludes loses eligible roles; one that never guesses cannot rank
well. The contribution is a formulation that separates what the employer *said* from what we
*deduced*, lets only the former exclude, and measures the resulting trade-off per persona.

## Formulation

Each posting is a ledger of atoms `(field, value, polarity, modality, zone, rule, span)`. Per field the
ledger yields a distribution and an epistemic type (stated / deduced / unknown). Ranking is
lexicographic: eligibility gate → match tier → glass-box utility → freshness.

### What can be said about leak and recall (precise version)

An earlier sketch of this idea claimed a single bound on "leak". That was imprecise. The two error
directions decompose differently:

* **Wrong-exclude (lost recall).** If gating rule `g` has precision `p_g` and removes `R_g` rows, the
  expected number of eligible rows lost to it is at most `(1 − p_g)·|R_g|`, summed over rules.
  Controlled by raising the evidence bar for `g` (rule lifecycle, Layer 7).
* **Leak (ineligible rows shown).** Two sources: (a) *silent ineligibility*, a row the person cannot
  take whose requirement the posting never states. The doctrine "an inference never excludes" makes this
  irreducible by the gate; only ranking can push it down. (b) gate misses on stated evidence.

So the object of study is the **leak–recall frontier as a function of how much deduced evidence is
allowed to gate** (threshold τ on deduced evidence). The production doctrine sits at τ = ∞ (deduction
never gates); the paper measures what τ < ∞ would buy and cost, per persona cell, and whether ranking
alone closes the gap from the silent-ineligibility side.

## Research questions and hypotheses

| id | question | prediction (falsifiable) | primary metric | backing now |
|---|---|---|---|---|
| H1 | Does zone + negation/modality reading reduce wrong-excludes against the regex tagger? | ≥ 50% fewer education/years wrong-excludes on a labelled sample | wrong-exclude rate on gold | probes only (3 of 3 fixed); **not measured** |
| H2 | Are per-field probabilities calibrated after label-model fusion? | ECE ≤ 0.03 on held-out gold | ECE per field | not started (Phase 2) |
| H3 | Does the leak–recall frontier bend: can modest deduced-evidence gating cut leak at little recall cost? | exists τ with leak −X% for recall −≤1pt in ≥ 80% of cells | frontier area, worst cell | not started |
| H4 | Does a monotone GA2M ranker beat hand-set tier points on interest order? | nDCG@20 +≥ 0.03, inversions −≥ 30% | nDCG@20, inversions/100 | not started (Phase 3) |
| H5 | Do self-healing rule lifecycles raise precision over time without human edits? | precision lower bound rises monotonically over 8 weeks; no gating rule promoted below 0.97 | rule precision trajectories | not started (Phase 4) |

## Baselines

* **B0** production before this work (tag `er-baseline`, code_hash recorded in the ledger).
* **B1** TF-IDF/cosine ranker with the same gate (today's `suitability_scorer`).
* **B2** a dense-retrieval ranker over the same candidates (offline comparison only).
* **B3** an LLM judge as an offline *upper reference* for eligibility labels, never a production arm.

## Ablations

Zones off · negation/modality off · boilerplate subtraction off · typo rescue off · gate on stated
only vs stated+deduced (the frontier) · monotone constraints off · top-k category vs argmax.

## Data and splits

PersonaBench personas (`scraper/personabench`), 270 grid + hand-written, test split frozen in
`results/splits/`. Postings from the production index snapshot, identified by posting id and URL
fingerprint; text only where released (see Study 2 and `ethics.md`). Gold labels per
`personabench/RUBRIC.md`.

## Threats to validity

* The oracle shares gate *tables* with the engine; a shared error is invisible to it (gold labels are
  the check; report oracle–gold agreement).
* Proxy interest grade before gold labels is built from the same fields the ranker uses (circular);
  report gold-only results for interest metrics.
* Index is ATS-derived: skewed to employers that use these ATSs; report coverage by sector/geography.
* LLM annotator bias (disclosed, human-adjudicated, agreement reported).
* Distribution shift over time as the catalogue grows: pin each result to a snapshot date and code_hash.

## Reproducibility

Every table cites ledger ids (`results/README.md`). Code at the cited git SHA; `code_hash` verifies
the container ran that code. Seeds are in the ledger payload.

## Status log

| date | event |
|---|---|
| 2026-11-27 | Phase 0/1 shipped: stored descriptions, zones, cues, atoms, reconcile, typo rescue, PersonaBench v0 |
| 2026-12-01 | research ledger, preregistration template, this plan |
