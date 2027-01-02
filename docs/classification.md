> Part of scraper/ architecture. Index: [CLAUDE.md](../CLAUDE.md) · pipeline overview: [docs/ARCHITECTURE.md](ARCHITECTURE.md).

# Classification (no LLMs - everything is regex-based)
- **Classification runs at ingest**, in `JobPosting.enrich()` (called from `__post_init__`, alongside the
  other data-quality rules) - see ADR 011. It used to run nowhere: `hierarchical_tagger` existed but its only
  caller was `patch_tagging.py`, a manual whole-table script, so every row scraped after the last manual run
  sat in Postgres with the dataclass defaults (`industry_domain='tech'`, `role_type='new_grad'`, `yoe_min=0`,
  empty `tech_stack`). Measured: the 12.4k rows scraped in the four days before the fix were 100% tech / 100%
  yoe 0 / 100% no stack - a third of the catalogue matched against the wrong profile, growing every scrape.
  Don't move enrichment back out into a batch job.
- `role_type` carries the real seniority ladder: `internship` / **`new_grad`** / `junior` / `mid` / `senior` /
  `lead_exec`, plus `founding_engineer`. **`new_grad` is a distinct tier, not a synonym for junior** (ADR 012)
  - junior wants 1-2 years, new-grad wants none - and getting it wrong is this platform's worst failure mode
  since its core audience is graduating students. A grade suffix after a role noun ("Engineer II" → mid,
  "Analyst III"/"IV" → senior; `taxonomy.title_rank_numeral`) ranks below intern/director/senior words and
  above every entry pattern, and lifts `yoe_min` to the grade (mid 2, senior 3). Grade I is left to the entry
  patterns so "New Grad Engineer I" stays new grad. Before it existed, "New Grad Software Engineer" classified
  as **mid with 2 YOE** and 152 live "New College Grad - …" rows were filed as mid, i.e. invisible to exactly
  the people they were for. `EXP_LEVELS` **dict order is the precedence order** (first match wins): internship
  beats new_grad (so "Graduate Engineer Internship" is an internship), and senior beats new_grad (so
  "Sr. Data Engineer I" isn't junior). `_HIRING_FUNCTION_RE` stops "Campus Recruiter" and "Early Career Talent
  Development Specialist" - jobs *about* graduate hiring - being filed as graduate openings.
- Bare `trainee` maps to **new_grad, not internship**: in India "Graduate Engineer Trainee" / "Management
  Trainee" are full-time new-grad programmes. `fresher` is handled for the same reason.
- **An explicit level in the title beats a YOE phrase**, not the other way round. YOE is usually lifted from a
  description and often a nice-to-have ("2+ years preferred"); overriding on it demoted senior roles to junior.
  YOE only fills in when the title says nothing. `internship`/`new_grad` always report `yoe_min = 0`.
- **Years stated in the title beat the description's minimum** (`extract_title_yoe`, issue #158). `extract_yoe` takes the
  minimum across title + description on purpose, so a boilerplate "0-2 years for associate roles" once filed a Cisco
  "| 2 to 4 years |" title as new_grad / 0 yrs. Title ranges, N+ and "N years exp" count without a context word;
  "2 Year Fixed Term Contract" / "2-year Programme" do not. Backfill: `retag_jobs.py --title-years` (only raises).
- **Hard eligibility signals are persisted and exposed** (ADR 017): `work_arrangement`, `visa_supported`,
  `relocation_supported` as columns, plus `education_req` / `clearance_req` / `employment_type` /
  `grad_year` / `yoe_min` in the `/api/jobs` payload. The tagger produced all of these from day one and the
  API threw them away, so a seeker could not filter on the things that decide whether they can take the job.
- `employment_type` (taxonomy.classify_employment_type): the title decides first; the description only
  when the title names nothing, first match wins. A description may only make a role a student engagement
  (internship/apprenticeship/trainee) when its level is internship or new_grad (`entry_level`):
  descriptions mention interns constantly, and 25,647 live mid/senior/principal roles were typed
  internship. Repair: `retag_jobs.py --student-types [--apply]` (title-derived type, else full_time).
  `work_mode=` and `visa=1` filter in SQL like domain/location.
- **Three defaults were masquerading as findings**, all the same mistake as location's old `remote` fallback:
  `mode` was a substring check on the location string alone (99.3% "Onsite", zero Hybrid across the entire
  live feed); the tagger defaulted `work_arrangement` to `on_site` and `education_req` to `high_school` when
  the posting said nothing. All three now return `unspecified`, and **`visa_supported` is tri-state**
  (True sponsors / False explicitly refuses / None never said) - reporting "not mentioned" as False told
  every international seeker that no job sponsors.
- **An offer needs the employer saying it** (`detect_visa_support`, 2026-12-07). The old offer list counted
  any mention (`h-1b`, `stem opt`, `employment pass`), so refusals that named a visa, application-form
  questions and HR duties were published as "Sponsors visa (stated)". Refusals are now matched across the
  words between the negation and "sponsor"; questions state nothing; a refusal anywhere beats an offer; when
  in doubt the answer is None. Add new live wording to `tests/test_visa_detection.py`. Re-read stored rows
  with `python retag_jobs.py --visa` (dry run), then `--apply` (writes `visa_undo_*.json`).
- **Location classification** (`classify_market_location_scope`, ADR 016) reads a location most-specific-signal
  first - explicit country, then US state / Canadian province, then stated-remote, then an unambiguous city -
  and returns **`unspecified`** (never `remote`) when it can't tell. The old version matched a hardcoded city
  list anywhere in the string and fell back to `remote`, which was wrong both ways: 32.8% of all rows landed
  in `remote` (mostly on-site US jobs - there were no state codes at all), while `Cambridge, MA` read as uk,
  `Dublin, OH` as ie and `La Defense, France` as us. Now: us 38.6%, remote 5.4%, and only 1.8% of rows are
  non-empty but unparsed. Don't add ambiguous cities (Cambridge/Birmingham/Manchester/Dublin/Sydney/Perth/
  Ontario) to `UNAMBIGUOUS_CITIES` - they name places in several countries and need a qualifier.
- Two-letter codes that are both a US state and a country (`CA`, `IN`, `DE`, `GA`…) are resolved **by
  position**: ISO-prefixing feeds put the country first (`CN,Shanghai`, `US,CA,San Jose`), a US address puts
  the state after the city (`Hawthorne, CA`). Without that rule every Californian job read as Canadian.
- `jobs.location_scope` is **persisted at ingest** and filtered in SQL, like domain and role_type. It used to
  be derived at read time and filtered in Python after the row LIMIT - the same starvation bug that hid 19.5k
  non-tech jobs, applied to location (asking for India returned only the India rows inside the newest 1500).
- Domain ties are broken by **earliest match position in the title**, because a title names the role first and
  its subject matter after - "Sr. Counsel, Datacenter Development & Infrastructure" is a lawyer, not an
  infrastructure engineer. Ties used to fall to dict order, which always handed them to `tech`.
- The level is derived from the title, **not** from `classified_role_type_ctx` - that contextvar defaults to
  `"internship"` and is only set when a source routes through `is_eligible()`, so reading it labels every
  directly-constructed posting an internship.
- `retag_jobs.py` backfills existing rows (`--apply`, `--only-untagged`). It builds a real `JobPosting` and
  reads the enriched fields back rather than re-implementing the mapping, so backfill and ingest cannot drift
  - a test asserts they agree. It replaced `patch_tagging.py`, which had its own copy of the mapping and its
  own hardcoded DSN, which is how they drifted in the first place.
  When the title names no level it keeps the stored level AND its years as a pair; a stored `yoe_min` of 0
  is a value. It once tested 0 for truthiness, kept `new_grad` and took the fallback's 2, leaving 4,424
  live rows as "new grad, 2+ yrs" (a pair the tagger never emits: internship/new_grad always report 0).
  Repair: `backfill_descriptions.py --split-levels --limit 5000 [--apply]` re-reads those postings
  (2026-10-12: 3,596 of 4,421 re-read and rejoined); `retag_jobs.py --rejoin-levels [--apply]` restores 0
  on the rest, whose pages could not be read (the bug is the only way the pair splits, so 0 was the value).
- **Claims only the description makes (#181, #183).** The description is a footer-heavy blob, so a
  few tags it could set alone were wrong at scale, measured read-only on 604k live rows on 2026-10-13:
  - `yoe_min`: `--title-levels` moved rows onto the internship/new_grad rung and only capped the
    old floor at 1, so 2,362 apprenticeships and "Entry Level" titles read as needing a year. It now
    writes 0 for those rungs (`title_level_yoe`), also moves a stored junior whose title names an
    entry rung outright (`title_level_moves`), and `--rejoin-levels --apply` runs in the daily
    maintenance profile as the invariant check (internship/new_grad always 0).
  - `industry_domain`: a Chef filed under law_policy because the legal footer outvoted a title that
    names no domain (14,028 live rows outside legal/finance/public alone). `reconcile_domain`
    (`hierarchical_tagger.DOMAIN_CLAIM_CATEGORIES`) replaces a title-unsupported claim in a category
    that contradicts it, by the title's own domain else the category's neutral home; applied at ingest
    and to stored rows by `retag_jobs.py --domains`. Broad domains (business, operations, finance,
    marketing, consulting, hardware) are never touched.
    A domain left `unspecified` takes its field's home (`DOMAIN_CATEGORY_HOME`): 2,300 business and hospitality rows.
  - `employment_type`: fellowship ("residency" is a work-authorisation phrase), postdoc and volunteer
    are title-only now, like volunteer already was; `--student-types` repairs stored rows (and
    new_grad rows typed internship off a description).
  - Method: export active rows, re-tag each title with the current tagger, and look at where title
    evidence and stored tags disagree. A claim is boilerplate when its category rarely has any title
    support for it (under 12% in the cells that mattered). Descriptions are not stored, so a title-only
    pass can only arbitrate claims the title can speak to; leadership and category stay description
    informed.
- Category keywords must name the work, not a word the work shares: bare `mobile` and `coding` were
  software keywords, so 1,253 live rows such as "Mobile Catering Assistant" and "Mobile Crisis Intervention"
  sat in software/mobile and 77 clinical coders in software. Mobile now needs a development phrase
  ("mobile developer", "software engineer, mobile", android, ios, flutter); clinical/medical coding roles
  are health_admin. Repair: `backfill_descriptions.py --software-misfiles --limit 2000 [--apply]`.
- `sector_adapters.py` classifies a posting into a primary domain (`tech`, `finance`, `life_sciences`,
  `law_policy`, `design_media`, `consulting`, `operations`, `business` - its `SECTOR_DOMAINS`/`DOMAIN_MATCHERS`,
  8 total) via keyword-pattern matchers, and exposes per-domain eligibility adapters used to accept/reject
  roles for a given sector. This is also what the dashboard's domain filter dropdown is limited to.
- `hierarchical_tagger.py` is the fuller progressive parameterizer: extracts YOE, grad batch year, work
  arrangement (remote/hybrid/on-site), market/location scope, visa sponsorship (H1B), and tech-stack keywords.
  Its `PRIMARY_DOMAINS` **imports the same 8 domain matchers from `sector_adapters.DOMAIN_MATCHERS`** (they used
  to be an independently hand-copied set that had already drifted - edit the pattern in `sector_adapters.py`
  and both benefit) plus two extra domains sector_adapters deliberately doesn't classify
  (`hardware_engineering`, `hr_people` - no UI filter bucket exists for them). Its `MARKET_SCOPES` (6 coarse
  buckets: india/us/uk/sg/eu/global_remote) is a genuinely different, coarser thing from
  `sector_adapters.classify_market_location_scope`'s ~35-country granularity - not consolidated, since they
  serve different granularity needs and merging would silently change either's output values.
- `suitability_scorer.py` does zero-cost TF-IDF + cosine-similarity matching between a parsed résumé and a job
  posting to produce a 0–100 suitability score. **Not stored in the DB** - computed per-request in
  `dashboard.py` against the logged-in user's profile, so scores are always per-user and never stale/shared.
  Scoring runs in Python, but **domain and role-type filtering is pushed into SQL** in `build_scored_jobs()`,
  ahead of its `ORDER BY scraped_at DESC LIMIT 1500` - that ordering is the whole point and must not be
  reversed (see ADR 010). Filtering in Python *after* the limit meant the newest-1500 window was all tech, so
  every non-tech domain filter returned literally zero while ~19.5k matching rows sat in Postgres. When no
  explicit domain filter is passed, the caller's onboarding `fields` preferences are pushed down the same way,
  so a finance user's row budget isn't spent on tech. `location_scope` is still filtered in Python - it's
  derived from free-text location at read time and has no column to filter on. yoe eligibility is likewise
  still Python-side.
- The scorer has **no artificial floor** - it used to hard-clamp every score to a 45–98 range (and 40 inside
  the raw TF-IDF calc, and a flat 80 for a résumé-less/empty profile), which meant a wildly wrong-domain,
  wrong-seniority job could never read as a bad match and an empty profile looked like a strong one on every
  listing. Floor is now 5 (just enough to avoid a nonsensical negative percentage after stacked penalties);
  an empty profile now reads as neutral (~50), not falsely confident (80). Don't reintroduce a floor "to make
  scores look nicer" - a low score being visibly low is the point.
- `skill_syncer.py` makes the tech-stack dictionary self-improving: it queries real custom skills from
  `user_preferences.skills`, fuzzy-clusters typos/variants against `SKILL_DICTIONARY` (`rapidfuzz` -
  `fuzzywuzzy` was unmaintained, swapped for a maintained drop-in), and persists newly-promoted canonical
  skills to `scraper/dynamic_skills.json`, which `suitability_scorer.py` loads at import time as an extra
  `SKILL_DICTIONARY["custom"]` category. Not wired to run automatically anywhere - it's a manually-run
  maintenance script like `audit_targets_coverage.py`, invoked via `python skill_syncer.py`.
  `dynamic_skills.json` is mounted as a docker volume (`scraper/deployment/docker-compose.yml`) so promoted
  skills survive redeploys instead of resetting to `[]` every time.
- **The skills list also grows from job descriptions** (issue #132). `skill_syncer.note_description` (already
  called per posting during a scrape) now also mines skill-shaped phrases after stock lead-ins ("experience
  with X, Y and Z", "proficiency in", "knowledge of"...), normalised and counted once per posting and once per
  employer; `sync_custom_skills` flushes the best single run per phrase to the `skill_candidates` table
  (`postings`, `employers`, `area`, `runs`; best-run not a sum, because every scrape re-reads the same open
  postings). `scripts/maintenance/build_skill_catalogue.py` (offline, read-only, reviewed) turns phrases with
  enough postings, enough different employers and more than one run into `scraper/skill_catalogue.json`
  (`{area id: [skill, ...]}`, committed, in the deploy manifest). `taxonomy.SKILL_AREAS` and
  `suitability_scorer.SKILL_DICTIONARY` read it once at import, so there is no per-request cost and the
  hierarchical tagger picks the new skills up too. `taxonomy.skill_label` is the one spelling function
  ("java" -> "Java", "postgres" -> "PostgreSQL") used by the CV reader and the client's `canonSkill`, so an
  imported or saved skill ticks the chip the picker offers. A skill name that means two things must not be
  two chips: clinical GCP is "Good Clinical Practice (GCP)" and the bare acronym only ever means Google Cloud
  (`hierarchical_tagger._SKILL_SKIP_ACRONYMS`).



## Remote, hybrid or on-site: the board's own field first (2027-01-01)

Twelve vendors say it themselves (Ashby, Lever, SmartRecruiters, Workable, Recruitee, Kula, Breezy, BambooHR, Pinpoint,
Oracle, Eightfold and some Workday boards). `with_workplace` puts that answer on the main place, "Austin, TX (Hybrid)",
because the location is what every later pass keeps, and `classify_work_arrangement` reads it before any other word. The
card hides the suffix and shows the mode. Traps:

- Ashby's `isRemote` is **true on hybrid roles** (1,267 of 1,878 roles on nine boards). Read `workplaceType`; the flag counts only without it.
- SmartRecruiters with both flags false is a default, not "on site".
- A location that differs only in this suffix must replace the stored one (`PLACE_SQL`), or an old "(Remote)" stays for good.

For boards without the field, the wording rules (`_WORK_DESC`) claim a mode only from words about the job. "WFH stipend", "one day of
remote work per week" and "work from anywhere for 4 weeks" are not remote jobs. Scored against the employers' own field on
116 boards the rules were not written from: 585 of 1,470 roles placed correctly (517 before), 90% right when they say something.
About half of all postings never mention it, and those stay unspecified.

## A specialty is not a doctor (2027-01-01)

A medical specialty in a title is where somebody works or what they sell, unless the title also names a doctor. Of 1,767
real titles from NHS Jobs and a drug maker's board, 197 moved, nearly all from a plainly wrong place: ward nurses and pharmacists under the
specialty's doctors, "Consultant Gastroenterologist" under business consulting, and oncology marketing under oncology.
`_classify_category` now settles a healthcare title in this order: a sales job is sales; another clinical job (nurse, pharmacist,
physiotherapist) beats the specialty; a desk job (`_DESK_JOB_RE`, no `_CLINICIAN_RE`) takes the other field the title
names, else `healthcare`. French "chef de ..." is a head of something, except in a kitchen and except the jobs we know by
name (chef de projet, de produit, de chantier).

`tests/test_vertical_golden.py` holds 100 hand-labelled titles across sales, creative, healthcare and hospitality; 98
must be right. Stored rows follow in the weekly `retag_jobs.py --categories --recategorize`.

## A clearance, and what is not one (2026-12-31)

`hierarchical_tagger.classify_clearance` is the one reader of clearances (US levels, DOE Q and L, UK SC and DV,
Australia's Baseline and NV). A police, DBS, medical, customs, child-safety or BPSS check shares the word and is open
to anybody, so none of them counts. `inference.sponsorship_likelihood` takes that reading (`clearance_req`): any level
means 0, "requires clearance or citizenship". It used to look for a few phrases of its own and gave roles asking for
DOE Q, SC or DV a small chance.

**Official shortage lists** (`inference.SHORTAGE_OCCUPATIONS`, January 2027). Germany (EU Blue Card list), Ireland (Critical
Skills Occupations List), Australia (Core Skills Occupation List) and Canada (Express Entry occupation categories) publish
the jobs they are short of. A silent posting in a listed field gets an estimate of at least 0.80 with the basis
`shortage_occupation`, and the tooltip says why. The table holds fields of our tree, only where the whole field is on the
list, with its sources and the day they were read; the lists change about once a year, so read them again each January.
The Netherlands has no such list (its route goes by salary). Stored rows follow weekly (`retag_jobs.py --shortage`). An
estimate stops at 0.95: 1.0 means the posting said so.

**Who may hold the job** (`classify_citizenship`, column `citizenship_req`, January 2027). `citizen`: nationals only.
`resident`: citizens and permanent residents, which US export rules call a "U.S. person". `none`: not stated. A work visa is
enough for neither, and many such roles (FedRAMP support, export-controlled data) name no clearance. Sentences that say
citizenship does not matter, may matter on some projects, or that a work permit does as well are not a demand. On 4,151
real postings it reads 108, all correct on reading them, and misses 2; 43 of them name no clearance. The feed
(`feed_index.route_mask` and `dashboard.eligibility_route_sql`, one rule in two places) shows a `resident` role only to
people with a lasting status in its country (as for a clearance), and a `citizen` role only to citizens; "I can work here"
keeps both. Stored rows are read weekly by `retag_jobs.py --clearance`.

**Years that are not experience** (`hierarchical_tagger._years_of_something_else`, January 2027). "Must be at least 21 years
of age", "over 30 years ago", "serving clients for more than 90 years" and "15 years full time education" are not the years a
job asks for. They were read as that until 3 January 2027: 12,539 live openings said 18 years, 2,281 said 21, and the level
followed, so guards, drivers and shop staff were "senior" and hidden from the people who could take them. Stored rows are put
right weekly by `retag_jobs.py --years` (ingest never rewrites `yoe_min` or `role_type` on a row it has).

**A country's code at the end of an address** (January 2027). SuccessFactors boards write "Stadtlohn, NW, DE, 48703", "Toronto, ON, CA", "Lima, LIM, PE".
DE, CA, IN, IL and others are also US states: of 1,516 real addresses on nine boards 120 read as another country. `_country_at_the_end` takes the last
code as the country when a region's code stands before it or the gazetteer knows the town there, and leaves "San Jose, CA" alone (none of 32,368
American addresses in the gazetteer moves). Stored rows: `retag_jobs.py --locations --misread-only`, weekly.

**"Hires anywhere" is a promise, not a product** (January 2027). "Globally distributed" is what a database, a cluster and a
team are; it made 418 of MongoDB's 426 openings jobs to do from any country. 463 of 478 readings on real postings were wrong.
`HIRES_GLOBALLY_KEYWORDS` now needs work, hiring or candidates in the same clause as "anywhere in the world", an employer of
record the job goes *through*, and no number of weeks beside it (a perk). "Schedule: Part time (20 hours)" and PRN titles are
part-time. Stored rows: `retag_jobs.py --facts`, weekly.

**"LLM" is not a degree** (January 2027). `\bll\.?m\b` read every mention of a language model as the law degree, so an AI role
that stated no degree asked for a master's: 173 of 226 such readings on 4,524 real postings. The law degree now needs its
dots, "in law" or an LLB beside it. `_edu_stated` also skips "optional", "is desirable" and "you don't need a PhD". Stored
rows are put right weekly (`retag_jobs.py --degrees`).

**Skills of the job, not of the employer** (`evidence/boilerplate.own_skills`, January 2027). A skill named only in sentences
an employer repeats on 40% of its job titles, across three or more fields of work, is taken off: "where everyone can excel"
put Excel on 679 Databricks openings, "runs on AWS, Azure and GCP" put three clouds on MongoDB's sales people, a privacy
notice put "arbitration" on all 210 Coinbase roles. On 4,524 real postings 3,352 of 38,354 skills go. Three fields, because
"BLS required" on a board of nurses repeats too and is a real requirement. New rows lose them at ingest, stored ones weekly
(`retag_jobs.py --employer-skills`). Everyday words have their own patterns in `_SKILL_EXTRAS` ("a safe environment" is not
SAFe); add a word there and to `retag_jobs.FALSE_SKILLS` together.

**The shift** (`shift_tags.py`, column `shifts`, January 2027): `day`, `evening`, `night`, `rotating`, `weekend`,
`as_needed` (per diem, PRN, casual). It reads the named shift ("3rd shift", "NOC"), the written hours ("7pm to 7am", split
at the middle of the shift) and rotations. Pay for a shift ("night differential"), a denied shift ("no weekends"), an
occasional one and an on-call rotation are not the shift of the job. On 385 real hospital, warehouse, hotel and call-centre
postings it tags 105; on 4,139 mostly technical ones 40. The feed's "Shift" chip keeps roles that state one of the chosen
shifts; a role that says nothing is never guessed at. Stored rows are read weekly by `retag_jobs.py --shifts`.

A clearance that is only welcome ("Secret clearance preferred", "a plus", "nice to have") is not asked for either
(`inference.CLEARANCE_OPTIONAL_RE`).

In the feed, a role that asks for a clearance reaches only people who could hold one: a status that does not run out
(`taxonomy.TEMPORARY_STATUSES` lists the ones that do, such as H-1B and OPT) in one of the role's countries. When the
role names no country, that means a country whose clearances we read (`taxonomy.CLEARANCE_SCOPES`). The rule is in
`feed_index.Engine.route_mask` and `dashboard.eligibility_route_sql`; change both.

A changed rule reaches new postings only, because the scrape never re-reads one it holds. The weekly maintenance
stores what a fresh read would: `retag_jobs.py --categories --recategorize`, `--domains` and `--clearance`, each with an
undo file. `tests/test_issue_examples.py` holds the example titles from the tagging issues.

## Job taxonomy, seniority and profile matching (`taxonomy.py`)
`industry_domain`'s 18 buckets stay - right granularity for a coarse Field chip, and the
whole index is tagged with them - but they cannot express what people search on: Anthropic
has ~10 teams under "AI", JPMC ~10 under finance, Narayana Health ~20 clinical departments.
`taxonomy.py` and `subfields.py` hold a **720-node tree** (16 fields) stored per posting as `jobs.category_path`
("engineering/software/backend"), so a parent filter is a SQL prefix and reaches every
child *plus* the parent's own misc roles (dropping those is how a category filter quietly
loses real jobs).
- **Specialities live in `subfields.py` (Jan 2027).** `SUBFIELDS` splits a second-level node
  ("healthcare/nursing" into intensive care, theatre, community, care assistants...) with an
  ordered list of `(id, name, regex)`; the first rule that matches the title wins.
  `taxonomy.refine_category` runs it last, and it only ever goes deeper inside the field already
  chosen, so adding a speciality can never move a role to another field. `NEW_FIELDS` and
  `NEW_SPECIALITIES` add nodes (the `environment` field: farming, forestry and fishing,
  conservation, environmental science, sustainability, water and waste, mining, oil and gas; plus
  childcare, libraries and museums, emergency services, local government, community, faith,
  performing arts, languages, crafts, casinos, funeral services, general management, trust and
  safety). `KEYWORDS` is their vocabulary: a phrase belongs to one node only.
  **`SETTING_WORDS` name where a job is, not what it is** ("retail", "farm", "dsp",
  "administrator"): they decide a title only when nothing else in it names a field, which is what
  keeps "Software Engineer, Retail" in engineering. Measured on 2,843 titles held out while the
  vocabulary was written: untagged 24% to 12%, tagged to a speciality 17% to 64%.
  Adding one: put the rule in `SUBFIELDS`, pin a title in `tests/test_subfields.py`, and measure
  the moves on a real title sample before shipping.
- **Titles in other languages: `title_words.py` (Jan 2027).** Job words in Spanish, Portuguese,
  French, German, Italian, Dutch, Danish, Swedish, Norwegian and Polish, as one regex per
  category. It is asked only when the English vocabulary names no field, or names a top-level
  field and nothing below it, so it cannot move an English title that already has a place. The
  earliest word wins ("Verkäufer mit Lagerverantwortung" sells). Measured on 1,132 titles from our
  own country pages (14 countries, English ones included) that the list had not seen: 82% got a
  category, 93% after filling the gaps they showed. `tests/test_title_words.py` pins real titles
  and checks that every path in the table exists.
- **Words that only count in a title** (`taxonomy._NOT_IN_A_DESCRIPTION`): every Polish posting
  carries "ochrony danych osobowych" (data protection), which filed shop managers and crane
  operators under security guards, and "data" is in every privacy notice. `retag_jobs.py
  --categories --recategorize` reads the stored rows of those two fields again (`MISREAD_FIELDS`).
- **Skills are checked against other languages too**: "dem" (German) is not digital elevation
  models, "jest" (Polish) is not the test library unless a front-end word is near, "sen" is not
  special educational needs, and NPS is often the National Park Service. `retag_jobs.py
  --false-skills` (weekly) takes them off stored rows whose text does not name them.
- **Matching is n-gram dict lookup, not a big alternation regex.** ~1,800 keywords in one
  compiled alternation is measurably slow on a description and gives no longest-match
  guarantee. Longest-phrase-wins-and-consume is the entire disambiguation strategy and is
  what resolves the real naming traps: "IT Support" vs "Customer Support", "Solution
  Architect" (software, despite the name), "Security Guard" vs security engineering. Put
  the specific phrase on the specific node; you never need a negative lookahead.
- **Geospatial has its own leaf (`engineering/core_eng/geospatial`, Nov 2026).** GIS, remote
  sensing, photogrammetry, cartography, LiDAR processing and land surveying used to scatter
  across civil, `public/urban`, trades or nothing (540 live rows moved). Two traps keep
  bare words out of it: "GIS" in power engineering is gas-insulated switchgear (Hitachi
  Energy, Siemens Energy; those go to `core_eng/energy`), and "mapping specialist" is a
  cardiac electrophysiology role. Only GIS *phrases* ("gis analyst", "gis solution
  engineer"...) are keywords; "Quantity/Building Surveyor" stays civil by longest match.
  **The description can make a generic title geospatial** - the one place it may change the
  top-level field. `classify_category` files an "Analyst", "Project Engineer", "Technician"
  or "Consultant" (any result in `taxonomy.GEO_OVERRIDABLE`) under geospatial when the
  description names 3+ distinct GIS tools/terms (`_GEO_DESC_RE`: ArcGIS, QGIS, PostGIS,
  LiDAR, photogrammetry, GNSS...). Specific software, AI, sales, PM and clinical leaves are
  never moved: on 9,925 real Greenhouse postings the rule only fired at Esri, Woolpert,
  Lyft maps and a GIS consultancy, and a geospatial firm's Market Director stays sales.
  Those roles reach geospatial seekers through skills instead: the `geospatial` skill area
  (ArcGIS, QGIS, ERDAS, ENVI, Pix4D, TerraScan, GNSS / GPS surveying...) is extracted into
  `tech_stack`. Existing rows only change when re-read, because a known posting is never
  re-upserted (`existing_fps`): run `retag_jobs.py --categories --recategorize` for the title
  rule and `backfill_descriptions.py --geospatial --limit N --apply` for the description
  rule (it re-opens generically filed rows at employers that already have geospatial roles).
- **Description credit per category is capped (`_DESC_CAP`).** Without it, a description
  saying "partner with marketing and sales" thirty times outvoted the title outright and
  "Senior Backend Engineer" classified as marketing. The description still decides alone
  when the title names nothing, which is the case the scan exists for.
- **Two words carry a rank sense and an ordinary sense, and `strip_non_rank_senses()`
  removes the ordinary one before any ladder matches.** `partner` put 73 live rows at
  lead_exec that are ordinary sales jobs ("Partner Sales Manager", "Cloud Partner
  Enablement Lead") plus every "HR Business Partner"; `staff` made "Staff Nurse" (a
  base-grade RN) and "Kitchen Staff" senior. Neither is expressible as a lookbehind
  (variable width) or a lookahead qualifier (the rank sense puts unbounded words before the
  role noun - "Staff Memory Circuit Design Engineer"). `hierarchical_tagger.EXP_LEVELS` had
  the identical bug and calls the same function; do not add a second copy.
- **Rank and leadership are separate passes.** One table forced an impossible precedence:
  the generic "manager" rule above "senior" made "Senior Product Manager" mid, below it
  made "Engineering Manager" an IC. `leadership` ('ic'/'manager') is orthogonal to the rung
  - a Staff Engineer and an Engineering Manager sit on the same one and are different jobs
  - and deliberately stays *unknown* for Product/Program/Project/Account Manager, which are
  normally ICs. Asserting otherwise hides every PM from anyone filtering for IC roles.
- `EMPLOYMENT_TYPE_PATTERNS` lives here because onboarding offers these as choices and the
  feed filters on them. The tagger knew only internship/contract/full-time, so Part time,
  Apprenticeship, Trainee, Fellowship, Postdoc and Volunteer were all offered and all
  matched nothing. `EMPLOYMENT_TYPE_ALIASES` keeps the ~200k rows spelling it "full-time"
  reachable - a filter that only knows the new id silently loses the whole existing index.
- `is_campus_url()` flags postings from student/early-careers boards, and
  `discover_campus_boards.py` finds the *separate* boards employers run alongside their main
  site (higher.gs.com/campus, /students-and-graduates). Those roles are frequently absent
  from the board we scrape, and no amount of parsing recovers a posting never fetched. It
  probes only hosts a target already names and keeps only boards that verifiably list roles
  - the discipline that separates discover_targets.py from the generators of ADR 015.
- `org_type` is decided by explicit text first ("founding engineer", "Fortune 500"), then by
  how many roles the employer's board returned - free, already counted, and a better signal
  than any title: a board with 400 open roles is not a startup whatever its copy says.


## Probabilistic signals (`inference.py`)
The explicit extractors answer "what does this posting say". For most eligibility signals
the answer is "nothing", and that is not an extraction bug - it is how postings are
written. `visa_supported` is stated on 0.2% of the live index. A feed gated on the literal
statement showed a candidate **three roles**; the same feed on inferred likelihood shows
**63,844**.
- **Sponsorship is a country prior, not a keyword.** An Indian role advertised to Indians
  has no reason to mention a visa. A US posting usually only mentions it to *refuse* it,
  because the H-1B lottery makes it expensive - so silence there leans negative (prior
  0.20). Singapore/Hong Kong/UAE roles at global firms almost never mention it because an
  Employment Pass is the ordinary route and firms run whole regions from those cities
  (0.82–0.85). The EU mentions it most, since Blue Card / highly-skilled-migrant routes are
  named processes (0.55–0.70). Measured averages on the live index match these priors.
- Relocation or visa-*support* language lifts any prior to 0.80 (an employer does not offer
  to move someone it cannot hire); a scarce specialism (quant, silicon, research) adds
  0.25; clearance/citizenship requirements return **0.0 outright**, not a low probability.
- **The rule that makes this safe: a deduction can never pass for a fact.**
  `visa_supported` keeps its tri-state meaning and is never overwritten; the card shows a
  filled "SPONSORS VISA" badge only for a statement and a dashed "LIKELY SPONSORS" one
  (with the reason on hover) for an estimate; the scorer ranks stated > likely and orders
  the likely by odds; `inferred_signals[]` records which signals were deduced and the
  scorer discounts a match made on one.
- **An inference must never *exclude*.** The education pushdown admits rows whose
  requirement was inferred and lets the ranking do the work. This was got wrong once: 31k
  rows carry an inferred degree requirement against ~2,700 that state one, so hard-filtering
  on it lost a candidate ten times more roles to our guess than to any employer's actual
  rule - and it landed on exactly the people an education filter exists to serve.
  **One deliberate exception (Oct 2026): `education_field`.** Fields whose qualification is
  a gate (engineering, data/AI, nursing for nurse titles, law, physician, core finance,
  school/higher-ed teaching: `inference._FIELD_REQUIRES`) infer their degree and mark it
  `education_field`, which the pushdown does *not* bypass. College dropouts looking for
  sales roles and apprenticeships were being shown silent engineering postings. Technician
  titles in those fields infer a diploma (ranking only); apprenticeships, trainees and
  helpers infer nothing. Trades / allied health infer a vocational floor that only ranks.
- **Oct 2026 defaults** (labelled estimated everywhere, never overriding a statement):
  - Sponsorship: the **US is "no" unless stated** (`us_default`, 0.10), except specialised
    roles (`scarce_skill`) and startups hiring remote on contract / hire-anywhere
    (`startup_flexible`). Skilled-shortage markets (DE, NL, IE, CA, AU, NZ, Nordics,
    Baltics, Gulf, JP) default to likely. A multinational with global capability centres
    (`_GCC_EMPLOYER_RE`, matched on company name) is capped low for a generic role
    (`mnc_local_hiring`: it staffs from the candidate's own country), not for a
    specialised one. Junior/new-grad/intern roles are discounted everywhere.
  - Work arrangement: physically-bound fields (wards, kitchens, sites, warehouses,
    classrooms) default to `on_site`, marked `work_arrangement` in `inferred_signals` and
    shown as "Onsite (likely)".
  - Clearance: `none` unless the posting names one (incl. UK SC/DV, AU NV1/NV2, Public
    Trust); bare "SCI" no longer matches (spinal-cord-injury nursing was "TS/SCI").
  - Education extraction takes the **lowest** level named ("BS/MS/PhD" is bachelors).
- `tech_stack` now holds **skills for every field** (`hierarchical_tagger.extract_skills`):
  the developer/vendor list plus every skill in `taxonomy.SKILL_AREAS` except "ways of
  working", each word-gated so ~400 patterns cost ~0.1ms on a description that names none.
- Backfill: `retag_jobs.py --inference [--apply]` re-applies these defaults to stored rows
  from their columns (no descriptions are stored), never touching a stated value, and
  writes `inference_undo_<stamp>.json`.

## Level rules and who sees what (feed-eligibility accuracy audit, Oct 2026)

- Title rank words: an explicit entry marker (junior, jr, entry level, trainee, new grad, fresher) beats the rank words around it ("Junior Art Director", "Entry Level Marketing Lead", "Jr/Sr Engineer" are entry), except vp/chief/head of. "Senior Graduate Program Manager" stays senior. Ordinary senses are stripped first (`taxonomy.strip_non_rank_senses`): Senior Living, Principal's Office, Lead Generation, Camp Staff, Junior High.
- Engineering/General/Group manager and distinguished/technical fellow are senior. Managers with reports (district, area, kitchen, call centre, operations...) never read as entry from a stray "0-2 years" (`taxonomy._TITLE_MANAGER`).
- Apprenticeship and first-job words in German/French/Spanish/Japanese (Ausbildung, Azubi, duales Studium, alternance, apprenti, Berufseinsteiger, jeune diplome, 新卒, インターン) map to internship/new_grad. "No experience required" / "freshers welcome" with no years reads junior.
- `feed_index.SENIOR_TITLE_SQL_FALLBACK` is the one title regex (Postgres `\m`/`\M`, Python `\b`); `dashboard.SENIOR_TITLE_SQL` is the same string. `grade` bit 4 = manager title (`MANAGER_TITLE_SQL`).
- Engine: a person with at most 2 years (not studying) no longer sees senior-typed, senior-titled or people-manager rows; the years ceiling is one year soft (`yoe <= hi + 1`); new-grad roles are hidden from 2+ YOE; for early-career profiles placeholder "mid" rows move to the far band and stated entry rows (graduate/trainee/junior/intern) lead it. The SQL fallback (`?engine=sql`) shares the title regex but not these engine-only rules.
- Tests: `tests/test_level_rules.py` (table in `tests/level_cases.py`), `tests/test_feed_eligibility_accuracy.py` (real-user mechanical-graduate regression, student/senior personas; SQL regression runs with `FEED_SQL_REGRESSION_DSN`). Audit: `scripts/audits/persona_level_audit.py <dsn>`. Backfill: `python retag_jobs.py --title-levels [--apply]` (dry run on the prod snapshot moves about 5,200 rows across the entry/mid/senior line).
### Locations, categories and SQL parity (second pass)

- `place_resolver.py` places rows the text classifier leaves `unspecified` (about 7% of live rows): feed prefixes (`IND-BLR-...`, `US FL JAX 347`) are facts; a bare ambiguous name (Manchester, Cambridge, Birmingham, Stafford) or an empty location is settled by the employer's country when at least 90% of its 5+ placed rows share one. Employer-derived placements are deductions: the backfill adds `location_scope` to `inferred_signals`, and the engine treats such a row as "same country" (never an exact place match). `python retag_jobs.py --infer-locations [--apply]` (dry run: 10,828 of 38,139 unplaced rows on the prod snapshot; 9,199 by employer, 1,494 by prefix, 135 ambiguous names settled). Genuinely unknown rows stay `unspecified`: reachable, ranked after the guessed-country rows, never exact for a single-country profile.
- Facts are read at ingest too (2027-01-01): a country written in front (`USA VA Arlington`, `CHN-Xinjiang-Urumqi`) and, when the location is blank or "2 Locations", the place in the posting's own link (`place_resolver.url_place`: Workday, SuccessFactors). Deductions run nightly (`retag_jobs.py --infer-locations`), and a scrape that reads the same text again keeps them (`scraper.PLACE_SQL`). A deduced country is never evidence for the next deduction.
- Categories: rows filed at a parent ("Project Engineer" at `engineering`) rank as the parent category (as close as a sibling of a pick). Discipline-engineering phrases (mechanical/civil/chemical/electrical engineering, draftsperson, BIM modeler, ...) now reach their leaves. Hand-labelled sample of 4 titles from each of the 26 largest leaf categories: about 91% right; the errors are description-only classifications of generic titles ("Operator" under legal/compliance, "Store Leader" under marketing).
- SQL fallback (`?engine=sql`) now applies the same early-career and experienced rules as the engine (years ceiling +1, senior/manager titles out for at most 2 years, new-grad hidden for 2+ years, manager titles out for students). `scripts/audits/feed_index_parity.py`: 18/18 cases identical on the 542k-row snapshot. Engine-only: guessed-mid demotion and the parent/ancestor ordering (ranking, not eligibility).


## "Full time" is bounded by stated years (2026-12-03)

`suitability_scorer._full_time_for`: for a profile past its first job, `full_time` expands without
`senior`/`lead_exec` up to 3 years and without `lead_exec` up to 5. A `leadership_track` or unstated
experience keeps the whole ladder. Those roles stay in the feed below the exact set.

## A description cannot make a role a data or AI one by itself (2026-12-31)

When a title names no field, the field comes from the description. At a data or AI company every description
says data and AI, so "Client Manager" was filed under data and "APAC Tax Lead" under AI, and both led those
feeds. Two rules in `taxonomy.py`:

* `_TITLE_ONLY`: words that name the field in a title and mean little in a description (tax, policy,
  recruiting, partnerships, client manager, trust and safety).
* `_not_a_technical_title`: a title that names a subject, none of it technical, never takes `data_ai` or
  `engineering/software` from its description. "Intern" and "Analyst II" name no subject, so they still do.

On one 735-role AI company board 29 roles moved. The weekly `retag_categories` step re-files stored rows.
