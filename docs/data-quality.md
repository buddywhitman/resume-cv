> Part of scraper/ architecture. Index: [CLAUDE.md](../CLAUDE.md) · pipeline overview: [docs/ARCHITECTURE.md](ARCHITECTURE.md).

# Data quality
`scraper.py`'s `JobPosting.__post_init__` and its main scrape loop are the single choke point every scrape
source (all ATS classes, `playwright_html`, Reddit, RSS aggregators) funnels through before a row reaches
Postgres - fix scraped-data-quality bugs there once rather than per-source:
- `clean_job_title()` strips the location/company/date/salary text `playwright_html` targets mash into the
  title (first line only, plus leading ISO dates, `Location:`/`Office:`/`Salary:` markers, trailing
  `"N days ago"` / `"· 8/6/2026"` / `"Posted …"`). Its run-of-spaces split is guarded on the first segment
  containing a role noun - otherwise `"New College Grad   - HBM Analog Verification Engineer"` loses the half
  that names the job. Only ever shortens, never below 3 chars.
- Jobs whose `url` isn't a real, specific job link are dropped (`is_valid_job_url`) - rejects missing/empty
  urls, JS-handler placeholder anchors (`javascript:;`, `#`) from targets that bind "Apply" to a JS handler
  instead of a real `href`, and bare landing-page links (site root, `/careers`, `/jobs`, ...) some targets
  return for every posting instead of a per-role URL.
- `is_probably_a_job_title(title, url)` is **two-tier, and the tiering is load-bearing** (see ADR 010). A row
  on an ATS's own host (`_ATS_HOST_RE`: greenhouse/lever/workday/smartrecruiters/…) is a real posting by
  construction and only has to clear the boilerplate blocklist. So is a row whose **reader** took it from a job
  system's records, whatever the host (`reads_records(scrape_method)`, every reader but `LINK_READERS`): on
  2 January 2027 the host test alone was refusing 501 of 3,415 openings (15%) on 18 such boards, 170 of 320 at
  Maruti Suzuki and 29 of 73 at Outokumpu, plus "Front of House Team Member", "Painter" and "Deputy Sheriff" on
  small-business and government boards; all 421 titles were real openings. When such a read fails and falls back to
  the careers page, its rows are judged as links. Anything else was scraped off a generic company page and must positively name a role (`_ROLE_NOUN_RE` / `_CJK_ROLE_RE`). Do **not** apply the
  role-noun bar to ATS rows "for consistency" - it's English-biased and rejected ~7% of structured-API rows,
  almost all of them legitimate Korean/Japanese/Portuguese/German postings. The old version was an exact-match
  blocklist only, which is why 65.7% of the live feed was things like "Overview", "Neck Creams" and
  "1-800-MY-APPLE". Non-English role nouns are in the regex too, so the untrusted tier still works for a
  German or Brazilian careers page.
- **Order matters: clean, then validate.** `__post_init__` calls `clean_job_title` at construction, long
  before the ingest choke point calls `is_probably_a_job_title` - so validation always judges the value that
  will actually be stored. Validating the raw title instead lets `'“ … 2 days ago'` pass and then clean down
  to a bare `'“'` shown as a job (this exact bug happened in `purge_junk_listings.py`, which now matches the
  scraper's order).
- These run at insert time only, so they don't reach rows already in Postgres, and `purge_stale_target_listings`
  only ages out rows a target *stops* returning - a careers page that still links "Neck Creams" keeps
  re-serving it. **`purge_junk_listings.py` retro-applies the gate** to existing rows: soft-deletes
  (`is_active = FALSE`, same mechanism as stale rows), dry-run by default, `--apply` to write, and every run
  writes a `purge_undo_*.json` that `--restore FILE` reverses. Re-running converges at 0.

`dashboard.py`'s `/api/jobs` response intentionally ships **only** fields that are actually scraped or reliably
derived from scraped text (title/location/company/domain classification). It used to also fabricate a `pay`
estimate (a hardcoded lookup table keyed on title keywords - not real salary data), a `cgpa` cutoff (hardcoded
to 8.5 for two companies, 0 for everyone else), a static per-job "requirements checklist" (`need`/`has`,
identical for every job), a `closing` "closing soon" flag (based on scrape age, not a real deadline), and a
`city` fallback of `"Bangalore"` for jobs with no scraped location. All of that got cut - don't add fabricated
per-job metadata back; if a field can't be reliably scraped, leave it out rather than guessing. (The user's
*own* profile pay/CGPA preference, entered during onboarding, is real and unrelated - that's still there.)

- **The UI must send its filter chips to the server.** The chips used to filter client-side over the
  already-fetched newest-1500 - ADR 010's starvation bug reintroduced one layer up. Measured: design_media
  3,276 rows in the DB but 20 in that window, law_policy 3,330 -> 5, hardware_engineering 4,964 -> 8,
  india 16,950 -> 27, cn 3,893 -> 0. `/api/jobs` takes `fields`/`domains`/`role_types`/`location_scopes`/
  `cities` as comma lists, all applied in SQL before the LIMIT and all part of the response-cache key.
  The refetch is debounced (250ms) with a sequence guard, and **silent** - it keeps the current list on
  screen instead of blanking, so the client-side pass still gives instant narrowing while the round trip
  only widens the pool.
- **City filtering is substring + synonyms, never equality.** `location` is free scraped text, so
  `f.city.indexOf(j.city)` matched almost nothing: "Bangalore" equals 613 rows but is a substring of 4,510,
  and another 3,050 are spelled "Bengaluru". `CITY_SYNONYMS` in `dashboard.py` is authoritative and mirrored
  as `CITY_ALIASES` in the template for the in-flight view.
- **`location_scope` had no UI at all** despite being a stored, SQL-filterable column - geography was only
  reachable through the broken City chips. The Location group's options come from `/api/domains` and only
  include scopes with >=25 live jobs, so no chip can return zero. "European Union" expands to member scopes
  via `LOCATION_GROUPS`.
- **Don't generalise the country-named-town rule in `classify_market_location_scope`.** Tried and reverted:
  "any country name before any US state token is a city" changed 646 live rows and most were regressions -
  328 Indian offices became US because the address carried a floor number (`FL 7` reads as Florida),
  `USA - New York - Malta` became Malta, `US, New Mexico, Albuquerque` became Mexico (suffix widening emits
  `mexico` from `new mexico`), `Brazil, PA, Juruti` became US (Pará shares an abbreviation with
  Pennsylvania). The shipped rule is an explicit `US_TOWNS_NAMED_AFTER_COUNTRIES` set, consulted only when
  the immediately following **segment** is a US state. Check adjacency against the pre-widening segment list,
  not `toks` - the widened suffixes are appended at the end, which made `Tijuana, Baja California, Mexico`
  read `california` as the token after `mexico`.

- **The tagger reads the WHOLE job description, and the scraper fetches one when the source doesn't
  provide it.** Nearly every eligibility signal - sponsorship, clearance, degree, real YOE, skills - is
  stated in the description, not the title. Only 12 of 30 scrapers passed a description; Workday alone is
  43% of the index and its list endpoint returns just title/location/path, so those rows could only ever be
  tagged from a title. `scraper.py`'s `backfill_descriptions()` fetches the posting for rows that arrive
  without one (Workday via its CXS detail endpoint - one request, clean JSON, no HTML parsing; otherwise the
  posting's own page). Measured on a live Workday target: education known 0/25 -> 13/25, tech_stack 0 -> 8,
  work mode 3 -> 19, and `yoe_min` became *parsed* values (0,2,5,7,10,18) instead of the three the seniority
  proxy could emit.
- **Never cap the description scan.** A cap silently decides which of a user's filters can work, and it
  always chooses wrongly for signals stated as closing boilerplate (sponsorship, clearance, EEO terms) - a
  `[:8000]` head-only cap is why `visa_supported` was NULL on 186,236 of 186,250 rows. It is affordable
  because the cost was never the text length, it was one pattern group: **`PRIMARY_DOMAINS` is 170-210ms of
  a ~250ms total** and the domain is decided by the title anyway (title hit = 10 points, description hit =
  1), so domain matching reads only `DOMAIN_SCAN_CHARS` of the description while every full-text regex sits
  behind a `_has_any()` substring pre-filter (0.16ms for six checks vs 8ms+ for the regexes). Measured on a
  38KB posting: 353ms -> 43ms with strictly more signal. `test_description_extraction` pins the budget.
- **The description fetch is bounded to postings not already in Postgres.** A known posting keeps the tags
  it was ingested with, so steady-state cost is proportional to new listings rather than catalogue size -
  re-fetching everything every 8h would be six figures of requests to learn nothing. Rows stored before this
  existed are handled out-of-band by `python backfill_descriptions.py --apply` (resumable, `--limit`,
  `--method`, dry-run by default). Descriptions are never stored, only the signals derived from them.
- **`tech_stack` is `text[]`, `certifications` is `jsonb`.** Passing `Json()` for tech_stack fails with
  *malformed array literal*; a bare list adapts to the array. Both `retag_jobs.py` and
  `backfill_descriptions.py` document this because it has now bitten twice.
- **Don't write to Postgres from inside `asyncio.gather(..., return_exceptions=True)`.** A psycopg2
  connection isn't safe across coroutines, and that gather swallows the errors - the first backfill run
  reported 1,540 successful fetches and 0 rows updated. Fetch concurrently, write serially afterwards.

- **Onboarding `kinds` (Internship / New grad / Full time) must reach both the SQL row budget and the
  score.** Reported from production: a user whose only preference was Internship got a Best-match feed topped
  by "Machine Learning Engineer, Perception" at 98%, with a real internship at 90% and a senior role on the
  same page. The *tagging was correct* (mid/yoe 3, internship/yoe 0, senior/yoe 5) - nothing read it.
  `fields` got a scorer bonus *and* a SQL pushdown; `kinds` got neither, and the scorer's seniority signal ran
  off `yoe_min` with bands (`<=1` bonus, `>3` penalty) that left every mid-level role completely unscored.
  `KIND_ROLE_MAP` now lives in `suitability_scorer.py` and is imported by `dashboard.py`, so the filter and
  the score cannot disagree about what "Internship" means. Measured after: 538 rows, 100% internships.
- **The kind/seniority weights deliberately dominate the TF-IDF term.** `dashboard.py` always passes
  `job_description=""` (descriptions aren't scraped), so similarity is computed over a ~4-word title and is
  weak, noisy signal - measured, "Machine Learning Engineer, Perception" scored 69 against a python/ML résumé
  while "Intern, AI Engineering" scored 14, purely on which title happened to repeat résumé keywords.
  Seniority is explicitly stated by the user, reliably classified, and a hard eligibility fact. Don't
  "rebalance" these down without first giving the scorer real description text to work with.
- `job_meta` passed to `score_job_match()` must include **`role_type` and `location`** - both were missing,
  and the scorer reads both. Without `location` the city and work-mode preference bonuses read an absent key
  and could never fire at all.

`dashboard_template.html`'s `finishOnboard()` used to copy the user's onboarding preferences (fields, cities,
modes, kinds) straight into the feed's hard filters (`state.f`), so completing onboarding silently narrowed
the feed to an exact-match AND of every axis - hiding roles the user was genuinely eligible for over one
non-matching filter (often a misclassified `field`/`city`). Preferences now only feed the server-side match
score; filtering the visible list stays opt-in via the filter panel.

`/api/org/hiring-intel` (the B2B PE-intelligence view) used to ship a hardcoded `avg_time_to_fill_days: 4.2`
and permanently-empty `top_in_demand_skills`/`ats_market_share` - same "fabricated metadata" problem as the
job cards, just on the B2B side. All three are now real: `avg_time_to_fill_days` is a genuine average of
`(last_seen_at - scraped_at)` over roles that actually went inactive in the last 90 days (`null`, not a fake
number, when there isn't enough closed-posting data yet); `top_in_demand_skills` aggregates the real
`tech_stack[]` column; `ats_market_share` joins live `jobs.target_id` counts against `targets.json`'s
per-target `ats` field via the new `get_target_ats()` (module-level `target_ats` dict, loaded alongside the
existing `target_tracks`).


## Data-quality traps that have already shipped
- **A regex written through a shell heredoc turns `` into an actual backspace byte
  (0x08).** The file parses, the pattern compiles, and it matches nothing. Found in
  `scraper.py` (24 bytes), `hierarchical_tagger.py`, and two test files - one a live
  assertion in the feed-integrity audit whose HTML-fragment branch could never fire.
  `tests/test_source_integrity.py` fails on any control character in source; do not
  delete it, and prefer the Edit tool or a script *file* over a heredoc for regex work.
- **`retag_jobs.py` fills gaps; it does not overwrite.** It has only a title and a
  location, so every description-derived signal it computes is weaker than what ingest
  produced. A blind run against production reclassified 29,722 rows' domain and 15,214
  rows' seniority (almost all to the tagger's `mid` fallback, which is what an
  unclassifiable title resolves to). `--force` restores the old behaviour for a deliberate
  matcher change.
- **"Join Our Talent Community" reaches the feed through the ATS shortcut.** Employers
  publish those pages via their own ATS, so they arrive with a myworkdayjobs.com URL and
  `is_probably_a_job_title` waves them through on "a row on an ATS host is a posting by
  construction". `_NOT_A_POSTING_RE` applies to both tiers and is deliberately narrow -
  "Talent Acquisition Partner" and "Community Manager" are real jobs.
- **The feed's quality ceiling is description coverage, not the filters.** Audited across
  12 personas: zero false positives, but three feeds were starved - Hyderabad new-grad
  data (0), and both sponsorship feeds (0 and 3). Cause: `visa_supported` was non-null on
  16 of 334,581 rows and `education_req` known on 1,310, so anything gated on a
  description-derived signal has almost nothing to match. Seniority has the same shape: a
  title naming no level resolves to `mid`, which is why India held 15,429 mid roles and
  125 new-grad ones. `backfill_descriptions.py` is the fix and gains a real YOE on ~93% of
  rows it fetches, an education requirement on ~25% and a visa signal on ~8%.
- **A lapsed domain gets squatted, and the parking page scrapes as a careers page.** Found
  by censusing apply-link hosts (`discover_ats_tenants.py --vendor-gaps`): `hugedomains.com`
  was the apply URL for 18 *active* rows across 2 employers (`trydan`, `waters-corporation`),
  titled "Do you offer payment plans?", "See more testimonials", "See domain". The fix is on
  the **host** (`_PARKED_DOMAIN_HOST_RE` in `is_valid_job_url`), and that placement is the
  interesting part: one of those rows is "How do I transfer to another registrar such as
  GoDaddy?", which clears `_ROLE_NOUN_RE` *honestly*, because **registrar is a real job**
  (university registrar, medical registrar). Tightening the title rules to catch it would
  reject genuine registrar postings; a domain marketplace never serves a posting under any
  title, so the host is the only safe place to decide. The pattern is end-anchored on the
  host so a real employer whose domain merely contains one of those strings is unaffected.
- **`target_health` rows outlive their targets.** `prune_dead_targets.py` removes an entry
  from `targets.json` and nothing removed its health row, so the table held 5,482 rows for
  2,352 configured targets and every ghost counted as a broken source - the report said 59%
  of targets were erroring when the real figure was 4.5%. A full scrape run prunes them now
  (only a full run: `--target`/`--methods`/`--sample` scrape a subset).
- **`discover_targets.py` is the highest-yield coverage lever, by a distance.** It reads ATS
  URLs out of already-ingested postings, so more scraping produces more targets. One run
  added 585 verified boards (2,352 -> 2,937) including NVIDIA, Cisco, Barclays, Philips.
  `repair_targets.py` is worth running too but its probes get throttled - 172 of 200 came
  back "inconclusive", which means re-run later, not broken.
- **`targets.json` is bind-mounted on the edge node AND in `deploy.ps1`'s file list.** Any
  repair/prune/discovery run writes it on the host; `scp` the file back into the repo and
  commit it before the next deploy, or the deploy silently reverts all of that work.
- **Run the backfill in small chunks.** `process()` holds every fetched description in
  memory until the chunk completes, so a 2,000-row chunk died silently seven minutes in
  and lost all its work. 300 rows at `--concurrency 4` completes in ~90s and commits.
  Concurrency 12 once saturated the home router's NAT and took SSH and the public site
  down with it. `description_fetched_at` makes the job resumable; `--scope india` lets the
  audience that needs the signals most be done first.

- **A board's postings are not always the board's own, and discovery used to inherit the
  wrong name.** SmartRecruiters served other companies' postings under optimus-prime,
  visteon, prodrive, segger and wandelbots. The scraper labelled them with the target's
  name, `discover_targets.py` named each foreign board after the row's company, and 102
  boards went in as "Optimus Prime", "Visteon", ... The 2026-10-11 scrape then filed
  ~40,000 roles (Intermarche, Greene King, JYSK, Inetum, Ramboll) under five names, 6.6%
  of the index. Now the SmartRecruiters scraper drops postings whose
  `company.identifier` is not the board's, discovery takes a board's name from the ATS
  itself (`board_check`: SmartRecruiters `company.name`, Greenhouse board name) and never
  from a same-ATS row of a different board (`name_from_row`), and
  `scripts/maintenance/fix_cross_board_employers.py` repairs rows and `company_daily`
  history (undo file `cross_board_undo_*.json.gz`). Signature to check for: one company
  name on many `target_id`s of the same ATS.

* **Greenhouse text is escaped HTML.** Its API returns the posting as `&lt;p&gt;...`, and until 2 January 2027 it was
  tagged and stored like that. Measured on 1,600 real postings: three in ten got a wrong tag (about 190 had the skill "point
  of sale systems" from a stray `pos`, 72 the wrong years, others the wrong field, pay, degree or employer size), and
  tagging took 77 ms a posting instead of 53. `JobPosting.__post_init__` now runs `description_store.plain_text` before
  anything reads the text, so a new source cannot bring markup back. Stored rows: `refresh_postings.py
  --stored-markup` re-reads our own copy with no requests (daily step `reread_markup`, until it reports "read 0").
  It leaves `job_descriptions.changed_at` alone, because the employer edited nothing.
* **A number of years inside a bigger one** ("8+ years, including at least 2 years leading") is part of it, and one
  marked preferred does not lower the one required (`hierarchical_tagger.extract_yoe`).

## Commission agencies and directory pages (2026-12-03)

- `feed_index._COMMISSION_AGENCY_RE`: American Income Life / Globe Life AO / AIL agencies and Spade
  Recruiting never count as exact and rank -200. One student's feed had 232 of them in the first 560
  exact matches. The rows are not relabelled `commission_only`: that stays for postings that say it.
  The SQL fallback engine does not apply this.
- `scraper._DIRECTORY_PAGE_RE`: wellfound `/role/`, remoterocketship `/jobs/`, `/support/contact-us`
  were ingested as one role each. Retro-apply with `purge_junk_listings.py`.
- Remote strings that open with an ISO3 code or a US state name now classify to that country.

## A read that failed is not a reading, and our clean-ups are not closes (panel, 2026-12)

`company_daily.observed` used to be true whenever `target_health.last_run_at` was today, and that column
is stamped on errors too: a board down for a week read as "opened 0, closed 0", a hiring freeze. And
`closed` needed `last_seen_at` today, so a role that vanished since the previous run was missed while
rows we de-duplicated were counted.

- `read_state` (`market_panel.READ_STATES`): `complete`, `partial`, `failed`, `not_read`. An employer is
  `complete` only when every board in use is; `degraded` is `partial`, and so is an `empty` read of a
  board on which we still hold open roles. `observed` needs at least one complete board. NULL before
  the column existed, exported as `unknown`.
- The best read of a day stands: a later failed run cannot undo it.
- `closed` counts `closed_at` on that day with the board's or the posting's own reason. Scripts that
  hide rows for our reasons must set `closed_at` and a `cleanup:*` reason (`dedupe_by_url.py`,
  `purge_junk_listings.py`, `verify_stale_listings.py`, `fix_cross_board_employers.py`).
- `closed` therefore steps up on the first day with a `read_state`
  (`market_panel.reads_recorded_since`). Past rows were not touched.
- `panel_coverage.read_states` holds the day's count of employers per state.

Tests: `tests/test_panel_reads.py` (Postgres).

## What the gate refused, per board (`target_reads.dropped`, 2027-01)

A refused row used to leave no trace, which is how the gap above lasted for months. `drop_reason(title, url, method)`
names the reason (`link`, `talent_pool`, `title`) and each read stores the counts with up to five of the titles:
`{"title": 3, "link": 1, "titles": ["..."]}`, NULL when nothing was refused. The ops console lists them under
Ingestion, "Refused postings". **A real job title in that list is a gap in our rules.** `purge_junk_listings.py` asks
the same function with the board's reader, or every night it would retire what the scraper keeps.

## Was that change the employer, or our reader? (`target_reads`, 2026-12)

`target_health` holds one row per board and is overwritten, so nobody could say whether a past change was
hiring or reading. Now every read adds a row to `target_reads` (`DB.record_read`): status, roles found and
kept, postings fetched and the total the vendor reports (Workday, jobsyn, Workable), whether we stopped at
a cap, how long it took, the source, and `reader_hash`: the board's config plus its reader class as code.
A raised cap or a new pager shows in the hash without anybody writing it down; comments do not move it.
About 33,000 rows a day; past 60 days one row per board and day is kept (`market_panel.roll_up_reads`).
**It cannot be rebuilt for past days**, which stay `unknown`.

What it feeds:

- **`read_state`**: a read that stopped at a cap, or fetched under 98% of what the vendor says it has, is
  `partial` whatever the reader reported. No change is measured from or to a partial day, in the chained
  index or in `hiring_signals.change`. A board that fills in 3% more each run is therefore never a surge.
- **`company_daily.reader_changed`**: the hash differs from the board's previous read. The day is left out
  of the chain, and any window that holds it is withheld as `our_change`.
- **Before the history**, `data/reader_changes.json` says from git when a target's config or a reader
  class changed (`scripts/maintenance/build_reader_changes.py`). Movers and `/index` leave those
  employers out of any window that holds such a day. `/index` prints how many and why.
- **Overnight halvings and doublings** (`panel_steps`) are withheld as `checking`. For a fall,
  `market_panel.py --adjudicate` (daily, in `maintenance.sh`) asks 40 of the closed pages: over 70% gone
  at the 95% lower bound puts the change back, dated on the cut and `known` on the day it was
  confirmed; under 30% at the upper bound makes it ours. A rise is judged by the vendor's own count.
- **Shared moves** (`hiring_signals.shared_moves`): 20 or more employers on one feed or vendor whose
  median differs from everybody else's by more than 4 robust standard errors are one mark
  (`shared_move`), and each of them is shown net of that median.

Not covered: a change in code a reader class calls outside itself (the page fetcher, title cleaning) does
not move its hash, and the headline index keeps the days in which boards were still filling in before
2026-12.

Tests: `tests/test_read_ledger.py` (Postgres).

## The employer behind an Unstop role (January 2027)

Unstop's public API answers our crawler with 403 (its `robots.txt` allows the path; the refusal comes from CloudFront), so
its roles are read from its pages, which name the employer only in the link. `role_identity.employer_from_link` takes what
follows the title's words (`hr-internship-innovynex-solutions-private-limited-1903223`) and leaves the name alone when the
link does not start with the title. It runs on every new role and, for stored ones, at the start of `dedupe_roles.py`. We
do not change our User-Agent to get past the refusal; access is a question for Unstop.

## Links that led to another employer (January 2027)

Five Phenom boards (Quest Global, Merck KGaA, Conduent, UCB, Titan) send no `applyUrl`. The reader then built the link on
`careers.cisco.com` whoever the employer was, so 3,740 open roles led to a dead Cisco page. `scraper.phenom_job_url` builds it on the
employer's own site, and migration step 4 moved the stored rows, their fingerprint and their description. A reader shared by
several employers must never name one employer's host: take it from the target.

Recruiters are filed under recruiting whoever they recruit (`taxonomy._RECRUITER_RE`): "Travel Nurse Recruiter" was in nursing and
"Recruiting Coordinator" in factory safety. "Recruitment drive", "recruitment day" and "recruitment incentive" are taken out of a
title before it is read, because they say how or with what the employer hires.

## One employer, one name (January 2027)

About 70 boards showed a name made from their id ("Ey", "Jll", "Spacex"), and about 25 worldwide boards were named after the one
office they were added for: "Bosch India (RBEI)" stood on 3,993 roles in 55 countries while "Bosch" found 11, and SAP's 1,661 roles
were under "SAP IT Business Systeme". Searching or following the real name missed them, and the employer's hiring history was split.
Nineteen boards were also read twice under two entries; one of those filed Intuit's roles under Credit Karma.

- The name in `targets.json` is the one people see. Write it as the employer does, and never name a worldwide board after a country.
- To correct a name, change it there **and** add `old: new` to `data/employer_names.json`. To drop a second entry for the same board,
  remove it from `targets.json` and add `id: id that stays` under `boards`.
- `dedupe_roles.py` applies both every night to the roles already stored, the daily panel, events, follows and what we believed about
  the employer (`company_entity_versions`). On a day that has both names the counts add up, because a role is stored under one
  board only. A second run changes nothing.
- `tests/test_one_role_one_row.py` (`Names`) fails when a corrected name or a merged board comes back.

## Pay ranges lost their upper figure (2 January 2027)

Greenhouse writes its pay block as `$204,000—$280,500 USD`, with a long dash `compensation.py` did not know. Measured on
4,139 stored descriptions: of 1,949 that state pay, 1,273 kept only the lowest figure and 126 more were given the wrong
currency (the `CAD` comes after the second figure). `R$347.900` was read as 347 US dollars an hour. Now read: every
dash, a period or currency code between the figures, unspaced thousands, `R$`, and amounts written with a code or in
lakhs (`INR 30,000`, `6-8 LPA`). A figure with no stated currency is still not pay. Stored rows correct themselves the
next time their board is read, because the scrape re-derives pay from the description.
