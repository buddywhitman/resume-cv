# Experiment log

The lab notebook: one entry per experiment, positive or negative, in time order. Numbers live in the
ledger (`results/`); this file says what was asked, what was run, what it showed and what we do next.

```
## YYYY-MM-DD  <study / hypothesis>  <one-line title>
Pre-registration: protocol/prereg-....md
Ledger ids: a-b (export ledger-YYYY-MM.jsonl) · git sha · code_hash
Result: (with the metric and interval)
Verdict: confirmed | refuted | inconclusive
Notes / next:
```

## 2026-12-01  Study 1  Phase 0 baseline not yet run

No experiment has been run. First entry will be the PersonaBench baseline on a production snapshot
(B0), which sets every later comparison. Blocked on the edge node being online to read the index.

## 2027-01-02  Study 1  Offline PersonaBench: ranking changes on a live sample (Duet session)
Pre-registration: none (engineering tuning on the dev use of an offline fixture, not a study result)
Ledger ids: not logged (scratch database, no ledger table) · branches bench/personabench-* and rank/* · fixture live-sample-2027-01-02
Result (295 personas, proxy grade g2, means): beta nDCG@20 0.819, inversions 16.5, Leak@50 0.0101,
recall 0.921. Level window + rung distance + guessed-level charge: nDCG 0.892, inversions 8.5.
Unnamed-country sponsored rows to the far band: Leak@50 0.0079. Employer spread (run 3, inside
closeness groups): one-employer share of the top 20 4.79 -> 3.87, other metrics unchanged.
Negative: skill weight 8 -> 16 or 30 per hit moved skill share 0.13 -> 0.14 and nDCG down 0.001;
recency points doubled moved median age 11.3 -> 10.9 days and nDCG 0.892 -> 0.889. Neither kept.
Spreading employers across whole bands raised Leak@50 to 0.014; dropped.
Verdict: inconclusive for the paper (proxy grade, no gold labels, 5k rows); kept as engineering changes.
Notes / next: the fixture has no descriptions, so skills and recency cannot be judged from it; a
production snapshot run and gold labels decide those.
