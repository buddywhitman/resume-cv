---
type: note
title: "market os"
---

# Market OS: Quant Research Platform with Enforced Anti-Leakage Principles

```yaml
id: market-os
org: independent
repo: buddywhitman/market-os   # 7 commits, 2026-07-03 (AI-assisted, Claude Code co-commits); backtest artifacts live uncommitted on the edge node
public: true
tracks: [quant-research, quant-dev, data-science, ml-eng, data-eng]
tier: A
```

## 0. The 30-second version
A systematic-trading research stack with three horizons: Theme Hunter (days to months, runnable),
Mini Hedge Fund (days to weeks, scaffolded), Market OS knowledge graph (research stubs). It has
**29 data fetchers**, a point-in-time feature store, PLS supervised-latent features, HMM regimes,
walk-forward XGBoost/HistGBM alpha models, cost-inclusive backtests with Monte Carlo expectancy,
risk sizing, a Streamlit PM cockpit and Telegram briefings. Its signature is **principles
enforced as code** (`principles.py`). The best result is a research log entry where I **broke my
own backtest**: a label-shuffle null test showed the edge was mostly basket beta.

## 1. Components
- **Fetchers (29):** yfinance, Polygon, Alpha Vantage, Finnhub, NSE, Screener, **Angel One
  (data + orders)**, EDGAR, CFTC (COT), CBOE, BIS, OECD, RBI, EIA, UN Comtrade, macro, crypto,
  Polymarket, Google News / Trends, news, Reddit, GitHub, Wikipedia, OpenSky (flights),
  Open-Meteo, **hiring** (Employed's per-ticker hiring features via `market_export.py`), plus an
  orchestrator.
- **Data lake:** `raw/` (immutable `{symbol}/{date}_{hash}.parquet`, hash verified on load) →
  `curated/` → `features/` → `models/` → `backtests/`; `DATA_CONTRACTS.md`.
- **Features:** technical, fundamental, cross-asset factor series, seasonality, ownership,
  screening, labeling, **latent (PLS2 supervised latent `sup_z1..z4`, fitted against fwd 5d/20d
  returns, 20d vol and large-move targets, scaler fitted on train only, cross-sectional IC)**,
  subspace, **market memory** (kNN over the latent space), registry.
- **Regimes:** `detect_regimes(returns, n_states=3, seed=7)` (Gaussian HMM), volatility-tercile
  labels, diagnostics (transition matrix, sojourn times).
- **Models:** `AlphaModel` (walk-forward XGBoost / HistGBM), latent-alpha and aggressive-sleeve
  backtests.
- **Backtest:** `walk_forward_splits` (train 300 d / test 60 d), purged + embargoed folds, trade
  log, attribution (SHAP), expectancy with Monte Carlo (p05 terminal).
- **Portfolio and risk:** allocator, construction, sleeves, conviction gate, action plan,
  opportunity screen, India snapshot; `RiskLimits.from_dict` (config-driven), ATR stop distance,
  position sizing, **sector caps**.
- **Ops:** pipelines (flows, scheduler), Streamlit dashboard (PM cockpit + Action Plan page),
  Telegram briefing notifier, Docker Compose, Makefile (`setup` / `demo` / `dashboard` / `test`).
  **84 tests** across 12 modules.

## 2. Principles enforced in code (`principles.py`)
| Assertion | Guards against |
|---|---|
| `assert_no_lookahead` | features using future data |
| `assert_monotonic_time` | out-of-order as-of timestamps |
| `assert_includes_delisted` | survivorship bias (exists but **not yet wired**: free data has no delisted history; logged as blocked by the vendor) |
| `assert_positive_expectancy(min_n=30)` | claiming edge on tiny samples |
| `assert_survives_label_shuffle(max_retained_fraction=0.35)` | "edge" that survives random labels, i.e. backtest artifacts |

## 3. The research log entry (2026-06-22): your best story here
- **Setup:** a 19-symbol AI / semis / power / defense / space / crypto basket (NVDA, AMD, AVGO,
  MSFT, PLTR, GEV, VST, CEG, ETN, LMT, RTX, NOC, CCJ, RKLB, PATH, COIN, MSTR, SPY, QQQ), ~5 years
  daily (2021-06 → 2026-06), train 300 / test 60 walk-forward, top-5 of 19, 20-day label,
  rebalance every 20 days.
- **Baseline OOS:** Sharpe **1.592**, win 0.674, profit factor 3.81, expectancy 0.0956/trade,
  max DD −0.580, n = 138 trades. It passes the n ≥ 30 gate.
- **Label-shuffle null (5 seeds):** shuffled Sharpe mean **1.073** (SD 0.164, range 0.86-1.31),
  i.e. **~67% of the "edge" survives random targets**. Verdict: mostly picking the top 5 from a
  basket that went up, i.e. basket beta, not skill.
- **Robustness:** dropping NVDA gives Sharpe 1.122 (DD −0.725), so there's concentration risk;
  dropping semis gives 1.232; dropping crypto gives 1.152. 2022-only OOS gives 1.051 on n = 12,
  which is inconclusive. kNN market-memory PF of 74.9 on n = 12 is explicitly called an artifact.
  Regimes are persistent (mean diagonal 0.965; sojourn ~14 d stress / 29 calm / 36 neutral).
- **Survivorship:** an attempt with delisted tickers (VORB, RIDE, FFIE) returned no data from free
  sources; SI/BBBY tickers had been **reassigned to other companies**, so using them would mislabel
  history. Blocked until a paid point-in-time vendor (CRSP / Norgate / Sharadar).
- **Decision: ITERATE, not KEEP.** Next steps: rank within market-neutral or sector-neutral
  universes or add a beta hedge; gate every finding on the shuffle test; cap NVDA.

## 4. README numbers: status
The README's "2015-2024" benchmarks (H1 Sharpe 0.68 / 8.2%, H2 0.74 / 9.1%, factor table,
regime case studies) are **from uncommitted edge-node backtests** (per you) and **don't match the
committed research log** (a 2021-2026 universe, the edge mostly beta). **Before quoting any of
them:** commit the config, commit hash, data snapshot hash and result files, and rerun them with
the shuffle gate. Until then, lead with the null-test story.

## 5. Bullets
- `[quant-research][2-line]` Built a walk-forward alpha research stack (PLS supervised-latent features, HMM regimes, XGBoost, purged and embargoed splits, Monte Carlo expectancy) and invalidated my own 1.59-Sharpe result with a label-shuffle null test (67% retained under random labels), then made "beats its own null" a hard gate.
- `[data-eng][1-line]` Integrated 29 market and alternative data sources (EDGAR, CFTC, BIS, EIA, Comtrade, NSE, Angel One, hiring signals, flights, weather, prediction markets) into an immutable, hash-verified point-in-time Parquet lake.
- `[quant-dev][1-line]` Encoded research hygiene as executable assertions (no lookahead, monotonic as-of time, minimum sample size, survivorship, label-shuffle survival) with 84 tests.

## 6. Keywords
Quantitative research, alpha research, walk-forward validation, purged k-fold, embargo, label
shuffling / permutation null, backtesting, transaction costs, Monte Carlo, Sharpe, profit factor,
drawdown, HMM, regime detection, PLS, latent factors, XGBoost, SHAP, feature store, point-in-time
data, survivorship bias, Parquet, Streamlit, Telegram, Angel One SmartAPI, yfinance, EDGAR, CFTC
COT.

## 7. Drill
- *Why a label-shuffle test?* It keeps the selection mechanics and breaks feature-target
  information. Whatever performance remains comes from construction (beta, universe, timing), not
  prediction.
- *How do you fix basket beta?* Market- or sector-neutral ranking, a beta-hedged long-short, or
  evaluating against the equal-weight basket instead of cash.
- *Purging vs embargo?* Purge training samples whose label windows overlap the test period; the
  embargo adds a gap after the test window to stop serial-correlation leakage.
- *Weakness to own:* AI-assisted, a small universe, no delisted names, and README claims that were
  ahead of the evidence.
