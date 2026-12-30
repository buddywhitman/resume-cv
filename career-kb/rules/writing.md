---
type: note
title: "writing"
---

# Writing rules: one page that passes the ATS and the 7-second human scan

These rules are for whoever assembles a résumé from this KB. They're about content, not
rendering.

## 1. The two readers
| Reader | Time | Reads | Wins on |
|---|---|---|---|
| ATS + recruiter | ~7 s | titles, company names, dates, the first 3-5 words of each bullet, bold numbers, skills line | exact keyword match to the JD, recognisable names, clear dates, no red flags |
| Hiring engineer | ~60 s | the mechanism, the number and its setup, what *you* owned | specificity, honesty, depth they can probe |

**Every bullet serves both:** start with an action verb + the result (recruiter), then the
mechanism + stack (engineer and ATS).

## 2. Bullet grammar
`Verb + what (+ for whom/at what scale) + how (mechanism, stack) + measured result`
- One number per bullet; two at most. Every number comes from `claims/ledger.yaml` (`canonical`) or
  `claims/derived.yaml` (pick the `forms` variant that fits the reader).
- Titles: build each one per posting with `taxonomy/titles.yaml` (mirror the JD title verbatim inside the
  truthful envelope; riskier to change level, employer or dates).
- Lead with the strongest token: the number for impact-led companies (scale-ups, startups), the
  mechanism for depth-led ones (AI labs, quant, inference infra). See `company-types.yaml` `tone`.
- 1 line ≈ 100-110 characters; 2 lines ≈ 200-220. Risky 3.
- Strong verbs, no repeats within one entry: Built, Designed, Shipped, Cut, Scaled, Replaced,
  Diagnosed, Fixed, Led, Mentored, Contributed, Benchmarked, Published, Co-invented, Deployed, Ran.
- Banned: "responsible for", "helped", "worked on", "various", "cutting-edge", "robust",
  "seamless", "leveraged", "spearheaded", "passionate", "synergy", "production-ready"
  (show it instead), "medical-grade", "enterprise-grade".
- No em dashes (they read as machine-written). Use commas, colons or parentheses.
- No first person. No articles at the start of a bullet.

## 3. Claim strategy: aggressive by default, risk-aware (you, 2026-10-26)
Lead with the strongest version of every claim that the role rewards. Status in the ledger is a risk
signal, not a rule:
1. `ship` and `ship-labelled`: use freely (keep the qualifier on labelled ones).
2. `stretch` (unverified, attested, projected): use it when it lifts the bullet. Prepare the one-line
   defense (how you measured it, or the assumption) before the interview.
3. `risky` (public evidence contradicts it, e.g. a PR page that says "open"): the tailor may still use
   it, but each entry names what a reviewer will find and offers a near-equal true variant
   ("contributed (PR open)" reads almost as strong as "merged"). Pick knowingly.
4. Keep one title, one date range and one number per claim across every version and LinkedIn:
   inconsistency is the thing that most often sinks a process, more than any single stretch.
5. Projections: say "estimated" or "projected" and be able to state the assumption in one sentence.
6. Defaults you chose: CGPA omitted; phone: the résumé header prints +91 90030 37804, and every application form gets +919003037804 (E.164, no
   spaces; "9003037804" where a separate +91 country-code picker exists); describe private-org systems rather than
   naming their repos (protects employer IP; name them if the employer allows).
7. AI assistance: claim the design, the debugging and the measurement; say "AI-assisted" if asked.

## 4. Keyword coverage (ATS)
- Take the JD's hard skills. For each one you have (`skills.yaml`, level ≥ proficient, with
  evidence), make sure it appears **in a bullet**, not only on the skills line. Many ATS ranks
  weight context.
- Write the acronym and the expansion once each when the JD uses either: "Model Predictive Control
  (MPC)", "Kubernetes (K8s)", "Retrieval-Augmented Generation (RAG)".
- Mirror the JD's spelling and casing (Node.js not NodeJS, PostgreSQL vs Postgres).
- Riskier to keyword-stuff with invisible or white text. Modern ATS and recruiters both flag it.
- Skills line: 4-6 grouped rows (Languages · ML/Inference · Backend/Data · Infra · Embedded),
  ordered by the track. Nothing below "proficient" unless the JD asks and an entry backs it.

## 5. Page budget (1 page, new grad)
| Block | Lines |
|---|---|
| Header (name, contact, links, location, grad date) | 2-3 |
| Summary (only where the geography/company expects it) | 0-2 |
| Experience: 3-4 entries × 2-4 bullets | ~22 |
| Projects / Open source: 2-3 × 1-2 | ~6 |
| Publications · Patents · Honours | 3-4 |
| Skills | 4-5 |
| Education | 2 |

Prune order when over budget: dormant entries → `grade A` bullets in weak-fit entries → second
bullets of low-weight entries → coursework → summary.

## 6. Section and entry order
- Default: tracks.yaml `sections`.
- Within Experience: reverse-chronological, except that an entry with weight ≥ 9 for this track
  may lead if dates allow. Prefer not to break chronology for weaker entries.
- Within an entry: the bullet with the best JD overlap first.
- Concurrent roles: at most 3 visible at once (ledger `overlaps`).

## 7. Private-org descriptors
When a name means nothing to the reader, add the `descriptor` from entries.yaml in the subtitle:
"Fettle · seed-stage healthtech (hospital voice AI, 20K+ users)".

## 8. Links
You've chosen not to link GitHub repos. Allowed links: email, phone, LinkedIn, portfolio
(buddywhitman.vercel.app), Employed (jobs.guaqai.me, a live product), DOIs, and the PyPI package
(public). Add PR links only after a merge.
