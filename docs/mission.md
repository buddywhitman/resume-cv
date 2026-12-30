---
type: note
title: "mission"
---

> Part of scraper/ architecture. Index: [CLAUDE.md](../CLAUDE.md).

# The platform's actual mission - read this before "improve coverage" work

**The goal is completeness with accuracy, not volume.** Every person who could plausibly
be job-hunting - any domain, any seniority, any geography, any visa situation - should be
able to find every live role they are actually eligible for, and only roles they are
actually eligible for. Two failure directions are equally real and equally worth fixing:
missing a role someone qualifies for, and showing a role they don't. A bigger number in
`/api/admin/observability` is not the win condition on its own; a bigger number of
*correctly tagged, currently-live, ingested-from-a-real-ATS* roles is. Fabricated
metadata, a mis-resolved employer, or a stale posting counted as fresh are all worse than
not having the row at all, because they cost the user's trust rather than their time.

**How this actually gets bigger over time - four real, running mechanisms, not one:**
0. **More employers, without a seed** (`discover_ats_tenants.py`): an ATS vendor publishes
   a directory of *all* its tenants so Google can index its customers' jobs, and that
   directory is a complete employer list we can read directly. This exists because
   mechanism 1 below is **seed-bound** - it can only reach an employer whose board is
   already linked from a posting we ingested, so an entire vendor none of our sources link
   to is invisible to it for ever. Measured early on (an older measurement, not the current index size): `applytojob.com` (JazzHR) appeared in **0** of
   386,014 live rows while JazzHR's own directory listed **7,600 tenants and ~115,000 open
   roles**. Being listed is not sufficient - every candidate is fetched, must not be a
   lapsed tenant, and must return real roles before an entry is written (91% did on the
   first measured batch; 34 lapsed tenants were correctly refused). Note this is still not
   web crawling: it reads one file the vendor publishes for exactly this purpose, then
   verifies each board independently.
   HiringThing is the same mechanism against the hardest-to-guess vendor shape: it is
   white-labelled, so an employer's board lives on the *reseller's* domain
   (`weldwerks.opendoor-ats.com`): the 4,575 employers configured from it are spread over
   **55 registrable domains**, and only 246 of them sit on hiringthing.com itself
   (prismhr-hire.com alone carries 1,463). There is no domain to append a name to,
   which is the useful part - the host can only be read off the vendor's own sitemap, so
   the slug-guessing failure mode is structurally unavailable rather than merely resisted.
   The employers it reaches are also exactly the ones nothing else here sees: single-site
   restaurants, car dealerships, home-care agencies, plant nurseries.
1. **More employers, from what we already have**: `discover_targets.py` reads ATS URLs out
   of postings already
   ingested (every scrape that finds a new board is a lead for the next one),
   `repair_targets.py` re-detects an employer that migrated ATS, and `verify_targets.py`
   removes only what's provably gone. Since 2026-12-08 `discover_site_boards.py` also reads an
   employer's own homepage and careers pages for the ATS link it carries, and `niche_ats.py` /
   `custom_site.py` read vendors and career sites with no big-ATS API. None of these guess - every addition is verified to
   answer its own API and return live roles first (ADR 015/019/022's whole point).
2. **Better tagging**: `hierarchical_tagger.py`/`sector_adapters.py`/`taxonomy.py` decide
   domain, seniority, category, and eligibility signals from title+description text -
   *deterministic pattern matching, not an LLM* (cheap enough to run at ingest on every
   row, and its failure modes are auditable and fixable in a diff, unlike a model's).
   `skill_syncer.py` promotes real user-typed skills the dictionary didn't know into
   `dynamic_skills.json`, so unusual or emerging terms stop being dead weight in a résumé
   match. `inference.py` fills the silence on signals employers rarely state outright
   (visa sponsorship above all) with a stated confidence, never presented as a fact.
3. **Fixing what's already wrong**: `target_health` + `classify_health_status` catch a
   source that goes quiet or drifts (`degraded`) before a user ever files a complaint
   about it, and every repair this file documents (India's IT majors, the ~30 degraded
   targets, the ADR-015 hostname guesses) came from reading that signal, not from a bug
   report. **This is expected, ongoing work, not a one-time cleanup** - the correct
   response to "not enough roles for X" is always to check `target_health` /
   `/api/admin/diagnose-feed` for what's actually broken for that domain, the same way
   the sessions that produced ADR 015/019/022/024 did, rather than assuming employers are
   simply absent.

**None of this is an LLM crawling "the whole internet" autonomously**, and it should not
be sold or described that way. It is closer to a large, disciplined, continuously-run
verification pipeline: a fixed catalogue of known employer boards (15,078 in
`target_health` on 2026-12-09, 14,129 of them with a live posting; what each number counts is in
[ingestion.md](ingestion.md)), each on a
specific ATS integration, a `custom_site` reader or Playwright, re-scraped at least daily when reachable (8-hourly scrape, see ingestion.md), with automated discovery
adding *candidates* that are only kept once they are independently proven live. If asked
to make it "search all of Google/the web for jobs" or similar - that is a different,
much lower-precision product (an aggregator, not an index), and should be flagged as a
material change in what the platform promises, not implemented quietly under the same
"index every job" claim.

**Niche and non-tech profiles are a first-class target, not an afterthought.** Hardware
(RTL/verification/DFT/physical-design, not just "C++"), legal, medical, mechanical/heavy-
industrial, hospitality, and every other vertical taxonomy.py names deserve the same
granular skills, categories and target coverage tech roles already have - a gap here
(as opposed to a gap from an actually-nonexistent employer or role) is a bug in this
platform's own scope, to be closed the same way the tech-side gaps already have been.
