# Duet session, 2 to 3 Jan 2027: PersonaBench offline and feed ranking

Written by a Claude Duet cloud session (not Claude Code) for whoever picks Employed up next.
Nothing here is merged, deployed or opened as a PR. All three branches are based on `beta`
at a6f75ca (#984) and merge cleanly into `beta` and into `ccr-5089bde5-kd2jed`.

## Branches (stacked: each contains the one above)

| branch | what it changes |
|---|---|
| `bench/personabench-fixture` | PersonaBench runs offline: `personabench/fixture.py` loads a frozen sample of 5,197 live rows (search API, no posting text) into a scratch Postgres; proxy grade g2 follows RUBRIC.md r1 (field, place AND level); recall counts a shown copy (`_drop_copies`) as returned; baselines in `research/results/`, write-up in `docs/personabench.md`. Benchmark code only. |
| `rank/closeness-by-rubric` | Feed ranking: `profile_level_window` keeps junior/new-grad (and lead for up to 8 years, mid from 9 years) out of an experienced person's exact set; a level two or more rungs off costs more than a neighbouring field; a guessed level is not charged as a miss past two years. SQL fallback (`dashboard.py`) narrows levels the same way. Eligibility unchanged. |
| `rank/unnamed-sponsor-far` | Ranking only: a role reached only by sponsorship, in a country the person neither works in nor named, goes to the far band. Kept separate because it touches a product question (below). |

## Numbers (offline fixture, 295 personas, proxy grade g2)

| | Leak@50 | recall | nDCG@20 | inversions /100 |
|---|---:|---:|---:|---:|
| beta (bench branch) | 0.0101 | 0.921 | 0.819 | 16.5 |
| rank/closeness-by-rubric | 0.0100 | 0.921 | 0.892 | 8.5 |
| rank/unnamed-sponsor-far | 0.0079 | 0.921 | 0.892 | 8.5 |

Under the old level-blind proxy (`--grade g1`) the ranking branch moves nDCG 0.862 to 0.860:
expected once level counts.

## Tests

`tests/test_feed_index.py` (new: level window, close-band order for a senior, sponsorship where
they asked), `tests/test_personabench.py`, `tests/test_personabench_fixture.py` pass. The full fast
suite has the same 3 failures as beta in a cloud session with no outbound ATS access
(`test_dataset_quickstarts` x2, `test_ingestion_launch_fixes` generic fallback).

## For the owner to decide

1. Remote or unspecified roles that refuse sponsorship are excluded for every profile with a stated
   work authorisation, because they name no country (about 9,500 roles on production). See
   docs/personabench.md.
2. The sponsored route admits roles in any country where sponsorship is likely; the oracle only in
   the countries the person asked about. `rank/unnamed-sponsor-far` only moves those rows down.

## Do not redo

The fixture, the g2 grade and the three ranking changes above. To re-measure:
`python -m personabench.fixture load --fixture personabench/fixtures/live-sample-2027-01-02.jsonl.gz --dsn $DSN --reset`
then `python -m personabench.run --dsn $DSN --out bench_out --sample 5197`.
