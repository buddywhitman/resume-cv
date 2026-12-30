---
type: note
title: "METHODOLOGY"
---

# Methodology

The single reference for *how* every number in this program is produced. Studies cite this file by
version. It is **append-only**: a change to a method is a new dated entry in the change log at the
bottom and a new version number, never an edit of what an earlier result relied on.

**Version: M1 (2026-12-01).** Each section says what the code does and names the file, so a reader can
check it. Where a method is planned but not built, it says so.

## 1. Data: where postings come from

* **Catalogue.** Verified employer boards on known ATSs (`scraper/targets.json`, ~10k entries), each fetched and
  shown to return real roles before being kept (docs/ingestion.md). It is not a crawl of the open web.
  Consequence: findings describe ATS-using employers, not all postings.
* **Collection conduct.** Reads go through `scraper/crawl_policy.py` (identifying `EmployedBot` User-Agent,
  robots.txt, Crawl-delay, per-host concurrency). Data collected before the 2026-11-16 conduct fix, and sources
  using browser automation, are outside the scope of any claim about conduct (`ethics.md`).
* **Quality gate.** Every posting passes `JobPosting.__post_init__` (title cleaning, URL validity, role-noun
  check, ATS-host shortcut), docs/ARCHITECTURE.md §4. Rows that fail are never stored, so they are not in any
  denominator.
* **Identity.** A posting is its apply URL (`fingerprint = sha1(url)`, ADR 020). Duplicate legacy rows per URL
  exist; any per-row measurement deduplicates by URL first (ARCHITECTURE.md §7).
* **Descriptions.** Kept in `job_descriptions` from 2026-11-27 (Phase 0), normalised (whitespace, 60,000-char cap),
  with `desc_sha1` and `changed_at`. Rows ingested before then have no stored text until re-read
  (`refresh_postings.py`); studies that need text say how many rows qualify.

## 2. Tagging (the system under test)

* **Baseline (B0).** Regex/keyword tagger at ingest: category (n-gram longest-phrase vote over a 236-node tree),
  seniority ladder (ordered rules, first match wins), domain, location scope, years, education, visa, work mode,
  skills, then `inference.py` priors for unstated signals (stated and deduced kept apart in `inferred_signals`).
  docs/classification.md, ARCHITECTURE.md §5-6.
* **EvidenceRank layers shipped (version `er-0.1`).** `scraper/evidence/`:
  * zones: heading cues (EN/DE/FR/ES) split text into requirements, preferred, responsibilities, benefits,
    company, legal; atoms in benefits/company/legal are ignored; an EEO sentence is legal wherever it sits;
  * cues: NegEx-style negation and modality inside the clause around a mention; scope ends at sentence ends,
    semicolons, bullets and at "but/however/although/though/whereas/while"; a negation more than 40 characters
    before the mention does not bind;
  * atoms: education (lowest level stated as a requirement), years (span = number + unit only), entry-open and
    entry-closed statements;
  * reconcile: may **only loosen** (education stated not required → `high_school`; preferred/"or equivalent" →
    marked `education` in `inferred_signals`; title names no level and entry candidates invited → `junior`, 0 years;
    years only preferred → `experience` and `seniority` markers). It never adds a requirement or closes a role;
  * typo rescue: tokens of ≥ 5 letters corrected to the taxonomy vocabulary at edit distance 1 (2 if ≥ 9 letters),
    unique match only, used only when the exact matcher found no category.
* **Planned, not built:** employer-contrastive boilerplate wiring (module exists, `evidence/boilerplate.py`: sentences in
  ≥ 30% of an employer's postings, minimum 5 postings), one-pass automaton, calibrated fusion, GA2M ranker,
  JobGraph, rule ledger (docs/evidencerank.md phases 1-4).
* **Versioning.** `evidence.VERSION` (`er-0.1`) and the ledger's `code_hash` (SHA-1 over the files in
  `research_ledger.TRACKED`, first 12 hex) identify the code that produced a result.

## 3. Personas (PersonaBench)

* **Grid** (`personabench/grid.py`): 15 field roots × 6 stages (second-year student, final year, new grad, 1-3,
  4-8, 9-15 years) × 3 variants (home; abroad needing sponsorship; studied an unrelated field) = 270, plus the
  hand-written personas in `tests/personas.py` (7 at the time of writing). Home country/city/work-authorisation
  rotate over India, US, UK, Germany, Singapore, UAE, Canada, Australia by cell index.
* **Profiles** use the exact keys onboarding saves, so the engine reads a persona as it reads an account.
* **Split.** `split_of(persona_id)`: `sha1(id) mod 100 < 20` is **test**, otherwise **dev**. Independent of run
  order and grid size; adding personas never moves an existing one. Tune on dev, report on test, once.
* **Weekly rotation.** `week_slice(dev ids, ISO week, 15)`: ids in a fixed hash order, 15 per week, cycling, so
  every dev persona is reached once per `ceil(n_dev / 15)` weeks (≈ 15 weeks at today's grid).

## 4. Judging a feed

* **Rule-based oracle** (`personabench/oracle.py`): a row-by-row judge written from the stated eligibility rules
  (education above theirs, stated years above range with one year of slack above 2 years, title-stated seniority or
  manager title for students, new-grad horizon of 18 months, internship for experienced, work-authorisation routes,
  strict and soft field-of-study gates). It shares the engine's gate *tables* but not its logic. Facts the classifier
  only **guessed** (`inferred_signals`) never make a row ineligible. Placeholder years escape only when level and
  years are *both* guessed.
* **Proxy grade** until gold labels exist: 2 = in a picked field and a named place (or remote), 1 = same field family,
  0 otherwise. The proxy uses fields the ranker also uses; interest metrics are reported on gold labels only once
  they exist.
* **Gold labels** (`personabench/labels/*.jsonl`, schema in `labels.py`, rubric `RUBRIC.md` r1): `eligible` and
  `grade` per (persona, posting). Human labels override LLM labels; the later of two humans wins. `validate()` checks
  every label.
* **Packets** (`personabench/sample.py`): per persona the top 25 of its feed, 10 eligible-by-oracle rows ranked
  below 200 or missing, 5 ineligible-by-oracle rows, each with the description (≤ 4,000 chars). 40 packets per
  persona; a weekly slice of 15 personas is **600 packets**. Selection deliberately over-samples where the system and
  the oracle may disagree, so label agreement statistics from packets are **not** population estimates; unbiased
  estimates need the 10% random audit below.
* **Annotation protocol.** First pass by an LLM offline (recorded as `by: llm:<model>@r1`); a person adjudicates every
  disagreement with the oracle and a 10% uniform random sample of packets; ≥ 2 humans label a doubly-labelled subset
  for κ. Disclosed in every paper with model, date, rubric version and agreement (`ethics.md`).

## 5. Metrics (`personabench/metrics.py`, `personabench/run.py`)

* **Leak@50** = |{top 50 rows judged ineligible}| / 50 (top-k shorter than 50: over the rows shown).
* **Eligible recall** = |eligible rows in the sampled pool that the feed returns anywhere| / |eligible rows in the pool|.
  The pool is a uniform random sample of active rows (`--sample`, default 20,000, seed 7); recall is an estimate with
  sampling error, reported with an interval once labels exist.
* **nDCG@20** with gains `2^g − 1`, ideal = best 20 grades among top-100 ∪ pool (so a feed that omits a grade-2 row is
  penalised).
* **Interest inversions per 100** = among pairs in the top 100 with different grades, the percentage ranked against
  their grade.
* **ECE** (10 equal-width bins) for any system emitting probabilities (from Phase 2).
* **Worst cell** reported beside the mean, over persona cells (field × stage).
* **Targets** (`metrics.TARGETS`) are proposals, not measurements: leak ≤ 0.2%, recall ≥ 98%, nDCG ≥ 0.85, inversions ≤ 3.
* **Uncertainty.** Resample **personas**, not rows (rows within a persona are not independent): bootstrap, 10,000
  resamples, 95% percentile interval. Paired comparisons between systems use the same personas and postings and a
  paired bootstrap on the metric difference. Not yet implemented in `run.py`; the first published table must include it.

## 6. Liveness measurement (`liveness.py`)

* **Closed** = ATS API 404/410 for the posting id (Greenhouse, Lever, SmartRecruiters), page 404/410, or *suspect twice*
  at least 6 hours apart; Workday's CXS 404 is suspect (tenant inferred from host). Suspect signals: closed wording
  (`CLOSED_TEXT_RE`) unless an apply control is also present, a posting URL with an id redirected to one without,
  JSON-LD `validThrough` more than a day past.
* **Unknown** (never closed): 403, 429, 5xx, timeouts, DNS/TLS errors, robots refusals.
* **Candidates** per sweep: rows clicked in the last 7 days, aggregator rows, rows whose board lacks a clean scrape in
  26 h, rows not re-confirmed in 26 h. Recheck: open rows after 72 h (24 h if clicked), unknown after 12 h, suspect after 6 h.
* **Observation resolution.** A closure is observed at the next check, so durations are interval-censored with width =
  the check interval of that row; open rows at study end are right-censored (survival estimators, never mean age).
* **Closure-rule precision.** A hand audit of ≥ 300 closures, stratified by rule and vendor, deduplicated by URL; Wilson
  interval per rule. Not yet run.
* **Logging.** Each sweep appends a `liveness_sweep` ledger entry (counts by state and reason, runner, `code_hash`).

## 7. Reproducibility

* **Ledger** (`scraper/research_ledger.py`): each PersonaBench run and liveness sweep records `git_sha`, `code_hash`,
  `tagger`, `runner`, Python version and the configuration/seed in `payload`, to Postgres `research_ledger` and
  JSONL. `scripts/research/export_ledger.py` writes `results/ledger-YYYY-MM.jsonl` (idempotent, ordered by id).
* **Seeds**: recall sample seed 7, packet sampler seed 11 (both in the ledger payload / command).
* **Compute**: PersonaBench builds the whole in-memory index from a database; it needs a production snapshot, so
  published numbers carry a snapshot date and row count.
* **Hosts**: which machine ran a job is recorded (`runner`); hosted-runner minutes are governed by
  `scripts/hosted_budget.py` (docs/deployment/actions-offload.md).

## 8. Known limitations (carried into every paper)

1. ATS-derived catalogue; employers without an ATS and boards we cannot read are absent.
2. The oracle and the engine share gate tables; shared errors are only detectable with gold labels.
3. Synthetic personas approximate users; the hand-written set is the realism check.
4. LLM-first-pass labels carry model bias; mitigated by adjudication, disclosed, agreement reported.
5. Posting text is third-party content; release is a counsel decision.
6. Conduct cut-off 2026-11-16 and browser-automated sources (`ethics.md`).
7. The first synthetic benchmark run (4,000 made-up postings, 2026-11-27) validated the harness only; it is not a result.

## Change log (append only)

| version | date | change |
|---|---|---|
| M1 | 2026-12-01 | First consolidated methodology: sections 1-8 as built through PR #311 plus weekly 600-packet rotation, frozen hash split, label validation. |
