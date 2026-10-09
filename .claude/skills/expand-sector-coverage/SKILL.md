---
name: expand-sector-coverage
description: Use when users in a field, industry or country report few or wrong roles ("sales users get tech jobs", "no nursing roles in the UK", "creative feed is empty"). Measures the gap on production, fixes tagging, finds and verifies new employer boards, backfills, and proves it with persona feeds. Written from the October 2026 healthcare/hospitality/creative/sales pass.
---

# Expand coverage for a sector

The order matters: measure, then fix tagging (cheap, affects every existing row), then add
sources, then backfill, then verify with the same measurement. Every step below is one
that was done and paid off; the "didn't work" notes are as important.

All production reads/writes run inside the **job-scraper-worker** container
(`ssh buddywhitman@192.168.1.200`, `docker exec job-scraper-worker ...`), never the
dashboard. Stage modified modules in `/tmp/<dir>` and `sys.path.insert(0, ...)` them before
`/app`, asserting `module.__file__` points at the staged copy.

## 1. Measure the gap first (read-only)

Three numbers decide what kind of fix it is:

1. **Pool per (leaf category x country)** - counts of active jobs whose `category_path`
   is under the leaf and whose `location_scope`/`location_scopes` contains the country.
   The October pass: US healthcare was fine (9k nurses), UK nursing 17, India hotel ops 23.
   A thin cell is a *sources* problem; a thick cell that users still don't see is a
   *ranking or tagging* problem.
2. **Misfiled titles** - titles matching a sector regex whose `category_path` root is
   something else, with 25 random examples per root. This found "Lead Server" under
   dentistry (benefits boilerplate), "Mobile Associate - Retail Sales" under mobile
   engineering, "Assistant Director, Sales" under film.
3. **Persona feeds** - `build_feed_relaxed` for synthetic profiles (category + city +
   country + work auth) per sector and market: total, `exact_total`, and the root of the
   top 20. Also run every *real* onboarded profile in the sector. A real profile with
   `fields` but no `categories` (older onboarding) was the cause of "sales users get tech
   jobs": no category meant no field to rank by.

## 2. Fix tagging (taxonomy.py)

- The classifier takes the **top-level field from the title** (role-noun phrases outweigh
  subject words) and only refines within it from the description. Keep it that way: a
  description mentions everything a job touches.
- Add vocabulary to `_SECTOR_KEYWORDS` (or the tree itself for new nodes). Multi-word
  phrases only for words that are ordinary English elsewhere ("server", "host", "gp",
  "bank", "colorist", "assistant director"). Never a bare word that means something else
  in another field ("GP" is a general partner in finance).
- Measure **churn before shipping**: classify a 40k random sample with the old and new
  taxonomy and print root moves with examples. Every big move should read as correct.
  Anything that reads wrong (e.g. "AI Architect" -> design) is a rule that is too loose.
- New nodes appear in onboarding and the filter pane automatically (`/api/taxonomy`).
  Broad legacy labels map through `taxonomy.FIELD_LABEL_CATEGORIES`.
- Pin the fixes in `tests/test_sector_classification.py` (sector titles + engineering
  titles that must not move).

## 3. Find new sources

What worked, best yield first:

1. **Official multi-employer public feeds** for a whole sector/country. NHS Jobs
   (`jobs.nhs.uk/api/v1/search_xml`, no key) added ~12,500 UK roles in one reader. Look
   for government/health-system/union boards with an XML/JSON feed before anything else.
   Check: stable paging (try a `sort` param and fetch the same page twice), the page-size
   ceiling, per-page retry, and whether the global `MAX_JOBS_PER_TARGET` would truncate it.
2. **Render detection of careers pages**: put candidate employers in
   `scraper/scripts/coverage/sector_candidates.json`, then
   `python scripts/coverage/sector_expand.py prepare sector_candidates.json out.json`,
   copy `out.json` as `targets.json` into a sandbox copy of `/app` in the worker and run
   `repair_targets.py --method playwright_html --render --apply` there (it loads each page
   in Chromium and verifies the ATS it calls). Then
   `sector_expand.py merge <sandbox targets.json>` appends only verified boards.
   ~10% of large-employer careers pages resolved (22 of 212); big wins were Workday and
   SmartRecruiters tenants (Minor Hotels 2,000, Domino's, Wynn, MSK, NYT).
3. **Darwinbox for Indian employers** - probe the JSON API
   (`/ms/candidateapi/job/alljobs?companyId=main`), never the HTML: every subdomain answers
   200. ITC Hotels was there (140 roles).
4. **Name probe** (`probe_employer_boards.py --names <ids>`) - pass ids, not display
   names. Accept only hits on a host or tenant that carries the employer's name (Workday
   tenant, `careers.<name>.com`); short slugs on Ashby/SmartRecruiters often belong to a
   different company with the same word.

5. **Vendor job searches that name the board.** Workable's directory filters by country
   (`discover_ats_tenants.py --vendor workable --location India`: 3,760 Indian postings,
   306 employers). SmartRecruiters' public search (`jobs.smartrecruiters.com/sr-jobs/search`)
   cannot page or filter by country, but its keyword matches locations and every posting
   carries `company.identifier`, which is the board slug:
   `scripts/coverage/smartrecruiters_country.py in out.json` queries role x city keywords.
   Run vendor passes one at a time: the name probe also hits Workable and SmartRecruiters
   from the same IP, and running them together got the Workable proof throttled to zero.
   Workable's `apply.workable.com` block outlives a run by hours (still 429 alone at
   16s/request); give it a day before retrying. SmartRecruiters keeps abandoned boards
   answering with years-old postings (VMware 2015, Hortonworks 2018), so a board counts
   only if it has postings released in the last 180 days (`live_roles`). Sector-title
   keywords (staff nurse, area sales manager, VFX...) found 174 more boards after the
   broad words saturated at 100 results per query.

6. **Employers' own careers pages, and the job systems behind them.**
   `scripts/coverage/careers_page_probe.py cand.json out.json` starts from a careers page or
   homepage, follows the employer's own Careers link, reads JobPosting markup and role-named
   job links, and records every JSON job feed the page loads. Aggregating those feed hosts
   across a few hundred employers is how unread Indian systems were found: Kula (Acko),
   PeopleStrong (Max Healthcare), Zwayam (cult.fit, Hinduja, Motherhood, Nova IVF), Keka
   (Inc42, Anarock), Recruitee (Framestore), plus ZingHR, Zoho Recruit and Zappyhire not yet
   read. Bespoke JSON feeds (Sahyadri Hospitals) need no code: `scrape_method: json_feed`.
   Treat probe `ok` as a lead, not a target: ~1 in 3 were nav text ("View openings", a
   leadership page). Every new target gets `scraper.py --dry-run --target <id>` first.
7. **Vendor-wide name discovery** where a vendor answers unknown tenants distinctly:
   `scripts/coverage/india_ats_tenants.py` (Keka: "Invalid Tenant" page vs portal JSON
   naming the org, kept only if the name matches; PeopleStrong: `response: null` vs
   `totalRecords`). Strip only legal suffixes from names: dropping "hospitals" makes Apollo
   Hospitals and Apollo Tyres the same slug.

Aggregators: LinkedIn and Naukri are enabled under a B2B agreement whose condition is at
least 8 hours between scraping attempts. Targets carry `min_interval_hours: 8`,
`rate_window` and `access_basis`; `claim_source_window` enforces it in every run, including
dry runs and `--target`. A development page load counts as an attempt: record it in
`source_windows` first. Naukri is read from the JSON its own search pages receive (never
the API directly; it needs a per-request page token). Reddit, Indeed, Foundit, Shine and
Apna stay off: no agreement. India's National Career Service (ncs.gov.in) encrypts its
search request bodies in the browser, an access barrier, so it is not a source.
MyGreenhouse's cross-employer search needs a login.

What didn't: most hospital and Indian employer careers pages are bespoke JS sites (Apollo,
Fortis, Kaiser, Mayo) that no render pass places; look for a sector feed instead. Workday
tenants on `wd102`+ were missed until the datacentre lists included them.

Redirect rejections (`landed on <other domain>`) are often the employer's own domain
(lseg.com, home.sandvik), the Workday board itself (myworkdayjobs.com), or a rename
(Viacom18 -> JioStar). Check each, then re-run just those ids with
`repair_targets.py --ids-file ids.txt --render --allow-redirected --apply`; add renames under
the current name.

Work arrangement is tagged from title/location broadly but from descriptions only by
phrases about the job (`hierarchical_tagger.classify_work_arrangement`). Clinical and
hospitality roles are where loose description words did the most damage.

## 4. Ship, then backfill

- Ship via a branch + PR (see `ship-and-verify`); merge to `main` deploys.
- `targets.json`: append only, never `json.dump` the whole file (memory:
  targets-json-edit-traps).
- Backfill tags: `retag_jobs.py --categories --recategorize` (dry run first, prints moves;
  `--apply` writes `undo/categories_undo_<stamp>.json` with previous paths).
- New targets are picked up by the next 8-hourly scrape in job-scraper-worker; don't
  restart the worker.

## 5. Verify with the same measurement

Re-run the pool table and persona feeds after the next scrape. The win condition is the
thin cells filling and persona top-20s staying in the right root, not a bigger total.
Then add the sector to `SECTOR_PERSONAS` in `tests/test_persona_feeds_e2e.py` (minimum
~40% of the measured exact count) and run
`TEST_BASE_URL=https://jobs.guaqai.me python -m unittest tests.test_persona_feeds_e2e.SectorPersonaFeeds`.

Measure feed latency only while nothing else heavy runs: an ingest loop on top of the
8-hourly scrape pushed cold feeds past Cloudflare's 100s limit (524), against 3-4s normally.
Darwinbox's API blocks by client fingerprint/WAF intermittently (curl always 403); its
existing targets fall back to Playwright. Don't burst-probe it from the edge network.
