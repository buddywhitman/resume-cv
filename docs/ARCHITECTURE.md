# Employed by GuaqAI - architecture and algorithm

How a job gets from an employer's careers page into somebody's feed, and every decision
made on the way. Written to be read top to bottom.

Two things this document tries hard to be:

* **Exact.** Where a gate is a regex, the regex is quoted. Where a threshold is a number,
  the number is given and so is the measurement that chose it.
* **Honest about what is *not* here.** There is no LLM anywhere in the pipeline, nothing
  crawls the open web, and several plausible-sounding mechanisms were tried, measured and
  removed. Those are recorded too, because the most expensive mistakes in this codebase
  have been re-attempts of things that already failed.

---

## 1. What the system actually is

A **verification pipeline over a known catalogue**, not a web crawler.

```mermaid
flowchart LR
    A["targets.json<br/>~10,000 employer boards"] --> B["scrape run<br/>every 8 hours"]
    B --> C["quality gate<br/>is this a real posting?"]
    C --> D["enrichment<br/>regex classification"]
    D --> E[("Postgres<br/>jobs table")]
    E --> F["feed query<br/>per-user filters"]
    F --> G["scorer<br/>TF-IDF + rules"]
    G --> H["/api/jobs"]
    I["discovery<br/>4 mechanisms"] --> A
    E --> I
```

The loop at the bottom is the important part: scraping produces URLs, URLs produce new
targets, new targets produce more scraping. That is the only sense in which the system
"grows by itself".

**Scale, as measured on 2026-09-10:** 9,992 targets tracked, ~500,000 active postings,
11,577 distinct employers with at least one live role.

---

## 2. Where targets come from

Four mechanisms, in descending order of trust. Every one of them ends at the same gate:
**a candidate is only written after it has been fetched and shown to return real roles.**

```mermaid
flowchart TD
    subgraph seeded["Seeded - needs something we already have"]
        A1["discover_targets.py<br/>reads ATS URLs out of<br/>postings already ingested"]
        A2["repair_targets.py<br/>re-detects an employer<br/>that migrated ATS"]
        A3["discover_campus_boards.py<br/>student boards on hosts<br/>a target already names"]
    end
    subgraph seedfree["Seed-free"]
        B1["discover_ats_tenants.py<br/>reads the vendor's OWN<br/>published tenant directory"]
    end

    A1 --> V{"Live probe:<br/>does the board answer<br/>AND return roles?"}
    A2 --> V
    A3 --> V
    B1 --> V
    V -- no --> X["discarded<br/>(costs nothing to<br/>rediscover later)"]
    V -- yes --> N{"Identity check"}
    N -- "shared ATS slug<br/>(greenhouse/lever/…)" --> W["WEAK - a slug proves nothing.<br/>6 recorded mis-resolutions."]
    N -- "employer's own hostname<br/>(careers.acme.com)" --> S["STRONG - the hostname<br/>is the proof"]
    N -- "vendor directory +<br/>board's own JSON-LD name" --> S
    W --> M["manual confirmation<br/>before writing"]
    S --> T["written to targets.json"]
    M --> T
```

### 2.1 The identity trap - the most expensive recurring bug

A slug on a shared ATS host proves **nothing** about who owns it. Six employers have been
mis-resolved this way, every one to a *live board with real jobs on it*, so no content
check would have caught them:

| target id | resolved to | actually |
|---|---|---|
| `us-bancorp` | greenhouse `us` | itel International |
| `galaxy_eye` | greenhouse `galaxy` | Galaxy Digital, Boston |
| `fi-money` | lever `fi` | a New York company |
| `knight-swift` | smartrecruiters `knight` | Knight Gayles (healthcare staffing) |
| `tcs` | greenhouse `tcs` | Thornbury Community Services (UK nursing) |
| `oliverwyman` | lever `oliverwyman` | a San Francisco startup |

**Rule:** never probe the bare first word of a target id as a slug. Trailing tokens may be
dropped only when they are a corporate form or a geography (`ai`, `ab`, `technologies`,
`india`) - never the distinctive half (`swift`, `bancorp`, `eye`, `money`).

`discover_ats_tenants.py` inverts the question and is therefore safe: it learns that slug
`foo` exists, then reads the employer's name out of that board's own `Organization`
JSON-LD. `1647` turns out to be "Engineer Up"; the slug never had to be guessed.

### 2.2 Rejected discovery mechanisms - do not retry

| approach | why it fails |
|---|---|
| **Certificate Transparency** (crt.sh) | Blind to both ATS shapes. Subdomain-per-tenant vendors use **wildcard certs** - `%.myworkdayjobs.com` returned 124 names, every one infrastructure (`dr`, `cp2-wd10`), not one employer. Path-per-tenant vendors (`jobs.lever.co/<slug>`) have no tenant hostname at all. |
| **Guessing `www.<id>.com/careers`** | ADR 015. 3,335 of 4,962 hostnames never existed. |
| **Widening TLD guesses** (`.se`, `.ca`, `.cn`…) | Matches unrelated organisations sharing a short name: `drdo.se`, `cpp.se`, `dehaat.cn` all "verified" by title match. |
| **HTML-fingerprinting Indian IT careers pages** | Every one is a JS shell naming no ATS. |
| **Breezy's sitemap as a tenant directory** | It is their marketing site. Checked, not assumed. |

---

## 3. One scrape run

```mermaid
flowchart TD
    S["cron: 0 */8 * * *<br/>flock -n /tmp/job_scraper.lock"] --> R["target_resolver.sync_targets()<br/>merges + appends, never removes"]
    R --> B{"backoff_hours(consecutive_failures)<br/>elapsed?"}
    B -- no --> SK["deferred this run<br/>(never disabled)"]
    B -- yes --> IL["interleave_by_method()<br/>round-robin across scrape_method"]
    IL --> SEM["asyncio.Semaphore(SCRAPE_CONCURRENCY=12)"]
    SEM --> DNS{"host_resolves()?"}
    DNS -- "NXDOMAIN only" --> ERR["health: error<br/>'hostname does not resolve'"]
    DNS -- yes --> UNR{"target.unresolvable?"}
    UNR -- yes --> SKIP["skipped silently<br/>writes no health row"]
    UNR -- no --> D["dispatch on scrape_method<br/>(33 registered scrapers)"]
    D --> TO{"finished within<br/>TARGET_TIMEOUT_SECONDS=300?"}
    TO -- no --> T2["health: timeout"]
    TO -- yes --> Q["quality gate, per posting"]
    Q --> DESC{"scrape_method in<br/>BULK_VENDOR_METHODS?"}
    DESC -- no --> BF["backfill_descriptions()<br/>for postings NOT already in Postgres"]
    DESC -- yes --> NOBF["skipped - handed to<br/>backfill_descriptions.py out of band"]
    BF --> INS["insert_many() - upsert on fingerprint"]
    NOBF --> INS
    INS --> TS["touch_seen(seen_fps)<br/>last_seen_at = NOW(), is_active = TRUE"]
    TS --> P{"STALE_PURGE_ENABLED<br/>AND status ok<br/>AND jobs_kept > 0?"}
    P -- yes --> PG["purge_stale_target_listings()<br/>retire rows older than scan start"]
    P -- no --> H
    PG --> H["record_target_health()"]
```

### 3.1 Backoff - a schedule, never a disable

```
consecutive_failures < 3   → 0h    retry every run
                    < 6    → 16h   roughly every other run
                    < 12   → 48h
                    ≥ 12   → 168h  weekly
```

`record_target_health` resets the counter to **0 on any success**, so a source that comes
back heals itself with no intervention. Keeping that reset is load-bearing.

### 3.2 Why the run is interleaved

`targets.json` is in discovery order, so a bulk acquisition appends thousands of
same-vendor targets contiguously - `discover_ats_tenants.py` added 7,073 JazzHR boards at
once, and later 4,575 HiringThing boards; the two are ~79% of a 14,737-target catalogue. Every concurrency slot would then hold the same vendor for
that whole stretch, which is measured to cause timeouts (ABB, Accenture, BNY and Blizzard
all completed interleaved and all timed out clustered). `interleave_by_method()` is a
deterministic round-robin - no RNG, so two runs schedule identically and a failure stays
reproducible.

### 3.3 Politeness is per-vendor when one vendor backs thousands of targets

`SCRAPE_CONCURRENCY` is **not** a rate limit - it bounds sockets and Chromium pages across
*different* hosts. JazzHR is the first vendor where one ATS backs thousands of targets, so
it has its own gate (`JAZZHR_CONCURRENCY`, `JAZZHR_DELAY=0.3s`). HiringThing has the same
shape and the same gate (`HIRINGTHING_CONCURRENCY`, `HIRINGTHING_DELAY`) - its hundreds of
reseller hostnames are cosmetic, one origin serves them all.

That gate deliberately defaults to *equal* `SCRAPE_CONCURRENCY`, not lower: the per-target
task takes the global semaphore **first** and the vendor gate **second**, so a narrower
gate does not slow the vendor down - it parks the difference *holding global slots* and
throttles the entire run to gate width.

---

## 4. The ingest quality gate

Every source funnels through one choke point. Order matters: **clean, then validate**, so
validation always judges the value that will actually be stored.

```mermaid
flowchart TD
    A["raw title + url"] --> C["clean_job_title()"]
    C --> C1["strip HTML entities<br/>strip leading ISO dates<br/>strip Location:/Salary: markers<br/>strip trailing 'N days ago'"]
    C1 --> U{"is_valid_job_url(url)"}
    U -- "empty / javascript:; / #" --> X1["DROP"]
    U -- "_PARKED_DOMAIN_HOST_RE<br/>hugedomains, afternic, sedo…" --> X2["DROP"]
    U -- "_NON_JOB_SECTION_RE<br/>/press /privacy /about /blog…" --> X3["DROP"]
    U -- "_GENERIC_LANDING_PATH_RE<br/>bare /careers, /jobs, site root" --> Q{"_has_job_identifier(query)?<br/>e.g. ?gh_jid="}
    Q -- no --> X4["DROP"]
    Q -- yes --> T
    U -- "specific job URL" --> T{"_NOT_A_POSTING_RE?"}
    T -- "'talent community', 'register<br/>your interest', 'general application'" --> X5["DROP"]
    T -- no --> H{"_ATS_HOST_RE matches?"}
    H -- "yes - greenhouse/lever/workday/…" --> K["KEEP<br/>a row on an ATS host is a<br/>posting by construction"]
    H -- no --> R{"reads_records(method)?"}
    R -- "yes - JazzHR, SuccessFactors, Phenom…<br/>on the employer's own host" --> K
    R -- "no - links off a page" --> N{"_ROLE_NOUN_RE or _CJK_ROLE_RE?"}
    N -- yes --> K
    N -- no --> X6["DROP<br/>scraped off a generic page and<br/>never names a role"]
```

### 4.1 Why the two tiers are load-bearing

Applying the role-noun bar to ATS rows "for consistency" rejects ~7% of structured-API
rows - almost all legitimate Korean, Japanese, Portuguese and German postings. The
untrusted tier keeps it because those rows came off a generic company page; the old
exact-match blocklist is why 65.7% of the live feed was once "Overview", "Neck Creams" and
"1-800-MY-APPLE".

### 4.2 Two gates that are decided on the URL, not the title

* **Parked domains.** A lapsed domain gets squatted and the parking page scrapes as a
  careers page. One such row is titled *"How do I transfer to another registrar such as
  GoDaddy?"* - which clears the role-noun bar **honestly**, because *registrar is a real
  job* (university registrar, medical registrar). Tightening the title rules would reject
  genuine registrar postings; a domain marketplace never serves a posting under any title.
* **Talent communities.** Employers publish those through their own ATS, so they arrive
  with a `myworkdayjobs.com` URL and the ATS shortcut waves them through.
  `_NOT_A_POSTING_RE` applies to **both** tiers and is deliberately narrow - "Talent
  Acquisition Partner" and "Community Manager" are real jobs.

---

## 5. Enrichment - what happens to a posting at ingest

Runs inside `JobPosting.__post_init__` → `enrich()`. It used to run *nowhere*: the tagger
existed and its only caller was a manual script, so 12.4k rows went in 100% tech / 100%
yoe 0 / 100% no stack.

```mermaid
flowchart TD
    A["title + location + description"] --> B["clean_job_title()"]
    B --> C["taxonomy.classify_category()<br/>226-node tree → category_path"]
    C --> D["EXP_LEVELS ladder → role_type<br/>internship|new_grad|junior|mid|senior|lead_exec"]
    D --> E["leadership pass (orthogonal)<br/>ic | manager | unknown"]
    E --> F["sector_adapters.DOMAIN_MATCHERS<br/>→ industry_domain (18 buckets)"]
    F --> G["classify_market_location_scope()<br/>→ location_scope"]
    G --> H["hierarchical_tagger<br/>yoe_min, grad_year, tech_stack,<br/>education_req, clearance_req,<br/>work_arrangement, visa_supported"]
    H --> I["inference.py<br/>fills SILENCE with odds"]
    I --> J["compensation.parse_compensation()<br/>employer-STATED pay only"]
    J --> K["compute_fingerprint() = sha1(url)"]
```

### 5.1 Rules inside that pipeline that have each cost a real bug

| rule | why |
|---|---|
| **Longest-phrase-wins-and-consume**, not one big alternation | ~1,800 keywords in one regex is slow and gives no longest-match guarantee. This is what resolves "IT Support" vs "Customer Support", "Solution Architect" (software, despite the name), "Security Guard" vs security engineering. |
| **Description credit per category is capped** (`_DESC_CAP`) | Without it a description saying "partner with marketing and sales" thirty times outvoted the title and "Senior Backend Engineer" classified as marketing. |
| **Domain ties break on earliest match position in the *title*** | A title names the role first and its subject after - "Sr. Counsel, Datacenter Infrastructure" is a lawyer. Ties used to fall to dict order, which always handed them to `tech`. |
| **`strip_non_rank_senses()` runs before any ladder match** | `partner` put 73 ordinary sales jobs at lead_exec; `staff` made "Staff Nurse" and "Kitchen Staff" senior. Not expressible as a lookbehind (variable width) or lookahead (unbounded words before the noun: "Staff Memory Circuit Design Engineer"). |
| **An explicit level in the title beats a YOE phrase** | YOE is usually a nice-to-have lifted from a description ("2+ years preferred"); overriding on it demoted senior roles to junior. |
| **Rank and leadership are separate passes** | One table forced an impossible precedence: generic "manager" above "senior" made "Senior Product Manager" mid; below it made "Engineering Manager" an IC. |
| **`DOMAIN_SCAN_CHARS = 12000`, everything else reads the WHOLE description** | `PRIMARY_DOMAINS` was 170–210ms of a ~250ms total and the domain is decided by the title anyway. A blanket `[:8000]` cap is why `visa_supported` was NULL on 186,236 of 186,250 rows - sponsorship is closing boilerplate. Measured 353ms → 43ms with strictly more signal. |

### 5.2 Location scope - most-specific-signal-first

```mermaid
flowchart TD
    A["location string"] --> S1{"1. explicit country<br/>in a whole segment?"}
    S1 -- yes --> C1["country code"]
    S1 -- no --> S2{"2. US state or<br/>CA province token?"}
    S2 -- yes --> C2["us / ca"]
    S2 -- no --> S3{"3. _REMOTE_RE matches?"}
    S3 -- yes --> R1{"country named beside it?<br/>'US Remote', 'Remote - US'"}
    R1 -- yes --> C3["that country"]
    R1 -- no --> R2{"restricting region?<br/>EMEA / APAC / LATAM"}
    R2 -- yes --> C4["multiple"]
    R2 -- no --> R3{"unambiguous city?<br/>'San Francisco (Remote)'"}
    R3 -- yes --> C5["that city's country"]
    R3 -- no --> C6["remote"]
    S3 -- no --> S4{"4. unambiguous city?"}
    S4 -- yes --> C7["that country"]
    S4 -- no --> S5{"5. multi-market marker?"}
    S5 -- yes --> C8["multiple"]
    S5 -- no --> C9["unspecified"]
```

Three traps encoded here:

* **`CA`, `IN`, `DE`, `GA` are both countries and US states.** Resolved *by position*:
  ISO-prefixing feeds put the country first (`US,CA,San Jose`), a US address puts the
  state after the city (`Hawthorne, CA`). Without this every Californian job read as
  Canadian.
* **`unspecified`, never `remote`, when unknown.** The old fallback put 32.8% of the index
  in `remote`, mostly on-site US jobs.
* **`in` is India's alias and also an English preposition.** Step 1 escapes it by matching
  whole comma-separated segments. When the "country beside remote" rule was added at word
  level it lost that protection and immediately reclassified 13 `Remote in EMEA` rows as
  **India** - `_NOT_A_COUNTRY_WORD` is the fix.

**Do not generalise this function further.** A previous attempt ("any country name before
any US state token is a city") changed 646 rows and most were regressions: `FL 7` read as
Florida, `USA - New York - Malta` became Malta, `Brazil, PA, Juruti` became US.

---

## 6. Fact versus deduction - the rule the whole product rests on

Most eligibility signals are simply **not stated**. `visa_supported` is explicit on 0.2%
of the index. A feed gated on the literal statement showed a candidate **three roles**.

```mermaid
flowchart LR
    A["posting text"] --> B{"does it SAY?"}
    B -- yes --> C["stored as fact<br/>visa_supported = TRUE/FALSE<br/>salary_min/max/currency/period"]
    B -- no --> D["inference.py<br/>country prior + modifiers"]
    D --> E["visa_likelihood 0..1<br/>+ visa_basis<br/>+ name added to inferred_signals[]"]
    C --> F["filled badge<br/>'SPONSORS VISA'"]
    E --> G["dashed badge<br/>'LIKELY SPONSORS' + reason"]
    F --> H["scorer ranks stated ABOVE likely"]
    G --> H
```

**Sponsorship is a country prior, not a keyword.** An Indian role advertised to Indians has
no reason to mention a visa. A US posting usually mentions it only to *refuse* it, because
the H-1B lottery makes it expensive - so silence there leans negative (prior 0.20).
Singapore/Hong Kong/UAE sit at 0.82–0.85 because an Employment Pass is the ordinary route.
The EU mentions it most (0.55–0.70) because Blue Card routes are named processes.

Modifiers: relocation or visa-support language lifts any prior to 0.80; a scarce specialism
(quant, silicon, research) adds 0.25; **a clearance or citizenship requirement returns 0.0
outright**, not a low probability.

**An inference must never *exclude*.** Got wrong once: 31k rows carry an inferred degree
requirement against ~2,700 that state one, so hard-filtering on it lost a candidate ten
times more roles to our guess than to any employer's rule - and landed on exactly the
people an education filter exists to serve.

### 6.1 Compensation - why not levels.fyi

| | levels.fyi | employer-stated (what we do) |
|---|---|---|
| access | no public API; scraping against terms | already in the posting text |
| keyed on | company + **internal level** ("L5", "IC3") | the posting itself |
| can we map it? | no - a title does not give an internal level | n/a |
| status | **rejected** | ~26.4% of postings, 43% of US roles |

`levels_fyi_benchmark.py` used to sit in the repo doing exactly the wrong thing: a
hand-written table of invented ranges labelled "Levels.fyi Benchmarks", with a currency
typo (`S$45k - £75k`), called from nowhere. Deleted, with a test keeping it deleted.

`compensation.py` anchors on pay context, rejects disqualifying context (revenue, funding,
valuation), and refuses anything outside per-period, per-currency plausibility bounds.
Three real errors it had to learn:

1. **`$43,500 - $48,333 MXN` stored as USD** - 23× overstated. `$` is a family of
   currencies; a trailing ISO code overrides the symbol.
2. **`$105,000 annually` stored as monthly** - "Monthly internet allowance" appeared
   earlier in the window and the period list was checked in fixed order. Period is now
   chosen by **proximity** to the amount.
3. **`$75,000–$85,000` stored as monthly** from a "Monthly work-from-home stipend" 85
   characters away. A qualifier only qualifies a number it is **next to**
   (`PERIOD_MAX_DISTANCE = 30`).

---

## 7. Liveness - what keeps the index current

```mermaid
flowchart TD
    A["scan_start_time = now()<br/>stamped BEFORE the first request"] --> B["scrape returns rows"]
    B --> C["quality gate → seen_fps[]"]
    C --> D["touch_seen(seen_fps)<br/>last_seen_at = NOW()<br/>is_active = TRUE"]
    D --> E{"purge guard"}
    E -- "status != ok" --> N1["no purge"]
    E -- "jobs_kept == 0" --> N2["no purge"]
    E -- "dry run" --> N3["no purge"]
    E -- "all clear" --> F["retire rows with<br/>last_seen_at < scan_start_time"]
```

### 7.1 `last_seen_at` meant *first* seen, and that broke every staleness measure

The ingest loop skips fingerprints already in Postgres, so a re-confirmed posting never
reached the upsert that refreshes the column. A role a board had listed unchanged for
months carried a months-old timestamp. **117,239 active rows appeared "unseen for 14
days"** - and probing 220 of them found **92% still open**. A purge keyed on that column
would have deleted ~168,000 live jobs and reported it as cleanup. `touch_seen` fixes the
column; only then does any purge built on it mean anything.

### 7.2 Order is load-bearing

`touch_seen` runs **before** the purge. Reversed, every re-confirmed row would be retired
and immediately revived, churning `is_active` across the catalogue twice a day.

### 7.3 The purge is self-correcting by design

`touch_seen` sets `is_active = TRUE`, so a row retired in error revives on the next scrape
whose board lists it - at most one cron cycle of exposure, never permanent. That property
is what makes it safe to be wrong.

Validated on a real target: of rows that actually left the feed, **82.9% were dead**
(404/410 or a "position has been filled" page); of rows kept, **0% were dead**.

> **Measurement warning recorded here because it nearly caused a disaster.** A first probe
> said the purge was deleting live jobs (73% of sampled retired rows probed alive). It was
> wrong: 287 of that target's URLs are held by 2–3 duplicate rows each (legacy, pre-ADR-020
> fingerprints), so a random sample of *inactive* rows kept drawing duplicates whose live
> twin was still active. **While a table holds duplicate rows per URL, any per-row liveness
> measurement must deduplicate first or it measures the wrong row.**

---

## 8. The feed query

`build_scored_jobs()` builds one SQL statement: eligibility in `WHERE`, preferences as a rank
expression (`feed_rank_sql`), `ORDER BY tier, rank DESC, scraped_at DESC` and
`LIMIT page_size OFFSET page*page_size`. **Nothing is filtered in Python after the limit**:
that was this codebase's most-repeated bug (ADR 010) - the newest-1500 window was all tech,
so every non-tech domain filter returned literally zero while ~19,500 matching rows sat in
Postgres. The per-card match % is computed in Python on each page, with the chips folded in.

### 8.1 Eligibility excludes; everything else ranks

The feed is **every role the person is eligible for**, ranked; scrolling far enough reaches all
of it (`page`/`page_size`, `LIMIT/OFFSET` over the ranked set, `FEED_PAGE` = 200).

* **Only a stated disqualifier excludes** (the SQL `WHERE`): a stated degree above theirs; a
  stated number of years, or a title-stated level ("Senior", "Engineer III"), above their
  range; for someone still studying (`still_studying`), any role stated above entry level;
  new-grad programmes for students far from graduating and internships for experienced
  professionals (each lifted by ticking that level); work-authorisation routes; sources they
  turned off. A posting that is *silent* is not evidence: inferred education, and rows whose
  level and years are both the classifier's placeholders (`'experience'` and `'seniority'`
  in `inferred_signals`), stay. 158,073 historic rows were marked `'experience'`.
* **Preferences and chips only rank** (`feed_rank_sql`), never exclude: field, city, country,
  level, hours & contract, work mode, company type, paid. Tiered points, each layer worth
  more than everything below it can add: tracked company 5000; in your field area 400 (+40
  exact pick / +30 its family / +20 parent / +10 top level / +0 adjacent field); your level
  150 (widened 100); each explicit chip 60 (30 when the posting does not say); your city,
  chosen country or remote 50; small tie-breakers (stated years in range, home over abroad,
  stated sponsor). A field the posting never stated earns 0 and sinks. So a TPM in Bengaluru
  comes first, then product roles in Bengaluru, then adjacent fields in Bengaluru, then TPM
  elsewhere in India, then everything else they can take. A picked city narrows its own
  country (most profiles store `["bengaluru"]` with `["in"]`); other countries count whole.
* **Exact matches first, then a "similar roles" card** (`feed_exact_sql`): a row within the
  parent of the field picked *and* in a place named (city, country, remote) is exact. The
  order is `tier, is_exact DESC, rank DESC`, the count query also returns `exact_total`, and
  the browser puts a full-width "That's all the exact matches we could find. Now showing
  similar roles..." card after that many rows (both layouts; best-match order only). No field
  or place picked: `exact_total` is null and there is no card.
* **Needs sponsorship everywhere** (`needs_sponsorship_everywhere`: an F-1 student who named the
  US with "need sponsorship" and nowhere else): no authorised home, but the routes still run with
  an empty one, so roles that state they will not sponsor stay out. Never answering still
  restricts nothing.
* **Abroad:** a stated sponsor ranks up; an employer that already hires where the person
  lives ranks down (−300), since it routes foreign applicants to its local office.
* **A guessed level ranks below a stated one.** Two thirds of the index carries a level the
  classifier guessed (`'seniority'` in `inferred_signals`; a silent posting is filed "mid,
  2 years"). Stated exact level 150, stated widened 100, guessed fit 50 (`RANK_LEVEL_GUESS`).
* **Places are lists.** `location_scopes` (TEXT[], `sector_adapters.location_scopes`) holds
  every country a role can be worked from: "Bengaluru; Singapore" → `[india, sg]`, "Remote -
  APAC" → every APAC country. Work authorisation and place match when ANY of them fits.
  Workday's "5 Locations" names no place: it is `unspecified` (shown, ranked low), never
  `multiple` (which matched no one and hid 29,354 roles); the posting's real places come from
  the detail JSON at ingest (`scraper.fetch_posting`/`apply_locations`) and for stored rows
  from `refresh_postings.py`. A placeholder never overwrites stored places on re-scrape.
* **A picked city matches only inside its own country** (or a row naming no country):
  Cambridge, UK is not Cambridge, MA. Short names match whole words ("Cali" ≠ California).
  The vocabulary (`taxonomy.CITIES_BY_COUNTRY`) covers 787 cities in all 197 countries;
  only those with ≥10 live roles are offered.
* **I'm feeling lucky** (`sort_by=lucky`, `feed_offbeat_sql`) is not the feed upside down
  (that is mostly postings missing fields). It leads with roles in fields unrelated to the
  person's, then adjacent fields, then their own; rows with no field last; shuffled within
  each band by a per-person, per-day seed. Still only roles they are eligible for.
* **Search is the one literal filter** (`feed_search.py`), applied inside the eligible set
  and cached like any feed (the query is part of the key). Terms are the longest known
  phrase first; every term must match, in any field (title, company, location, category,
  country, level, hours/contract, work mode, tech stack), under any spelling: synonyms
  ("swe" = "software engineer"), city spellings, accents, company acronyms and the same
  employer under several names (`entities.resolve`: "Jpmc" = "JPMorganChase"). The browser
  stops re-filtering once the server has answered that query.
* **Levels: stated vs guessed.** A level decided by years the posting states is stated, not
  guessed (145,575 rows were mis-flagged). Internship titles in other languages (Werkstudent,
  stagiaire, becario...) are stated. With no level and no years, front-line titles (cashier,
  caregiver, picker) guess junior/1 year instead of the blanket mid/2. `retag_jobs.py --levels`.
* **Digests:** one cadence per plan: Free quarterly, Pro monthly, Ultimate weekly (`digest.py`),
  in the feed's order, by email and Telegram (`render_telegram`). `digest_runner.py` runs daily and sends at most `DIGEST_DAILY_EMAIL_CAP` emails a run.
* **New-role alerts** (`role_alerts.py`): new roles at the companies in "Interested in", narrowed
  to each company's field chips (`company_alerts.matches_fields`, by category), on every channel
  that is on (email, Telegram, the Notifications tab; category `role_alerts`). Run after each
  scrape, for Pro and Ultimate (following companies is a paid feature).
* **Telegram bot commands** (`/api/webhooks/telegram`, `telegram_bot.handle_command`): /start
  (gives the chat ID), /status, /alerts on|off, /digest on|off, /feed, /unsubscribe (turns the
  Profile Telegram card off until "Turn on alerts" is pressed again).
* **Never empty:** if the eligible set is under 20 (a small market), `build_feed_relaxed`
  re-runs with the routes as a rank tier instead of a filter (`routes_as_rank`): roles they
  can take first (tier 0), the rest below (tier 1).
* **Type of role is two groups.** *Level* (Internship, New grad, Experienced: `role_type`) and
  *Hours & contract* (Full time, Part time, Permanent, Contract, Freelance: `employment_type`),
  combined as `internships OR (job levels AND hours)` (`kind_condition`). Full time is hours,
  Permanent is duration.
* **Grade suffixes set the level** (`taxonomy.title_rank_numeral`): Engineer II → mid,
  III/IV → senior. 6,587 stored rows repaired (`retag_jobs.py --rank-numerals`).
* **The browser never re-filters or re-sorts what the server sent**; it only applies search
  text and "Posted within", and keeps the server's order across pages.

### 8.2 Counting

`total_count` is a `COUNT(*)`, never `len(scored_rows)`. The scored list is capped at 1500,
so reporting its length made every broad filter say exactly "1500 jobs" beside city chips
counting the whole index and reading 12,669. Neither figure was wrong; they answered
different questions under one label.

---

## 9. Scoring

`suitability_scorer.score_job_match()` - zero-cost TF-IDF + cosine similarity, computed
**per request** against the logged-in user's profile, never stored.

Weighting is deliberately lopsided: `dashboard.py` passes `job_description=""`, so
similarity is computed over a ~4-word title and is weak, noisy signal. Measured: "Machine
Learning Engineer, Perception" scored 69 against a python/ML résumé while "Intern, AI
Engineering" scored 14, purely on which title repeated résumé keywords. Seniority is
explicitly stated by the user, reliably classified, and a hard eligibility fact - so
`KIND_ROLE_MAP` is weighted to dominate. **Do not rebalance these down without first
giving the scorer real description text.**

**No artificial floor.** It used to clamp to 45–98, so a wrong-domain, wrong-seniority job
could never read as a bad match and an empty profile looked strong on every listing. Floor
is 5; an empty profile reads ~50 (neutral), not 80 (falsely confident).

---

## 10. Health and drift

```mermaid
flowchart TD
    A["scrape finished"] --> B{"threw / timed out?"}
    B -- yes --> C["error | timeout"]
    B -- no --> D{"zero rows?"}
    D -- "yes, and a warning<br/>was logged during the scrape" --> E["error<br/>(ScrapeWarningCapture)"]
    D -- "yes, silent" --> F["empty"]
    D -- no --> G{"classify_health_status()"}
    G -- "dominant apply host<br/>changed from last run" --> H["degraded"]
    G -- "jobs_kept < 40% of<br/>historical max" --> H
    G -- neither --> I["ok"]
```

`status = ok` used to mean only "the scraper didn't throw". Microsoft's careers page
migrated to a different ATS and the target kept reporting `ok` with exactly one row - a
stray Bing search URL - for weeks.

**`degraded` targets are still scraped at full frequency.** Backoff keys off the
*mechanical* status, because a degraded target is reachable and needs watching, not
resting.

---

## 11. Deployment

```mermaid
flowchart LR
    A["git push main"] --> B["GitHub-hosted runner<br/>full test suite + Postgres service"]
    B -- pass --> C["self-hosted runner<br/>ON the edge node"]
    C --> D["cp + docker cp<br/>hot-swap into the container"]
    D --> E["docker restart"]
    E --> F["smoke test"]
```

Two operational facts that have each cost real time:

* **`docker cp` hot-swaps do not survive `docker rm`/recreate.** A recreated container runs
  whatever the last built *image* holds.
* **A deploy kills any in-flight scrape.** `docker restart` terminates the `docker exec`
  running `scraper.py`, and `flock` only prevents *overlap*, not this. A run started at
  02:30 died 2.5 minutes in and covered 219 of 9,937 targets.

The deploy file list is derived by AST-walking both entrypoints' imports
(`tests/test_deploy_manifest.py`), because it drifted three times - `db_schema.py` crashed
a deploy visibly, while `target_resolver.py` and `targets.json` were absent far longer and
failed *invisibly*.

---

## 12. Invariants - things that must not be broken

| invariant | what breaks if you do |
|---|---|
| Filter in SQL, before the `LIMIT` | Whole domains silently return zero (ADR 010) |
| `absent` must never exclude | Filters delete roles people are eligible for |
| A deduction must never pass for a fact | Someone books a flight on a visa guess |
| Never truncate JSON before parsing | 402 healthy targets reported as errors, one step from deletion |
| 403/429/5xx is not evidence of "gone" | Throttling reads as 200 dead employers |
| Run deletion tools against **production** | `MIN_PROVEN_TARGETS = 500`; a dev DSN once marked 122 live employers removable |
| Never write to Postgres inside `asyncio.gather(..., return_exceptions=True)` | Errors swallowed; reported 1,540 fetches and 0 updates |
| `tech_stack` is `text[]`, `certifications` is `jsonb` | *malformed array literal* |
| No regex through a shell heredoc | `\b` becomes a literal backspace byte; compiles, matches nothing |
| A media-query override must come **after** its base rule | Same specificity → source order wins |
| Any rule targeting a `.btn` must carry the same classes | `.btn.wide` is (0,2,0); media queries add no specificity |

---

## 13. Known gaps

* **Clerk is on the production instance (`clerk.guaqai.me`).** Google and Apple are off until
  their OAuth apps are approved. The `__clerk_handshake` churn came from the dev instance's
  third-party cookie and is gone with the first-party domain.
* **`DODO_ENVIRONMENT` defaults to `live_mode`.** Local development must set `test_mode` on purpose.
* **`brassring.com`** (IBM/Kenexa) - 2,164 jobs across 3 employers, no scraper.
* **Taleo** has no scraper; Virtusa and others sit on it.
* **Description coverage is the feed's real quality ceiling**, not the filters. Anything
  gated on a description-derived signal is limited by how many postings have been opened.
