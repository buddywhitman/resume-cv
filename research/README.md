# Research program

The engineering work in this repository (EvidenceRank, PersonaBench, liveness) is also a research
program. This folder is where it becomes publishable: pre-registered questions, instrumented
experiments, an append-only log of every run, and the paper plans that read from that log.

**Status on 2026-12-01: nothing here is a result yet.** Phase 0 shipped the instruments. The only
measurements so far are six hand-picked probes (anecdotes, not evidence) and a synthetic benchmark
run on 4,000 made-up postings (a smoke test). Every claim below is tagged with what backs it.

**Methodology:** [METHODOLOGY.md](METHODOLOGY.md) is the single, append-only reference for how every number is produced (version M1). **Weekly labelling:** [labeling/ROUTINE.md](labeling/ROUTINE.md).

## Studies

| # | Working title | Kind | Needs before it can be written | Plan |
|---|---|---|---|---|
| 1 | EvidenceRank: eligibility-constrained job ranking with epistemically typed evidence | method | Phase 2 (calibrated fields) + Phase 3 (GA2M ranker) + PersonaBench baselines | [studies/01-evidencerank.md](studies/01-evidencerank.md) |
| 2 | PersonaBench: per-persona evaluation of eligibility and interest in job feeds | dataset / benchmark | gold labels (≥ 3,000 judged pairs), frozen test split, licensing review | [studies/02-personabench.md](studies/02-personabench.md) |
| 3 | How long do filled jobs stay up? Posting liveness across employer ATSs and aggregators | measurement | ≥ 8 weeks of liveness sweeps in the ledger, a hand-audited closure sample | [studies/03-staleness-measurement.md](studies/03-staleness-measurement.md) |

Study 3 is the one that can be written soonest, and every week the sweeps do not run is data that
cannot be recovered. That is why the liveness sweep logs to the ledger from its first run.

## Rules every study follows

1. **Pre-register.** Copy [protocol/preregistration-template.md](protocol/preregistration-template.md),
   fill it in, commit it *before* running the experiment it describes. Changing a hypothesis after
   seeing results means a new, dated entry, never an edit.
2. **Every number comes from the ledger.** `scraper/research_ledger.py` appends one entry per
   PersonaBench run and per liveness sweep, stamped with the git SHA, a hash of the files that
   decide tags and ranking (`code_hash`), the tagger version, the runner and the configuration.
   A figure in a paper cites a ledger `id` range. See [results/README.md](results/README.md).
3. **Freeze the test split.** PersonaBench's test personas and labelled postings are chosen once,
   recorded in `results/splits/`, and never used for tuning. Tune on dev, report on test, once.
4. **Report the worst cell next to the mean.** The mission is every persona, not the average.
5. **Negative results stay in.** A hypothesis that failed is logged with its ledger ids in
   [EXPERIMENT-LOG.md](EXPERIMENT-LOG.md).
6. **No model at inference.** Offline annotation by an LLM is allowed and must be disclosed with
   model, rubric version and agreement with humans (see the labelling protocol). The system under
   test never calls one.
7. **Conduct is part of the method.** Anything that touches a third party (probing postings, reading
   boards) follows [ethics.md](ethics.md) and the compliance audits in the private `Guaq-AI/guaq` repository (`ventures/employed/business/compliance/`).

## Venues

CORE ranks and journal percentiles change, and so do deadlines. This list is for planning only;
**check the current ICORE rank (portal.core.edu.au/conf-ranks) and the current Scopus CiteScore
percentile (Scopus Sources) before committing to a target.** Ranks below are as recalled, not verified.

| Study | Conference candidates (CORE A*/A as recalled) | Journal candidates (check CiteScore percentile) |
|---|---|---|
| 1 method | KDD (Applied Data Science track), The Web Conference, SIGIR, WSDM, RecSys | ACM Transactions on Information Systems; IEEE Transactions on Knowledge and Data Engineering; ACM Transactions on Recommender Systems |
| 2 benchmark | NeurIPS Datasets & Benchmarks, SIGIR resource track, RecSys reproducibility/resource, CIKM resource | ACM Transactions on Information Systems; Information Processing & Management |
| 3 measurement | Internet Measurement Conference, The Web Conference | ACM Transactions on the Web; Data Mining and Knowledge Discovery |

A paper goes to one venue at a time. A benchmark paper and a method paper from the same project is
normal when the benchmark is released first and the method paper uses it as an external yardstick.

## Open items for the authors

* Author list, affiliations and ORCIDs (a `CITATION.cff` is not created until these exist).
* Whether the repository, the labels or any posting text may be released: a counsel question,
  see [ethics.md](ethics.md).
* Who adjudicates gold labels (the plan needs at least two humans for an agreement figure).
