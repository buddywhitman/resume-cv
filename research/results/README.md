---
type: note
title: "README"
---

# Results and the ledger

`ledger-YYYY-MM.jsonl` files here are exports of the `research_ledger` table, one JSON object per line,
written by `scripts/research/export_ledger.py` and committed so the history survives the database.

```json
{"at": "2026-12-02T06:21:04Z", "kind": "liveness_sweep", "git_sha": "...", "code_hash": "a1b2c3d4e5f6",
 "tagger": "er-0.1", "runner": "github-hosted", "python": "3.12.3",
 "payload": {"checked": 5000, "closed": 212, "by_reason": {"closed:greenhouse_api_404": 140}, "applied": true}}
```

Kinds: `personabench` (summary per run, seed, sample size, label count, leak reasons) and
`liveness_sweep` (counts by state and reason). Add a kind by calling `research_ledger.append(kind, payload)`.

* **Cite ranges**: a table in a paper says "ledger ids 120-148 (export ledger-2026-12.jsonl)".
* **Never edit** an exported line. A wrong run is superseded by a later one and noted in EXPERIMENT-LOG.md.
* `code_hash` is the first 12 hex of a SHA-1 over the files that decide tags and ranking
  (`research_ledger.TRACKED`); a result is reproducible when the code at the cited `git_sha` has that hash.
* `splits/` holds the frozen PersonaBench test split once chosen (persona ids and posting ids).
* Aggregates for the measurement study: `scripts/research/liveness_study.py --out research/results/`.
