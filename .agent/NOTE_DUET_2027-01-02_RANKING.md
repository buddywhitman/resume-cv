# Duet session, 2 to 3 Jan 2027: PersonaBench offline and feed ranking

Written by a Claude Duet cloud session (not Claude Code) for whoever picks Employed up next.
Nothing here is merged, deployed or opened as a PR. Every branch is based on `beta` at a6f75ca
(#984) and merges cleanly into `beta`. `rank/combined` is `rank/employer-variety` plus
`rank/unnamed-sponsor-far` (their only overlap was appended tests): every ranking change in one
branch, without the eligibility change. `elig/remote-refusal-on-combined` is `rank/combined` plus
the eligibility change (benchmark conflicts resolved): the one branch to take if you say yes to both.

## Branches

```
bench/personabench-fixture            offline fixture (5,197 live rows, no text), g2 grade, recall counts copies
├─ bench/personabench-edge-personas   10 edge personas, own table; oracle judges a profile with no authorised home
│  └─ bench/personabench-diagnostics  first-screen diagnostics: age, skills, one-employer share of top 20
├─ rank/closeness-by-rubric           level window, rung distance, guessed-level charge; SQL fallback in step
│  ├─ rank/unnamed-sponsor-far        TIP: sponsored roles in countries the person never named -> far band
│  └─ rank/levels-from-years          (+ edge personas) hours-only profiles rank by the level their years imply
│     └─ rank/employer-variety        TIP: (+ diagnostics) one employer's rows spread among equally close rows
└─ elig/remote-refusal-employer-home  TIP, eligibility change: remote roles that refuse sponsorship open where the employer hires
```

## Numbers (offline fixture, 295 grid+hand personas, proxy grade g2)

| | Leak@50 | recall | nDCG@20 | inversions /100 | one employer in top 20 |
|---|---:|---:|---:|---:|---:|
| beta | 0.0101 | 0.921 | 0.819 | 16.5 | 4.8 |
| rank/closeness-by-rubric | 0.0100 | 0.921 | 0.892 | 8.5 | 4.8 |
| rank/employer-variety | 0.0101 | 0.921 | 0.892 | 8.5 | 3.9 |
| rank/unnamed-sponsor-far | 0.0079 | 0.921 | 0.892 | 8.5 | 4.8 |
| rank/combined | 0.0080 | 0.921 | 0.892 | 8.5 | 3.9 |

Edge personas (own table): career switcher nDCG 0.85 -> 1.00, cleared citizen 0.50 -> 1.00,
leadership track 0.57 -> 0.71, part-time returner 0.48 -> 0.79. `elig/remote-refusal-employer-home`:
recall 0.991 -> 0.995 with its own oracle rule; about 9,500 production roles are affected.
Negative results (skill weight, doubled recency, band-wide spreading): research/EXPERIMENT-LOG.md.

## Tests

`tests/test_feed_index.py`, `tests/test_personabench*.py`, `tests/test_surface_sync.py` pass;
`tests/test_board_seen.WhoMayTakeIt` (needs a database) passes against a scratch Postgres on the
eligibility branch. The full fast suite has the same 3 failures as beta in a cloud session with
no outbound ATS access (`test_dataset_quickstarts` x2, `test_ingestion_launch_fixes` generic fallback).

## For the owner to decide

1. Eligibility: `elig/remote-refusal-employer-home`.
2. The sponsored route admits roles in any country where sponsorship is likely; the oracle only
   in the countries the person asked about. `rank/unnamed-sponsor-far` only moves those rows down.
3. The SQL fallback keeps to saved answers only; the index now defaults levels from years for
   hours-only profiles (as it already did for students).

## Re-measure

`python -m personabench.fixture load --fixture personabench/fixtures/live-sample-2027-01-02.jsonl.gz --dsn $DSN --reset`
then `python -m personabench.run --dsn $DSN --out bench_out --sample 5197` (scratch Postgres with the
real schema: `DATABASE_URL=$DSN python -c "import dashboard"`).
