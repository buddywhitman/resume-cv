# Hiring signals (public markets, phase 2)

`scraper/hiring_signals.py` turns the chained same-store series (`intel.series`, built from `company_daily`) into momentum and dated events. Pure functions, no I/O; `intel.signals` feeds it and `/api/intel/signals` + `/v1/intel/signals` serve it (`entity` required, `days`, default 180). Audience: public_markets. Cached 30 min through `intel_cached`.

## Momentum (latest observed day)
`chg_7d_pct`, `chg_28d_pct`, `chg_90d_pct` (chained index), `z_7d` (this week's change against the entity's own prior weekly changes, overlapping windows, ordinal not a p-value), `net_openings_7d`, `opened_7d`, `closed_7d`, `source_events_28d`, `history_days`. A change is blank when a source event (new board, coverage step) falls in its window; `z_7d` is blank with `z_blank_reason` until 8 prior weekly changes exist. Under 10 open roles: no row.

## Events
Each has `type`, `date`, `magnitude`, `confidence`, `basis`. One per type per 14 days.
- `surge`: 7-day change >= +20% and z >= 2 (high at z >= 3; low when z is not yet available).
- `freeze`: 7-day opens <= 20% of the prior four-week weekly average (average >= 5, level >= 20).
- `mass_removal`: closes in 7 days >= 30% of the level a week ago; high when opens are under a quarter of closes.
- `new_geography`: a country or city with 0 roles on every observed day of the prior 28 days and >= 3 now.
- `leadership_hiring`: `lead_exec` roles at least 3 above and at least double the prior-28-day median.
Events inside a window holding a source event are not emitted: that is our crawler, not the employer.

## For traders
Hiring moves over weeks. Daily z-scores are not a day-trading signal; use `surge`/`freeze` as regime flags and read them beside the earnings window (`/v1/intel/earnings`). Evidence of any link to prices is in the Evidence section below; this module claims none.

## Evidence (what the data can and cannot support)
`market_export.information_coefficient` (per-date Spearman rank IC, mean with a block-bootstrap 95% CI, verdict) and `market_export.event_study` (own forward return minus the median of the other priced names, per event type, n and CI) run inside `scripts/audits/hiring_backtest.py`. Verdicts say "not distinguishable from zero" unless the whole CI clears zero AND there are 20+ dates (events: 8+ per type).

Run 2026-12-10, read-only inside `job-scraper-dashboard` (market-os prices, 12 priced US names, 23,069 hiring rows, panel from 2026-09): 7-day change, rank IC at 1/5/10 trading days = -0.002 [-0.109, 0.106], 0.087 [-0.075, 0.253], 0.168 [-0.060, 0.354] over 37/33/28 dates; 28-day change had only 14-18 dates. Top-minus-bottom-third spreads flip sign across horizons. Every verdict: not distinguishable from zero. Event study (7-day move of 20% or more, stored-feature proxy, 436 events but only those on priced names count): 4-7 events per type per horizon, below the 8 needed, so no estimate is published. Conclusion: the pipeline works and the sample is far too small to claim any link to prices. NSE/BSE names are not in the price store yet (no market-os prices), so there is no India evidence at all; do not market one.

## Screener (`/v1/intel/screener`)
`intel.screener` ranks `intel.tickers()` (same-store change, 7 days and N days) and `hiring_signals.screen` adds `universe_pctile_7d`, `universe_pctile_n`, `sector_pctile_7d` (a group under 8 names gets none), `indices` (registry tags such as `Nifty 50`; filter is an exact tag match) and filters `sector`, `country`, `index`, `min_roles` (default 10; thinner tickers are neither ranked nor counted). One cached call (1800 s), no per-click SQL. It is a watchlist and regime filter, not a day-trading signal.

## Mix shift
`signals` also returns `mix_shift` for `by_function`, `by_skill` and `by_country`: share of the entity's roles in each key over the last 7 observed days against the 28 days before, as percentage-point shifts (top 5; keys under 5% in both windows ignored; a window with fewer than 4 observed days gives no shift and a `history_short` reason). Skill shares count roles mentioning a skill, so they do not sum to 100.

## Alerts (`intel_alerts.py`)
The weekly watchlist email now carries dated events as well as 7-day surges: `freeze`, `mass_removal`, `new_geography`, `leadership_hiring` at medium or high confidence, dated within the last 7 days of the entity's series (90 days are read so the baseline exists). Never while a source change sits in the window. Repeat rule: once per entity and event type per 7 days (the `intel_alert_sent` key is `entity#event`). Wording: a dated observation, not a forecast. Same unsubscribe scope (`intel_alerts`), same one-mail-per-week cap, preview with `intel_alerts.run`.

## Not built yet
Vendor adoption and visa/offshoring mix features, Parquet signals datasets in `/v1/datasets`, pandas quickstart. Done since: screener UI (Screener tab), alerts for events, price evidence run.
