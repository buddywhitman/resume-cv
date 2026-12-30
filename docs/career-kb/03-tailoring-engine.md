---
type: note
title: "03 tailoring engine"
---

# 03: Tailoring engine

Reference implementation: `jobhunt/tailor.py`, `jobhunt/kb_sweep.py`, `jobhunt/kb.py`. Input: KB + posting text (+ optional per-role `overrides.yaml`). Output: one-page PDF/HTML/TXT, `report.json`, `kb_sweep.md`.

## Pipeline
1. **Parse the posting** (regex only): title, location, work arrangement, years asked, degree asked, visa/residency sentences, must/nice sections, tech terms (matched against `skills.yaml` surface forms and aliases).
2. **Classify**: primary track (+ up to two secondary) by `tracks.yaml` title patterns and must-keywords; company type; industry; region.
3. **Sweep** (`kb_sweep`): scan every KB area (ledger, derived metrics, entries, all bullets, taxonomy, answers, blockers, dossiers, catalog, company file) against the posting's terms, and list what the page does *not* currently use but could. This is the rule "tailor from the whole KB, never from `bullets.yaml` alone".
4. **Score bullets**: `score = track_weight + keyword_overlap(TF-IDF over JD terms) + entry_weight + recency - redundancy`. Excluded before scoring: status not allowed, grade `U`, `variant_group` already used, concurrent-role overflow, near-duplicate (token Jaccard >= 0.6).
5. **Select** entries by score with section order from the track lens; pin/drop honoured from overrides.
6. **Fit to one page**: render, measure fill ratio, drop the lowest-scoring bullet or switch to `short`, repeat until it fits with fill >= 0.95. Orphan guard: a follow-on bullet never prints without its lead (or uses `standalone`).
7. **Coverage**: share of the posting's terms present on the page *with evidence*. Terms with no evidence are listed under `jd_keywords_without_evidence`: **real gaps, never added to the page**.
8. **Report**: pages, fill, coverage, bullets chosen with why, `context_warnings` (must be empty), gaps, claims used with grades.

## Overrides (human-in-the-loop, still deterministic)
Per role the user (or a helper) writes `overrides.yaml`; the tailor treats it as data. Keys: `headline`, `summary` (<= 45 words), `availability`, `track`, `sections` (order), `pin_entries`, `pin_bullets`, `drop_entries`, `rewrite` (id -> wording, must keep the ledger numbers), `extra_keywords` (only terms already evidenced). Lessons: pin one of two bullets carrying the same number; never put a term in a headline the KB cannot evidence (the owner's draft once wrote "Go-style backends" with no Go in the KB).

## Title mirroring
`titles.yaml` maps a posting title to the entry's allowed display titles. The page may print the closest *allowed* variant, never a promotion. Exact-match mirroring inside a truthful envelope raises ATS match without lying.

## Gap handling
A gap is stated honestly in the report and, if a form asks, in `answers.yaml` ("not yet done"). The tool may suggest the cheapest proof to build (a small PR, a project) but never a bullet that claims it.

## Output hygiene (from `rules/`)
ATS-safe: single column, no tables for content, standard section names, text selectable, `resume.txt` printed as a screener's parser would read it and checked for order and dropped glyphs.
