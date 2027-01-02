> Part of scraper/ architecture. Index: [CLAUDE.md](../CLAUDE.md) · blueprint (visual, private to the owner until shared): https://claude.ai/artifact/J1UppBc91pni81TYYAU1ik

# EvidenceRank

The redesign of tagging and feed ranking: a posting is read as a ledger of typed evidence, every
field carries a calibrated probability and an epistemic type (stated / deduced / unknown), only
stated evidence may exclude, and ranking is lexicographic (eligibility, tier, glass-box utility,
freshness). Learning happens offline; production runs compiled, deterministic rules. No model or
LLM call at ingest or request time.

Publication plan, pre-registration and the experiment ledger: [research/README.md](../research/README.md).

## Phases

| phase | what | status |
|---|---|---|
| 0 | store descriptions (`job_descriptions`), evidence trace per posting, PersonaBench baseline | **shipped in this change** |
| 1 | zones + employer-contrastive boilerplate + one-pass automaton reproducing today's tags; turn on negation/modality | zones, cues, negation/modality for education/years/entry, typo rescue **shipped**; boilerplate **wired in shadow** (trace only, see below); automaton next |
| 2 | gold sets by active learning, label model, calibration; top-k + epistemic type per field | **mostly built, gold labels outstanding**: category top-3, margin and basis (`evidence/confidence.py`) and an epistemic type per field, stated / deduced / unknown (`evidence/epistemic.py`), are stored in the trace; `personabench/active.py` picks the least-certain postings to label next (spread across categories, 10% random audit); `evidence/calibration.py` fits an isotonic score-to-probability map and reports ECE and Brier. Not done: the labels themselves (needs people or the offline annotator), a label model over several weak labellers, and applying the fitted map in production |
| 3 | GA2M intent ranker on IPS-weighted `apply_events`, interleaving | **method built, not wired**: `personabench/intent.py` is an additive model (one readable shape function per feature, boosted on the IPS-weighted logistic loss) with `examination()` / `ips_weight()` and an AUC check; it serialises to a lookup table. The randomised swap that measures position bias now exists (`position_swap.py`): with `POSITION_SWAP_RATE` set above 0 (default 0, capped 0.5), that share of paid people have rank 1 and one of ranks 2 to 5 trade places on the first page of the default feed, for the day, never across the exact/similar line. The response carries `swap_k`, the Apply beacon echoes it into `apply_events.swap_k`, and feeds served per arm go to `swap_views`; `position_swap.report()` gives clicks and views per arm, which is the examination curve `intent.examination` needs. Switching it on is an owner decision (it changes what a few people see). Nothing in ranking changes until the curve is measured and PersonaBench agrees |
| 4 | JobGraph propagation + self-healing rule ledger, nightly | **groundwork built, not scheduled**: `personabench/jobgraph.py` links a company's postings with similar titles and proposes a value for an unknown field from siblings that *state* it (weighted vote, minimum support and confidence; never overwrites a stated value, never lets a deduction vote). `evidence/ledger.py` keeps each rule's fired/correct counts and lists for retirement the rules whose Wilson upper bound is below the floor on enough evidence. Not done: the nightly job, persistence, and applying proposals, all of which wait on gold labels and PersonaBench |

## What Phase 0/1 changed at ingest (`scraper/evidence/`)

`JobPosting.enrich()` runs the evidence pass after the regex tagger and inference, in its own
`try` block:

* **Zones** (`zones.py`): requirements / preferred / responsibilities / benefits / company /
  legal, from line headings or inline `Heading:` forms, in English, German, French and Spanish.
  Atoms in benefits, company and legal zones are ignored. An EEO sentence is legal wherever it is.
* **Cues** (`cues.py`): NegEx-style negation and modality inside the clause around a mention.
  Scope ends at sentence ends, semicolons, bullets and at "but / however / although".
* **Atoms** (`atoms.py`): education (with the lowest level stated as a requirement), years
  (span is the number and unit only, so a trailing "preferred" binds), entry-open ("new grads
  encouraged", "no experience required") and entry-closed ("recent graduates are not eligible").
* **Reconcile** (`reconcile.py`), one direction only, never tightening:
  * education stated as *not required* -> `education_req = high_school` (everyone clears it);
  * education only *preferred / or equivalent experience* -> marked `education` in
    `inferred_signals`, so it ranks but no longer gates (both feed engines already honour it);
  * title names no level and the posting invites entry candidates -> `junior`, 0 years;
  * title names no level and years are only preferred -> `experience` + `seniority` markers.
* **Typo rescue** (`variants.py`): a title no phrase matched is corrected token by token to the
  taxonomy vocabulary (edit distance 1, 2 for long words, unique match only) and re-classified.

The trace (`atoms`, policies, `changes`) is stored in `job_descriptions.evidence`.

* **Boilerplate, per board** (`boilerplate.py` + `reconcile.boilerplate_pass`, run in
  `scraper.py` after the description backfill): the sentences an employer repeats in at least
  30% of the board's postings (5 postings minimum) are its boilerplate. When the education or
  years gate the tagger stored is stated only there, and the title names neither, the gate
  would become a preference (`education` / `experience` + `seniority` markers; the stored
  values never change). **Shadow by default:** the trace gets
  `boilerplate: {share, would: [...]}` and nothing else changes, because an employer-wide rule
  can be real ("all roles require a degree"). Skills are different: one named only there is taken off (`own_skills`).
  `EVIDENCE_BOILERPLATE=on` applies the rest
  (`applied: [...]`), `off` skips the pass. Turn it on only after PersonaBench shows Leak@50
  holds with the would-be changes applied; `job_descriptions.evidence->'boilerplate'` is
  the set to measure.

Measured on the probes from the blueprint: "degree is not required" now stores `high_school`
(was `bachelors`, a stated gate); "3-5 yrs preferred but new grads encouraged" stores
`junior/0` (was `mid/3`); "Sofware Enginer Intern" files under `engineering/software` (was none).

## Rules for changing it

* reconcile may only loosen. A rule that adds a requirement belongs in Phase 2's calibrated
  layer, behind PersonaBench, not here.
* Every new cue or zone heading needs a case in `tests/test_evidence.py`, including the
  negative case it must not fire on.
* Stored rows only change when re-read: `refresh_postings.py` (now offloaded to Actions,
  `description-refresh.yml`) re-derives them with this code.
