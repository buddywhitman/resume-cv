---
type: note
title: "EXPERIMENT LOG"
---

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
