---
type: note
title: "02 personabench"
---

# Study 2: PersonaBench

**Working title:** PersonaBench: Evaluating Eligibility and Interest in Job Feeds per Persona
**Kind:** dataset / benchmark · **Status:** v0 harness shipped; no gold labels yet

## Why a benchmark

Job-recommendation papers report average relevance on one platform's clicks. They do not measure the
failure that hurts applicants most: being shown a role they are not eligible for, or never shown one
they are. Eligibility depends on a *person* (stage, field of study, work authorisation, place), so an
average over users hides whole populations. PersonaBench scores a feed per persona cell and reports the
worst cell beside the mean.

## Construction

* **Personas:** 15 field roots × 6 career stages × 3 situations (home, abroad needing sponsorship,
  off-field) = 270, plus hand-written real-user cases. Profiles use the exact keys onboarding saves.
* **Postings:** an index snapshot (id, URL fingerprint, derived tags, timestamp). Descriptions live in
  `job_descriptions`.
* **Judgments:** per (persona, posting): `eligible` (bool) and `grade` (0/1/2). Rubric `r1`
  (`scraper/personabench/RUBRIC.md`). Packets are produced by `personabench.sample`: top of each feed,
  eligible-but-missed, and ineligible rows, so labels concentrate where systems disagree.
* **Annotation:** first pass by an LLM offline (model and rubric version recorded per label), human
  adjudication of every disagreement with the rule-based oracle plus a 10% random audit, ≥ 2 humans on a
  doubly-labelled subset for agreement.

## Metrics

Leak@50, eligible recall (sampled pool), nDCG@20 against graded interest, interest inversions per 100
pairs, ECE for any system emitting probabilities, and the worst cell for each. Definitions:
`docs/personabench.md`.

## Agreement targets (to be met before release)

Human–human Cohen's κ on `eligible` ≥ 0.8 and weighted κ on `grade` ≥ 0.6; LLM–human agreement reported
per field and per persona stage. If a target is missed the rubric is revised (`r2`) and the subset
relabelled, with both versions kept.

## Splits

Dev and test split by **persona cell and by posting snapshot**, so a system cannot memorise either axis.
Test is chosen once, recorded in `results/splits/`, and used for final reporting only.

## Release

* Release: persona definitions, grid generator, oracle, metrics, rubric, labels (persona id, posting id,
  URL fingerprint, eligible, grade, annotator class), baselines and the harness.
* Not released by default: posting text. It is third-party content; whether any can be shared is a
  counsel question (`ethics.md`). A fallback is a script that rebuilds the text from the listed URLs for
  postings still live, plus a hashed text digest to verify what was labelled.
* Datasheet: [../datasheet-personabench.md](../datasheet-personabench.md).

## Baselines to report

Production feed (B0), TF-IDF ranker with and without the gate, a dense-retrieval ranker, and an LLM
reranker as an offline reference.

## Threats

Persona realism (grid vs real users: validate against the hand-written set and, with consent, anonymised
real onboarding profiles); label subjectivity in `grade`; catalogue skew toward ATS-using employers;
temporal drift of postings (pin snapshot dates).

## Status log

| date | event |
|---|---|
| 2026-11-27 | v0 harness: grid, oracle, metrics, packets, rubric r1 |
| 2026-12-01 | datasheet skeleton, agreement targets, split plan |
