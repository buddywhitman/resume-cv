---
type: note
title: "README"
---

# Career knowledge base: the single source of truth for résumé tailoring

Everything a tailoring agent (or you) needs to build a résumé for any role, company, industry
and country. It also works for last-minute interview revision. It covers all ~211 repos the
account can reach, all 47 authored PRs, and all 48 past résumés (489 bullets reconciled).
Rebuilt 2026-10-26.

## Progressive disclosure: read top-down, stop as soon as you have enough

| Layer | File(s) | Size | Read when | Answers |
|---|---|---|---|---|
| **L0 index** | this README | ~1K tokens | always | where everything is; the 8-step recipe below |
| **L0 guardrails** | [`claims/ledger.yaml`](claims/ledger.yaml) | ~6K | **always, before writing a number or date** | canonical titles, dates, metrics; status as risk signals (ship / stretch / risky); overlap answers |
| **L1 lenses** | [`taxonomy/tracks.yaml`](taxonomy/tracks.yaml) · [`company-types.yaml`](taxonomy/company-types.yaml) · [`industries.yaml`](taxonomy/industries.yaml) · [`geographies.yaml`](taxonomy/geographies.yaml) | ~7K total | once per job | what this reader screens for; which entries lead; section order; tone; format |
| **L1 entries** | [`entries.yaml`](entries.yaml) | ~8K | once per job | 41 résumé line items (experience, research, OSS, projects, leadership, credentials) with tags, weights, descriptors, status |
| **L1 skills** | [`taxonomy/skills.yaml`](taxonomy/skills.yaml) | ~3.5K | building the skills line / checking JD coverage | ATS surface forms, honest level, evidence per skill |
| **L1 titles** | [`taxonomy/titles.yaml`](taxonomy/titles.yaml) | ~2K | once per job | JD title → allowed display title per entry (exact-match mirroring inside a truthful envelope); headline pattern |
| **L0 extras** | [`claims/legacy-extra.yaml`](claims/legacy-extra.yaml) + [`sources/legacy-inventory.md`](sources/legacy-inventory.md) | ~5K | pulling an item the main layers don't have | every claim from the 125-résumé corpus, structured with status; the full raw line inventory (2,828 lines) |
| **Harnesses** | [`measurements/`](measurements/README.md) | ~1K | re-running a V-grade benchmark | MPC solve time, Redis oversell stress, strategy-gain simulation, Lighthouse/RUM commands |
| **L1 metrics** | [`claims/derived.yaml`](claims/derived.yaml) | ~7K | choosing the headline number per bullet | ~70 measured/derived metrics (impact, performance, UX, scale, quality, ownership, adoption, business, leadership) with forms, method, grade; `projections` (14 business/ROI/capacity estimates, each with formula, inputs, assumptions, range and a ship-labelled / internal / needs-input status); `ux_fix_list`; what to collect next |
| **L2 bullets** | [`bullets.yaml`](bullets.yaml) | ~17K (filter by entry) | per selected entry | 113 atomic bullets: full + short variants, tracks, claims, status, grade |
| **L2 rules** | [`rules/writing.md`](rules/writing.md) · [`rules/ats.md`](rules/ats.md) | ~2K | writing or editing bullets | grammar, bans, page budget, ATS parsing |
| **L2 knockouts** | [`answers.yaml`](answers.yaml) · [`blockers.md`](blockers.md) | ~3K | application forms; pre-flight check | work auth, availability, GPA, relocation; the 16 blockers and their fixes |
| **L3 dossiers** | [`dossiers/`](dossiers/README.md) (24 files) | 2-8K each | only for the 3-5 selected entries, when writing a new bullet or prepping an interview | architecture, ownership, decisions, problems, metrics, drill Q&A |
| **L4 evidence** | [`catalog.yaml`](catalog.yaml) (repo-level scores and inventory) · [`progression.md`](progression.md) (first → last commit gains, the DCPR benchmark) · [`rankings.md`](rankings.md) · [`market-strategy.md`](market-strategy.md) · [`next-steps.md`](next-steps.md) | large | audits, strategy, "is this claim real?" | raw evidence and analysis |

**Sweep rule:** the layers are for reading order, not for skipping areas. Before tailoring anything for a role, `python jobhunt/kb_sweep.py` scans every file above (ledger, derived, legacy-extra, entries, all bullets, taxonomy, answers, blockers, every dossier, catalog, progression, rankings, market strategy, sources, company files) against the posting and lists what the page is missing. It runs automatically on deep and forced packets (`applications/<id>/kb_sweep.md`).

**Why the layers:** L0-L2 for one job costs about 20K tokens, and it never forces the agent to
read 500KB of dossiers to write one page. Facts live in exactly one place (the ledger); entries
and bullets point to it by id, so a correction propagates everywhere.

## The recipe (per job posting)
1. **Classify the posting:**
   - primary track (+≤2 secondary) from `tracks.yaml` `job_titles`/`must_keywords`;
   - company type from `company-types.yaml`;
   - industry from `industries.yaml`;
   - region from `geographies.yaml`;
   - seniority (intern / new grad / early career).
2. **Pre-flight:** check `blockers.md` for this region and company type (work authorization, GPA
   cutoff, grad date). If a knockout fails, apply anyway only when the posting says sponsorship
   is offered. Answer forms from `answers.yaml`.
3. **Pick entries:** take the track's `lead` + `support` from `entries.yaml`, re-weighted by
   `company_fit` and `industries`. Drop `status: dormant` unless `include_only_for` matches.
   Respect `nameable` and add the `descriptor`.
4. **Pick bullets:** from `bullets.yaml` for those entries, filter `tracks ∋ primary`,
   `status: ship` (or `confirm` items you've cleared), one per `variant_group`. Rank by JD
   keyword overlap using `skills.yaml` `ats` forms.
5. **Numbers, dates and titles:** numbers from the `claims/ledger.yaml` canonical values or
   `claims/derived.yaml` (choose the `forms` variant for the reader); titles from
   `taxonomy/titles.yaml` (mirror the JD title verbatim when the entry allows that function). Run every bullet
   against the ledger `risky_variants` (use knowingly).
6. **Tone and order:** follow `company-types.yaml` `tone`/`cut`, the `tracks.yaml` `sections`
   order, and the `rules/writing.md` page budget. Use `short` variants when space is tight.
7. **Skills line:** the JD's hard skills ∩ `skills.yaml` (level ≥ proficient, with evidence),
   grouped and ordered by the track.
8. **Verify:** the ATS checklist (`rules/ats.md`). The same titles and dates as LinkedIn. Every
   `grade: A` bullet has an interview story (its dossier §drill).

## Tag vocabularies (shared by entries, bullets and catalog)
- **tracks:** 22 canonical ids in `taxonomy/tracks.yaml`, plus `aliases` that roll up.
- **industries:** `taxonomy/industries.yaml` keys.
- **company_fit:** `taxonomy/company-types.yaml` ids.
- **signals:** ownership, production, scale, rigor, research, leadership, customer, speed,
  low_level, ml_depth, honesty, founder, mentoring.
- **grade:** V (verified today) · R (repo-reported) · A (attested by you) · P (projected, label it) · U (unverified: usable as a stretch).
- **status:** ship · ship-labelled · stretch (unverified, use with a defense line) · risky (public evidence contradicts it; usable knowingly) · dormant. Posture: flexible and aggressive (rules/writing.md §3).

## What's open (your input needed)
`claims/ledger.yaml` has **20 `confirm` items**: titles and dates (Fettle, Guaq, DCPR, Council,
MTTN, Symbionic, SolarMobil), MRR, Teachafy hours, Fettle concurrency, uptime and the
recommender, event-portal DAU, the TTFB figure, the firmware LOC and sensor count. Also your
CGPA and availability (`answers.yaml`; phone is settled: forms get `+919003037804`, the résumé prints `+91 90030 37804`). Each one unblocks bullets currently marked
`confirm`.

## Scoring rubric (catalog.yaml)
Composite = 0.25·depth + 0.20·rigor + 0.25·ownership + 0.15·engineering + 0.15·aura (each
1-5). Tiers: S lead every résumé they fit · A strong support · B track-specific · C rarely ·
X eliminated. Current S tier: Employed, OR-DML, Fettle voice agent, DCPR pipeline, HFT
engine, fashion retrieval. Open source is A (S-level targets, unmerged). Full table in
`rankings.md`.

## Privacy
This KB holds personal data and lives only in the private `resume-cv` repo; never copy it to the
public plugins mirror. Never copy secret values into it.
