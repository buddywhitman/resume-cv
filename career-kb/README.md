# Career knowledge base

The evidence layer for the résumé-tailoring pipeline. It covers every repository from Guaq AI,
Fettle, Teachafy, DCPR AI, SolarMobil, MIT research, freelance work and personal projects,
classified, scored and checked against the code, git history and live systems.
Built 2026-10-26.

| File | What it is |
|---|---|
| [`catalog.yaml`](catalog.yaml) | Machine-readable source of truth. Organizations, then one entry per project: org, role, period, status, category, role tracks, stack, ATS keywords, scores, tier, metrics (each with an evidence grade and source), headline bullets, caveats, and the eliminated repos with reasons. |
| [`rankings.md`](rankings.md) | Human view: overall ranking, what each experience entry should lead with, and the best five projects for each of 14 role tracks. |
| [`market-strategy.md`](market-strategy.md) | 2026-27 new-grad market research (sourced) and the recommended target mix. |
| [`next-steps.md`](next-steps.md) | Claims on current résumés that need a source, impact numbers to collect, the dossier plan, the tailoring layer, and repo cleanup. |
| [`dossiers/`](dossiers/) | **Exhaustive interview-grade write-ups for every kept project**, indexed by résumé section in [`dossiers/README.md`](dossiers/README.md), plus [`profile.md`](dossiers/profile.md) (identity, education, publications, patents, skills inventory). |

## Summary

- **Every repo the account can reach (~211 incl. forks), plus all 47 authored PRs.** Pass 1 (48 attached repos) gave 24 projects; pass 2 (2026-10-26) added the open-source dossier, Guaq client sites and demo suite, the marketing site and hackathon organising: **29 projects**, **40 eliminated entries** (some grouped), the rest folded into a parent project.
- **Tier S (5):** Employed by Guaq AI · OR-DML causal inference (AISTATS 2027 submission) · Fettle trilingual voice agent · HFT engine · compositional fashion retrieval.
- **Tier A (7):** Guaq Events · distributed OCR pipeline (PyPI) · VizBag.AI · Market OS · Frappe↔Supabase sync · Fettle unified backend · WhatsApp HR suite.
- **Tier B/C:** solar strategy, firmware, ECG, RV32I, freelance and mobile apps. Track-specific only.

## Scoring rubric

Each dimension is scored 1-5. Composite = 0.25·depth + 0.20·rigor + 0.25·ownership + 0.15·engineering + 0.15·aura.

| Dimension | 5 looks like | 1 looks like |
|---|---|---|
| Depth | New theory, lock-free systems, a multi-subsystem product | CRUD screens, a template |
| Rigor | Measured, verified, tested, claims match evidence | No tests; README numbers with no source |
| Ownership | Sole or majority author of the design and the code | Teammate's repo, bot-generated, an upstream fork |
| Engineering | In production with CI, deploys, failure handling | Runs on a laptop only |
| Aura | One line makes a reviewer stop | Common bootcamp project |

## Evidence grades

Every metric in `catalog.yaml` carries one:

- **V**: verified today against the repo or a live system (Employed API, PostHog, PyPI, npm, git).
- **R**: reported in the repo's own docs or results files.
- **A**: attested by you first-hand, no artifact in a repo (e.g. 20K+ Fettle users, 50TB+ DCPR output). Fine to ship; keep the source ready for interviews.
- **P**: projected or estimated from a stated formula (the ROI sections in the dossiers). Ship only labelled as an estimate.
- **U**: no source yet. Don't ship it.

Private org repos are marked `public: false`. Never name or link them on a résumé; their bullets have to carry the proof alone.

## Using it from the pipeline

```python
import yaml
kb = yaml.safe_load(open("career-kb/catalog.yaml"))
track = "quant-dev"
picks = sorted((p for p in kb["projects"] if track in p.get("tracks", [])),
               key=lambda p: -p["scores"]["composite"])
safe_metrics = [m for p in picks for m in p.get("metrics", []) if m["grade"] in ("V", "R", "A")]
```
