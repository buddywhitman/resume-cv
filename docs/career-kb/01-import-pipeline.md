---
type: note
title: "01 import pipeline"
---

# 01: Fresh, deterministic import

Goal: from zero, build a usable career-kb in minutes with no model calls. Each source is a **reader** that emits `Observation` records; a deterministic **reconciler** merges them into entries, bullets and claims. Readers never write the KB directly.

```
Observation = {source, source_ref, kind, text, fields{}, dates, url, fetched_at, hash}
```
`source_ref` is a stable pointer (repo+path+commit, file+page+line, ORCID put-code, LinkedIn CSV row). Every KB claim keeps the list of observations that support it.

## Readers
| Source | Input | What it yields | Notes |
|---|---|---|---|
| GitHub | username (public API; optional token for private repos the user owns) | repos (language mix, topics, stars, forks, created/pushed, README), authored PRs to other repos (title, repo, state, merged_at, additions/deletions), release/tag list, org membership | Grade `R` (repo-reported) for counts; `V` only for numbers the importer re-computes itself (commit counts via `git log`, package download counts from the registry API) |
| Résumé file | PDF, DOCX, TeX, Google Doc link | section split by heading dictionary (Experience, Education, Projects, Publications, Skills, Awards), bullets, dates, degree lines | Reuse `resume_parser.extract_text`; TeX parsed from `\resumeSubheading`-style macros as well as plain text. Numbers found here are grade `A` (attested) until a second source confirms them |
| LinkedIn export | the data-export ZIP the user downloads (Profile, Positions, Education, Skills, Certifications, Projects CSVs) | canonical titles, employers and dates | Never scrape LinkedIn. The export is the user's own data. Mark as `profile_authority` for titles/dates/employers (it did exactly that in the owner's ledger) |
| ORCID | ORCID iD (public API v3) | works (title, year, DOI, type, venue), employments, educations | Dedupe against Crossref by DOI (public API) for venue and author order. Status of a work is whatever the registry says: "under review" is not a publication |

## Reconciliation rules (all deterministic)
1. **Employer/title/date authority order**: LinkedIn export > résumé file > GitHub org/bio. A conflict is recorded, not silently resolved: it becomes an `open_question` the user answers once.
2. **Entity matching**: normalise names (casefold, strip punctuation and legal suffixes, alias table), then match on token-set Jaccard >= 0.8 plus date overlap. Never merge on name alone when date ranges are disjoint.
3. **Bullets**: each résumé bullet becomes a bullet record verbatim (`text`), with a derived `short` (first clause, <= 110 chars, number first if there is one). No rewriting. Splitting is on sentence boundaries and `;`.
4. **Claims**: numbers are lifted with a regex set (`\d[\d,.]*\s?(%|x|k|m|ms|s|users|downloads|stars|…)`), each tagged with the bullet, unit, and the nearest noun phrase. Same number+unit+noun on two sources raises the grade (`A` -> `R`); a mismatch raises a **conflict** for the owner (this is the "25TB / 50TB / 250TB" failure from the owner's ledger).
5. **Skills**: dictionary match against `taxonomy/skills.yaml` (ATS surface forms, aliases). Evidence per skill = the bullets, repos (language bytes), and certifications that mention it. A skill with no evidence is not listed.
6. **Open source**: a merged PR to someone else's repo becomes an entry of type `oss` with `status: ship-labelled` only if the PR state is `merged`; `open` becomes "PR open"; closed-unmerged is dropped. (The owner's KB learned this the hard way: see 06.)
7. **Publications**: from ORCID/Crossref; status vocabulary fixed to `published | accepted | preprint | under-review`. `under-review` never prints a venue.

## Output of an import
A KB directory (02) plus `import-report.md`: what was found per source, conflicts to resolve, claims with no second source, bullets with no number (candidates for the user to quantify), and sections the résumé file had that no reader could place. The report is the user's to-do list; nothing is guessed to close it.

## Re-import
Idempotent by `hash`. A re-run adds new observations, never deletes user edits: user-authored fields carry `edited_by: user` and win over any reader. Removed upstream items become `stale: true` and drop out of tailoring until the user confirms.

## Privacy
Tokens are used in memory and never stored in the KB. The KB is the user's file set; hosted storage is per-user, encrypted at rest, deletable in one call. The importer fetches only the identifiers the user supplies. See 07.
