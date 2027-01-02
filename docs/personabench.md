> Part of scraper/ architecture. Index: [CLAUDE.md](../CLAUDE.md).

# PersonaBench

The feed measured per persona, not on average. An average hides a nursing graduate in Manchester
getting a bad feed behind thousands of software engineers who are happy.

## What it runs

* **Grid** (`personabench/grid.py`): 16 field roots x 6 career stages (second-year student,
  final year, new grad, 1-3, 4-8, 9-15 years) = 96 cells, each in three variants: at home,
  wanting to work abroad with sponsorship, and having studied an unrelated field. 288 personas,
  plus every hand-written persona in `tests/personas.py`. Home countries rotate across India,
  US, UK, Germany, Singapore, UAE, Canada and Australia.
* **Oracle** (`personabench/oracle.py`): a row-by-row eligibility judge written from the product
  rules (ARCHITECTURE.md §8.1, dashboard.md "Who can realistically be considered"). It shares the
  engine's gate *tables* but not its logic, so a disagreement is a bug in one of the two.
  Gold labels override it.
* **Metrics** (`personabench/metrics.py`):

| metric | definition | target |
|---|---|---:|
| Leak@50 | share of the top 50 the persona cannot apply to | ≤ 0.2% |
| Eligible recall | share of eligible rows (random sample of the index) the feed returns at all | ≥ 98% |
| nDCG@20 | against grades (2 would apply today, 1 maybe, 0 no) | ≥ 0.85 |
| Interest inversions | top-100 pairs ranked against their grade, per 100 pairs | ≤ 3 |
| ECE | calibration of field probabilities (Phase 2) | ≤ 0.03 |

Until gold labels exist the grade is a proxy (`oracle.grade`): picked field and named place = 2,
same field family or same field elsewhere = 1.

## Running it

```bash
python -m personabench.run --out bench_out              # DATABASE_URL from env/.env, read-only
python -m personabench.run --only "nursing" --no-variants
python -m personabench.run --baseline prev/report.json --fail-on-regression
```

Weekly and on demand: `.github/workflows/personabench.yml` (edge node, read-only, report in the
job summary and as an artifact for 90 days). Use it before shipping any tagging or ranking change.

## Offline fixture (2027-01-02)

The production database is out of reach from a laptop or a cloud session, and beta holds one
employer in ten. `scraper/personabench/fixture.py` loads a frozen sample of live rows into a
scratch Postgres, so the benchmark runs anywhere and a ranking change can be measured before it
reaches beta:

```bash
# scratch database with the real schema (dashboard.py creates it on import)
DATABASE_URL=postgresql://postgres@127.0.0.1:55432/job_alerts_ci python -c "import dashboard"
python -m personabench.fixture load --fixture personabench/fixtures/live-sample-2027-01-02.jsonl.gz \
    --dsn postgresql://postgres@127.0.0.1:55432/job_alerts_ci --reset
python -m personabench.run --dsn postgresql://postgres@127.0.0.1:55432/job_alerts_ci --out bench_out --sample 5000
# rebuild a fixture from new search-API pulls
python -m personabench.fixture build --rows 'rows_*.jsonl' --out personabench/fixtures/<name>.jsonl.gz
```

How it was sampled: the public search API (`search_jobs`), 25 live rows for each of 16 field roots
x 10 places (india, us, uk, de, sg, ae, ca, au, nl, remote), plus internship and new-grad strata
for each root in india, us and uk. Each row records the strata it was drawn under (`_q`).

What it is not:

* **Search-API fields only.** Category, level, years, work arrangement, country, visa, skills and
  employment type are production's (it read the description). Everything else (education, the
  country list, leadership, grad years, org type, remote-hiring flags, clearance) is this branch's
  `enrich()` on title, employer and location. Each row lists its fields in `_prod` and `_derived`.
* **No descriptions.** No posting text is stored (research/ethics.md).
* **Inferred flags are a heuristic.** Production's `inferred_signals` are not returned; the
  title-only guess is kept except where production states years, or its level or work arrangement
  differs from the guess.
* **A few thousand rows, not 800k.** Recall is measured inside the sample, and a thin cell runs
  out of roles in its own field and place after a handful of rows, so the top 50 reaches far
  rows (other fields, sponsored roles in countries the persona did not name) much sooner than on
  production. Leak@50 and inversions on thin cells overstate production. No persona hit the
  authorisation floor (`Engine.min_rows`) on the 2027-01-02 fixture. Compare runs against each
  other, not against the targets.
* **Empty text is NULL.** The loader writes `''` as NULL for the columns `scraper.py` does
  (`pay_kind`, `org_type`, `visa_basis`, ...). It matters: the index reads `pay_kind IS NOT NULL`
  as "says it is unpaid", and a first load that kept `''` put every row outside every exact set.

## Proxy grade g2 (2027-01-02)

Where no gold label exists, nDCG and inversions use `oracle.grade`. The first proxy (g1) gave 2
for a picked field in a named place and 1 for the same top-level field anywhere, whatever the
level, so a senior role scored 2 for a student and a neighbouring field scored 0. g2 follows
RUBRIC.md r1: 2 is a picked field, a named place and their level; 1 is exactly one of the three a
step off (the same top-level field or one next to it in `taxonomy.ADJACENT_ROOTS`, the same
field where they could work but did not name, or one rung of level away, new-grad and junior
being one rung); 0 is anything further. A level the classifier only guessed counts as theirs.
`--grade g1` keeps the old proxy, and a baseline with another grade version is compared on
Leak@50 and recall only.

## Baseline on the offline fixture (2027-01-02)

5,197 rows, 295 personas, recall sample = the whole fixture. Commit `bench/personabench-fixture`.

| metric | g1 mean | g2 mean | g2 worst cell | target |
|---|---:|---:|---:|---:|
| Leak@50 | 0.0101 | 0.0101 | 0.42 | 0.002 |
| Eligible recall | 0.921 | 0.921 | 0.822 | 0.98 |
| nDCG@20 | 0.862 | 0.819 | 0.235 | 0.85 |
| Inversions / 100 pairs | 12.3 | 16.5 | 88.9 | 3 |

Recall counts a posting as returned when the feed shows its copy (same employer, title and place:
the feed keeps one, `feed_index._drop_copies`); counting the hidden twin as a miss had put recall
at 0.819. Most of what is still missed is one rule: a remote or unspecified role that states it
will not sponsor is excluded for every profile with a stated work authorisation
(`route_mask` / `eligibility_route_sql`, "authorized" arm), because it names no country to match.
That hides it from the people who can take it too: a US citizen saw 3 of the fixture's 71 such
roles (ePromos, BlackSky in Virginia, a Bethesda tutoring firm, Toptal "Anywhere"). On production
that is 2,831 remote and 6,662 unspecified roles (count_jobs, visa=refused, 2027-01-02), about
1.2% of the index. Branch `elig/remote-refusal-employer-home` admits them where the employer's
other live roles are in one of the person's countries (`FeedIndex.company_scope_table` in the
index, a subquery in `eligibility_route_sql`), and gives the oracle the same rule through
`employer_scopes`. On the fixture, with that oracle, recall goes 0.991 -> 0.995 and Leak@50
0.0101 -> 0.0102; most fixture employers have a single row, so production gains more. It is an
eligibility change, so it waits for the owner.

What the leaks are (top 50, all personas): 129 of 149 are "not authorised" and almost all come
from the sponsored route. The engine's sponsored route admits a role in any country the person is
not authorised in when sponsorship is likely (`route_mask`), while the oracle only lets it through
in a country the person said they would need sponsorship for. A Germany-based student who asked
for sponsorship in the Netherlands sees UK apprenticeships. One of the two is wrong, and which one
is a product decision. The rest are "years 2 > 1+0" (a stated two years shown to someone with at
most one).

What the inversions are (g1): among the close rows (band 1) a role in a neighbouring field at the
person's level sorts above a role in their own top-level field one level off (closeness charges 3
for a level miss and 2 more for the root), and above a role in a picked field and place whose only
miss is the level or hours.

Row ids are production ids, so a leak in a report can be opened on the live site.

## Edge personas (2027-01-02)

`grid.EDGES`: ten profiles the grid never produces (a career switcher, remote only, sponsorship
needed everywhere, a part-time student, a freelancer, a leadership track, two authorised
countries, a cleared citizen, a school-leaver apprentice, a returner working part time). They run
by default and are reported in their own table, outside the grid's means; `--no-edges` leaves them
out. The first run (research/results/personabench-offline-edges-2027-01-02.md) found the oracle
skipping the place test for someone with no authorised country; fixed, that persona's recall is
0.80 and Leak@50 0.40 (sponsored roles in countries they did not name). The returner (part time,
nDCG 0.48) and the leadership track (nDCG 0.57) rank worst.

## First-screen diagnostics (2027-01-02)

Reported beside the metrics, never scored: the median age of the top 20 (the employer's date),
the share of the top 20 naming one of the persona's skills, and the most rows one employer holds
in the top 20. The proxy grade knows nothing of recency, skills or variety, so a change that moves
these is read from this table rather than tuned against nDCG. Baseline: median age 11 days,
skill share 0.14, and one employer holds 4.8 of the top 20 on average (19 in the worst feed).

## Gold labels

`python -m personabench.sample --out packets.jsonl` writes, per persona, the top 25 of its feed,
10 rows the oracle calls eligible that the feed leaves out or ranks low, and 5 it calls
ineligible, each with the description from `job_descriptions`. Label them against
`personabench/RUBRIC.md` and save to `personabench/labels/<date>-<who>.jsonl`.

An LLM may be the first-pass annotator **offline only** (a scheduled cloud session reading the
packets and writing a labels file for review). A person adjudicates every disagreement with the
oracle and a 10% random sample. Human labels override LLM labels. Nothing in the product ever
calls a model.

## First run (synthetic, 2026-11-27)

On a 4,000-row seeded database, the first run found the oracle missing three documented rules
(soft field-of-study gates, people-manager titles for students, the 18-month new-grad horizon).
After adding them, mean recall was 0.92 and Leak@50 0.002, with the remaining leaks all from
`build_feed_relaxed`'s never-empty floor on a tiny index. That floor shows roles a persona
cannot take below the ones they can, which the mission says should not happen at all. It is
the first question for the production baseline.

## Weekly labelling (600 packets)

`python -m personabench.sample --out packets.jsonl --week 2026-W49` writes the week's rotating slice: 15 dev
personas x 40 packets = 600. The persona split is frozen by hash (`grid.split_of`: 20% test, never used in the weekly
routine). `ops/laptop/drain.py` produces the file weekly; the routine in `research/labeling/ROUTINE.md` labels it
offline and humans adjudicate. Methodology: `research/METHODOLOGY.md`.
