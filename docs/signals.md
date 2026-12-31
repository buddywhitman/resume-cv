# Hiring signals (public markets)

`scraper/hiring_signals.py` holds the one definition of a hiring change, the test of whether it is unusual, and dated events. Pure functions; `intel.py` loads the data. The Screener, Signals, the watchlist (page and mail), Movers and the market-os export all call it, so the same name and dates give the same number everywhere (`tests/test_one_change.py`). Audience: public_markets.

## A change (`change`)
Two sums anyone can add up from `company_daily`: `before` and `after` are the roles of the employers behind the name that were read at both dates (a reading may be at most 2 days older than the date it stands for). `chg_pct` is after over before. `opened` is roles first seen in between, `closed` is what must have closed for the count to move that far.

An employer is left out when its number moved because of us: one of its boards first produced a posting inside the window, or its count jumped overnight by more than an employer's does (`intel.STEP_MIN`) and nobody has confirmed it. When what is left covers under 90% of the name's roles, the change is withheld:

| `mark` | Meaning | Shown |
|---|---|---|
| (none) | read at both ends | everything |
| `partial` | a board was not read at both ends | level only |
| `our_change` | a board we added or repaired | level only |
| `checking` | an overnight jump nobody has confirmed | level only |
| `small` | under 30 roles at the start | the two counts, no percentage |
| `no_history` | our history does not reach back that far | level only |

The market-wide and sector lines on charts still use the chained same-store index, which leaves employers out one day at a time.

## Is it unusual? (`test_week`)
1. The change is variance-stabilised (Anscombe: `2(√(after+3/8) − √(before+3/8))`), so a 40-role and a 4,000-role name compare.
2. It is divided by the name's own spread: the largest of what its turnover implies, its past 12 weekly moves, and half its largest past move. Four clean earlier weeks are needed; before that a name is not tested.
3. The median of its sector and size band is taken off (its sector, then the market, under 8 names), then a robust spread over all names, never below 1.
4. Two-sided p-values for every name, together with the week's "openings stopped" tests, go through Benjamini-Hochberg. `q <= 0.10` and at least 10 roles moved makes a flag. Every answer carries `n_tested` and `n_flagged`; about one flag in ten is chance.

The test always runs over the whole listed universe. Filtering the Screener never changes a `z` or a `q`.

**What the thresholds do on noise** (`tests/test_hiring_signals.py` runs the first row on every build; 400 names, 14 to 6,000 roles, 26 weeks, openings and closings at 2 to 4% a day with no change in hiring; then 10 names above 100 roles really move 40% in one week):

| Hiring process | Weeks with any false flag | False flags a week | Real moves found, of 10 (worst run) |
|---|---|---|---|
| Independent postings | 3% | 0.04 | 10 (10) |
| 30% of names post in batches of 5 | 57% | 1.4 | 9.8 (8) |
| 30% of names post in batches of 10 | 55% | 1.4 | 9.4 (8) |
| Rules before 2026-12-25, independent postings | every week | about 28 (450 events in 110 days) | |

Employers that post in batches are the known weakness: the spread they need is only learned from their own past.

## Events
Rises, falls and stopped openings belong to weeks ending Wednesday, are published only for listed names, and only when they are flagged. Each event carries `q` (null for the two that are not part of the weekly test) and `basis`, the numbers it came from. There are no confidence words.
- `surge`: an unusual rise.
- `fall`: an unusual fall. `mass_removal`: an unusual fall of 20% or more of the base. Both compare counts, so replaced roles do not trigger them.
- `freeze`: openings stopped. The last two weeks' share of eight weeks' openings is below the median share in the sector, by an exact binomial test on openings deflated by how much the name posts in batches, and they are at most a quarter of what was expected. Needs 30 openings in the six weeks before. Openings that stay stopped are one event, dated when they stopped.
- `new_geography`: a country or city with no role on any read day of the 28 days before, and 3 or more now with 3 different titles. Places go through `city_resolver` first; "2 locations", "multiple" and "remote" are not places.
- `leadership_hiring`: the share of `lead_exec` roles is higher than 28 days ago (Fisher exact, p <= 0.001) and 3 or more were added.

No mix event and no mix shift is given when a new board, an unconfirmed jump or a re-tag (`intel.RETAG_DAYS`) falls inside its window.

## Against its own past (`z_7d`)
This week's change against the name's earlier weeks that do not overlap. It needs 12 clean ones and uses the sample standard deviation; until then it is null and `z_possible_from` is the first date it can exist. The version withdrawn on 2026-12-25 published after 8 overlapping days, about 1.6 independent weeks, and passed `z >= 3` on pure noise in 24% of cases at 22 days of history.

## For traders
Hiring moves over weeks. Daily z-scores are not a day-trading signal; use the events as regime flags and read them beside the earnings window (`/v1/intel/earnings`). Evidence of any link to prices is in the Evidence section below; this module claims none.

## Evidence (what the data can and cannot support)
`scripts/audits/hiring_backtest.py` runs `market_export.price_tests` and holds itself to what a buyer should ask of us:

- **Entry after the row existed.** The first session open, else close, after `knowledge_ts`, in the exchange's own time zone. Never the as-of day.
- **Back-filled rows are left out**, and the output says how many.
- **Weekly signal dates that do not overlap**: a 10-session horizon uses every second week.
- **One correction for the whole run**: every signal, horizon and event type goes through Benjamini-Hochberg together. An effect needs `q <= 0.05` and 20 independent dates.
- **The smallest effect it could have found** (80% power at 5%) is printed next to each result, from the names and independent weeks actually used: `2.8 / sqrt(weeks x (names - 1))` for a rank correlation.
- **Every run is kept** in `research_ledger` (kind `price_test`) with its hypotheses and stop date, nulls included, and the output lists the earlier runs.

Checked in `tests/test_market_export.py`: a signal equal to the return between the as-of date and the knowledge time scores zero (the old method would have scored it near 1); a true rank correlation of 0.10 with 300 names over 26 weeks is found; on pure noise at most 7% of 1,000 runs report any effect.

| Priced names | IC 0.02 needs | IC 0.03 | IC 0.05 |
|---|---|---|---|
| 12 (today) | 1,782 weeks | 792 | 286 |
| 250 | 79 | 35 | 13 |
| 400 | 50 | 22 | 8 |

These weeks are optimistic: hiring and returns are correlated within sectors.

**Runs.** Filled from the script's output on production.

| Date | Tests | Smallest corrected p | Back-filled rows left out | Detectable IC, 5 sessions | Effects |
|---|---|---|---|---|---|
| 2026-12-30 | 2 (of 6; the rest had no dates yet) | 0.036, on 3 dates where 20 are needed | 24,152 | none yet: no 5-session dates | none |
| 2026-12-10 (old method, superseded) | 12 | not corrected | kept, not counted | not computed | none |

The run of 2026-12-10 entered on the as-of day, kept back-filled rows and did not correct its 12 estimates. It found nothing, and the sample (12 priced US names) could only have found a very large effect. The conclusion stands: no link between these signals and prices can be distinguished from zero, and none is claimed. There are no NSE or BSE prices in the store, so there is no evidence on India at all.

`earnings_study` marks a report `reconstructed` when the hiring row before it was computed later: every report before 2026-11-13 is.

## Screener (`/v1/intel/screener`)
`intel.screener` lists every ticker with its 7-day and N-day change, `change_7` and `change_N` (the two sums and what was left out), `mark`, `z`, `q`, `unusual`, `openings_stopped`, percentiles (groups under 8 names get none) and `indices`. The default order is strength of evidence, never percent: flagged names by `q`, then tested names, then names not tested, then withheld changes, then bases under 30. `spark` is eight weeks of same-store change with a gap where a week was withheld; `boards` and `top_employer_share` say what stands behind the ticker. Pages come from the server (`limit`, `page`, `total`, `pages`); `view` is `all`, `unusual`, `rising`, `falling` or `stopped`. When nothing matches, `relax` lists how many names each single filter hides.

Index tags (`entities.INDEX_TAGS`) come from the registry's dated source line and belong to a listing, so RACE.MI is not RACE. The registry holds the members we have looked up, not the whole index: `coverage` gives, per index, its size, how many are in our registry, matched to an employer we read, hiring now, and read completely at both ends of the week. Curated issuers that never came through an index list (Infosys, NVIDIA) have no tag.

Filters: `sector`, `country`, `index`, `min_roles` (default 10), `q`. The universe is computed once per panel version (`intel.universe`), so a filter costs nothing.

## Brief (`/v1/intel/brief`, `/v1/intel/brief_roles`)
`market_brief.build` answers for up to 50 names from the same universe as the Screener, so a name has one number wherever it is read. Rows are in order of evidence. A name that is not listed gets the same change from a panel of its own and is never tested (`untested`). `numbers.change` is the whole list on the same employers at both dates, an employer in two names counted once. `quiet` is true when nothing was flagged and no event fell in the last seven days. Headlines come only from what the News tab already fetched: the brief never waits for a news site. Warm answer for 50 names over 700,000 postings: 88 ms.

`market_brief.postings` lists what is behind a row. Each employer is counted between its own two reads, the ones its change rests on. A posting we removed ourselves (`cleanup:%`, `unconfirmed_%`) is counted apart, never as closed by the employer. `tie` states opened less closed next to the change shown, or the difference and why: a role that closed and came back keeps one entry, and a count is taken at the hour a board was read.

Lists shared by an organisation live in `intel_lists` (`/api/markets/lists`, scope from the seat, never from the request). The page's address holds a list's id, not its names; someone outside the organisation, or a colleague opening a personal list, is told it is private.

## Name (`/v1/intel/name`)
`market_name.build` puts one company on one screen. The line is the same chained index as everywhere else, one point a day, and each point says how the day was read (`all`, `part`, `none`); a day nobody read has no value and is drawn as a band. The sector line is the median of the other listed names in the sector with at least 30 roles when the window opened, and is left out below five of them, with the reason in `sector_line.why`. `change_log` is `intel.change_log`, the same list the `method_changes` dataset is built from, so a date cannot be in one and not in the other. A shift in share is withheld when our own tagging changed inside the weeks it compares.

`growth` splits the roles opened in 28 days. A role is a replacement when the same employer closed one with the same title and place in the 60 days before; everything else is a new seat. This is our proxy, the answer says so (`proxy`), and both counts open their postings (`brief_roles` with `kind`). `entities` lists every employer behind the ticker with its boards and share; `mostly_not_issuer` is true when more than half the roles are not the issuer's own.

Every figure opens through `brief_roles` with one of `function`, `country`, `city`, `skill` or `kind`. A list narrowed that way does not add up to a change, and `tie.text` says so. Over 700,000 postings and a name with 11,700 of them the answer takes 0.9 s; it is cached for half an hour.

## Evidence (`/v1/intel/evidence`, `/v1/intel/check_names`)
`market_evidence.build` gives read quality by day, our own changes, coverage by index, the datasets with the first day each was known, and every price test in the ledger, whatever it found. `provenance` holds the statements we make about collection. Each names the setting it is read from or the test that proves it, and `tests/test_market_evidence.py` fails when a setting or a test is gone: add no statement without one. Change `reviewed` only after reading them all again; the page says a review is due after 120 days.

`market_evidence.check` answers for up to 1,000 names in one call (the page sends 200 at a time). A symbol listed in both the United States and India is `ambiguous` unless the line says which.

## Mix shift
`signals` also returns `mix_shift` for `by_function`, `by_skill` and `by_country`: share of the entity's roles in each key over the last 7 observed days against the 28 days before, as percentage-point shifts (top 5; keys under 5% in both windows ignored; a window with fewer than 4 observed days gives no shift and a `history_short` reason). Skill shares count roles mentioning a skill, so they do not sum to 100.

## Alerts (`intel_alerts.py`)
The weekly watchlist mail carries 7-day changes over the reader's own threshold, and this week's `fall`, `mass_removal`, `freeze`, `new_geography` and `leadership_hiring` events. A change must also be 3 times what the employer's own turnover would cause by chance, so a 40-role name that replaces most of its roles is not news at +17%. A withheld change is never sent. Repeat rule: once per entity and event type per 7 days (the `intel_alert_sent` key is `entity#event`). Wording: a dated observation, not a forecast. One mail per week, unsubscribe scope `intel_alerts`, preview with `intel_alerts.run`.

## Quickstart (pandas)
```python
import os, pandas as pd
from guaq_client import Guaq              # stdlib client, downloadable from /docs
c = Guaq(api_key=os.environ["EMPLOYED_API_KEY"])

screen = pd.DataFrame(c.intel("screener", index="Nifty 50", days=30, min_roles=25)["rows"])
print(screen[["ticker", "open_roles", "chg_7_pct", "mark", "q", "unusual"]].head(20))

sig = c.intel("signals", entity="T:INFY", days=180)
print(sig["momentum"])                                   # changes["7d"]: before, after, chg_pct, mark
print(pd.DataFrame(sig["events"]))                       # type, date, magnitude, q, basis
print(pd.DataFrame(sig["mix_shift"]["by_function"]["shifts"]))
```
Blank is information: `mark` says why a change is withheld. Point-in-time per-ticker rows (with `knowledge_ts`) are in the `ticker_features` dataset.

## What each trader persona gets
| Persona | Useful | Not for |
|---|---|---|
| Long-horizon fundamental / equity research | `signals` momentum and mix shift to see build-outs and freezes weeks before filings; `screener` to find outliers inside an index or sector; `earnings` for hiring before reports | Precise timing of a move |
| Macro / thematic | Market and country indices (`series`, `sectors`, `geography`), visa breaks | Single-name conviction |
| Quant research | `ticker_features` and `company_daily` Parquet with `knowledge_ts`, coverage flags to drop our own reading changes; the IC and event study as a sanity check | Treating the sample as alpha evidence: 12 priced US names, no India prices, every CI spans zero |
| Event-driven | Dated events (stopped openings, removals, new places, senior hiring) with q and basis, watchlist alerts, earnings-window context | Predicting price reactions: events are observations, not forecasts |
| Short-horizon / HFT / day trading | Nothing. Hiring data changes over weeks and our panel is daily | Any intraday or few-day signal; use the screener only as a regime filter |
| Indian equities | Mapped NSE issuers with board-backed hiring (see docs/india-listed-coverage.md for the share with live roles and every gap) | Issuers without a verified board: they read as unobserved, not as no hiring |

## Not built yet
Vendor adoption and visa/offshoring mix features, Parquet signals datasets in `/v1/datasets` (events per ticker need a single-pass SQL; per-ticker `intel.series` over thousands of tickers is too heavy for the daily job). Done since: screener UI (Screener tab), alerts for events, price evidence run.
