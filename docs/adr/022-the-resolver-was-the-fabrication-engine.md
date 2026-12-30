---
type: note
title: "022 the resolver was the fabrication engine"
---

# 022 - The Resolver Was the Fabrication Engine

Date: 2026-08-24

## Context

ADR 015 recorded that most of `targets.json` was invented: 4,962 entries of which 3,335
hostnames did not resolve. It attributed this to the bulk generators in
`scraper/generators/`, and the remedy was `prune_dead_targets.py` plus a one-off cleanup
that brought the file to 2,143 verified entries.

That diagnosis was incomplete, and the gap mattered: **`target_resolver.sync_targets()`
runs at the start of every scrape**, scans the vault folders, and writes new entries to
`targets.json`. The generators were a one-time event. The resolver is a standing process.
Every cleanup was being undone by the next scrape.

Measured directly: a scrape started immediately after the 2,143-entry cleanup added 37
targets, taking the file to 2,180. Among them were `new folder`,
`new folder (3)` -> `https://new folder (3).com` (a URL with literal spaces in the host)
and `new folder (4)` -> `https://www.yahoo.com`.

## The four paths

1. **Hard fallback.** `resolve_target()` ended with an unconditional
   `return {... "scrape_url": f"https://{company}.com" ...}`. No request was made. Every
   folder scanned became a target, whatever it was.

2. **Search fallback.** Failing everything else, it took the "first non-generic organic
   domain" from a Yahoo result for `"{company} careers"` - an arbitrary page that nobody
   checked was a careers page, or this company's site, or a site at all.

3. **Careers-domain probe.** It accepted any 200 from `https://{name}.com/careers`. A 200
   is not evidence of identity: `next.com/careers` answers 200 by redirecting to
   `apple.com`, so the target "Next" (the UK retailer) pointed at Apple, and the anchor
   scan duly ingested "iPhone", "Watch" and "Store" as Next's job postings.

4. **ATS probe.** It checked only the HTTP status. SmartRecruiters answers *every* slug
   with `200 {"totalFound":0,"content":[]}`, so it matched every company ever probed. One
   run resolved all 35 unresolved folders to SmartRecruiters, including the typo folders
   `felxport`, `golbalfoundries`, `coackroach-labs` and `biunekkl`.

A fifth was found while verifying the fix, and is the subtlest of them. Once the ATS probe
required a *non-empty* posting list, the search path started returning boards that were
real and populated but belonged to someone else: a search engine silently corrects a
misspelt query, so the folder `felxport` resolved to Greenhouse slug `flexport` -
Flexport's genuine board. A content check cannot catch this. The result is the worst kind
of bad target: live, verified, full of real jobs, and attributed to the wrong employer.

## Decision

**Unverifiable resolves to `None`.** Paths 1 and 2 are deleted outright. The caller
already filtered falsy results, so a company that cannot be placed simply keeps its folder
and is re-resolved on a later run once it has a real board.

**Identity is checked wherever a candidate comes from outside.** `stems_match()` -
containment on the alphanumerics - backs both `host_matches_company()` (path 3) and
`slug_matches_company()` (path 5). Containment rather than fuzzy matching is deliberate:
it accepts the legitimate variants (`abb` for `abb-india`, `soundcloud71` for
`soundcloud`, `infineon-technologies` for `infineon`) while rejecting a transposition,
which is exactly what a typo is. Edit-distance matching would wave every typo through,
since a typo is by definition one edit away.

**Existence is not evidence of a board.** The ATS probe parses the response and requires
a non-empty posting list, mirroring the per-ATS key checks already in
`discover_targets.py`.

**Filesystem debris is not an employer.** The vault is hand-edited on Windows, so
`New folder (3)` exists in it. `JUNK_FOLDER` skips those rather than searching the web for
them.

## Consequences

On the same filesystem, the same run: **35 fabricated targets became 4**, every one
verified real - CERN (65 live roles), CACI (14), and two careers pages served from the
employer's own domain.

The load-bearing consequence is about the *other* tools. `prune_dead_targets.py`,
`repair_targets.py` and `dedupe_by_url.py` were all fighting a process that regenerated
their input. Pruning a fabricated target accomplished nothing while the next scrape
re-created it. Only now that resolution is verify-or-nothing does cleanup stick, and only
now is it worth running the pruner against the production catalogue at all.

## What this cost elsewhere

Two deployment gaps were found while confirming the fix would actually take effect, and
neither would have surfaced from reading the code:

* `target_resolver.py` is imported at `scraper.py`'s top level and was **not in the deploy
  file list**. Deployment is a hot-swap of named files into a running container, so an
  omission does not fail the deploy - it pins that module to whatever the last built image
  holds. The edge node was running a stale copy, so this fix would have changed nothing in
  production.
* `targets.json` was never deployed either, so the 4,962 -> 2,143 cleanup and every
  repaired target had stayed on a laptop while production scraped the old list.

The list had drifted three times by then (`db_schema.py` once crashed a deploy on import,
which was the *visible* failure mode; these two failed invisibly, which is worse). It is
no longer hand-maintained: `tests/test_deploy_manifest.py` walks both entrypoints' imports
through the AST - including the ones inside functions, which a top-of-file grep misses -
and fails if any repo module is absent from `deploy.ps1` or from the `FILES=` line in
`scraper-ci.yml`, or if the two disagree.
