---
type: note
title: "or dml aistats"
---

# Reliable Causal Estimation under Latent Markov Confounding (AISTATS 2027 submission)

```yaml
id: or-dml-aistats
org: mit_research
role_held: Lead researcher / first author (492 of 496 commits; anonymized submission, so confirm the author list before naming co-authors)
repo: buddywhitman/aqi-informatics-india   # public; check double-blind rules before linking while under review
period: 2026-03-23 -> 2026-10 (submitted; Oct 2026 scientific correction; follow-up branch "followup/icml2027-debiased")
status: submitted to AISTATS 2027 (under review). Riskier to write "accepted"
tracks: [research, ml-research, applied-scientist, causal-inference, quant-research, data-science]
tier: S
```

## 0. The 30-second version

When an **unobserved, persistent regime** (a latent Markov state) drives both the treatment and
the outcome in a time series, the usual fix is to infer the state with an **HMM** and run
**regime-aware Double ML**, trusting it when the posterior is confident and the score Jacobian is
well-conditioned (large `λ_min`). I showed that this reliability rule **fails in a checkable
way**: a generated state inflates the apparent causal information. The smallest eigenvalue of the
generated-state Gram matrix *grows* as state error grows, which I call **"phantom causal
resolution"**. I derived exact laws for the bias and an estimator, **OR-DML**, whose nuisances are
conditioned on the posterior, making the coupled score **exactly Neyman-orthogonal for every
posterior**. Evaluated on real-data-calibrated semi-synthetic air-quality series from four Indian
megacities, plus an audited observational stress test.

## 1. Problem setup (say it crisply)
- Data: dependent observational time series (Y outcome, D treatment, X covariates) with a latent
  persistent state S_t following a Markov chain, and only an imperfect proxy for it.
- DML residualizes on observed X (orthogonal scores, cross-fitting) but doesn't fix confounding by
  a mis-estimated latent state.
- The question: how does state uncertainty propagate into causal error, and when can you trust
  the estimate?

## 2. Contributions
1. **Proposition 1:** the exact population displacement of the coupled regime score under state
   confusion. It isolates soft-weight leakage even with oracle regime-wise nuisances, and
   reproduces a **4,900-run factorial experiment within 2%** (obs/pop ratio median 0.999, IQR
   0.993-1.008, range 0.98-1.02 over 42 cells).
2. **Lemma 1:** conditioning nuisances on the **posterior** (not weighting by it) makes the coupled
   score exactly Neyman-orthogonal for every posterior.
3. **Theorem 4:** the **residual-state bias law**, exact for both the pooled and the
   regime-coupled estimator.
4. **What these laws explain:** the non-monotone error ("hump": an interior maximum at 4 noise
   levels, e.g. peak median error 320 at σ₁ = 0.08, argmax ε = 0.05); why `ε/λ_min` stops tracking
   error once posteriors are learned (Spearman **0.995 → 0.52**); why **soft posteriors help as
   features but hurt as weights**; and λ inflation of ~70× as ε goes 0 → 0.4 (λ 0.0028 → 0.199).
5. **OR-DML with posterior-adjusted nuisances** is the most accurate regime-aware estimator in every
   synthetic frontier cell and every city of the semi-synthetic benchmark. The earlier
   posterior-weighted design is kept as an ablation.

## 3. Estimator (`src/or_dml.py`, 648 lines)
- `LatentRegimeHMM`: probabilistic state inference (posteriors).
- `estimate_optimal_embargo(max_tau=24, c_log=2.0)`: data-driven embargo length.
- `PurgedBlockKFold`: **temporally purged, embargoed block cross-fitting** (no leakage across
  dependent folds).
- `OverlapAwareRegimeDML` (`nuisance_mode='posterior'`): posterior-adjusted nuisances, **spectral
  regularization** of the cross-regime score Jacobian inversion, **HAC** standard errors (lag 24 h
  in the city tests).
- Uncertainty (Oct 2026 correction): the canonical estimator uses the derivative and centred score
  of the equation it solves. `ate_se_` includes the empirical posterior-occupation
  cross-covariance, `sate_se_` treats occupation shares as fixed, and `pate_se_` is a conservative
  population variant. Numerical regressions are in `test_inference_regression.py`.

## 4. Evidence
- **Factorial experiment:** 4,900 runs, reliability correlations (difficulty ρ = 0.995; proxy-error
  ρ = 0.626; inverse-λ ρ = 0.521; additive 0.535). Risk-coverage: mean error 2.61 at 40% retention
  vs 48.81 at 100%, so selective trust works when keyed on the right signal.
- **Learned-posterior study:** ε/λ_proxy ρ = 0.517 (run level) vs 0.750 with an oracle λ; the
  scaled version reaches 0.695 (run) / 0.863 (cell).
- **Semi-synthetic benchmark:** real OpenAQ/CPCB pollutant and Open-Meteo weather data for **Delhi,
  Mumbai, Bengaluru, Kolkata** on a **corrected hourly grid**, keeping persistence, seasonality,
  missingness and regime overlap while the causal effects are known.
- **Observational stress test** (NO₂ → PM2.5, Feb 2025 - Jun 2026): e.g. Delhi ATE 0.234 (SE
  0.029; weighted variant 0.241; regime effects 0.430 / 0.102); Mumbai N = 8,113 → 6,256 after
  telemetry screening (22.9% of complete cases flagged), with the ATE moving 3.02 → 0.38 after
  screening. That is the kind of artifact the paper insists on reporting. Raw λ_min spans
  0.0012-63.2 across cities, but standardized λ spans only 0.20-0.46: **scale is not
  information**. **Aligned lead placebos**; falsification is reported explicitly where temporal
  causal interpretation is unsupported.
- **Sensitivity analysis** with robustness values (they bound the bias rather than correct it).
- **Bias-law fit RMSE:** 0.012.

## 5. Research engineering (a résumé signal of its own)
- **Every number in the PDF is a generated LaTeX macro** (`paper/generated/numbers.tex`, ~247
  macros; `claims.csv` maps each macro → result file → computation). Tables come from
  `make_tables_numbers.py`. Nothing is typed by hand.
- `verify_submission.py --fast` checks every number in the PDF against the result files, the page
  budget and anonymity; `reproduce.sh` reruns the core experiments and rebuilds figures, tables,
  PDF and the supplementary archive (~12 min on 2 cores); `--full` reruns the legacy benchmarks.
- GitHub Actions: `scientific-reproduction.yml` (recomputes affected uncertainty results, uploads
  rebuilt artifacts) and `submission.yml`.
- **Appendix Q records every claim that changed during consolidation:** two-hour time grid, placebo
  alignment, scope of ε/λ_min, estimator design and ranking, retired analyses. The manuscript
  lineage (pre-pivot, an earlier Nature-targeted draft, branches `feature/or-dml-phase2-pivot`,
  `v2-bias-law`, `synthesis/aistats2027-final`) is archived.
- Repo size: ~18.8K lines Python, 214 CSV result files, 38 .tex files, 2 saved Keras models.

## 6. Bullet bank
- `[research][2-line]` First-authored an AISTATS 2027 submission on causal inference under latent Markov confounding: identified "phantom causal resolution" (state error inflates λ_min) and derived exact bias laws plus a posterior-adjusted, Neyman-orthogonal regime-aware DML estimator.
- `[research][1-line]` Validated the closed-form law against a 4,900-run factorial experiment (within 2%) and a real-data-calibrated semi-synthetic benchmark across four Indian megacities' air-quality networks.
- `[ml-eng][1-line]` Built a fully reproducible research pipeline: purged and embargoed cross-fitting, HAC inference, generated LaTeX numbers checked against result files in CI, and one-command reproduction.
- `[quant][1-line]` Showed why regime posteriors help as features but hurt as weights, which matters for any regime-switching model (financial regimes, sensors), and that the standard "confident posterior + well-conditioned Jacobian" trust rule is miscalibrated.

## 7. Keywords
Causal inference, Double/Debiased Machine Learning, Neyman orthogonality, cross-fitting, hidden
Markov models, regime switching, latent confounding, time series, HAC standard errors,
semi-synthetic benchmarks, placebo/falsification tests, sensitivity analysis, robustness values,
spectral regularization, air quality (PM2.5, NO₂), OpenAQ, CPCB, Open-Meteo, reproducibility,
Python, NumPy, SciPy, scikit-learn, statsmodels, LaTeX.

## 8. Interview drill
- **Explain phantom resolution in one breath:** "If your inferred states are wrong in a
  structured way, they create artificial variation in the treatment across regimes. The Gram
  matrix looks better conditioned, so a λ_min-based reliability check says 'trust me' exactly when
  you shouldn't."
- *Why posterior-adjusted, not posterior-weighted?* Weighting leaks across regimes (soft-weight
  leakage) and breaks orthogonality; conditioning the nuisances on the posterior restores it for
  any posterior.
- *Why purged cross-fitting?* Serial dependence leaks information across folds; purging plus an
  embargo removes the overlap window.
- *Assumptions and limits:* probability limits under linear regime shifts, exogenous treatment
  innovations and calibrated posteriors; robustness values bound but don't correct.
- *Why air quality?* Strong persistent latent regimes (meteorology, boundary layer, seasonal
  burning) and dense public sensors: a realistic stress test with known effects in the
  semi-synthetic version.
- *What would you do next?* Debiased extensions for nonlinear regime effects (the ICML follow-up
  branch), calibrated posteriors via conformal methods, transfer to financial regimes
  (`financial_regime_transfer.py` exists).

## 9. Progression
Mar → Oct 2026: result files 0 → 136, generated manuscript numbers 0 → 247, Python modules 24 → 188 (V); the reliability-rule finding (ε/λ ρ 0.995 → 0.52) emerged from that expansion.

## Status update (2026-11-25, owner)
Review round done; now in the **author-rebuttal round**, overall recommendation **borderline accept**. Implications for the application packs:
- Wording stays "under review at AISTATS 2027" (résumés, cover letters, form answers, outreach). Do not quote the recommendation or scores: reviews are confidential and a borderline is not a decision.
- The rebuttal is the highest-leverage work this week: answer each reviewer's concern with an experiment or a proof sketch, using the existing 4,900-run harness, rather than rhetoric. Applications that cite the paper (Google Student Researcher, the research-track roles) depend on the same artefacts.
- When the decision lands, the `on_accept` / `on_reject` steps in ledger `aistats_venue` say what to change.
