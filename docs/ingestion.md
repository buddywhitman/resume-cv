> Part of scraper/ architecture. Index: [CLAUDE.md](../CLAUDE.md) · pipeline overview: [docs/ARCHITECTURE.md](ARCHITECTURE.md).

# Ingestion (`scraper.py`, `target_resolver.py`)

## What the catalogue numbers count (read-only prod, 2026-12-09 12:44 UTC; ledger kept in the private `Guaq-AI/guaq` repository)

Older prose in this file and elsewhere says "~5,000 employer boards". That was the catalogue's size
in October; it is not a current figure. Quote the number that matches the thing you mean:

| Number | Value | What it counts |
|---|---|---|
| Catalogue boards | 15,078 | `target_health` rows; also the entry count of `scraper/targets.json` at this commit. 12,204 had status `ok` at their last run |
| Boards with a live posting | 14,129 | distinct `target_id` on `is_active` rows (the public `boards_live` in `public_numbers.py` also excludes aggregators) |
| Employers with a live posting | 22,169 | distinct company strings, not entities |
| Live postings | 753,788 | `is_active` rows (`/llms.txt` read 753,793 later the same day) |
| Live postings seen in 24 h | 489,180 | `last_seen_at` within 24 h: a freshness measure, not a count of new roles |

Live postings by source type, same read: Workday 266,194 (440 boards), SmartRecruiters 115,112 (329),
JazzHR 82,237 (6,607), Greenhouse 37,952 (441), Oracle 27,483 (23), SuccessFactors 22,020 (87),
HiringThing 19,924 (4,184), Phenom 19,514 (17), JobSyn 16,569 (3), Ashby 14,041 (447), NHS Jobs
10,466 (1), Lever 9,383 (119). Boards here are those with a live posting; the catalogue holds more
(JazzHR 7,069 and HiringThing 4,575 configured at this commit). Counts of configured targets by
`scrape_method` change with every `targets.json` edit: count them, do not copy them.
- **`SCRAPE_ROLE_TYPE=all` is the default and means "ask upstream for everything"** (`role_search_terms()`,
  shared by the Workday/Google/Microsoft/Eightfold/HN scrapers) - see ADR 011. Each of those used to build its
  upstream query only from early-career keywords ("intern", "graduate", "sde 1", …), which is a coverage
  *ceiling*, not a filter: a senior SRE or a staff nurse at one of those employers could never enter the index
  because nothing ever asked for them. There was no "everything" setting - even `both` only unioned intern +
  new-grad terms, and Google additionally hardcoded "software" into every query. Narrow modes are kept for
  targeted re-scrapes. If you pin `SCRAPE_ROLE_TYPE` in a deployment config, you re-introduce the ceiling -
  all of `deployment/` was flipped from `both` to `all` for exactly this reason.
- `MAX_JOBS_PER_TARGET` (default 1200) bounds one target's share of a run; in "all" mode a single large
  Workday tenant would otherwise starve every other target.
- **A large share of `targets.json` was fabricated by the bulk generators** (ADR 015). 3,000 entries are
  literally `global-enterprise-1` … `global-enterprise-3000` with invented hostnames, and hundreds of real
  companies had their URL guessed as `https://www.<id>.com/careers` - `www.eicher-motors.com`,
  `www.10x-genomics.com`, neither of which exists. Measured when the catalogue held 4,962 entries (October): **3,335 of 4,962 hostnames did not resolve**. This
  is why `playwright_html` reads as "6% of targets work" - the denominator is mostly fiction, and most of a
  scrape's wall clock is spent waiting for DNS to fail. Use `python prune_dead_targets.py` (dry-run by
  default) to repair/remove; it **repairs before removing** (de-hyphenating recovers ~40% of them as real
  companies) and never touches a target that has ever produced a job, whatever DNS says today.
- `targets.json` (~2MB) is the source of truth: 15,078 entries on 2026-12-09 (see the table above), each with `id`, `tier`, `track`, `ats`,
  `scrape_url`, `scrape_method`. Adding a company = adding an entry here (see `scraper/README.md` for the schema).
- Per-target scraping dispatches on `scrape_method`: `greenhouse_api` / `lever_api` / `ashby_api` /
  `workday_api` / `google_api` / `microsoft_api` / `github_api` all hit public/hidden JSON APIs directly.
  `playwright_html` is the fallback for anything without a known API, using headless Chromium + page-hash
  change detection (`page_hashes.json`).
- `target_resolver.py` auto-discovers/backfills target entries by scanning the reference-vault folders
  (`ai/`, `hardware/`, `finance/`, ...) and formatting company names. **It runs at the start of every
  scrape and writes `targets.json`** - which is why it, not the generators, was the real source of the
  fabricated targets in ADR 015 (see ADR 022): every cleanup was undone by the next run. It now resolves
  to `None` rather than guessing, and identity-checks anything that came from outside - a 200 is not proof
  (`next.com/careers` 200s by redirecting to `apple.com`), a slug existing is not proof (SmartRecruiters
  answers *every* slug with `200 {"content":[]}`), and a *populated* board found by search is still not
  proof (search corrects typos, so the folder `felxport` resolved to Flexport's real board). Keep
  `stems_match` containment-based, not fuzzy: a typo is one edit away, so edit-distance matching passes
  exactly the cases this must reject. `--target X` skips the sync entirely - a debug run must not rewrite
  the file that decides what production scrapes.
- `scraper/generators/*.py` are one-off scripts that bulk-generated large batches of `targets.json` entries
  (10k/50k/global-2000 directories, non-tech expansion). Not part of the runtime path - only re-run when
  deliberately expanding target coverage.
- `SCRAPE_ROLE_TYPE=all` paginates properly, so `TARGET_TIMEOUT_SECONDS` (default 90, was a literal 45) and
  `WORKDAY_PAGE_DELAY` (0.4s, was 2s) matter: Workday caps page size at 20, so a deep fetch is dozens of
  sequential pages and the old budget spent 120s asleep against a 45s timeout - **every** large Workday target
  timed out with zero rows. Verified after the fix: boeing 705 roles, cadence_india 572, broadcom 360, all
  previously 0.
- **Repeatedly-failing targets are backed off, never disabled** (`backoff_hours`, ADR 018): 0-2 consecutive
  failures retry every run, 3-5 wait 16h, 6-11 wait 48h, 12+ weekly; a board that answered with no
  openings, or that we ran out of time on, waits a day at most. `target_health` used to record failures
  that nothing acted on, so a month-dead target was retried every 8h forever while healthy ones queued behind
  it. The never-disable property is load-bearing: a source that comes back heals itself, and
  `record_target_health` resets the counter to 0 on any success - keep that `THEN 0` or recovery breaks
  silently (there's a test).
- **`skill_syncer` runs at the end of every scrape.** It was dead code - nothing had ever called it - so the
  "self-improving" half of matching never happened and `SKILL_DICTIONARY` only knew hardcoded terms. Wrapped
  so a failure logs and continues; a skill-dictionary problem must not fail an ingest.
- **`prune_dead_targets.py` refuses to run against a database with <500 proven targets.** It decides removals
  partly on "has this target ever produced a job", so pointing it at a local dev DB would delete targets that
  are working in production - unrecoverable coverage loss dressed up as cleanup. Run it inside the edge-node
  container where `DATABASE_URL` is the real one.
- **A DNS pre-check runs before each target** (ADR 016): if the hostname doesn't resolve, the target is
  skipped immediately and recorded as `error: hostname does not resolve`, rather than burning the 90s timeout.
  With two thirds of `targets.json` pointing at domains that never existed, this was the biggest remaining
  time sink - measured 44.9s -> 24.6s on 80 `playwright_html` targets. It is deliberately non-destructive
  (nothing is deleted, a domain that starts resolving is picked up next pass) and treats *only* a definitive
  NXDOMAIN as failure, since a resolver timeout must not read as "this employer doesn't exist".
- **Targets are scraped concurrently** (`SCRAPE_CONCURRENCY`, default 12) - see ADR 014. Sequentially a full
  pass over the then-~4,960 targets took **~7 hours** against an 8-hour cron, so runs routinely didn't finish and
  `last_seen_at` never advanced for whatever they didn't reach: 68% of the live catalogue had gone 15-18 days
  without a refresh. Measured on the same 60 targets: 4m08s sequential vs 53s at concurrency 12 (4.7x), with
  identical results. Don't make this sequential again to "be polite" - different targets are different hosts;
  the cap exists to bound sockets and concurrent Chromium pages, not request rate to one site.
- Because of that concurrency, **`ScrapeWarningCapture` routes through a ContextVar hung off the logger
  object**, so each task collects only its own warnings (misattributing a failure would make `target_health`
  name the wrong broken source). It's on the logger rather than at module scope because `scraper.py` gets
  exec'd more than once per process (`retag_jobs.py` and the tests load it by path) and each exec would
  otherwise attach its own handler and double-count every record.
- **Two robustness rules apply to every source** (ADR 013). (1) The shared httpx client is built with
  `AsyncHTTPTransport(retries=3)`: every scraper here gives up on a target the moment a request raises, so one
  flaky TCP/TLS handshake used to cost that employer's whole catalogue - measured against careers.cisco.com,
  1 in 6 cold connections failed and dropped all ~1,175 Cisco roles. (2) A `scrape_method` with no registered
  scraper falls back to the generic Playwright path instead of returning nothing for ever - `successfactors_api`
  was configured for 9 large employers (Wipro, HCLTech, Moody's…) with no implementation for a long time.
- **Four ATS integrations were added after measuring which vendors the catalogue actually runs on**, rather
  than by picking well-known names. Each fixes a whole class of silent zeros:
  - `successfactors_api` (SAP RMK) is the only source here with **no JSON API** - it renders the job list
    server-side, which is why watching a careers page for job-shaped JSON finds nothing for these tenants.
    Two layouts are both live: `tr.data-row` (Halliburton, Knorr-Bremse) and `li.job-tile` carrying `data-url`
    (Acer). Paging is `?startrow=N` with a per-tenant page size, so measure it from page one.
  - `icims_api` - the classic `*.icims.com/jobs/search` portal serves an empty shell, but the Career Site in
    front of it exposes clean JSON on the *company's own* host at `/api/jobs?page=N&limit=100` (`limit` caps
    at 100; 200 is a 422). Each record wraps its fields in a `data` key - read the outer object and every
    field comes back empty.
  - `darwinbox_api` - common across large Indian employers. Its WAF fingerprints the **client**, not the
    headers: byte-identical requests get 200 from urllib and 403 from httpx, so this one source deliberately
    uses the stdlib client on a worker thread. It also needs the careers site's `Origin`/`Referer`.
  - **Every `phenom_api` target must carry a `ref_num`** and point `scrape_url` at the `/widgets` endpoint.
    Without either it bails to Playwright and silently yields nothing - 8 of 11 Phenom targets were in that
    state while Cisco, which had one, returned 1,000 roles. The value is in the POST the careers page makes
    on load, so read it from there rather than guessing. Two tests pin both invariants.
- **`repair_targets.py --workday-scan` finds a Workday board from the target id alone.** Workday needs
  tenant + datacentre + site and only the tenant is guessable, but the CXS endpoint distinguishes its failure
  modes - **404 = right datacentre, wrong site; 422 = wrong datacentre or unknown tenant** - so one bogus-site
  probe per datacentre locates the datacentre in ~10 requests and a company not on Workday stops there. Found
  20 boards unattended. Expect a tail it cannot place: real site names are arbitrary strings
  (`External_Career_Site_Barclays`, `Careers_at_Quantiphi`, Flowserve's `applied`).
- **`verify_targets.py` asks every configured endpoint whether it still exists**, which is the other half of
  `target_health`: health says a target produced nothing, this says whether the *URL* is the reason. It is the
  only thing that deletes from `targets.json`, so its buckets are the safety property - `live` / `empty` /
  `malformed` / `mismethod` / `gone` / `error` / `unknown`, and **only `gone` AND never-produced is removable**
  (job counts unreadable ⇒ nothing is removed at all). Four rules it has already had to learn:
  - **Run it against production, or it deletes working employers.** `scraper/.env` sets
    `DATABASE_URL=postgresql://postgres@localhost/job_alerts`, so any of these tools run from `scraper/`
    silently reads the *dev* database - 8,899 rows across 122 targets against production's 335,303 across
    ~1,900. "Has this target ever produced a job" then answers *no* for nearly everything, and every 404
    becomes a removal: one run marked **122 live employers removable** (Canon, Bose, DHL, Danaher,
    Deere, Asian Paints, CME Group…) and wrote it to `targets.json` before the DSN was checked.
    `MIN_PROVEN_TARGETS = 500` now makes `load_job_counts()` fail closed below that bar, the same rule
    `prune_dead_targets.py` already had. Run it inside the edge-node container, and treat any tool that
    decides deletions on "has it ever produced" as production-only.
  - **Never truncate the response before parsing it.** A `read(cap)` on JSON made valid Greenhouse boards
    unparseable and reported **402 healthy targets as errors** - the tool's own bug, one step from deleting
    them. Cap HTML if you like; never JSON.
  - **A 403/429/5xx is not evidence.** Only 404/410 (and Workday's 422) mean the board is gone; everything
    else is throttling, and the run prints an error breakdown so a wall of 429s is visibly a bad probe rather
    than 200 broken employers. For `playwright_html` targets a page that loads but looks empty proves nothing
    - they are JS-rendered, which is why they use Playwright.
  - **Distinguish "gone" from "configured wrong".** 25 `workday_api` targets could never be read at all: 13
    pointed at the human-facing URL (`…/en-US/SiteName`) rather than the CXS API, and 12 were not Workday
    URLs at all after the employer migrated. Both reported clean runs forever. `cxs_url_from_human()` is an
    exact transform, so applying it is a repair, not a guess - and if the derived endpoint 404s, the *board*
    is gone (that used to be filed as `error`, which meant it was never removed). A non-Workday URL on
    `workday_api` is `mismethod`: reclassified to `playwright_html`, never deleted, because the page is
    usually still a real careers page.
- **India's largest graduate employers are not on any ATS we can read, and that is a known, measured gap.**
  Mphasis, Coforge, Virtusa and Cyient are absent from `targets.json` entirely (Hexaware and Zensar are
  configured as `oracle`, Cognizant and Tech Mahindra as `custom`, re-checked 2026-12-13); TCS, Infosys, Capgemini
  and LTIMindtree are configured but point at marketing pages. Together they hire graduates in the tens of thousands, which is most of the "there are only N
  new-grad roles in Hyderabad" gap. Three approaches were tried and **all failed, so don't repeat them**:
  (1) HTML fingerprinting the careers page - every one is a JS shell that names no ATS; (2) the Phenom
  `refNum`-in-page trick - no `refNum` on any of them; (3) probing each known ATS API endpoint
  (SuccessFactors `/search/`, iCIMS `/api/jobs`, Eightfold `/api/apply/v2/jobs`, SmartRecruiters, Oracle
  CX) against their careers hosts - nothing answered. Only one was placeable at all: Virtusa is on Taleo (`virtusa.taleo.net/careersection/`, and there is no Taleo
  scraper here). Mphasis was listed here as Phenom, but careers.mphasis.com is a custom site with no `refNum`
  and no Phenom markers (checked 2026-12-13), so it needs a per-site scraper like the rest. The rest run bespoke portals - TCS iBegin/NextStep, Infosys's own career portal,
  Cognizant's - which need a per-site Playwright scraper each. That is real work, not a config fix.
- **Do not widen ATS/domain guessing to more TLDs.** Tried and reverted: probing `.se/.ca/.cn/.co.in/...`
  for a company stem matches unrelated organisations that share a short name - `drdo.se`, `dor.se`, `cpp.se`,
  `dehaat.cn`, `dribble.co.in` all "verified" by title match. Same class as the `felxport` -> Flexport and
  `splunk` -> Cisco traps: a live, populated, wrong-company board is the worst failure mode here.
- **Never probe the bare first word of a target id as an ATS slug** (`probe_employer_boards.slug_candidates`).
  Every other candidate that function emits says "the same name, spelled another way"; the first word alone
  says "some company whose name *starts* like this", which on a shared ATS host is a claim any employer who
  registered that slug first will happily satisfy. One `verify_targets --apply` run mis-resolved four
  employers this way, all to live boards with real jobs on them, so no content check would have caught any
  of them: `us-bancorp` -> greenhouse `us` (itel International), `galaxy_eye` -> `galaxy` (Galaxy Digital,
  Boston), `fi-money` -> lever `fi` (a New York company, not the Bengaluru neobank), `knight-swift` ->
  smartrecruiters `knight` (Knight Gayles, healthcare staffing). The suffix-trimming loop above it is the
  correct mechanism and reaches every legitimate shortening *by rule* - a trailing token is droppable only
  when it is a corporate form or a geography (`ai`, `ab`, `technologies`, `india`), never when it is the
  distinctive half of the name (`swift`, `bancorp`, `eye`, `money`). `tests/test_probe_slug_candidates.py`
  pins both directions. Note `stems_match` does **not** help here: it is containment both ways, so it passes
  `knight` ⊂ `knight-swift` exactly as it passes the `abb` ⊂ `abb-india` it exists to accept.
- **A migration found on a shared ATS host is weaker evidence than one on the employer's own domain.** A
  SuccessFactors board at `careers.asianpaints.com` or a Workday tenant at `bridgestone.wd5...` proves
  identity by the hostname itself; a Greenhouse/Lever/Ashby/SmartRecruiters slug proves nothing on its own.
  When `verify_targets --apply` reports migrations, the shared-host ones are worth opening before trusting.
- Scrapers disagree on how they signal failure - some return `None`, some log a warning and return `[]`. The
  Playwright fallback triggers on **either**: `None`, or zero rows with a warning logged during the scrape
  (via `ScrapeWarningCapture`). Only the `None` convention used to count, so Google's long-dead careers API
  silently produced nothing every run rather than falling back.
- **Jobsyn reads back off and admit gaps.** 4 pages at a time, 429s retried honouring
  `Retry-After`. A dropped page, a spent time budget or a read capped below the board's total calls
  `mark_read_incomplete`, so unseen listings are not purged. `max_jobs` on a target raises the cap.
- **The scraper reconnects to Postgres.** `DB.conn` pings before handing out the connection and reopens it
 with backoff (`RECONNECT_WAITS`, about 60 s), so a restart of the database no longer stops every later write
 of an hours-long run. Hold the `DB` object, not `db.conn`, in anything long-lived. A failed `touch_seen`
 marks the target `degraded` so the stale purge cannot retire a board that was never re-confirmed.
- **`target_health` records how every target's last scrape actually went** (status
  ok/empty/error/timeout, jobs found/inserted, consecutive failures, last error) - written by
  `DB.record_target_health()` from the main scrape loop, read by `python target_health_report.py`
  (`--status error`, `--never-run`). It exists because ~3,100 of the then-~4,960 configured targets produced zero rows
  and nothing distinguished "this employer has no openings" from "this scraper has thrown for a month"; the
  only signal was a WARNING in a log nobody reads. Scrapers that swallow their own fetch errors and return `[]`
  are still caught: `ScrapeWarningCapture` watches what they log during a target's scrape, so a zero-row run
  that emitted a warning is recorded as `error`, not `empty`. That avoids threading an error channel through
  ~25 independent scraper classes and works for future ones for free.
- **`status = 'degraded'` catches a source that runs clean but stopped meaning what it used to** (ADR 024).
  `ok` used to mean only "the scraper didn't throw" - Microsoft's careers page migrated to a different ATS
  and the target kept reporting `ok` with exactly one row (a stray Bing search URL) for weeks.
  `classify_health_status()` reclassifies a mechanically-`ok` run as `degraded` on either of two independent
  signals: the dominant apply-link host (`dominant_apply_host()`, majority vote so one outlier URL can't
  trigger it) changed from last run, or jobs surviving the quality gate fell under 40% of the historical max.
  `consecutive_failures`/backoff still key off the *mechanical* status - a degraded target is reachable and
  must keep being scraped at full frequency, not backed off like a dead host.
- **`repair_targets.py`/`discover_targets.py` now feed on `degraded` too, and every applied repair is
  audited** (ADR 024). `--status` defaults to `degraded,empty,error`; `load_broken()` no longer filters
  degraded rows to zero jobs, since a degraded target by definition still returns some. Every `--apply`
  writes a `target_repairs` row (prev/new config, jobs before) before mutating `targets.json`, and
  `--update-outcomes` later compares job counts and marks each `improved`/`no_change`/`reverted` - the same
  "make it visible as data, not a WARNING nobody reads" principle `target_health` itself was built on. None
  of this runs unattended yet; a weekly cron entry is proposed in ADR 024 pending confirmation, since it's a
  standing change to production. Known gap: automated re-detection only covers
  Greenhouse/Lever/Ashby/SmartRecruiters/Workable/Workday - a drifted Eightfold/Oracle/Phenom/iCIMS/
  SuccessFactors/Darwinbox target still needs a manual browser probe like the one that found Microsoft's move.
- **Dedup is by `fingerprint = sha1(url)` - the apply URL alone is a posting's identity** (ADR 020). It used
  to include `target_id` and `title`, so the same URL re-scraped with a slightly different title became a
  second row (6,423 duplicates on the live index; one Toast error-page URL stored 23 times under 23 titles),
  and two boards covering the same employer each kept their own copy of every shared role - which made
  acquiring a second board for an already-covered company unsafe. The query string is deliberately kept:
  `?gh_jid=` identifies the role on several ATSs. `dedupe_by_url.py` collapses pre-existing duplicates.
  (`deduplicate_regional_jobs()` was removed before v1: it kept only the Asia copy of any title posted in
  several regions - 116/888 Databricks, 30/701 Stripe, 19/916 Veeva real roles dropped per run, then
  retired by the stale purge. The URL fingerprint above is the only dedup.)
- **`discover_targets.py` acquires new company boards from job URLs already ingested** (ADR 019). Aggregator
  postings link straight at the employer's ATS, and each slug is a whole board we weren't scraping - 321
  verified live on first run (Cisco, GE Aerospace, Logitech, Marvell, Postman, Renesas). Every board is
  verified to answer its API *and* return roles before being written; that check is the whole difference
  between this and the generators that invented `targets.json`. Self-improving: more scrapes -> more ATS URLs
  -> more boards. Run it after a prune, not on the 8-hour cron (it makes a network call per candidate).
- **`discover_ats_tenants.py` enumerates a vendor's tenants from the vendor's own published
  directory**, which is the only discovery mechanism here that needs no seed. `VENDOR_DIRECTORIES`
  is the registry; a vendor goes in it only after its directory has been fetched and its
  tenant regex checked against the real bytes, or we'd be reintroducing ADR 015 one level up.
  Four things it has already had to learn:
  - **Certificate Transparency does not work for this. Do not retry it.** The idea is sound
    on paper - every ATS-hosted board has a TLS cert, so crt.sh should enumerate the tenant
    universe - and it fails on both ATS shapes. Subdomain-per-tenant vendors (Workday,
    iCIMS, Phenom) serve tenants off a **wildcard** cert, so `%.myworkdayjobs.com` returned
    124 names of which *every one* was infrastructure (`dr`, `cp2-wd10`, `aade-wd106`) and
    not one was an employer. Path-per-tenant vendors (Greenhouse, Lever, Ashby,
    SmartRecruiters, Workable - `jobs.lever.co/<slug>`) have no tenant hostname for CT to
    have logged at all. crt.sh also 502s on the second heavy query, so a run that looks
    partially successful is mostly rate limiting.
  - **The directory inverts the identity trap, so use it that way.** The six recorded
    mis-resolutions here (us-bancorp, galaxy_eye, fi-money, knight-swift, greenhouse `tcs`,
    lever `oliverwyman`) all come from starting with a company name and guessing its slug. A
    directory starts from the other end: slug `foo` demonstrably exists, so ask *its own
    board* who it belongs to. Every target written carries the name from the board's
    `Organization` JSON-LD - `1647` is "Engineer Up", `easeinc` is "Ease Inc" - never the
    slug and never our inference. Where the board states no name, the slug is used as-is
    rather than prettified into a guess.
  - **Verify on posting links, not on layout markup.** The first liveness probe keyed on
    JazzHR's row CSS class, which JazzHR inlines into *every* board's stylesheet whether or
    not it has roles - that would have promoted empty boards. Counting links that match the
    posting URL shape answers the actual question and survives a redesign.
  - **A connection error at this width is us, so `verify()` asks once more.** A pass over
    HiringThing's 3,470 harvested hosts reported **2,955 unreachable** - and a sample of 30
    of those, probed one at a time, came back **30/30 live with roles**. Nothing was dead;
    the run had simply outrun its own sockets, and each of those employers was gone for
    that whole pass. `verify()` now retries a non-HTTP failure once after 1.5s. An HTTP
    status is *not* retried: the host answered, and re-asking doubles the load to re-learn
    a 404. The difference is worth stating because the counters are how you decide whether
    a vendor is worth integrating at all - a throttled probe reported as "unreachable"
    reads exactly like a vendor whose tenants have all lapsed.
- **`jazzhr_api` reads a board in one request per employer, and is the first vendor where
  one ATS backs thousands of separate targets.** Two things follow from that and both are
  load-bearing:
  - **Politeness has to be per-vendor, across targets.** Every other scraper here throttles
    *within* one target (page N to page N+1) because one target is one host. `SCRAPE_CONCURRENCY`
    is explicitly not a rate limit (ADR 014 - it bounds sockets and Chromium pages across
    *different* hosts), so 7,600 same-vendor targets at 12-wide is ~23 sustained req/s at one
    vendor. `JazzHRScraper._vendor_gate()` is a module-level semaphore (`JAZZHR_CONCURRENCY`,
    `JAZZHR_DELAY`) shared by every target in a run - the only place that limit can live.
  - **Match `https?`, not `https`.** Boards differ in scheme: `easeinc` emits `http://` hrefs
    where `10pearls` emits `https://`. An https-only pattern returned **zero roles for a board
    that visibly had one**, with no error and a clean `empty` health status - across 7,600
    tenants, an unknown but certainly non-zero slice of a whole vendor missing silently. The
    URL is normalised to https before fingerprinting, since dedup is sha1(url) (ADR 020) and
    the same posting under two schemes would otherwise store twice.
  - Rows are found by **splitting on the row-start marker**, not by matching a start..end
    pair: a row's location lives in a nested `<ul><li>…</li></ul>`, so an end-anchored pattern
    stops at that inner `</li>` and a row with an *empty* location list runs on into the next
    row, merging two postings and dropping one.
  - A lapsed tenant serves a 200 page titled "Inactive Career Page" with no roles. That reads
    as a healthy-but-empty board to anything counting rows, so it is detected explicitly and
    warned about - `ScrapeWarningCapture` then records `error`, not `empty`, which is exactly
    the distinction `target_health` exists to draw.
- **`hiringthing_html` is the white-label case, where the tenant is a whole host.** HiringThing's
  customers are served from the *reseller's* domain - `weldwerks.opendoor-ats.com`,
  `ovation-bistro-bar-llc.prismhr-hire.com`, `ca25.hiring-dutchbros.com` - and a 40-tenant sample of
  the vendor's sitemap index hit **18 registrable domains with exactly one board on
  hiringthing.com**; across the full pass it is 4,575 employers over **55 domains**, of which
  hiringthing.com is 246 and prismhr-hire.com is 1,463.
  That removes the slug-guessing temptation entirely: there is no fixed domain to
  append a name to, so `harvest_hiringthing` reads the host off the `/job/<id>/` URLs inside the
  vendor's own child sitemaps (index on S3 -> 2,823 `cid_*_sitemap.xml.gz` children -> hosts). One
  customer id can carry two hosts, so hosts are collected per URL, not per child. Three measured
  details the reader depends on:
  - The employer's name comes from `og:title`, because the listing page carries **no ld+json at
    all**. It is character-for-character the `JobPosting.hiringOrganization.name` on that same
    board's detail pages, so it is still the employer naming itself - one request earlier.
    `org_name()` falls back to it for the same reason.
  - `div.job-description` on the listing is a **stopword-stripped search blob**, not prose
    ("passively collecting applications packaging technician but may not currently opening"). It
    must never reach a card; descriptions come from `backfill_descriptions.py` via
    `BULK_VENDOR_METHODS`, as with JazzHR.
  - Pay is machine-readable per row (`data-react-props` on `HiringThing.Components.JobSalary`), and
    all four salary fields travel together or none are written - 87 of 206 measured rows had a null
    amount or currency, and a figure without its period is a number, not a salary.
  - Unlike JazzHR there is **no lapsed-tenant page** to key on: a never-existent tenant and a
    cancelled one both serve a 200 reseller placeholder with zero rows, so both land in `empty`.
    `verify()` therefore treats `inactive` as optional rather than required.
- **`discover_ats_tenants.py --vendor-gaps` censuses apply-link hosts across the live index**
  and names the ATS vendors we have no integration for, counted in *distinct employers*
  rather than postings (a 5,000-role tenant is not market share; 200 employers with 5 roles
  each is). This is what stops discovery being a one-off import: `discover_targets.py` can
  only ever verify vendors it already knows, so a vendor with no reader is invisible to it
  however many employers sit on it. First run surfaced `brassring.com` (IBM/Kenexa - 2,164
  jobs, 3 employers, no scraper) and the parked-domain rows below. It also showed the
  catalogue is heavily concentrated. That reading (Workday 601 employers, 251,782 jobs, ~65% of the
  index) predates the JazzHR and HiringThing catalogues; on 2026-12-09 Workday is 440 boards and
  266,194 of 753,788 live postings (35%).
- Older dedup note: fingerprint on the `jobs` table; a target's postings not seen in the latest scan get
  `is_active = FALSE` via `last_seen_at` tracking rather than being deleted.
- `job_board_aggregator.py` pulls in non-ATS sources: RSS boards (WeWorkRemotely, RemoteOK) and Reddit JSON APIs,
  with `clean_reddit_for_hire.py` filtering out "candidate pitch" / self-promo posts via regex.


## Crawl conduct (robots.txt, User-Agent, no stealth)

robots.txt is matched per RFC 9309 (`crawl_policy.Robots9309`: longest rule wins, Allow wins a tie, `*` and `$`). The standard library's first-match reading forbade sites that allow their careers paths. A site that really disallows us stays skipped unless we hold written permission.

Workday tenants share one request gate (`WORKDAY_GLOBAL_CONCURRENCY`) and a short common cooldown after a 429; a read that runs out of time ends as partial.

**A read costs what is new on the board, not its size (2026-12-31).** The run loop hands each board the fingerprints
Postgres already holds (`known_fingerprints_ctx`). A posting in that set is confirmed as open and counted for
`skill_candidates`, and not tagged: its new tags were always thrown away. Tagging them held the event loop, on the
edge node for 6,914 s on one board (Anduril, 2,640 roles in one response), and every other board of that process
ran into its limit meanwhile. Measured on a real board of 734 roles with 20 new: 74 s before, 2.5 s after.
- `take_turn()` in the readers that get a whole board in one response lets the other boards run once a second.
- `LoopLag` measures how long the loop was blocked, and `wait_for_hard` adds that to a board's limit, up to
  `LAG_CREDIT_MAX_SECONDS` (3600). The run logs `[LOOP] blocked Ns` when it adds up to more than a minute.

**A board read in part (2027-01-01).** Every reader that pages calls `read_time_up()` before the next page. At
85% of the board's time limit it stops and returns what it has; at the limit itself the run drops all of it, which is
what happened to about 25 large boards in most runs. `stopped_at_cap()` does the same for a board larger than
`MAX_JOBS_PER_TARGET`, and a page that fails after the first one calls `mark_read_incomplete()`. All three record the
board as `degraded`, so nothing it did not show is taken for closed. Before this, a capped board (Dollar General: 5,000 read) or a
half-read one counted as complete, and its unread roles were retired. A new paging reader needs all three.
`retry_wait()` is the one rule for waiting after a 429: `Retry-After` in seconds or as a date, plus up to 25% at random.

**429 strategy (2026-12-11).** Prod on 2026-12-11: 204 Workday boards `degraded`, 86,569 roles read against a
192,716 peak; Workable 44 degraded, Oracle 4. Those boards are throttled per IP, not blocked, so the fix is
pacing and resumption, not negotiation.
- `AdaptivePacer` (scraper.py): AIMD gap between request starts, one instance per vendor (`WORKDAY_PACER`,
  `WORKABLE_PACER`, `ORACLE_PACER`) shared by all tenants. A 429 widens the gap 1.5x (cap 8 s), a success narrows it
  2% (floor `WORKDAY_MIN_INTERVAL` 0.25 s, `WORKABLE_MIN_INTERVAL`/`ORACLE_MIN_INTERVAL` 0.5 s). `paced_send` retries
  a 429 with growing waits (2/6/14 s) or `Retry-After`, capped at 20 s.
- **Time limit and the line (2027-01-01).** With six boards of eight pages waiting at the widest gap the line was
  over five minutes, and the clock was read before joining it. In eight days 167 of 471 Workday boards (Applied
  Materials, T-Mobile, Jabil) ended every read at the 300 s limit: all pages thrown away, no cursor saved, 1,640 reads
  lost. `wait(deadline, first)` now takes no slot past the limit and stands at most `AHEAD` gaps in line, and a
  board's first page goes ahead of deep pages. The request rate is unchanged. A read with no rows that was cut short
  is an `error`, never `empty`.
- Resume cursor: the Workday offsets that failed (429, time budget) are saved in `custom_site_state/workday_<id>.json`
  and read first next run. Before this the same tail of a big board lost the race every run and was never read.
- Workable and Oracle now call `mark_read_incomplete` when a later page fails, so a short read can no longer purge.
- Probe from the edge (CVS tenant, no concurrent load of ours): 429s arrive in bursts even at a 3 s gap and carry no
  `Retry-After`, so the limit is shared IP state; the pacer finds the tolerated rate instead of guessing it.
- Measure the effect with the `target_health` degraded/peak counts after two full scrape cycles.

All ingestion requests go through `scraper/crawl_policy.py`: the `EmployedBot/1.0 (+https://jobs.guaqai.me/bot; support@guaqai.me)` User-Agent (`BOT_UA`, never a browser string), a per-host robots.txt check with 24h cache and logged skips, and Crawl-delay spacing. It hooks the shared httpx client, `crawl_policy.goto` replaces `page.goto`, and urllib POSTs call `check_sync`. Vendors with written permission are listed in `ROBOTS_ALLOWLIST` (SmartRecruiters). New scrapers must use the shared client or call these helpers; `tests/test_crawl_policy.py` fails on a Chrome-style UA or on `page.goto` in `scraper.py`. playwright-stealth is kept on the Playwright flows by founder decision and is disclosed in the DDQ; do not claim "no bot-detection evasion". Detail and open items: `business/compliance/remediation-status-2026-11-16.md`.


## Finance and law employer boards (2026-11-18)

For the `/jobs/high-finance` and `/jobs/big-law` hubs (`job_hubs.SETS`). `json_feed` also reads POST/GraphQL feeds (`feed.body` with a `{page}` placeholder, `headers`, `page_size`, `max_pages`; a list-valued `location` key is flattened): Goldman Sachs `goldman-sachs-higher` (higher.gs.com, ~734 roles; the old Oracle `goldman-sachs` board only saw ~10). `icims_api` targets with `"icims_classic": true` parse the server-rendered `/jobs/search?ss=1&in_iframe=1` pages (Latham, Cravath, Milbank, Ropes & Gray). Workday: Morgan Stanley `ms/wd5/External`, PJT `pjtpartners`, Apollo `athene/Apollo_Careers`. Phenom: BCG `BCG1US`. Lazard Oracle site is `LazardProfessionalCareers` on `icbpjb`. Not machine-readable or unfound: McKinsey, Bain (careers.bain.com BrassRing-style), KPMG, EY (timeout), Kirkland, Skadden, Freshfields, White & Case, Jones Day, Sidley, Weil, Cooley, WSGR (403 to non-browsers).

## City coverage and read cadence (2026-12-07)

- **Cadence**: every reachable board is read at least daily; root cause, numbers and the knobs
  (`MAX_READ_INTERVAL_HOURS` 24, `RUN_DEADLINE_HOURS` 7.5) are in
  [deployment/read-cadence.md](deployment/read-cadence.md). Who runs what, from code (`ops/edge-node/crontab`,
  `ops/edge-node/bin/maintenance.sh`, `.github/workflows/`):
  - **Scrape**: cron `5 3 * * *` (host time IST, so 21:35 UTC: the full run, `SCRAPE_SHARDS=2`, `SCRAPE_CONCURRENCY=6`) and `30 20 * * *` (15:00 UTC: a small one, 1 process, 3 boards) on the edge node, see deployment/edge_node.md "Fast hours", under
    a lock on `/tmp/job_scraper.lock`; a board is skipped until its interval has elapsed (`quiet_interval_hours`:
    0 h if a posting was first seen in the last 2 days, 16 h up to 7 days, else 24 h; failing boards back off
    per `backoff_hours`, `empty` and `timeout` boards capped at 24 h). Per-target limit `TARGET_TIMEOUT_SECONDS` 300 s.
  - **Daily 06:30 maintenance**: tagging gaps, junk purge, panel snapshot backstop, entity refresh,
    `market_export`, datasets. **Weekly Sunday 06:45**: `discover_targets`, `repair_targets`, URL dedupe.
    **Monthly 1st 07:15**: `verify_targets`, `prune_dead_targets`, `discover_campus_boards`.
  - **Liveness sweep**: GitHub Actions at 06:17 and 18:17 UTC (`liveness-sweep.yml`); the check at the Apply
    click is on demand. See [liveness.md](liveness.md).
  - **Retire unconfirmed rows**: manual `workflow_dispatch` only (`retire-unconfirmed.yml`, edge runner), not a
    schedule. Dry run by default; `--apply` retires only `orphan_duplicate` rows unless `categories` widens it
    (see "Retire unconfirmed rows" below).
  - **Freshness** is `freshness.py`: `/v1/meta` carries `freshness` (`last_read_at`, `share_read_24h`,
    `median_age_hours`, `p90_age_hours`, per-source ages), cached 120 s, computed from `target_health`.
- **Measure a city**: `scripts/audits/city_coverage.py` (read-only; `--psql-cmd` runs the SQL
  through `docker exec ... psql` so no DB class is constructed on production). It prints per-city
  live roles, employers, new-in-7-days and seen-in-24-hours, how many of the 416 employers in
  `data/bangalore_employers.json` (GCCs, unicorns, startups, IT services, banks, pharma, hospitals,
  hospitality, auto, telecom, media) have a target and live Bengaluru roles, and the targets whose
  live count is far below their own peak. Bengaluru on 2026-12-07: 19,584 live roles from 1,330
  employers; 186 of the 416 listed employers had Bengaluru roles, 114 had no target at all, 138
  had a target yielding none.
- **The recurring gap is a placeholder target, not a missing ATS.** Large employers
  (Wells Fargo, Mastercard, Novartis, P&G, eBay, Workday, SAP, IBM, Oracle, Walmart, Flipkart,
  Myntra, Dream11 ...) were configured as `playwright_html` against a marketing URL and yielded
  0-10 roles each. Repair by finding the real board (`probe_employer_boards.py`, Workday
  tenant/site probe) and writing it with `scripts/coverage/apply_resolved.py`, which re-verifies
  each board and edits `targets.json` as text. An employer that publishes no vacancies is not a
  gap: Ola (ANI Technologies) is on TurboHire and its public page says "no vacancies"; Razorpay
  (16), CRED (11) and Swiggy (141 on SmartRecruiters) match what their boards publish.
- **Check for an existing target before repairing a placeholder.** On 2026-12-07 three
  placeholders already had a live board under another id: `mastercard` (read by
  `mastercard-corporatecareers`), `procter-gamble` (`pg-1000`) and `workday` (`workday-workday`).
  These placeholders are now marked `unresolvable`, and the old id keeps its history. LSEG is read by
  `london-stock-exchange-group`. Pointing a second target at the same board fails
  `test_no_two_active_targets_scrape_the_same_board`. Repaired in place that day: Wells
  Fargo, Novartis, eBay. Added: Gartner, FICO, `amazon-india`.
- **Global search caps hide a country.** The `amazon` target reads the newest 1,200 roles
  worldwide and held 3 Bengaluru rows; `amazon-india` passes `search_params`
  (`normalized_country_code[]=IND`, server-side, ~2,000 roles) and `max_pages`.

## Custom career sites: `custom_site` (2026-12-07)

For employers on no ATS (IBM, Oracle, SAP, Walmart, Flipkart, Myntra and the long tail).
`scraper/custom_site.py` (pure, no scraper.py import) does the fetching; `CustomSiteScraper`
in `scraper.py` turns records into `JobPosting`, so title cleaning, `is_eligible` and the main
loop's `is_valid_job_url`/`is_probably_a_job_title` gate apply as for any ATS.

Preference order for a site: (1) a public JSON endpoint the site itself uses, via `json_feed`;
(2) `site.kind = "sitemap"` (job URLs from the sitemap, schema.org `JobPosting` JSON-LD on each
detail page); (3) `"listing"` (JSON-LD on listing pages, optional `job_url` regex for links to
detail pages); (4) `"rss"`. A page with no JobPosting markup yields no record; nothing is guessed.

```json
"scrape_method": "custom_site",
"site": {"kind": "sitemap", "url": "https://x.com/sitemap.xml", "job_url": "/jobs/\d+", "max_details": 40}
```

- **Single fetch**: one conditional GET (ETag / Last-Modified, stored) for the sitemap, feed or
  listing per run. A 304 costs no body. Detail pages are fetched only for URLs that are new or
  whose sitemap `lastmod` moved (or, with no `lastmod`, after 7 days), at most `max_details` per
  run; every cached record is re-emitted on later runs so the posting stays seen. A URL dropped
  from the sitemap, or a 404/410, retires the posting.
- **Conduct** (same rules as the rest, see "Crawl conduct"): the shared client carries the
  `EmployedBot` UA and the `crawl_policy` robots.txt/Crawl-delay hook; one request at a time per
  host and at least `CUSTOM_SITE_MIN_GAP` (2 s) apart; a short `Retry-After` is waited once; a
  403/429 stops the site for the run and backs it off 24 h, doubling to 7 days
  (`blocked_until` in the state file), with **no Playwright fallback**. A backed-off site returns
  `None` (a failed read, never "no openings"), so its postings are not retired.
- **Time budget and state saves**: detail fetching stops after `CUSTOM_SITE_TIME_BUDGET` seconds per
  target (default 200, overridable per site as `site.time_budget`) so the 300 s target limit
  (`TARGET_TIMEOUT_SECONDS`) cannot discard a half-read site; the state file is saved after every 10
  detail fetches, so a timeout keeps what was read and the next run continues. Unfetched URLs wait for the
  next run (`max_details` caps new fetches per run, default 40).
- **State**: `scraper/custom_site_state/<target id>.json` (git-ignored; the dir is inside the
  bind-mounted scraper directory, so it survives deploys).
- XML from third parties refuses any DTD/entity declaration.
- Tests: `tests/test_custom_site.py` (recorded fixture shapes, request counting, 304 reuse,
  429/403 back-off, host spacing).

## Every place of a posting (2026-12-31)
Ashby (`secondaryLocations`), Lever (`categories.allLocations`) and Workable (`locations`) list every place a role is open in; we kept
the first. On 76 Ashby and Lever boards sampled that day 354 of 3,606 roles had more than one, so a role in San Francisco and Bengaluru
never reached anyone in India. `join_places` writes them all, "San Francisco; Bengaluru", the board's main place first:
- `location_scopes` reads the countries from the whole text and the feed matches on any of them. A role in several countries has
  `location_scope` "multiple", which our country counts leave out. The day this reached a database is `migrate.py` step 2, and
  `intel.change_log` shows it, so shifts between countries are withheld around it.
- The daily city counts and a card's first line use the first place, so keep the main one first.
- On a re-read a stored text is replaced only when the new one starts with it, so another main place never overwrites a real one.
- A re-post on an aggregator counts as a copy when its country is any of the role's (`role_identity.match`).
- A missing place stays blank. Workable's used to be written as "Remote", and Lever's as the team's name; both invented a fact.

## Retire unconfirmed rows (2026-12-07/08)

`scripts/maintenance/retire_unconfirmed_rows.py` hides active rows that no scan can confirm or retire:
*orphans* (the row's `target_id` is no longer in `targets.json`) and rows of *failing* targets (not scraped
cleanly). Defaults: orphans unconfirmed 14 days, failing 21 days; rows the liveness sweep verified open
in the last 14 days are never touched. Orphans split three ways: `orphan_duplicate` (a current target
confirmed a twin, same employer, title and location, within 3 days, and at least as many fresh twins as
orphans with that key, so a twin covers one orphan, not every orphan with its title), `orphan` (employer
still read, no twin) and `orphan_uncovered` (no current target reads the employer). Only `orphan_duplicate`
is retired by default: the 2026-12-08 dry-run sample found 89 of 200 `orphan` rows and 117 of 200 `failing`
rows still open on the employer's site. Every `--apply` writes an undo file (`--restore FILE`) and a later
scrape of a row sets `is_active` back. Run it through the manual `Retire unconfirmed rows` workflow; detail in
[liveness.md](liveness.md).

## Reader inventory (counted from `scraper/targets.json` at this commit, 2026-12-09)

Configured targets by `scrape_method`: `jazzhr_api` 7,069, `hiringthing_html` 4,575, `playwright_html` 1,136,
`greenhouse_api` 463, `ashby_api` 457, `workday_api` 442, `smartrecruiters_api` 405, `lever_api` 124,
`successfactors_api` 89, `niche_ats` 52 (Gem 20, Rippling 14, Breezy 11, BambooHR 5, Personio 2),
`neogov_html` 48, `zoho_recruit_api` 30, `oracle_api` 24, `workable_api` 24, `phenom_api` 17,
`linkedin_jobs_api` 17, `icims_api` 13, `peoplestrong_api` 11, `ripplehire_api` 2, `keka_api` 10, `eightfold_api` 9,
`talentbrew_api` 6, `darwinbox_api` 5, `zwayam_api` 4, `recruitee_api` 4, `taleo_api` 3, `custom_site` 3
(SAP, Parexel, IKEA), `jobsyn_api` 3, `kula_api` 2. The Indian HRMS and niche readers (Keka, PeopleStrong,
Zwayam, Zoho Recruit, Kula, Darwinbox) landed on 2026-10-15; `niche_ats` and the seed-to-board discovery on
2026-12-08. Targets are configured, not necessarily live: compare with the board counts above.

## Employers in thin fields (2027-01-01)

42 boards for fields with few roles: childcare, museums and libraries, mining and metals, oil field
services, waste and water, farming and food, conservation and aid, ambulance services, casinos and live
shows, language work. About 12,900 open roles between them on the day; `woodside-energy` was pointed at
its working SuccessFactors feed. The 163 employers looked at, with what was found for each, are in
`scraper/scripts/coverage/niche_candidates.json`. Left out: Cargill, Co-op (UK), Terracon, Nutrien, Teck
and Davey Tree (robots.txt disallows the listing endpoint), SWCA, PRG and Severn Trent (unreachable),
Persefoni (no open roles), Corteva (the reader finds none).

## Boards found by hand in a browser (2027-01-02)

200 boards from three passes over about 430 employers, checked one by one in a cloud browser: the employer's
own careers page, then its job listings, then the ATS behind them, with the live count read on the board
itself (`discovered_roles`, about 98,800 roles on the day). 141 are new employers and 59 replace a
`playwright_html` entry that pointed at a marketing page (`repaired_from` records it). Readers: Ashby 46,
Workday 26, SuccessFactors 22, Greenhouse 20, niche_ats 15, Oracle 11, TalentBrew 11, Phenom 10, Lever 7,
Zwayam 6, Darwinbox 5, Workable 5, RippleHire 4, Eightfold 3, and Kula, Keka, BrassRing, Jobsyn,
SmartRecruiters, Recruitee. Markets: US 57, global 49, India 39, Europe and UK 23, Asia-Pacific 15, LatAm 9,
Canada 3, Africa 3, Middle East 2. Examples: Kotak, Adani, IDFC First, Maruti, Mahindra, Persistent, Fortis,
Manipal Hospitals; HSBC, Standard Chartered, UBS, Deutsche Bank, GSK, UnitedHealth, Allianz, OCBC, Walgreens,
Nike, Mayo Clinic, Kaiser Permanente; Cohere, Cognition, Thinking Machines, Lambda, Baseten, Crusoe, MatX,
Saronic; Toss, PayPay, Mercado Libre, Nubank, Octopus Energy, Checkout.com.
`targets_edit.apply_items` wrote them; the network this was done from could not reach the vendor APIs, so
the browser count stood in for `verify()`. Run `scraper.py --dry-run --target <id>` on each before relying on it.
What was skipped, and boards that need a reader we don't have (Talentio, Comeet, TurboHire, Sense, Avature, Teamtailor,
EU Greenhouse), are in `scraper/scripts/coverage/manual_browse_2027_01_02.json`. Shape checks:
`tests/test_manual_browse_targets.py`.

## Round 6 (2027-01-03)

27 more boards, browser only (about 1,800 roles on the day), outside the US and India: UK (BT Group, BBC,
ITV, Sky, NatWest on its RBS Workday, Trustpilot), Europe (Flix, Babbel, Vinted, Trade Republic, King,
Kahoot!, Danske Bank, Novonesis), the Gulf (ADNOC, G42, Majid Al Futtaim, Aramco, Emaar, Etihad), Africa
(MTN, Standard Bank, Discovery, Safaricom, Takealot) and Southeast Asia (PropertyGuru, Lalamove). Five of
them replace old `playwright_html` rows (flixbus, natwest, kingcom, trade-republic, novozymes). Boards on EU
Greenhouse or EU Lever (AUTO1, Rightmove, Jumia, SEB), Teamtailor, MokaHR, Salesforce-sites and Vodafone's
Eightfold (its API refused the browser) are in the leads file.

## Round 5 (2027-01-03)

29 more boards, browser only (about 26,700 roles on the day): US defence and services (Lockheed Martin,
L3Harris, Leidos, HII, KBR, Trinzic), medtech and research services (BD, Boston Scientific, ICON, Quest,
Fortrea), industrials (3M, Johnson Controls, Otis, Teradyne, Volvo Group) and US consumer tech (Carvana,
Zillow, Rocket, Gopuff, Peloton). Only about half of 88 large US, defence, medtech and GCC names were
uncovered, so this pass found fewer gaps than the first four.

## Round 4 and Avature boards (2027-01-03)

31 more boards found the same way (`discovered_from: manual_browse_2027_01_03`, about 17,000 roles on the
day) on existing readers (Zendesk, SentinelOne, Wiz, DigitalOcean, monday.com, Disney, Wolters Kluwer, Axis
Max Life, eClerx, Tata Motors PV, ReNew, Syngene, Pearson ...). Five Avature boards (Tesco, TSMC,
Woolworths Group, TotalEnergies, Siemens Energy/Omterra) and two HiBob boards (Volocopter, Ualá) went in
through a follow-up pull request, so beta's scraper run is the readers' first live read: paging was checked
in a browser, but this network could not send the scraper's own requests (HiBob's feed answers 401 without
the `companyIdentifier` header). The Avature boards keep `timeout_seconds` 1800, since a full read is
total/page size requests at least 2 s apart. If beta marks a read incomplete, no jobs are purged.

## Four more niche_ats vendors (2027-01-03)

`niche_ats` now also reads Sense (`<tenant>.sensehq.com/careers?pageSize=1000`, the page's own
`__NEXT_DATA__`; job URL built as `/careers/jobs/<id>`), Deel (`jobs.deel.com/<org>/llms.txt`, which Deel's
robots.txt points agents to; no date or description), Gupy (`<tenant>.gupy.io/`, `__NEXT_DATA__`; talent-pool
entries kept) and Talentio (`open.talentio.com/r/1/c/<company>/homes/<id>`, one board per "home"; referral-only
postings skipped). Robots: Deel allows all but `/api/`; Gupy disallows only `/companies` and `/candidates`;
Talentio disallows nothing; Sense hosts serve no robots.txt. 12 boards use them (about 1,950 roles on the day):
Zetwerk, LTTS, Klarna, Deel, Ambev, Itaú, PagBank, Preferred Networks (3 homes), LayerX (2 homes). Tests:
`tests/test_niche_ats_<vendor>.py` with trimmed real fixtures in `tests/fixtures/niche_ats/`.
Looked at and not added: TurboHire (robots `Disallow: /` and a token-gated API), Jobvite (HTML only),
Taleo (RSS capped at the 10 newest jobs). Avature and HiBob got readers the same day (next section).

## HiBob and Avature readers (2027-01-03)

**HiBob** (`niche_ats` vendor `hibob`, board `https://<tenant>.careers.hibob.com/`). Feed
`https://<tenant>.careers.hibob.com/api/job-ad`: one JSON response with every published ad (`jobAdDetails`; no
paging). It answers 401 unless the request carries `companyIdentifier: <tenant>`, the tenant selector the careers
SPA's own HTTP interceptor adds from the host's first label (no login, cookie or token). `VENDORS[v]["headers"]`
holds per-vendor header templates, `niche_ats.feed_headers(vendor, slug)` formats them, and `NicheAtsScraper`
passes them to `custom_site.polite_get(..., headers=...)`, which merges them into the request; the client's
EmployedBot User-Agent and the robots/Crawl-delay hook are untouched (a `User-Agent`, `Cookie`, `Authorization` or
transport header in `headers` is ignored). Job URL `/jobs/<uuid>`; location from `postingLocations` ("city, country",
"; "-joined) or the ad's `country`, "" when `hideLocationInformation`; description = description, responsibilities,
requirements and benefits HTML; `company` stays "" (not in the feed, so the target's name is used). Robots: the hosts
serve the SPA shell for `/robots.txt`, i.e. no rules. Seen: Volocopter (9 roles), Ualá (9). Header-only sufficiency
was read from the SPA's code and its anonymous calls in a browser; not yet fetched with the bot UA.

**Avature** (`scrape_method: avature_api`, `scraper.AvatureScraper`; pure parser `niche_ats.parse_avature` and
`niche_ats.avature_total`). Portals sit on the employer's own domain, one per path
(`https://<host>/<ll_CC>/<portal>/<list page>`). The RSS feed (`<list page>/feed/`) always holds the 20 *oldest*
postings and ignores paging, so the reader pages the server-rendered listing, newest first:
`<scrape_url>/?jobRecordsPerPage=N&jobOffset=K`. Target:
`{"scrape_method": "avature_api", "scrape_url": "https://careers.tesco.com/en_GB/careers/SearchJobs",
"avature": {"page_size": 10, "offset_param": "jobOffset", "size_param": "jobRecordsPerPage"}}`. Folder-style lists
(Omterra `.../en_US/jobs/Jobs`) use `folderRecordsPerPage`/`folderOffset`, with `listFilterMode=1` kept in
`scrape_url`'s own query.
- The tenant caps the page size (Tesco 10, TSMC 10, Woolworths 6, TotalEnergies 20, Omterra 20), so the offset
  steps by the results a page actually returned. The read ends when a page adds no new job URL or the offset
  reaches the legend's total ("1-10 of 743 results"; "999+" gives no total, so it pages until a page adds nothing).
- One request at a time per host through `polite_get` (robots.txt and Crawl-delay on the shared client,
  `MIN_HOST_GAP`, a 403/429 stops the board). It follows "A board read in part": `read_time_up()` before every
  page after the first, `stopped_at_cap()` past `MAX_JOBS_PER_TARGET`, `mark_read_incomplete()` when a later page
  fails or is blocked. A blocked or robots-refused first page returns None with no browser fallback.
- A full board is about total/page-size GETs (Tesco ~75, TSMC ~80, Woolworths ~67) at >= 2 s each; such a target
  needs `timeout_seconds` above the default, or it ends each run `degraded` at 85% of its limit.
- Records: title, JobDetail/FolderDetail URL (`source=` tracking parameter dropped), numeric `job_id`, location,
  posted date and legal entity where the tenant's theme shows them (`list-item-*` classes); never invented.
  Robots: the five hosts checked allow `/<portal>` and `/*/<portal>` and disallow only `*qtvc=` URLs
  (TotalEnergies ends `Disallow: /`, but `Allow: /*/careers` is the longer match). Tests: `tests/test_niche_ats_avature.py`, `tests/test_niche_ats_hibob.py` (fixtures in
  `tests/fixtures/niche_ats/`); the paging and header-wiring tests skip where `scraper.py` cannot be imported.

## Niche startups and more ATS vendors (2026-12-08)

- **New readers** (`scraper/niche_ats.py`, `scrape_method: niche_ats`, target `board: {vendor, slug}`):
  Personio, Breezy, BambooHR, Rippling, Gem, Pinpoint. One GET per board per run through the
  polite same-site fetch in `custom_site.py`. Dropped after checking: Teamtailor (tenant robots.txt
  is `Disallow: /`), Freshteam (robots disallows the JSON path), Join, Homerun, Jobvite (no public
  no-auth feed found). Breezy and BambooHR lists carry no description; BambooHR and Rippling carry
  no posted date; those fields stay empty, never invented.
- **Seed to board** (`scraper/discover_site_boards.py seeds.json out.json`, then
  `scripts/coverage/apply_resolved.py out.json --apply`, a text edit that re-verifies each board):
  for each seed `{name, url}` it reads the employer's own homepage and up to four careers-like
  pages (robots.txt checked, 2 s per host, EmployedBot UA, stop on 403/429) and keeps the ATS link
  the page itself carries (Greenhouse, Lever, Ashby, Workable, SmartRecruiters, plus the niche
  vendors). The board must answer with live roles. The target name is the seed's own. A board
  claimed by two seeds is ambiguous and dropped (two seeds both linked Gem's own board).
- **Seeds**: the public YC company list (name and website only, taken from the `yc-oss` mirror of
  YC's public directory), active and hiring: 1,478 seeds gave 281 verified boards and 3,844 live
  roles on 2026-12-08 (222 Ashby, 25 Greenhouse, 10 Lever, 24 niche); 275 written after dropping id
  collisions and the ambiguous board. Other seed lists (accelerator portfolios, Indian startup
  lists) run the same way: check the list's terms first, use only name and website.
- `discover_ats_tenants.py` / `discover_targets.py` `--apply` still rewrite targets.json with
  `json.dump`; do not use their `--apply`. Use their report, then `apply_resolved.py`.
- **Not done**: Workday (429 from the dev machine; run the probes from the edge node), the 56
  custom-site candidates and 51 no-board reasons in the notes folder, TCS (host hangs), Dell,
  Nutanix, CBRE, Virtusa, DXC, Concentrix, S&P Global. IBM (AWS WAF challenge), Walmart (Workday
  429, robots disallow), Flipkart (robots), Myntra (JS only), Google (no markup) cannot be read
  respectfully today.
- **Large employers repaired**: SAP (custom_site sitemap), Oracle (`oracle_api`), HCLTech (India
  facet via `facet_filters`, 30 min limit), Wipro (30 min limit), plus new boards for Tata Capital,
  Sobha, EXL, Aster DM, Kroger, Quest Global, Conduent, Lendingkart.

`scripts/coverage/probe_custom_site.py candidates.json out.json` decides whether a career site can be
read by `custom_site` (robots allows, sitemap lists posting URLs, two sampled detail pages carry
JobPosting JSON-LD). Of the 56 large-employer candidates: 3 qualified (Parexel, IKEA, Times Internet;
the first two added), 48 list no posting URLs in a sitemap (JS-rendered), 3 answered 403/429 and were
left alone. Dell is Oracle HCM on `enterpriseplatform.dell.com` (`oracle_api`); DXC is Workday
`dxctechnology/DXCJobs`. A name-guessed board must be checked against the employer (a Greenhouse
`virtu` board for Virtusa is Virtu Financial, not Virtusa).

### Prod dry-run findings (2026-12-08, after PR #398 deployed)

- `oracle` 3,066 roles, `exl` 2,399, `kroger` 2,799: read as expected.
- **HCLTech reads 0 and cannot be fixed by timeouts or facets**: `careers.hcltech.com/robots.txt`
  disallows `/services/recruiting/v1/jobs`, so the shared client skips it (and the Playwright fallback
  on www.hcltech.com fails with ERR_HTTP2_PROTOCOL_ERROR). Stays skipped unless HCLTech gives written
  permission (add the host to `ROBOTS_ALLOWLIST` with a dated record in the private compliance folder (`Guaq-AI/guaq`, `ventures/employed/business/compliance/`)).
- **SAP answered 403** to the sitemap detail pages from the edge node (curl and httpx get 403, a plain
  urllib GET got 200 once: a fingerprint rule, not a rate we exceed). `custom_site` stopped and
  backed the target off (24 h doubling to 7 d, one probe request per back-off). Not worked around.

Second YC pass (companies not flagged hiring, 2,921 seeds, 58 min): 108 boards verified, 104 written
(4 dropped as id collisions or ambiguous). 2,471 had no ATS link on their own pages, 278 answered
403/429 (left alone), 56 linked a board that was empty or dead. YC total: 379 startup boards.

### Before / after (read-only prod SQL, `city_coverage.py`)

| | 2026-12-07 (before) | 2026-12-08 (interim, mid-cycle) |
|---|---|---|
| targets | 14,687 | 14,970 (+283: 8 large employers, 379 YC boards not all deployed yet, Dell, DXC, Parexel; 15,078 on 2026-12-09) |
| boards read in 24 h | 89% (13,070) | 89% (13,350); median age 20.7 h -> 6.5 h, p90 24.1 h -> 25.0 h |
| Ashby / Greenhouse targets | 191 / 419 | 410 / 444 |
| Bengaluru live roles | 20,741 (1,334 employers) | 22,510 (1,347 employers) |
| Hyderabad / Pune / Chennai / Mumbai / Delhi NCR | 6,352 / 5,084 / 3,882 / 5,745 / 8,095 | 6,593 / 5,491 / 4,163 / 5,784 / 9,459 |
| Kochi | 441 | 636 |

Interim: the new boards had their first reads only partly done and playwright targets were mid-cycle
(24 h read share 84% -> 60%, median age 20.9 h, to watch after the next full cycle). Re-run
`city_coverage.py` after two full cycles and replace this table (not yet re-run; this table is as of 2026-12-08).

### TCS iBegin (2026-12-09): moved to /candidate/next, read through its CSRF handshake

`ibegin.tcsapps.com/candidate/` now 302s to an Angular app at `/candidate/next/`; the old `searchJ` API is
dead. The new search API (`POST /candidate/next/api/en-IN/search/jobs`) answered 403 until the request
carried what the page itself sends every visitor: the anti-CSRF token the server hands out on any GET to
`/api/...` (`X-NEXT-XSRF-TOKEN` response header, echoed back as a `NEXT-XSRF-TOKEN` request header, with the
cookie jar and the page's `Origin`/`Referer`). `TcsIbeginScraper._scrape_next` does exactly that with the honest
EmployedBot UA (about 1,197 roles, 50 per page, 1-based `page`; 200 per page is a 400). A 403/429 stops the read
with no browser fallback. Roles link to `/candidate/next/en-IN/jobs/<id>`; the listing has an apply-by date only,
so `posted_at` stays empty. The legacy path stays as a fallback.

### Vendor-directory pass (2026-12-09)

`discover_ats_tenants.py` no longer writes targets.json: `--apply` is disabled (it used `json.dump`);
`--emit FILE` writes the verified candidates, then `scripts/coverage/apply_resolved.py FILE
--trust-verified-roles --apply` adds them as text. First pass after the 24 h cadence work: JazzHR 686 and
HiringThing 630 newly verified boards (live roles, not lapsed), 1,316 verified (686 JazzHR already landed via another PR; 630 HiringThing net new) after dropping id collisions and
boards two tenants share. Workable (India slice) and Wikidata-seeded startup discovery follow in later PRs.

Workable (India slice, `--location India --pages 190`): 51 verified boards added. `scripts/coverage/append_targets.py FILE --apply`
appends many already-verified entries in one text pass (skips existing ids and scrape_urls).

Wikidata-seeded pass (2026-12-10): ~24,400 company names + official websites (CC0, companies founded 2000+, India and 10 other
countries; US, DE, ID, BR queries returned HTTP 500 and are not covered) through `discover_site_boards.py` (46 h at 16 workers): 143 boards
verified, 130 added. 20,616 pages carried no ATS link, 3,579 answered 403/429 (left alone), 45 linked an empty or dead board.
TCS iBegin: the reader (#481) is live but the host answers 403 to every request from the edge since 2026-12-09 evening,
including plain curl; left alone, re-test later.

## Offices, campuses and tech parks on the map (2026-12-13)

Goal: every employer's real buildings, and every tech park, SEZ and industrial estate a posting can name,
India first, then the world. Only facts with a public source; a posting that gives no evidence of where
it sits is shown "somewhere in <city or district>", never on a guessed building.

Where a posting's pin goes (`map_pins._targets`, most specific first):

1. an office whose label the location text names ("Microsoft Research, Lavelle Road");
2. the employer's offices near a district or park the text names (`locality_for`: `data/localities.json`
   plus every `data/parks_*.json.gz`, looked up by word n-grams, longest name first, the copy nearest the
   resolved city, within `max_km`; a park name made only of generic words such as "IT Park" is ignored);
3. every campus the employer has in the city, but only up to `SPREAD_MAX` (6): an employer with more
   campuses than that and no evidence goes to step 4 instead of repeating the roles on every building;
4. the named district or park, else the city point.

Sources of office points (all read by `map_pins.osm_offices()` next to the `company_offices` table, then
merged into campuses within `CAMPUS_KM`):

| File | Script | Where it runs | Coverage |
|---|---|---|---|
| `data/offices_osm.json` | `fetch_osm_city_offices.py` (Overpass) | hosted runner | top 300 employers x 27 cities |
| `data/offices_<code>.json.gz`, `data/parks_<code>.json.gz` | `extract_osm_campuses.py` (pyosmium) | `campus-extract.yml`, hosted runner | a whole country |
| `data/offices_ats.json.gz` | `harvest_ats_offices.py` (SmartRecruiters posting addresses) | `ats-offices.yml`, hosted runner | every SmartRecruiters employer, worldwide |
| `data/park_tenants.json` | hand-curated from published tech-park tenant lists (ELCITA roll, landlords, directories), source and date per park | edited in a PR | India; used only for an employer with no other office within 40 km of the park |
| `data/offices_ov_<code>.json.gz` | `extract_overture_places.py` (DuckDB on the S3 release) | same workflow, `iso` input | a whole country |

`extract_osm_campuses.py` reads a Geofabrik extract (the workflow pre-filters it with `osmium tags-filter`
so the node cache stays small): an office, office/commercial/industrial building, commercial or industrial
landuse, works or coworking space whose name, operator or brand starts with a `targets.json` employer's
stem and then a word break is that employer's office (generic one-word stems such as "Global" never
match). Named tech/IT/business parks, SEZs, STPI centres and industrial estates go to the park list. A way
is placed at the mean of its nodes; relations are skipped. ODbL: OpenStreetMap contributors.

Run it: dispatch `campus-extract.yml` with `region=asia/india scope=india code=in`, review the data PR it
opens into beta. Other countries: `europe/united-kingdom uk gb`, `asia/singapore singapore sg`, and so on.

`extract_overture_places.py` reads Overture Maps places (CDLA-Permissive 2.0, the latest release found
through its STAC catalog, read anonymously so no AWS credentials are sent) inside the country's box. A
place whose name or brand starts with an employer's stem is that employer's office only when it is a
workplace (under `services_and_business` in a corporate-office, B2B, technical or professional branch,
with no consumer word such as ATM, bank, store, fuel, hotel or agent in its path or name) and one of:
its website is the employer's (its own careers host, its name run together, or its initials: `site`),
Overture's brand is the employer (`brand`), or the employer's stem has two words or more and the place
lists no other website (`office`). Each row keeps the rule in `ev`.

Measured on the 2026-11-18 release around Bengaluru (95,351 places with confidence 0.6 or more): name
plus website alone gave 6,673 matches, nearly all ATMs, bank branches, fuel pumps, stores and franchise
agents (some named after the agent, a person), plus collisions such as bolt.earth for Bolt. With the
workplace rule, the label rule and the outlet-chain rule it gives 235 offices for 133 employers that read
as real sites (Amazon at Bagmane Tech Park, Cisco Campus, Alstom Country HQ). Known residue: some fuel
company points (Indian Oil) whose category says office.

Both extractors share these guards (`extract_osm_campuses.py`):

- An office label that does not start with the employer's name is replaced by the name (placement
  matches labels inside location text, so a label "Bangalore" would pull every Bengaluru posting onto
  one point).
- Outlet chains: a label found in more than `OUTLET_CELLS` (6) separate ~2 km spots within `OUTLET_KM`
  (30 km) of one of them is a chain, and so is every spot of it within 30 km of such a one. Counted
  around places, not per nearest town: a metro's outlets are filed under its suburbs (Anekal, Hoskote,
  Yelahanka) and straddle any grid line. NoBroker's 47 "Nobroker" listing points were this.
- National chains: one label in more than `CHAIN_REGIONS` (15) ~50 km regions is dropped.
- Branch and dealer networks: an employer whose places, whatever their labels, cover more than 15
  regions, or 8+ separate spots of which fewer than 65% lie within 25 km of a city of 1M+, keeps only
  places whose label names an office (Regional Office, Bhavan, Terminal, Plant, Campus, R&D, ...).
  Measured on India's 2026-11-18 Overture release: Hero MotoCorp 18% metro, Bajaj Finserv 20%,
  Shriram Finance 29%, Panasonic 30% (dealers and gold-loan branches); IIFL 28 regions, Indian Oil 32;
  Accenture, Infosys, Wipro, Cognizant 73-95% and at most 13 regions. Tata Motors keeps its plants and
  regional offices, Indian Oil its terminals, depots and Bhavans.
- City names come from `data/world_cities.json` (one name per point, the most populous known spelling),
  never a transliteration from `city_coords.json`'s alternate names ("Baeng-Geollo").

OSM-only rules (`build_stems`, `employer_for`, `collect`):

- A one-word stem that `stem()` cut from a longer name ("Safe Software" -> "safe", "Beta Technologies"
  -> "beta") matches only the whole name less legal words, so "Safe Express" is not Safe Software.
- A one-word name that is an ordinary word in the country's own object names (`common_words`: found
  mid-name at least half as often as first; tower 4.2, network 6.8, urban 2.0 against Infosys 0.03)
  matches nothing.
- A name whose rest is only a building designation ("Tower 19", "Block B") matches nothing.
- Real-estate developers (`DEVELOPERS`: Prestige, Lodha, Brigade, Sobha, DLF, Embassy, RMZ, ...) name
  the buildings other employers rent after themselves; their objects are not their offices. Their parks
  reach the map through the park list.
- Schools, showrooms, godowns, hostels, dark stores, petrol pumps, service centres (`NOT_AN_OFFICE`)
  and brickworks/kilns are never an employer's office.

Overture-only: the brand rule needs a stem of two words or more, and a place whose name continues after
the employer's with a dealer word ("Panasonic India Karwa Enterprises", "Tata Motors VST Motors",
"Bajaj Finserv- Kun Motorcycles") is a dealer (`is_dealer`).

Known residue: homonyms of one-word employers that have no postings in the country ("Milan Plaza",
"Next Coworks"). They are harmless on the map, which uses an employer's offices only for its own
postings, and are left rather than guessed away.

Joining postings to offices: `map_pins.employer_key()` keys both sides by `entities.resolve()`'s
canonical name, so a board's "Qualcomm India (QNN/ADAS)", "The Cigna Group", "Jpmc" or "TCS" meets the
offices of "Qualcomm", "Cigna", "JPMorgan Chase", "Tata Consultancy Services". Before, the join was the
exact lowercase name.

India, 2026-12-13 (OSM extract from openstreetmap.fr, Overture 2026-11-18): `offices_in` 1,499 offices
for 583 employers and `parks_in` 797 parks; `offices_ov_in` 1,055 offices for 389 employers. Simulated on
beta's 59,282 roles in India's top 25 cities (city-level location text only, so a lower bound): office
11.6% -> 16.1%, spread 41.0% -> 37.3%, city point 47.4% -> 46.6%. Chennai 0% -> 17.6% office, Mumbai
9.5% -> 16.3%, Coimbatore, Indore and Jaipur 0% -> 22-28%. Bengaluru's city share rises (27% -> 36%)
because Amazon and Accenture now have more than `SPREAD_MAX` known campuses there, so a posting that
names no locality stays at the city point rather than being spread over a partial list.

### Suburbs and neighbourhoods (`data/districts_<code>.json.gz`)

`extract_osm_campuses.py --districts` also writes every named `place=suburb`, `quarter` and
`neighbourhood` node (one row per name per ~1 km, the bigger kind first). It leaves out a name shorter
than 4 letters, a state, region or city spelling of the country ("Karnataka", "Bengaluru"), and a name
made only of generic words ("Main Road", "Industrial Area"); a numbered "Sector 62" is kept, because
Noida, Gurugram, Navi Mumbai and Chandigarh are addressed by sector. India, 2026-12-13: 20,691 names.

`map_pins.locality_for` consults them last, after `localities.json` and the parks, through
`_district_for`: a suburb counts only within `DISTRICT_KM` (25) of the city the text resolved to, and only
when every copy of the name in that radius lies within `DISTRICT_SPREAD_KM` (3) of the others. "Gandhi
Nagar" is in 42 places in India; two of them in one city leave the role at the city point. Checked on 36
location strings in the style of India's boards: no hit on city-only text ("BANGALORE", "Bangalore HQ",
"Bengaluru (Hybrid)", "Mumbai, Maharashtra"); hits on Koramangala, Gachibowli, Andheri, Hinjewadi,
Sholinganallur, Airoli, Noida Sector 62 and Gurugram Sector 44, each at the right place.

A suburb's centroid places a role in its part of the city; it is never used to place an office
(`locality_for(..., districts=False)` in the registry harvest below).

### Registered and head-office addresses (`harvest_registry_offices.py`)

For employers that OSM and Overture do not know (startups, private companies), the public company
registers give an address the company itself filed. One script, three sources, each run from a presence
file (`{companies: {employer: [[city, lat, lng, roles]]}}`, built from the map API with `--from-map`):

| Source | What it reads | Placed by | Output |
|---|---|---|---|
| `sec` | SEC EDGAR: `efts.sec.gov` company lookup, `data.sec.gov` submissions (business address) | US Census batch geocoder | `offices_sec.json.gz` |
| `ch` | Companies House BasicCompanyData bulk file (OGL), streamed from the zip | postcodes.io (ONS Postcode Directory, OGL) | `offices_ch.json.gz` |
| `gleif` | GLEIF LEI Golden Copy (CC0): legal and headquarters address of every LEI holder | a tech park or estate the address names (India); Census (US) or postcode (GB) | `offices_gleif.json.gz` |

The match rules, in order of strength: the employer's US ticker (from `entities`' reviewed issuer table)
appears in the EDGAR filer's display name ("Meta" and "Meta Platforms, Inc. (META, METAM)", "Cisco
(Silicon One)" and "CISCO SYSTEMS, INC. (CSCO)"); else the filer's name equals the employer's less legal
words ("Amazon.com" counts "com" as one); else their stems are equal; else `entities`' canonical names are
equal. A stem of one word ("Temporal Technologies" -> "temporal", "Axon") is never enough on its own: in
review it matched "Temporal Systems Limited" (a virtual-office address), "Axon Solutions Limited" and
"Block Solutions Holdings Limited". GLEIF lets it through only when the extra words name the country
("Marvell Technology India Private Limited"), which is how India's subsidiaries are named. In GLEIF the
exact name is preferred within each country, so an exact US parent does not hide the Indian arm.

The address must be the company's own premises:

- SEC: an operating company with a US business address that is not an apartment or a mailbox (PMB, PO
  box). A filer with no periodic or registration filing (a private company known only from a Form D)
  must also name premises (suite, floor, building).
- Companies House: active, files full, group or medium accounts, is not dormant, has no care-of or PO
  box, and does not share its address with more than `CH_MASS` (10) active companies (a formation agent,
  an accountant or a virtual office). A one-word brand meets only a company of exactly its name.
- GLEIF: an active general or branch entity, never a fund, trust, gratuity, provident or pension
  scheme, or a sole proprietor.

Then `decide` keeps a row only when exactly one candidate (copies within 0.5 km count as one) lies within
`NEAR_KM` (40) of a city where the employer has `MIN_ROLES` (3) live roles or more. Each row keeps the
registry id (`cik`, `ch`, `lei`) and no street address.

SEC, 2026-12-13: 2,681 employers looked up, 601 with a same-named filer, 241 with an operating US
address, 213 geocoded, 157 kept (NVIDIA and AMD in Santa Clara, Roku in San Jose, F5 in Seattle, Truist in
Charlotte, GE HealthCare in Chicago, BlackLine in Woodland Hills). The first pass kept 153: Cerebras,
Jacobs, Skyworks and Unity were left out by the one-word rule because `entities` had no US ticker for
them ("Jacobs" is Jacobs Solutions, whose board is jacobs.jobs). They are now curated in
`ticker_registry/build_registry.py` and `data/listed_issuers.json` and the run was re-checked. Unity's old row in `startup_funding.json` (a 2009 Series A copied from Crunchbase, for a company listed since 2020) was removed, because `test_startup_funding` rightly refuses a listed issuer there. Still out:
Logitech (its issuer row is the SIX listing, and EDGAR's address is not its head office) and Epiq (a
filer last active in 2016).

Companies House, 2026-12-13: 55 UK registered offices. Why it is strict: the first run kept 83 rows, of which about 15 were homonyms, all micro or
small companies or stem-only matches of one-word brands ("Adobe Group Limited", a 2023 micro holding
company; "Block Solutions Holdings Limited"; "Ramp Technologies Ltd"). The real ones (AbbVie in
Maidenhead, Capital One in Nottingham, Medtronic in Watford, Raytheon Systems in Harlow, GE HealthCare in
Amersham, Morgan Stanley in Canary Wharf) all file full or group accounts.

GLEIF places an Indian address only when it names a tech park, SEZ or estate from the parks files
(`map_pins.is_park`), never a district ("Whitefield", "Andheri"), whose centroid can be kilometres from
the building. 2026-12-13, presence from beta: India 28 offices (Arista and Marvell at Global Technology
Park, Infineon, Renesas and Dover at Bagmane, HERE at NESCO IT Park, PayPal at Futura IT Park, Stryker at
Vatika Business Park, STMicroelectronics at Knowledge Park III), and 309 rows across India, the US and the
UK. A review of 45 random US and UK rows found 2 wrong (Axon Solutions, Unity (Services) Limited), both
now excluded by rule or by `REVIEWED_NOT`.

Lease-deal news, coworking announcements and press releases were looked at and not used: none is a
structured, per-company, per-address source, and reading them would mean extracting facts from prose.
India's own register (MCA21) has registered offices for every company but is not reachable from the
hosted runners; it can run from the laptop.

Overture, all countries run so far (2026-12-13, from a cloud session while hosted minutes were exhausted,
with the whole-name office rule below):

| Country | Offices | Employers | By website | By brand | By name |
|---|---|---|---|---|---|
| India | 923 | 346 | 793 | 40 | 90 |
| United States | 3,889 | 2,223 | 3,493 | 128 | 268 |
| United Kingdom | 971 | 492 | 951 | 1 | 19 |
| Germany | 787 | 403 | 770 | 12 | 5 |
| Canada | 480 | 296 | 461 | 13 | 6 |
| Netherlands | 363 | 204 | 356 | 3 | 4 |
| France | 334 | 213 | 315 | 11 | 8 |
| Singapore | 145 | 109 | 139 | 3 | 3 |
| Ireland | 92 | 72 | 90 | 2 | 0 |
| UAE | 54 | 50 | 48 | 2 | 4 |

The `office` rule (name alone) now needs the place's name to be the employer's whole name, less legal
words, followed only by office words (`names_the_employer`). Before, any place that started with a
two-word stem passed, and a US sample of 20 such rows had 14 other businesses ("Red Hawk Midstream" for
Red Hawk Technologies, "Royal Oaks Energy Services" for Royal Oaks, "Lone Star House of Quilts" for Lone
Star Ag). After, a sample of 20 named the employer in every row; a few employers with generic names
("Premier Property Management", "A & Associates") remain a homonym risk. UK sample, 30 rows: the real
sites (NVIDIA Reading, Vestas R&D in Cowes, Rolls-Royce's blade casting facility) plus a few bank
branches and shops, which are still that employer's workplaces.

The country boxes live in `fetch_osm_techparks.COUNTRY_BBOX` (36 countries: India, the main job markets
of North America, Europe, Asia-Pacific, the Middle East, Africa and Latin America; add a box before
running another). `overture-offices.yml` runs the Overture pass alone for a list of countries or `ALL`
and opens one data PR with a file per country.

`harvest_ats_offices.py` keeps each distinct street address with coordinates that an employer's own
SmartRecruiters postings publish (a point with no street is the board's geocode of the city centre and is
dropped, as are remote postings, (0, 0) and points outside the posting's country). This is the employer's
own statement of where the job sits, so it outranks both map datasets. Other boards that publish posting
coordinates can be added as functions next to `fetch_sr`.

Measure before and after any office or park source with `scripts/audits/map_pin_precision.py`: per city,
the share of roles on one named office, spread across several, at a district or park, and at the city
point, read from the public map API. A good source moves roles out of "city" without inflating "spread".

Next sources, in order (none of these are in yet):

2. **Wikidata** (CC0): headquarters (P159) and facility coordinates (P625) for listed and large employers.
3. **Postings that carry coordinates** (some ATS APIs and JSON-LD `jobLocation.geo`): the most specific
   evidence there is, per posting.
4. **Government lists** for India: SEZs (sezindia.gov.in) and STPI centres (stpi.in) publish names and
   states, not coordinates; geocode once and keep a reviewed JSON, never at request time.
5. **Google Places** only for the gaps left after 1 to 4, after a budget decision.

The older Overpass tech-park fetch (`fetch_osm_techparks.py`, `techparks-fetch.yml`, output
`data/techparks_osm.json`) is superseded by the park list above for any country with an extract.

## "Remote", but only for one country (2026-12-31)

Many boards say just "Remote" while the posting's page names whose residents may apply, in its JSON-LD
`applicantLocationRequirements`. We ignored it, so roles open only to the Philippines, Mexico or the US were
shown to everyone. Now:

* `custom_site.remote_places` reads it (codes and names; more than eight countries, or a name we cannot place,
  says nothing) and the location becomes "Remote (Philippines)".
* `backfill_descriptions` reads the page of a new "Remote" role even on the bulk vendors (JazzHR, HiringThing),
  `BULK_REMOTE_READS` per board and one at a time.
* `refresh_postings.py --bare-remote` does the same for stored rows, 500 a day in the nightly maintenance. Each
  row is read once: step 3 of `migrate.py` records the date from which pages are read this way.
* `title_country_scope` also takes a country at the end of a title ("Drug Screening Specialist - Philippines"),
  and `clearance_country_scope` one named by a clearance (TS/SCI and SkillBridge are the US, SC and DV the UK).

## Added by hand from the ops console (2027-01-02, #99)

`/admin` > Ingestion & coverage > "Add by hand" (`manual_ingest.py`, `GET`/`POST /api/admin/ingest`):

* **Employer boards.** Up to 500 links, typed, pasted from a sheet or from a CSV, ten checked at a time. A board on a
  vendor we read must answer now with at least one role; it is then written to `targets.json`
  (`discovered_from: ops_console_manual_import`) and read by the next scrape. An employer's own careers page joins the
  coverage queue instead, and job sites and social pages are refused.
* **Job description.** One pasted message, email or description. Title, employer, place, link and work mode are read with
  rules, shown for correction, and the tags it would get are shown first, with those nobody stated marked. Phone
  numbers and email addresses are removed before anything is stored.
* **Google Form.** `forms.gle` links are followed to Google's own form page and read from `FB_PUBLIC_LOAD_DATA_`. A form
  that takes no more answers is refused.
* **History.** Every batch with who added it and a one-click undo: boards leave `targets.json`, roles close.

A role added by hand goes through `JobPosting`, the same title and link checks, and the same one-role-one-row rule as a
scraped one, with `target_id = 'manual'`. Its page is asked first; one that says it has closed is refused. After that
the daily check closes it like any other (docs/liveness.md).

The work runs in a child process (`python manual_ingest.py <op>`, JSON in and out): importing `scraper` in the web
process would set up its logging and error reporting a second time.
