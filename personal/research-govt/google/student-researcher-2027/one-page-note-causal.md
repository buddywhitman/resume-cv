---
type: note
title: "one page note causal"
---

# Identifying the latent regime before estimating the effect (one-page note, Pulkit Kumar)

**Where my work stops.** In my AISTATS 2027 submission (first author, under review) a latent Markov regime confounds a time-series treatment and outcome. Regime-aware double ML trusts its estimate when the posterior is confident and the score Jacobian is well-conditioned. I show this check fails in a predictable way: a generated (HMM-inferred) state inflates the smallest eigenvalue of the Gram matrix as state error grows ("phantom causal resolution"). I derive exact bias laws and OR-DML, whose nuisances are conditioned on the posterior so the coupled score is Neyman-orthogonal for every posterior; the closed-form law matches a 4,900-run factorial experiment within 2%.

**What it leaves open.** The estimator is robust to a wrong posterior, but the regime is still inferred from an HMM with no identifiability guarantee. If the regime were identified rather than merely fitted, both the bias and the reliability diagnostic would improve.

**Idea.** Treat known regime shifts (policy changes, sensor interventions, seasonal breaks) as interventions on the latent state and borrow interventional causal-representation-learning results to identify the regime up to permutation, then plug the identified state into OR-DML.

**Questions.** (1) Which intervention structure on a Markov latent is enough for identifiability in time series? (2) How fast does OR-DML's bias shrink as the identified state's error shrinks, and does the phantom-resolution effect vanish? (3) Can the reliability diagnostic be made to certify identification?

**Plan (12-16 weeks, remote).** Simulation study extending the existing factorial design; a score-based identification step; evaluation on the four-city air-quality benchmark already built for the paper; write-up.
