---
type: note
title: "021 ats routing repair"
---

# 021 - Repairing Broken Targets by Routing Them to the Real ATS

Date: 2026-08-23

## Context

After ADR 015/019, ~1,127 targets sat in `target_health` as `empty`: the scrape ran, the
page loaded, and no jobs came out. Deleting them would have been the easy move and the
wrong one - most are real employers whose careers page we simply cannot parse.

Almost every company careers portal is powered by one of a handful of ATS providers, and
every one of those providers exposes a public JSON API. A target failing as
`playwright_html` against a JS-heavy portal can very often be re-pointed at the real board
and become a reliable API target. That is a repair, not a workaround.

## Two detection routes

**Slug probing** (cheap, no browser): derive candidate slugs from the target id and ask
each ATS API directly.

**Rendered detection** (`--render`): load the careers page in Chromium and watch network
traffic for ATS endpoints. This matters because an earlier attempt at *static* detection
scored **0 hits on 45 targets** and I wrongly concluded the idea wasn't worth pursuing -
modern careers pages load their ATS over XHR or inside an iframe, so the signature is
never in the initial HTML. Rendering finds Greenhouse (Monzo, Darktrace) and BambooHR
(Rightmove) immediately.

## Identity verification is the whole design

The obvious implementation - take the first token of the id and try it - produces
confident, silent, wrong answers. Measured against real boards:

| target | naive slug | what that board actually is |
|---|---|---|
| `atlas-copco` - industrial, ~50k staff | `atlas` | a startup hiring a "Founding Applied AI Engineer" |
| `eon` - German energy utility | `eon` | a space startup |
| `icon-plc` - clinical research org | `icon` | a startup hiring "Founding Sales" |
| `sona-blw` - Indian auto components | `sona` | an unrelated ML startup |

Short generic slugs get claimed by whoever registers first, and nothing downstream would
ever flag the mistake: the jobs would simply appear under the wrong employer's name, with
working apply links, forever. That is data corruption, strictly worse than the empty
target it replaced.

So the rules are:

* Candidate slugs are only the id, the de-hyphenated id, or the id minus a **region or
  legal** suffix (`abb-india` → `abb`, `continental-ag` → `continental`). Never a bare
  first token.
* Where the ATS exposes a company name - Greenhouse's board endpoint, SmartRecruiters'
  `company.name` - it must fuzzy-match the target's name at ≥80.
* Where it does not (Ashby, Lever, Workable), only exact or de-hyphenated slugs are
  accepted, because a suffix-stripped guess cannot be checked.

With verification on, all four false positives above are rejected and the survivors are
provably the right employer: **ServiceNow 539 jobs, WPP 229, Clifford Chance 159,
HighRadius 89**, plus Together AI, Udemy, Supercell, Thought Machine, insitro, LVMH.

## Consequences

- Repair rate is ~10% of broken targets. That sounds low until you notice what it
  converts: ServiceNow alone is 539 roles that were previously unreachable, and every
  repaired target moves from the fragile HTML path to a stable API.
- Repaired targets carry `"repaired_from": "playwright_html"` so the change is auditable
  and reversible as a group.
- The remaining ~90% are genuinely hard: portals behind bot protection, bespoke in-house
  systems, and pages needing interaction (clicking "search" before any jobs render).
  Rendered detection with a stealth profile is the next lever for those, and it is
  deliberately opt-in (`--render`) because it costs a browser launch per target.
- This does **not** replace pruning. `prune_dead_targets.py` removes what cannot exist;
  this rescues what can. Run repair first - a target that can be fixed should never reach
  the pruner.
