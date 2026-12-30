---
type: note
title: "010 feed integrity junk listings and domain coverage"
---

# 010 - Feed Integrity: Junk Listings, Domain Coverage, and Broken Apply Links

Date: 2026-08-22

## Context

An audit of what users actually see in the feed - run against all ~111k live production
rows rather than a test fixture - found the feed was mostly not job listings, and that
the majority of the real listings were unreachable. Five distinct defects, all
user-visible, all live in production:

1. **65.7% of the feed was not a job.** "Overview", "Luxembourg", "Neck Creams",
   "1-800-MY-APPLE", "Follow us on X, formerly Twitter", "ORA 16,11€ -0,22%",
   "Skip to main content" were all being served as job listings.
2. **~19,500 real listings across 9 domains were reachable by nobody.** Every non-tech
   domain filter returned exactly zero.
3. **~1,000 real postings were stored as raw HTML** - company name and apply URL both
   literally `<a href="..."><strong>Google</strong></a>`.
4. **Every Workday apply link 404'd**, because the URL was built against the wrong root.
5. **Six of ten domains were mislabelled "Software"** in the UI.

## Decisions

### 1. Two-tier title validation (`scraper.py`)

The old `is_probably_a_job_title` was an exact-match blocklist of ~40 strings. A
blocklist cannot enumerate open-ended junk - a company careers page yields product
names, press releases, cookie banners and stock tickers, and each new target invents
new ones. Replaced with a positive signal, tiered by how trustworthy the source is:

* **URL is on an ATS's own host** (`greenhouse.io`, `lever.co`, `myworkdayjobs.com`,
  `smartrecruiters.com`, …): the row is a real posting by construction. Only the
  explicit boilerplate blocklist applies.
* **Anything else** (a generic company page scraped with `playwright_html`): the title
  must positively name a role.

The tiering is not incidental - it is what makes the check safe. Requiring an English
role noun everywhere rejected **~7% of rows from structured ATS APIs, almost all of them
non-English** (Korean, Japanese, Portuguese, German postings that real ATSs returned).
Deleting those would have been a worse bug than the one being fixed. Non-English role
nouns are also included for the languages present in the corpus, so a German or
Brazilian careers page still works in the untrusted tier.

Measured on the full production corpus: drops 62.7% of rows, while dropping only
**335 of 22,152 ATS-hosted rows - every one of which was verified genuine nav text**
("Learn More", "Apply now", "Vacancies").

### 2. Titles are cleaned before they are judged (`clean_job_title`)

Card-innerText scrapes mash fields together on one line: `"Chief Architect  Location:
Bengaluru, Karnataka, India  1 day ago"`. `__post_init__` previously only took the first
*line*, which does nothing here. Now strips leading dates, `Location:`/`Office:`/`Salary:`
markers, and trailing `"N days ago"` / `"· 8/6/2026"` / `"Posted …"`.

The run-of-spaces split is guarded on the first segment containing a role noun,
otherwise `"New College Grad   - HBM Analog Verification Engineer"` loses the half that
says what the job is. Only ever shortens, never below 3 chars.

**Order matters: clean first, then validate.** `purge_junk_listings.py` originally
classified the raw title and cleaned afterwards, which let `'“ … 2 days ago'` pass
validation and then clean down to a bare `'“'` sitting in the feed as a job. The scraper
already had the right order (clean in `__post_init__`, validate at the ingest choke
point); the purge script now matches it.

### 3. Domain/role filters pushed into SQL, before the row limit (`dashboard.py`)

`build_scored_jobs()` ran `ORDER BY scraped_at DESC LIMIT 1500` and *then* filtered by
domain in Python. With ~110k active rows and recent scrapes dominated by tech targets,
the newest 1500 were all tech - so every other domain filter matched nothing in the
window and returned zero, despite business having 8,986 rows, finance 2,872, operations
1,998, and so on.

Domain and role type are real columns, so they now go in the `WHERE` clause and the row
budget gets spent on rows that can actually match. `location_scope` stays in Python - it
is derived from free-text location at read time and has no column to filter on.

Additionally, when no explicit domain filter is given, the user's **onboarding field
preferences** are pushed into SQL. Without this a finance-focused user's 1500-row budget
was still spent on whatever was scraped most recently, i.e. tech.

The response cache key had to grow to include the filters - it keys the scored list, and
that list is now filter-dependent.

### 4. Complete domain → field map (`dashboard.py`)

`DOMAIN_FIELD_MAP` covered 4 of the 10 domains the classifiers emit. The other six
(`operations`, `design_media`, `law_policy`, `hardware_engineering`, `hr_people`,
`life_sciences`) hit the `"Software"` default - so a compliance role, a nurse posting and
an HR generalist all displayed as "Software" and matched the Software filter.

The map is now complete, and the UI's chip vocabulary is **derived from it**
(`UI_FIELD_LABELS`) and served from `/api/domains`, which the frontend fetches on load.
The template's hardcoded `FIELDS` array is only a seed/fallback now. A hardcoded list
that omits a domain makes every job in that domain unreachable by filtering, which is
exactly how this failed.

### 5. Source-level parser fixes

* **speedyapply** - upstream switched its Markdown tables from `[text](url)` links to
  HTML anchors. The parser only understood the Markdown form, so every cell fell through
  to the raw-text branch and ~1,000 real postings landed in Postgres with
  `<a href="…"><strong>Google</strong></a>` as both company name and apply URL. Now
  parses both forms.
* **Workday** - `externalPath` ("/job/New-York/BDC-Finance-Associate_49973") is relative
  to the *career-site* root, not the host, but the base was computed as everything before
  `/wday/cxs/`. Verified live: the produced URL 404s and the correct one 200s. The
  `<site>` segment from the CXS path is now carried through, with a safe fallback for
  configs that don't use a CXS URL.

### 6. Retro-cleanup, soft and reversible (`purge_junk_listings.py`)

The scraper's quality gate only runs at insert time, so fixes never reach rows already
stored, and `purge_stale_target_listings` only ages out rows a target *stops* returning -
a careers page that still links "Neck Creams" keeps re-serving it. This script applies
the current gate to existing rows.

Soft-deletes (`is_active = FALSE`, the mechanism already used for stale rows) rather than
`DELETE`, and writes every affected id to a JSON undo file. Dry-run is the default.

Applied to production: **73,548 rows deactivated, 4,409 titles cleaned, 37,669 real
listings remain**, and a re-run converges at 0 - the gate is now idempotent against its
own output. Undo files are on the edge node at
`~/guaq-ai/employed/scraper/purge_undo_*.json` (`~/job-alerts/scraper/` before 2026-11-05); `--restore FILE` reverses a run.

## Consequences

- The catalogue is now ~37.7k listings rather than a nominal 111k. The difference was
  never real inventory. Every domain retains meaningful volume (tech 23.7k, business
  8.1k, finance 1.7k, operations 1.4k, consulting 822, design_media 658,
  hardware_engineering 651, law_policy 527, hr_people 274, life_sciences 174).
- `tests/test_feed_integrity_e2e.py` is the standing guard for all of this, and runs in
  CI. It takes `TEST_BASE_URL`, so the same suite audits production:
  `TEST_BASE_URL=https://jobs.guaqai.me python -m unittest tests.test_feed_integrity_e2e`.
  Coverage assertions use the DB as ground truth when it's reachable and fall back to a
  weaker form when auditing a remote deployment, so it is meaningful against both CI's
  handful of seeded rows and the full production dataset.
- Assertions in that suite deliberately do **not** duplicate `DOMAIN_FIELD_MAP`; they
  assert the invariant (one domain yields one field label) instead. A hardcoded copy in a
  test just goes stale - it did, within this same change.
- **Still open: ~10% of apply links are dead (404).** A sample of 60 live production
  links returned 47×200, 6×404, 5×403 (bot-blocking, fine for real users), 2 network
  errors. Half the 404s were the Workday bug, now fixed; the rest are genuinely-closed
  roles. Nothing currently detects a posting that goes dead between scrapes - a periodic
  liveness sweep that flags `is_active = FALSE` on repeated 404s is the obvious next step,
  and is deliberately not part of the ingest path (it needs its own budget and backoff).
