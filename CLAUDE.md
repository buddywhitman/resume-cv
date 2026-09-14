# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this repo is

Two unrelated things live side by side:

1. **`scraper/`** — the only real codebase: **CareerAlerts PRO / "Employed by Guaq AI"**, a commercial
   multi-tenant SaaS (jobs.guaqai.me) built around a 24/7 off-campus job-ingestion engine (see below). It's
   grown past "personal scraper with a UI" — Clerk-authenticated B2C accounts, referral payouts, a paid tier,
   and a B2B org-facing PE/hiring-intelligence portal all sit on top of the same ingestion pipeline. Everything
   else in this section is about `scraper/`.
2. **Everything else** — a personal job-search reference vault, not code:
   - `ai/`, `hardware/`, `embedded/`, `software/`, `finance/`, `research-govt/`, `bschools/`, `foss/`, `bounty/`,
     `postgrad/` — one folder per target company/program, used to track applications. Mostly empty placeholder
     dirs; don't treat them as something to build out.
   - `master/` — LaTeX résumé sources (`*.tex`) for different tracks (swe, embedded, hardware, data, devops, etc.),
     compiled with `pdflatex <file>.tex`.
   - `docs/adr/` — architecture decision records for the scraper platform; check these for *why* before changing
     ingestion, tagging, or dashboard auth/payment logic.
   - `docs/ARCHITECTURE.md` — the whole pipeline end to end with mermaid diagrams: where
     targets come from, every decision gate in a scrape run, the exact regex the quality
     gate applies, the enrichment order, fact-vs-deduction, the feed query's filter chain,
     and a table of invariants. Start here before changing ingestion or the feed.
   - `docs/deployment/edge_node.md` — details on the remote edge-node deployment target.

## Commands

All commands run from `scraper/`.

```bash
# Setup
pip install -r scraper/requirements.txt
playwright install chromium
cp scraper/env.example scraper/.env   # set DATABASE_URL, GITHUB_TOKEN

# Scraping
python scraper.py --dry-run --target nvidia   # single target, no DB writes
python scraper.py --dry-run                   # all targets, no DB writes
python scraper.py                              # full run, writes to Postgres

# Dashboard (serves UI + API)
python dashboard.py --port 8050
# Add ?e2e_bypass=1 to the URL to reach the authenticated app shell without a real Clerk
# sign-in (dev_admin identity) — real Clerk sign-in isn't automatable without seeded test
# credentials, so this is how both local manual testing and the Playwright suites below
# reach the feed/filters/tabs.

# Review queue
python review.py --stats
python review.py --applied 42
python review.py --mark 37

# Tests — run from scraper/, either as "tests.xxx" (cwd=scraper/) or "scraper.tests.xxx"
# (cwd=repo root) both work. Pure-function suites need no DB/server:
python -m unittest tests.test_e2e_flow tests.test_suitability_scorer tests.test_job_posting_title_sanitization tests.test_hierarchical_tagger tests.test_clerk_webhook tests.test_risk_engine tests.test_health_drift tests.test_kind_preference_scoring tests.test_domain_taxonomy tests.test_remote_and_visa tests.test_description_extraction tests.test_education_matching tests.test_taxonomy tests.test_profile_matching
# Persona feed audit — builds the profile a real person would have after onboarding, asks
# /api/jobs for their feed, and checks EVERY returned row against what they are eligible
# for. Needs a populated database, so run it against production, not CI:
TEST_BASE_URL=https://jobs.guaqai.me python -m unittest tests.test_persona_feeds_e2e
# Feed integrity audit — junk listings, domain coverage, apply links, fabricated metadata.
# Spawns its own server; uses the DB as ground truth when reachable. Point it at prod to audit prod:
python -m unittest tests.test_feed_integrity_e2e
TEST_BASE_URL=https://jobs.guaqai.me python -m unittest tests.test_feed_integrity_e2e
# Retro-apply the data-quality gate to rows already in Postgres (dry-run by default):
python purge_junk_listings.py            # report
python purge_junk_listings.py --apply    # soft-delete + clean titles, writes purge_undo_*.json
# Needs a reachable Postgres (DATABASE_URL / .env):
python tests/test_multi_domain_ingestion.py           # plain script, not unittest — no assertions, just prints
python -m unittest tests.test_e2e_all_personas         # spawns its own dashboard.py on a scratch port
python -m unittest tests.test_auth_security            # spawns dashboard.py with ENABLE_DEV_BYPASS=false — the real prod posture
python -m unittest tests.test_risk_gate_e2e            # asserts the abuse-risk gate is actually wired, not just written
python -m unittest tests.test_record_target_health_drift  # asserts drift classification is actually persisted, not just correct in isolation
TEST_BASE_URL=http://127.0.0.1:8050 python -m unittest tests.test_comprehensive_e2e  # needs dashboard.py already running
python tests/test_ui_filters_e2e.py                    # Playwright browser E2E (async), spawns its own server
python tests/test_full_ui_e2e.py                       # Playwright browser E2E (async), spawns its own server
python tests/test_mobile_layout_e2e.py                 # Playwright: asserts no horizontal overflow at 360/412/768px
```

**Config precedence gotcha, in the order it actually bites:** the edge node's `scraper/.env` feeds
`docker compose`, which bakes env into the container at *creation*; the cron line's `docker exec -e ...`
overrides that per-run. `SCRAPE_ROLE_TYPE` was pinned to `both` in *both* the host `.env` and the crontab,
silently re-imposing the early-career coverage ceiling that `all` was meant to remove — changing the repo's
compose file alone did nothing. Also: **`docker cp` hot-swaps do not survive `docker rm`/recreate** — a
recreated container runs whatever the last built *image* holds, so re-copy the files after any recreate.

Deployment (`deploy.ps1` from repo root) runs the fast unittest suites, then `scp`s the files
dashboard.py and scraper.py actually import — plus `targets.json` — to the edge node and
`docker cp`s them into the running `job-scraper-dashboard` container (hot-swap, no rebuild).
**Don't hand-edit that list: `scraper/tests/test_deploy_manifest.py` derives it** by walking both
entrypoints' imports through the AST (including imports inside functions, which a grep misses) and
fails if anything is missing from `deploy.ps1` or the `FILES=` line in `scraper-ci.yml`, or if the
two disagree. It exists because the list drifted three times: `db_schema.py` crashed a deploy on
import (the visible failure), while `target_resolver.py` and `targets.json` were absent for far
longer and failed *invisibly* — a hot-swap only replaces what it names, so an omitted file keeps
whatever the last built image holds. The edge node was running a stale resolver, and no target
repair or prune had ever reached production. Defaults
to `192.168.1.200` (LAN — the only one reachable from outside the home network right now; the
Tailscale IP in `docs/deployment/edge_node.md` requires the caller's own machine to be on the
tailnet). Docker/Compose files are in `scraper/deployment/`.

### CI/CD (`.github/workflows/scraper-ci.yml`)
- `test` job (GitHub-hosted `ubuntu-latest`, triggers on any push/PR touching `scraper/**`):
  installs `scraper/requirements.txt` + Playwright Chromium, spins up a Postgres service
  container, and runs the full local test suite above end to end.
- `deploy` job (`needs: test`, only on push to `main`): runs on a **self-hosted runner
  registered directly on the edge node** (labels `[self-hosted, edge-node]`) — so "deploy" is
  just `cp` + `docker cp` + `docker restart` on the same machine, no SSH keys or LAN access
  needed as GitHub secrets. The runner itself has to be registered once by hand (short-lived
  registration token from repo Settings → Actions → Runners, or `gh api
  repos/<owner>/<repo>/actions/runners/registration-token -X POST`) — that's a one-time,
  human-run setup step, not something to automate from CI itself.

## The platform's actual mission — read this before "improve coverage" work

**The goal is completeness with accuracy, not volume.** Every person who could plausibly
be job-hunting — any domain, any seniority, any geography, any visa situation — should be
able to find every live role they are actually eligible for, and only roles they are
actually eligible for. Two failure directions are equally real and equally worth fixing:
missing a role someone qualifies for, and showing a role they don't. A bigger number in
`/api/admin/observability` is not the win condition on its own; a bigger number of
*correctly tagged, currently-live, ingested-from-a-real-ATS* roles is. Fabricated
metadata, a mis-resolved employer, or a stale posting counted as fresh are all worse than
not having the row at all, because they cost the user's trust rather than their time.

**How this actually gets bigger over time — four real, running mechanisms, not one:**
0. **More employers, without a seed** (`discover_ats_tenants.py`): an ATS vendor publishes
   a directory of *all* its tenants so Google can index its customers' jobs, and that
   directory is a complete employer list we can read directly. This exists because
   mechanism 1 below is **seed-bound** — it can only reach an employer whose board is
   already linked from a posting we ingested, so an entire vendor none of our sources link
   to is invisible to it for ever. Measured: `applytojob.com` (JazzHR) appeared in **0** of
   386,014 live rows while JazzHR's own directory listed **7,600 tenants and ~115,000 open
   roles**. Being listed is not sufficient — every candidate is fetched, must not be a
   lapsed tenant, and must return real roles before an entry is written (91% did on the
   first measured batch; 34 lapsed tenants were correctly refused). Note this is still not
   web crawling: it reads one file the vendor publishes for exactly this purpose, then
   verifies each board independently.
1. **More employers, from what we already have**: `discover_targets.py` reads ATS URLs out
   of postings already
   ingested (every scrape that finds a new board is a lead for the next one),
   `repair_targets.py` re-detects an employer that migrated ATS, and `verify_targets.py`
   removes only what's provably gone. None of these guess — every addition is verified to
   answer its own API and return live roles first (ADR 015/019/022's whole point).
2. **Better tagging**: `hierarchical_tagger.py`/`sector_adapters.py`/`taxonomy.py` decide
   domain, seniority, category, and eligibility signals from title+description text —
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
   report. **This is expected, ongoing work, not a one-time cleanup** — the correct
   response to "not enough roles for X" is always to check `target_health` /
   `/api/admin/diagnose-feed` for what's actually broken for that domain, the same way
   the sessions that produced ADR 015/019/022/024 did, rather than assuming employers are
   simply absent.

**None of this is an LLM crawling "the whole internet" autonomously**, and it should not
be sold or described that way. It is closer to a large, disciplined, continuously-run
verification pipeline: a fixed catalogue of ~5,000 known employer boards, each on a
specific ATS integration or Playwright, re-scraped on a schedule, with automated discovery
adding *candidates* that are only kept once they are independently proven live. If asked
to make it "search all of Google/the web for jobs" or similar — that is a different,
much lower-precision product (an aggregator, not an index), and should be flagged as a
material change in what the platform promises, not implemented quietly under the same
"index every job" claim.

**Niche and non-tech profiles are a first-class target, not an afterthought.** Hardware
(RTL/verification/DFT/physical-design, not just "C++"), legal, medical, mechanical/heavy-
industrial, hospitality, and every other vertical taxonomy.py names deserve the same
granular skills, categories and target coverage tech roles already have — a gap here
(as opposed to a gap from an actually-nonexistent employer or role) is a bug in this
platform's own scope, to be closed the same way the tech-side gaps already have been.

## Architecture

### Ingestion (`scraper.py`, `target_resolver.py`)
- **`SCRAPE_ROLE_TYPE=all` is the default and means "ask upstream for everything"** (`role_search_terms()`,
  shared by the Workday/Google/Microsoft/Eightfold/HN scrapers) — see ADR 011. Each of those used to build its
  upstream query only from early-career keywords ("intern", "graduate", "sde 1", …), which is a coverage
  *ceiling*, not a filter: a senior SRE or a staff nurse at one of those employers could never enter the index
  because nothing ever asked for them. There was no "everything" setting — even `both` only unioned intern +
  new-grad terms, and Google additionally hardcoded "software" into every query. Narrow modes are kept for
  targeted re-scrapes. If you pin `SCRAPE_ROLE_TYPE` in a deployment config, you re-introduce the ceiling —
  all of `deployment/` was flipped from `both` to `all` for exactly this reason.
- `MAX_JOBS_PER_TARGET` (default 1200) bounds one target's share of a run; in "all" mode a single large
  Workday tenant would otherwise starve the other ~4,900 targets.
- **A large share of `targets.json` was fabricated by the bulk generators** (ADR 015). 3,000 entries are
  literally `global-enterprise-1` … `global-enterprise-3000` with invented hostnames, and hundreds of real
  companies had their URL guessed as `https://www.<id>.com/careers` — `www.eicher-motors.com`,
  `www.10x-genomics.com`, neither of which exists. Measured: **3,335 of 4,962 hostnames do not resolve**. This
  is why `playwright_html` reads as "6% of targets work" — the denominator is mostly fiction, and most of a
  scrape's wall clock is spent waiting for DNS to fail. Use `python prune_dead_targets.py` (dry-run by
  default) to repair/remove; it **repairs before removing** (de-hyphenating recovers ~40% of them as real
  companies) and never touches a target that has ever produced a job, whatever DNS says today.
- `targets.json` (~2MB) is the source of truth: ~5,000+ companies, each with `id`, `tier`, `track`, `ats`,
  `scrape_url`, `scrape_method`. Adding a company = adding an entry here (see `scraper/README.md` for the schema).
- Per-target scraping dispatches on `scrape_method`: `greenhouse_api` / `lever_api` / `ashby_api` /
  `workday_api` / `google_api` / `microsoft_api` / `github_api` all hit public/hidden JSON APIs directly.
  `playwright_html` is the fallback for anything without a known API, using headless Chromium + page-hash
  change detection (`page_hashes.json`).
- `target_resolver.py` auto-discovers/backfills target entries by scanning the reference-vault folders
  (`ai/`, `hardware/`, `finance/`, ...) and formatting company names. **It runs at the start of every
  scrape and writes `targets.json`** — which is why it, not the generators, was the real source of the
  fabricated targets in ADR 015 (see ADR 022): every cleanup was undone by the next run. It now resolves
  to `None` rather than guessing, and identity-checks anything that came from outside — a 200 is not proof
  (`next.com/careers` 200s by redirecting to `apple.com`), a slug existing is not proof (SmartRecruiters
  answers *every* slug with `200 {"content":[]}`), and a *populated* board found by search is still not
  proof (search corrects typos, so the folder `felxport` resolved to Flexport's real board). Keep
  `stems_match` containment-based, not fuzzy: a typo is one edit away, so edit-distance matching passes
  exactly the cases this must reject. `--target X` skips the sync entirely — a debug run must not rewrite
  the file that decides what production scrapes.
- `scraper/generators/*.py` are one-off scripts that bulk-generated large batches of `targets.json` entries
  (10k/50k/global-2000 directories, non-tech expansion). Not part of the runtime path — only re-run when
  deliberately expanding target coverage.
- `SCRAPE_ROLE_TYPE=all` paginates properly, so `TARGET_TIMEOUT_SECONDS` (default 90, was a literal 45) and
  `WORKDAY_PAGE_DELAY` (0.4s, was 2s) matter: Workday caps page size at 20, so a deep fetch is dozens of
  sequential pages and the old budget spent 120s asleep against a 45s timeout — **every** large Workday target
  timed out with zero rows. Verified after the fix: boeing 705 roles, cadence_india 572, broadcom 360, all
  previously 0.
- **Repeatedly-failing targets are backed off, never disabled** (`backoff_hours`, ADR 018): 0-2 consecutive
  failures retry every run, 3-5 wait 16h, 6-11 wait 48h, 12+ weekly. `target_health` used to record failures
  that nothing acted on, so a month-dead target was retried every 8h forever while healthy ones queued behind
  it. The never-disable property is load-bearing: a source that comes back heals itself, and
  `record_target_health` resets the counter to 0 on any success — keep that `THEN 0` or recovery breaks
  silently (there's a test).
- **`skill_syncer` runs at the end of every scrape.** It was dead code — nothing had ever called it — so the
  "self-improving" half of matching never happened and `SKILL_DICTIONARY` only knew hardcoded terms. Wrapped
  so a failure logs and continues; a skill-dictionary problem must not fail an ingest.
- **`prune_dead_targets.py` refuses to run against a database with <500 proven targets.** It decides removals
  partly on "has this target ever produced a job", so pointing it at a local dev DB would delete targets that
  are working in production — unrecoverable coverage loss dressed up as cleanup. Run it inside the edge-node
  container where `DATABASE_URL` is the real one.
- **A DNS pre-check runs before each target** (ADR 016): if the hostname doesn't resolve, the target is
  skipped immediately and recorded as `error: hostname does not resolve`, rather than burning the 90s timeout.
  With two thirds of `targets.json` pointing at domains that never existed, this was the biggest remaining
  time sink — measured 44.9s -> 24.6s on 80 `playwright_html` targets. It is deliberately non-destructive
  (nothing is deleted, a domain that starts resolving is picked up next pass) and treats *only* a definitive
  NXDOMAIN as failure, since a resolver timeout must not read as "this employer doesn't exist".
- **Targets are scraped concurrently** (`SCRAPE_CONCURRENCY`, default 12) — see ADR 014. Sequentially a full
  pass over ~4,960 targets took **~7 hours** against an 8-hour cron, so runs routinely didn't finish and
  `last_seen_at` never advanced for whatever they didn't reach: 68% of the live catalogue had gone 15-18 days
  without a refresh. Measured on the same 60 targets: 4m08s sequential vs 53s at concurrency 12 (4.7x), with
  identical results. Don't make this sequential again to "be polite" — different targets are different hosts;
  the cap exists to bound sockets and concurrent Chromium pages, not request rate to one site.
- Because of that concurrency, **`ScrapeWarningCapture` routes through a ContextVar hung off the logger
  object**, so each task collects only its own warnings (misattributing a failure would make `target_health`
  name the wrong broken source). It's on the logger rather than at module scope because `scraper.py` gets
  exec'd more than once per process (`retag_jobs.py` and the tests load it by path) and each exec would
  otherwise attach its own handler and double-count every record.
- **Two robustness rules apply to every source** (ADR 013). (1) The shared httpx client is built with
  `AsyncHTTPTransport(retries=3)`: every scraper here gives up on a target the moment a request raises, so one
  flaky TCP/TLS handshake used to cost that employer's whole catalogue — measured against careers.cisco.com,
  1 in 6 cold connections failed and dropped all ~1,175 Cisco roles. (2) A `scrape_method` with no registered
  scraper falls back to the generic Playwright path instead of returning nothing for ever — `successfactors_api`
  was configured for 9 large employers (Wipro, HCLTech, Moody's…) with no implementation for a long time.
- **Four ATS integrations were added after measuring which vendors the catalogue actually runs on**, rather
  than by picking well-known names. Each fixes a whole class of silent zeros:
  - `successfactors_api` (SAP RMK) is the only source here with **no JSON API** — it renders the job list
    server-side, which is why watching a careers page for job-shaped JSON finds nothing for these tenants.
    Two layouts are both live: `tr.data-row` (Halliburton, Knorr-Bremse) and `li.job-tile` carrying `data-url`
    (Acer). Paging is `?startrow=N` with a per-tenant page size, so measure it from page one.
  - `icims_api` — the classic `*.icims.com/jobs/search` portal serves an empty shell, but the Career Site in
    front of it exposes clean JSON on the *company's own* host at `/api/jobs?page=N&limit=100` (`limit` caps
    at 100; 200 is a 422). Each record wraps its fields in a `data` key — read the outer object and every
    field comes back empty.
  - `darwinbox_api` — common across large Indian employers. Its WAF fingerprints the **client**, not the
    headers: byte-identical requests get 200 from urllib and 403 from httpx, so this one source deliberately
    uses the stdlib client on a worker thread. It also needs the careers site's `Origin`/`Referer`.
  - **Every `phenom_api` target must carry a `ref_num`** and point `scrape_url` at the `/widgets` endpoint.
    Without either it bails to Playwright and silently yields nothing — 8 of 11 Phenom targets were in that
    state while Cisco, which had one, returned 1,000 roles. The value is in the POST the careers page makes
    on load, so read it from there rather than guessing. Two tests pin both invariants.
- **`repair_targets.py --workday-scan` finds a Workday board from the target id alone.** Workday needs
  tenant + datacentre + site and only the tenant is guessable, but the CXS endpoint distinguishes its failure
  modes — **404 = right datacentre, wrong site; 422 = wrong datacentre or unknown tenant** — so one bogus-site
  probe per datacentre locates the datacentre in ~10 requests and a company not on Workday stops there. Found
  20 boards unattended. Expect a tail it cannot place: real site names are arbitrary strings
  (`External_Career_Site_Barclays`, `Careers_at_Quantiphi`, Flowserve's `applied`).
- **`verify_targets.py` asks every configured endpoint whether it still exists**, which is the other half of
  `target_health`: health says a target produced nothing, this says whether the *URL* is the reason. It is the
  only thing that deletes from `targets.json`, so its buckets are the safety property — `live` / `empty` /
  `malformed` / `mismethod` / `gone` / `error` / `unknown`, and **only `gone` AND never-produced is removable**
  (job counts unreadable ⇒ nothing is removed at all). Four rules it has already had to learn:
  - **Run it against production, or it deletes working employers.** `scraper/.env` sets
    `DATABASE_URL=postgresql://postgres@localhost/job_alerts`, so any of these tools run from `scraper/`
    silently reads the *dev* database — 8,899 rows across 122 targets against production's 335,303 across
    ~1,900. "Has this target ever produced a job" then answers *no* for nearly everything, and every 404
    becomes a removal: one run marked **122 live employers removable** (Canon, Bose, DHL, Danaher,
    Deere, Asian Paints, CME Group…) and wrote it to `targets.json` before the DSN was checked.
    `MIN_PROVEN_TARGETS = 500` now makes `load_job_counts()` fail closed below that bar, the same rule
    `prune_dead_targets.py` already had. Run it inside the edge-node container, and treat any tool that
    decides deletions on "has it ever produced" as production-only.
  - **Never truncate the response before parsing it.** A `read(cap)` on JSON made valid Greenhouse boards
    unparseable and reported **402 healthy targets as errors** — the tool's own bug, one step from deleting
    them. Cap HTML if you like; never JSON.
  - **A 403/429/5xx is not evidence.** Only 404/410 (and Workday's 422) mean the board is gone; everything
    else is throttling, and the run prints an error breakdown so a wall of 429s is visibly a bad probe rather
    than 200 broken employers. For `playwright_html` targets a page that loads but looks empty proves nothing
    — they are JS-rendered, which is why they use Playwright.
  - **Distinguish "gone" from "configured wrong".** 25 `workday_api` targets could never be read at all: 13
    pointed at the human-facing URL (`…/en-US/SiteName`) rather than the CXS API, and 12 were not Workday
    URLs at all after the employer migrated. Both reported clean runs forever. `cxs_url_from_human()` is an
    exact transform, so applying it is a repair, not a guess — and if the derived endpoint 404s, the *board*
    is gone (that used to be filed as `error`, which meant it was never removed). A non-Workday URL on
    `workday_api` is `mismethod`: reclassified to `playwright_html`, never deleted, because the page is
    usually still a real careers page.
- **India's largest graduate employers are not on any ATS we can read, and that is a known, measured gap.**
  Cognizant, Mphasis, Coforge, Hexaware, Virtusa, Zensar, Cyient and Tech Mahindra are absent from
  `targets.json` entirely; TCS, Infosys, Capgemini and LTIMindtree are configured but point at marketing
  pages. Together they hire graduates in the tens of thousands, which is most of the "there are only N
  new-grad roles in Hyderabad" gap. Three approaches were tried and **all failed, so don't repeat them**:
  (1) HTML fingerprinting the careers page — every one is a JS shell that names no ATS; (2) the Phenom
  `refNum`-in-page trick — no `refNum` on any of them; (3) probing each known ATS API endpoint
  (SuccessFactors `/search/`, iCIMS `/api/jobs`, Eightfold `/api/apply/v2/jobs`, SmartRecruiters, Oracle
  CX) against their careers hosts — nothing answered. Only two were placeable at all: Mphasis is Phenom
  (careers.mphasis.com) and Virtusa is on Taleo (`virtusa.taleo.net/careersection/`, and there is no Taleo
  scraper here). The rest run bespoke portals — TCS iBegin/NextStep, Infosys's own career portal,
  Cognizant's — which need a per-site Playwright scraper each. That is real work, not a config fix.
- **Do not widen ATS/domain guessing to more TLDs.** Tried and reverted: probing `.se/.ca/.cn/.co.in/...`
  for a company stem matches unrelated organisations that share a short name — `drdo.se`, `dor.se`, `cpp.se`,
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
  correct mechanism and reaches every legitimate shortening *by rule* — a trailing token is droppable only
  when it is a corporate form or a geography (`ai`, `ab`, `technologies`, `india`), never when it is the
  distinctive half of the name (`swift`, `bancorp`, `eye`, `money`). `tests/test_probe_slug_candidates.py`
  pins both directions. Note `stems_match` does **not** help here: it is containment both ways, so it passes
  `knight` ⊂ `knight-swift` exactly as it passes the `abb` ⊂ `abb-india` it exists to accept.
- **A migration found on a shared ATS host is weaker evidence than one on the employer's own domain.** A
  SuccessFactors board at `careers.asianpaints.com` or a Workday tenant at `bridgestone.wd5...` proves
  identity by the hostname itself; a Greenhouse/Lever/Ashby/SmartRecruiters slug proves nothing on its own.
  When `verify_targets --apply` reports migrations, the shared-host ones are worth opening before trusting.
- Scrapers disagree on how they signal failure — some return `None`, some log a warning and return `[]`. The
  Playwright fallback triggers on **either**: `None`, or zero rows with a warning logged during the scrape
  (via `ScrapeWarningCapture`). Only the `None` convention used to count, so Google's long-dead careers API
  silently produced nothing every run rather than falling back.
- **`target_health` records how every target's last scrape actually went** (status
  ok/empty/error/timeout, jobs found/inserted, consecutive failures, last error) — written by
  `DB.record_target_health()` from the main scrape loop, read by `python target_health_report.py`
  (`--status error`, `--never-run`). It exists because ~3,100 of ~4,960 configured targets produce zero rows
  and nothing distinguished "this employer has no openings" from "this scraper has thrown for a month"; the
  only signal was a WARNING in a log nobody reads. Scrapers that swallow their own fetch errors and return `[]`
  are still caught: `ScrapeWarningCapture` watches what they log during a target's scrape, so a zero-row run
  that emitted a warning is recorded as `error`, not `empty`. That avoids threading an error channel through
  ~25 independent scraper classes and works for future ones for free.
- **`status = 'degraded'` catches a source that runs clean but stopped meaning what it used to** (ADR 024).
  `ok` used to mean only "the scraper didn't throw" — Microsoft's careers page migrated to a different ATS
  and the target kept reporting `ok` with exactly one row (a stray Bing search URL) for weeks.
  `classify_health_status()` reclassifies a mechanically-`ok` run as `degraded` on either of two independent
  signals: the dominant apply-link host (`dominant_apply_host()`, majority vote so one outlier URL can't
  trigger it) changed from last run, or jobs surviving the quality gate fell under 40% of the historical max.
  `consecutive_failures`/backoff still key off the *mechanical* status — a degraded target is reachable and
  must keep being scraped at full frequency, not backed off like a dead host.
- **`repair_targets.py`/`discover_targets.py` now feed on `degraded` too, and every applied repair is
  audited** (ADR 024). `--status` defaults to `degraded,empty,error`; `load_broken()` no longer filters
  degraded rows to zero jobs, since a degraded target by definition still returns some. Every `--apply`
  writes a `target_repairs` row (prev/new config, jobs before) before mutating `targets.json`, and
  `--update-outcomes` later compares job counts and marks each `improved`/`no_change`/`reverted` — the same
  "make it visible as data, not a WARNING nobody reads" principle `target_health` itself was built on. None
  of this runs unattended yet; a weekly cron entry is proposed in ADR 024 pending confirmation, since it's a
  standing change to production. Known gap: automated re-detection only covers
  Greenhouse/Lever/Ashby/SmartRecruiters/Workable/Workday — a drifted Eightfold/Oracle/Phenom/iCIMS/
  SuccessFactors/Darwinbox target still needs a manual browser probe like the one that found Microsoft's move.
- **Dedup is by `fingerprint = sha1(url)` — the apply URL alone is a posting's identity** (ADR 020). It used
  to include `target_id` and `title`, so the same URL re-scraped with a slightly different title became a
  second row (6,423 duplicates on the live index; one Toast error-page URL stored 23 times under 23 titles),
  and two boards covering the same employer each kept their own copy of every shared role — which made
  acquiring a second board for an already-covered company unsafe. The query string is deliberately kept:
  `?gh_jid=` identifies the role on several ATSs. `dedupe_by_url.py` collapses pre-existing duplicates.
  NB `deduplicate_regional_jobs()` is a different thing — it runs *within* one target's results only.
- **`discover_targets.py` acquires new company boards from job URLs already ingested** (ADR 019). Aggregator
  postings link straight at the employer's ATS, and each slug is a whole board we weren't scraping — 321
  verified live on first run (Cisco, GE Aerospace, Logitech, Marvell, Postman, Renesas). Every board is
  verified to answer its API *and* return roles before being written; that check is the whole difference
  between this and the generators that invented `targets.json`. Self-improving: more scrapes -> more ATS URLs
  -> more boards. Run it after a prune, not on the 8-hour cron (it makes a network call per candidate).
- **`discover_ats_tenants.py` enumerates a vendor's tenants from the vendor's own published
  directory**, which is the only discovery mechanism here that needs no seed. `VENDOR_DIRECTORIES`
  is the registry; a vendor goes in it only after its directory has been fetched and its
  tenant regex checked against the real bytes, or we'd be reintroducing ADR 015 one level up.
  Three things it has already had to learn:
  - **Certificate Transparency does not work for this. Do not retry it.** The idea is sound
    on paper — every ATS-hosted board has a TLS cert, so crt.sh should enumerate the tenant
    universe — and it fails on both ATS shapes. Subdomain-per-tenant vendors (Workday,
    iCIMS, Phenom) serve tenants off a **wildcard** cert, so `%.myworkdayjobs.com` returned
    124 names of which *every one* was infrastructure (`dr`, `cp2-wd10`, `aade-wd106`) and
    not one was an employer. Path-per-tenant vendors (Greenhouse, Lever, Ashby,
    SmartRecruiters, Workable — `jobs.lever.co/<slug>`) have no tenant hostname for CT to
    have logged at all. crt.sh also 502s on the second heavy query, so a run that looks
    partially successful is mostly rate limiting.
  - **The directory inverts the identity trap, so use it that way.** The six recorded
    mis-resolutions here (us-bancorp, galaxy_eye, fi-money, knight-swift, greenhouse `tcs`,
    lever `oliverwyman`) all come from starting with a company name and guessing its slug. A
    directory starts from the other end: slug `foo` demonstrably exists, so ask *its own
    board* who it belongs to. Every target written carries the name from the board's
    `Organization` JSON-LD — `1647` is "Engineer Up", `easeinc` is "Ease Inc" — never the
    slug and never our inference. Where the board states no name, the slug is used as-is
    rather than prettified into a guess.
  - **Verify on posting links, not on layout markup.** The first liveness probe keyed on
    JazzHR's row CSS class, which JazzHR inlines into *every* board's stylesheet whether or
    not it has roles — that would have promoted empty boards. Counting links that match the
    posting URL shape answers the actual question and survives a redesign.
- **`jazzhr_api` reads a board in one request per employer, and is the first vendor where
  one ATS backs thousands of separate targets.** Two things follow from that and both are
  load-bearing:
  - **Politeness has to be per-vendor, across targets.** Every other scraper here throttles
    *within* one target (page N to page N+1) because one target is one host. `SCRAPE_CONCURRENCY`
    is explicitly not a rate limit (ADR 014 — it bounds sockets and Chromium pages across
    *different* hosts), so 7,600 same-vendor targets at 12-wide is ~23 sustained req/s at one
    vendor. `JazzHRScraper._vendor_gate()` is a module-level semaphore (`JAZZHR_CONCURRENCY`,
    `JAZZHR_DELAY`) shared by every target in a run — the only place that limit can live.
  - **Match `https?`, not `https`.** Boards differ in scheme: `easeinc` emits `http://` hrefs
    where `10pearls` emits `https://`. An https-only pattern returned **zero roles for a board
    that visibly had one**, with no error and a clean `empty` health status — across 7,600
    tenants, an unknown but certainly non-zero slice of a whole vendor missing silently. The
    URL is normalised to https before fingerprinting, since dedup is sha1(url) (ADR 020) and
    the same posting under two schemes would otherwise store twice.
  - Rows are found by **splitting on the row-start marker**, not by matching a start..end
    pair: a row's location lives in a nested `<ul><li>…</li></ul>`, so an end-anchored pattern
    stops at that inner `</li>` and a row with an *empty* location list runs on into the next
    row, merging two postings and dropping one.
  - A lapsed tenant serves a 200 page titled "Inactive Career Page" with no roles. That reads
    as a healthy-but-empty board to anything counting rows, so it is detected explicitly and
    warned about — `ScrapeWarningCapture` then records `error`, not `empty`, which is exactly
    the distinction `target_health` exists to draw.
- **`discover_ats_tenants.py --vendor-gaps` censuses apply-link hosts across the live index**
  and names the ATS vendors we have no integration for, counted in *distinct employers*
  rather than postings (a 5,000-role tenant is not market share; 200 employers with 5 roles
  each is). This is what stops discovery being a one-off import: `discover_targets.py` can
  only ever verify vendors it already knows, so a vendor with no reader is invisible to it
  however many employers sit on it. First run surfaced `brassring.com` (IBM/Kenexa — 2,164
  jobs, 3 employers, no scraper) and the parked-domain rows below. It also showed the
  catalogue is heavily concentrated: Workday alone is 601 employers and 251,782 jobs, ~65%
  of the index.
- Older dedup note: fingerprint on the `jobs` table; a target's postings not seen in the latest scan get
  `is_active = FALSE` via `last_seen_at` tracking rather than being deleted.
- `job_board_aggregator.py` pulls in non-ATS sources: RSS boards (WeWorkRemotely, RemoteOK) and Reddit JSON APIs,
  with `clean_reddit_for_hire.py` filtering out "candidate pitch" / self-promo posts via regex.

### Classification (no LLMs — everything is regex-based)
- **Classification runs at ingest**, in `JobPosting.enrich()` (called from `__post_init__`, alongside the
  other data-quality rules) — see ADR 011. It used to run nowhere: `hierarchical_tagger` existed but its only
  caller was `patch_tagging.py`, a manual whole-table script, so every row scraped after the last manual run
  sat in Postgres with the dataclass defaults (`industry_domain='tech'`, `role_type='new_grad'`, `yoe_min=0`,
  empty `tech_stack`). Measured: the 12.4k rows scraped in the four days before the fix were 100% tech / 100%
  yoe 0 / 100% no stack — a third of the catalogue matched against the wrong profile, growing every scrape.
  Don't move enrichment back out into a batch job.
- `role_type` carries the real seniority ladder: `internship` / **`new_grad`** / `junior` / `mid` / `senior` /
  `lead_exec`, plus `founding_engineer`. **`new_grad` is a distinct tier, not a synonym for junior** (ADR 012)
  — junior wants 1-2 years, new-grad wants none — and getting it wrong is this platform's worst failure mode
  since its core audience is graduating students. Before it existed, "New Grad Software Engineer" classified
  as **mid with 2 YOE** and 152 live "New College Grad - …" rows were filed as mid, i.e. invisible to exactly
  the people they were for. `EXP_LEVELS` **dict order is the precedence order** (first match wins): internship
  beats new_grad (so "Graduate Engineer Internship" is an internship), and senior beats new_grad (so
  "Sr. Data Engineer I" isn't junior). `_HIRING_FUNCTION_RE` stops "Campus Recruiter" and "Early Career Talent
  Development Specialist" — jobs *about* graduate hiring — being filed as graduate openings.
- Bare `trainee` maps to **new_grad, not internship**: in India "Graduate Engineer Trainee" / "Management
  Trainee" are full-time new-grad programmes. `fresher` is handled for the same reason.
- **An explicit level in the title beats a YOE phrase**, not the other way round. YOE is usually lifted from a
  description and often a nice-to-have ("2+ years preferred"); overriding on it demoted senior roles to junior.
  YOE only fills in when the title says nothing. `internship`/`new_grad` always report `yoe_min = 0`.
- **Hard eligibility signals are persisted and exposed** (ADR 017): `work_arrangement`, `visa_supported`,
  `relocation_supported` as columns, plus `education_req` / `clearance_req` / `employment_type` /
  `grad_year` / `yoe_min` in the `/api/jobs` payload. The tagger produced all of these from day one and the
  API threw them away, so a seeker could not filter on the things that decide whether they can take the job.
  `work_mode=` and `visa=1` filter in SQL like domain/location.
- **Three defaults were masquerading as findings**, all the same mistake as location's old `remote` fallback:
  `mode` was a substring check on the location string alone (99.3% "Onsite", zero Hybrid across the entire
  live feed); the tagger defaulted `work_arrangement` to `on_site` and `education_req` to `high_school` when
  the posting said nothing. All three now return `unspecified`, and **`visa_supported` is tri-state**
  (True sponsors / False explicitly refuses / None never said) — reporting "not mentioned" as False told
  every international seeker that no job sponsors.
- **Location classification** (`classify_market_location_scope`, ADR 016) reads a location most-specific-signal
  first — explicit country, then US state / Canadian province, then stated-remote, then an unambiguous city —
  and returns **`unspecified`** (never `remote`) when it can't tell. The old version matched a hardcoded city
  list anywhere in the string and fell back to `remote`, which was wrong both ways: 32.8% of all rows landed
  in `remote` (mostly on-site US jobs — there were no state codes at all), while `Cambridge, MA` read as uk,
  `Dublin, OH` as ie and `La Defense, France` as us. Now: us 38.6%, remote 5.4%, and only 1.8% of rows are
  non-empty but unparsed. Don't add ambiguous cities (Cambridge/Birmingham/Manchester/Dublin/Sydney/Perth/
  Ontario) to `UNAMBIGUOUS_CITIES` — they name places in several countries and need a qualifier.
- Two-letter codes that are both a US state and a country (`CA`, `IN`, `DE`, `GA`…) are resolved **by
  position**: ISO-prefixing feeds put the country first (`CN,Shanghai`, `US,CA,San Jose`), a US address puts
  the state after the city (`Hawthorne, CA`). Without that rule every Californian job read as Canadian.
- `jobs.location_scope` is **persisted at ingest** and filtered in SQL, like domain and role_type. It used to
  be derived at read time and filtered in Python after the row LIMIT — the same starvation bug that hid 19.5k
  non-tech jobs, applied to location (asking for India returned only the India rows inside the newest 1500).
- Domain ties are broken by **earliest match position in the title**, because a title names the role first and
  its subject matter after — "Sr. Counsel, Datacenter Development & Infrastructure" is a lawyer, not an
  infrastructure engineer. Ties used to fall to dict order, which always handed them to `tech`.
- The level is derived from the title, **not** from `classified_role_type_ctx` — that contextvar defaults to
  `"internship"` and is only set when a source routes through `is_eligible()`, so reading it labels every
  directly-constructed posting an internship.
- `retag_jobs.py` backfills existing rows (`--apply`, `--only-untagged`). It builds a real `JobPosting` and
  reads the enriched fields back rather than re-implementing the mapping, so backfill and ingest cannot drift
  — a test asserts they agree. It replaced `patch_tagging.py`, which had its own copy of the mapping and its
  own hardcoded DSN, which is how they drifted in the first place.
- `sector_adapters.py` classifies a posting into a primary domain (`tech`, `finance`, `life_sciences`,
  `law_policy`, `design_media`, `consulting`, `operations`, `business` — its `SECTOR_DOMAINS`/`DOMAIN_MATCHERS`,
  8 total) via keyword-pattern matchers, and exposes per-domain eligibility adapters used to accept/reject
  roles for a given sector. This is also what the dashboard's domain filter dropdown is limited to.
- `hierarchical_tagger.py` is the fuller progressive parameterizer: extracts YOE, grad batch year, work
  arrangement (remote/hybrid/on-site), market/location scope, visa sponsorship (H1B), and tech-stack keywords.
  Its `PRIMARY_DOMAINS` **imports the same 8 domain matchers from `sector_adapters.DOMAIN_MATCHERS`** (they used
  to be an independently hand-copied set that had already drifted — edit the pattern in `sector_adapters.py`
  and both benefit) plus two extra domains sector_adapters deliberately doesn't classify
  (`hardware_engineering`, `hr_people` — no UI filter bucket exists for them). Its `MARKET_SCOPES` (6 coarse
  buckets: india/us/uk/sg/eu/global_remote) is a genuinely different, coarser thing from
  `sector_adapters.classify_market_location_scope`'s ~35-country granularity — not consolidated, since they
  serve different granularity needs and merging would silently change either's output values.
- `suitability_scorer.py` does zero-cost TF-IDF + cosine-similarity matching between a parsed résumé and a job
  posting to produce a 0–100 suitability score. **Not stored in the DB** — computed per-request in
  `dashboard.py` against the logged-in user's profile, so scores are always per-user and never stale/shared.
  Scoring runs in Python, but **domain and role-type filtering is pushed into SQL** in `build_scored_jobs()`,
  ahead of its `ORDER BY scraped_at DESC LIMIT 1500` — that ordering is the whole point and must not be
  reversed (see ADR 010). Filtering in Python *after* the limit meant the newest-1500 window was all tech, so
  every non-tech domain filter returned literally zero while ~19.5k matching rows sat in Postgres. When no
  explicit domain filter is passed, the caller's onboarding `fields` preferences are pushed down the same way,
  so a finance user's row budget isn't spent on tech. `location_scope` is still filtered in Python — it's
  derived from free-text location at read time and has no column to filter on. yoe eligibility is likewise
  still Python-side.
- The scorer has **no artificial floor** — it used to hard-clamp every score to a 45–98 range (and 40 inside
  the raw TF-IDF calc, and a flat 80 for a résumé-less/empty profile), which meant a wildly wrong-domain,
  wrong-seniority job could never read as a bad match and an empty profile looked like a strong one on every
  listing. Floor is now 5 (just enough to avoid a nonsensical negative percentage after stacked penalties);
  an empty profile now reads as neutral (~50), not falsely confident (80). Don't reintroduce a floor "to make
  scores look nicer" — a low score being visibly low is the point.
- `skill_syncer.py` makes the tech-stack dictionary self-improving: it queries real custom skills from
  `user_preferences.skills`, fuzzy-clusters typos/variants against `SKILL_DICTIONARY` (`rapidfuzz` —
  `fuzzywuzzy` was unmaintained, swapped for a maintained drop-in), and persists newly-promoted canonical
  skills to `scraper/dynamic_skills.json`, which `suitability_scorer.py` loads at import time as an extra
  `SKILL_DICTIONARY["custom"]` category. Not wired to run automatically anywhere — it's a manually-run
  maintenance script like `audit_targets_coverage.py`, invoked via `python skill_syncer.py`.
  `dynamic_skills.json` is mounted as a docker volume (`scraper/deployment/docker-compose.yml`) so promoted
  skills survive redeploys instead of resetting to `[]` every time.

### Dashboard (`dashboard.py` + `dashboard_template.html`)
- `dashboard.py` is a single-file `http.server.BaseHTTPRequestHandler` app (`DashboardHandler`), no web
  framework — but it's now purely the REST API + template server. Routes are dispatched by string-matching
  `self.path` inside `do_GET`/`do_POST` (grep `elif path ==` to find endpoints, e.g. `/api/jobs`,
  `/api/stats/live`, `/api/user/profile`, `/api/user/onboarding`, `/admin`).
- The frontend (vanilla JS/HTML/CSS, no build step) lives entirely in `dashboard_template.html` — a single
  ~90KB file covering the marketing landing page, the guided onboarding wizard, the main app shell (feed/saved/
  referrals/feedback/profile), and the B2B org hiring-intel shell, toggled via `display:none/block` on their
  `#view-*` containers. `dashboard.py` reads it off disk (cached in-process for 60s) rather than embedding HTML
  strings — edit the template file directly for UI changes, not `dashboard.py`.
- Auth is Clerk; profile data (status, college, branch, CGPA, YOE range, skills, fields, cities, pay range) is
  persisted server-side in Postgres `user_preferences` via `/api/user/onboarding` and `/api/user/profile`, not
  `localStorage` — sessions are meant to carry across devices. (`localStorage` is still used client-side for
  incidental UI state like saved-job ids and filter panel open/closed, not as the source of truth for profile.)
- In-memory sliding-window rate limiter (`security_engine.py`): 120 req/min public endpoints, 15 req/min
  sensitive ones (auth, admin, feedback voting). It still backstops static/template requests, but `/api/*`
  is governed by the risk gate below, which sets the budget per caller instead.
- **`risk_engine.py` scores every `/api/*` request for abuse and sets that caller's limits** (ADR 023). It
  replaces `security_engine.enforce_device_session_limit`, a max-2-devices rule that **permanently suspended
  the account on a third device** — and that *had never been called from anywhere*, so it had never once run.
  It would have been wrong if it had: its fingerprint hashed the full User-Agent, so a Chrome auto-update
  burned a device slot and a one-line header change evaded it entirely, while the actual threat (one account,
  one device, 9,000 req/hr) never tripped it because behaviour wasn't a signal.
  - `DashboardHandler.risk_gate()` is the choke point, called at the top of `do_GET`/`do_POST`. Signals sum
    to 0-100 across five tiers — allow / monitor / verify / restrict / block — and the tier sets
    `requests_per_min` plus export/bulk access. **`RESTRICT` deliberately keeps the feed readable** (20/min):
    a suspected account that turns out to be a real user must not lose the product while a human looks.
  - **Two invariants have tests and must survive any weight change.** (1) *No single signal reaches BLOCK* —
    every weight is < 85, so a block always needs independent corroboration; `test_no_single_signal_can_block`
    asserts this over the whole `W` table, which is what keeps a travelling user or an office NAT out of the
    ban list. (2) *Nothing is permanent without a human* — deny-registry entries carry an expiry, and only an
    admin passing `days=0` can make one permanent; automated scoring cannot.
  - **The gate fails open**: any exception scores nothing and the request proceeds. A bug in abuse detection
    must never take the product down. Localhost is exempt, same as the flat limiter, or the E2E suites
    throttle themselves.
  - `stable_device_id()` hashes only platform/GPU/cores/memory/screen — things that survive a browser
    update. Volatile parts (UA, timezone, language, canvas) are stored separately and compared with
    `device_similarity()`. Don't fold a volatile component back into the stable hash; that's the exact bug
    the old fingerprint had.
  - ASN/datacentre detection is **reverse DNS, not a paid feed** — hosting providers name their PTR records
    after themselves (`ec2-….compute.amazonaws.com`). Resolved on a background thread and cached, because a
    cold resolver can take seconds and this sits on every request.
  - Set **`RISK_HASH_SALT`** in the deployment `.env`. Deny-registry identifiers are salted hashes (no raw
    email/IP/card token is stored); changing the salt later invalidates every existing entry.
  - Payment signals (`card_country`, `distinct_cards`, `chargeback_count`,
    `card_seen_on_banned_account`) are scored but **nothing populates them yet** — Clerk Billing would have to
    surface BIN and dispute data first. They contribute nothing until then; that's known, not an oversight.
  - Callers: `POST /api/security/device` (browser posts fingerprint components, server derives the id),
    `POST /api/security/signup-check` (pre-signup, bypassable) with the `user.created` webhook branch as the
    non-bypassable backstop, and `GET /api/admin/risk` / `POST /api/admin/risk-action` backing the review
    queue in the `/admin` portal.
- **The live site's Clerk app (`Employed by GuaqAI`) has only a development instance** —
  `dashboard_template.html` loads `pk_test_...clerk.accounts.dev`, verified via `clerk apps
  list`/`clerk config pull` (the Clerk CLI is authenticated on the dev machine; `clerk link`
  targets this app by its `application_id`). Dev instances carry Clerk's own user-count cap
  and a "Development mode" posture never meant for real signups — moving to a paid
  production instance (custom domain verification, `clerk deploy`) is the highest-leverage
  fix available here and needs the account owner's go-ahead (billing, DNS), not something
  to switch silently.
  - **The dev instance's own config was the direct cause of a real, reported signup bug.**
    `auth_email.verification_strategies` had both `email_code` and `email_link` enabled
    together, `auth_username.required_for_sign_up` was `true`, and `user_model.last_name.
    required` was `true` — none of `username`/`lastName` are read anywhere in this codebase
    (grepped `dashboard.py`/`dashboard_template.html`; the only hit is a `fullName ||
    firstName` display fallback), so both were pure friction. Combining required custom
    fields with email-**link** verification is a documented Clerk failure pattern in a
    modal/SPA context: the emailed link completes verification in a *different* browser
    tab/session than the one the custom fields were typed into, so that second context has
    to ask for them again (reported as "the same redundant fields in a clerk page"), the
    original tab is never told verification finished (reported as "missing feed
    redirects"), and a person who already completed it can land back on the sign-up form
    on a later visit (reported as "taken back to the sign-up page"). Reproduced directly by
    pulling the config (`clerk config pull`) rather than guessed at from symptoms.
  - **The fix is a `clerk config patch`**, prepared and dry-run validated but requiring
    explicit confirmation before applying (it changes live auth behaviour for a real
    product): drop `email_link` from both `verification_strategies` and
    `sign_in_strategies` (keep `email_code` alone — no cross-tab problem, since the code is
    entered in the same tab/session that requested it), set `auth_username.
    required_for_sign_up = false`, and set `user_model.last_name.required = false` (kept
    `enabled` for anyone who wants to add it, just not gating signup). Re-run `clerk config
    pull` after applying to confirm, and re-test the exact reported sequence (fill the
    modal, receive the code, verify, land on the feed) before considering this closed —
    this analysis was not accompanied by a live re-test of the *applied* fix.
- **Auth is real, not just cosmetic** (see ADR 008 for the full writeup — this used to have no server-side
  verification at all). `DashboardHandler.resolve_clerk_id(claimed_id)` is the gate every identity-sensitive
  route (`/api/jobs`, `/api/user/profile`, `/api/user/onboarding`) calls: a valid
  `Authorization: Bearer <clerk session token>` (verified via `security_engine.verify_clerk_session_token` —
  Clerk's public JWKS, RS256, no secret key needed) always wins; without one, a claimed identity other than
  the anonymous `dev_admin` is refused unless `ENABLE_DEV_BYPASS` is on. **`ENABLE_DEV_BYPASS` now defaults to
  `false`** (it used to default to `true`, silently granting `is_pro=True` to every user in any deployment
  that never explicitly set it — set it explicitly in local `.env`/CI, never in a real deployment). The
  frontend's `authFetch()` helper in `dashboard_template.html` attaches `Clerk.session.getToken()` to every
  call to those routes.
- `/admin`, `GET /api/admin/users`, and `POST /api/admin/manage-user` require HTTP Basic Auth
  (`DashboardHandler.require_admin_auth()`) against `ADMIN_EMAIL`/`ADMIN_PASSWORD` — previously wide open to
  anyone who found the URL. No hardcoded password fallback: an unset `ADMIN_PASSWORD` generates and logs a
  random one per process start instead of reusing a committed default. `/api/dev/bypass-pro` (grants `is_pro`
  to any clerk_id, no verification at all) 404s unless `ENABLE_DEV_BYPASS` is on.
- **`POST /api/webhooks/clerk`** (see ADR 009) is the only thing that syncs Clerk Billing upgrades/downgrades
  into Postgres `users.is_pro`/`plan_tier` — without it, checking out in Clerk has zero effect on the platform.
  Gated by `security_engine.verify_clerk_webhook()`, a stdlib (no `svix` package) HMAC-SHA256 implementation of
  Svix's signature scheme, checked against `CLERK_WEBHOOK_SIGNING_SECRET`. `dashboard.py.parse_body_json()`
  stashes the exact raw request bytes on `self._raw_body` for this route, since Svix signs those bytes
  verbatim — a re-serialized `json.dumps(json.loads(...))` body would fail verification. Register the endpoint
  in Clerk Dashboard → Webhooks (subscribed to `subscription.created/updated/active`,
  `subscriptionItem.canceled`) and set `CLERK_WEBHOOK_SIGNING_SECRET` in the deployment `.env` — neither step
  can be done from this repo. Org (B2B) seats/tiers now live in `organizations.py`'s `organizations`/
  `organization_members` tables, but this webhook doesn't touch them — B2B has no self-serve checkout
  (`dodo_payments.py` defines no org-tier product), so a subscription event naming one never arrives. Orgs are
  provisioned by hand via `/api/admin/orgs` (`create`/`seats`/`tier`, admin-auth gated) until B2B billing ships.
- **Two separate B2B surfaces exist, at different maturity.** `/api/org/hiring-intel` (`view-org`'s basic KPI
  cards, shown on a real Clerk organisation switch) is the simpler one — see ADR 007/008 (007's
  `/api/admin/competitors`/`/api/admin/tech-investments` were never actually built under those paths; this
  single endpoint is the real implementation). `/api/intel/{overview,company,vendors,technologies}`
  (`signals.py`/`market_panel.py`/`vendors.py`) is the fuller analyst workspace — market structure, per-company
  drill-down, ATS/vendor share, a daily point-in-time panel for real time series — reached via
  `window.enterIntel()`, gated server-side on `platform_role` (`member`/`analyst`/`admin`, resolved in
  `resolve_clerk_id`-style fashion, never trusted from the client) rather than on an org context. `analyst`
  seats are the ones `/api/admin/orgs` `seats` provisions. `?e2e_bypass=1&view=intel` reaches it without a real
  Clerk organisation, which is what let `tests/test_intel_workspace_e2e.py` exist at all. The market panel's
  time series only has history from the day `market_panel.write_daily_snapshot()` started running at the end
  of every full production scrape — a fresh deployment reads "no snapshots yet" honestly until that accrues.
- **The cross-user "who applied here and what happened" aggregation (interview questions/outcomes pooled
  across applicants, Glassdoor/Levels.fyi-style) does not exist.** `user_job_applications` (dashboard.py) is
  the private, per-user application tracker (status pipeline + remarks) that a future aggregation would read
  from — nothing currently reads it across users, and building that (moderation, anonymisation, abuse
  resistance) is a distinct, unscoped feature, not a B2B-intel gap.
- Card-tile and header-wordmark markup both used to share a `.logo` CSS class with conflicting rules (a
  46×46px fixed-size tile rule clobbered the header wordmark). The job-card avatar tile is `.co-tile`; `.logo`
  is the header wordmark only (`.emp-box` = the stylized "E" mark, `.emp-text` = "mployed"). Keep that split —
  reintroducing a shared class here silently wrecks the header again.
- **The app's real filter sidebar's id is `appFilters`** (`<aside class="pane filters" id="appFilters">`).
  There's a *second*, unrelated `id="filters"` on a landing-page marketing section further up the file — a
  past `renderFilters()` wrote into `$("filters")` instead of `$("appFilters")`, so the entire Type/Work
  mode/Field/City/Source/Match/Posted-within/eligible-only filter panel silently rendered into a hidden
  `display:none` landing-page element instead of the visible app sidebar. The sidebar rendered as a
  permanent 0×0 box and **no filter has ever actually been usable in production**. If the sidebar ever goes
  visually blank/zero-size again, check for an id collision like this one before anything else — it's an
  easy one to reintroduce by accident (e.g. copy-pasting a `group(...)` block near the landing page).
- **CSS cascade order matters here in a way that already caused a real bug twice.** The `@media (max-width:
  900px){.filters{position:static;...}}` override used to sit *above* the base `.filters{position:sticky;...}`
  rule in the file — same selector specificity, so source order decides, and the base rule (coming later)
  always won regardless of viewport width. The filters sidebar stayed permanently `position:sticky` and
  visually overlaid the job list on mobile. Fixed by moving all three `.shell`/`.filters`/`.detail`
  `@media` overrides to *after* their base rules (see the comment block above them in the CSS). If you add a
  new responsive override for an existing base rule, it must go after that base rule in the file, not before.
- **Specificity is the other half of that, and it has now bitten the same element twice.** `.btn.wide` is
  (0,2,0); a bare `.filters-toggle-btn` is (0,1,0). Source order never enters into it and **media queries add
  no specificity**, so `.filters-toggle-btn{display:none}` lost at *every* width and the mobile-only Filters
  control rendered as a full-width bar across the desktop layout for as long as it has existed. The identical
  trap had already been found on the same element for `width` and is documented in a comment a few lines
  away — the `display` rule was just missed. Any rule targeting a `.btn`-classed element must carry the same
  classes the `.btn` rule does (`.btn.wide.filters-toggle-btn{...}`), and both the hidden and shown halves
  must be written at matching weight so one cannot drift. `tests/test_feed_counts_and_age.py` pins both.
- **In dark mode the offset shadow has to be far quieter than its light-mode twin.** It was cream at `.85`
  alpha behind ~44 shadowed elements, on a theme whose borders are *also* cream, so every card carried a
  bright outline and a bright block behind it. A light mark on a dark ground advances much harder than a dark
  mark on a light one, so the same geometry that reads as depth in light mode reads as glare — which is what
  "even night mode is very overstimulating" was describing. Same offsets, `.22` alpha.
- **The company avatar tile palette (`COMPANY_COLORS`) is deliberately not restricted to the brand palette.**
  Those colours are employer identity, not product chrome; the "mustard and pink" complaint was about the
  product's own surfaces, and `--pink`/`--yellow` are retired from those (see the token block).
- Mobile/tablet nav is a real hamburger menu now (`#navHamburger` toggles `#tabs.open`, ≤900px — widened from
  700px because `.tabs`'s own `flex-wrap` let tab buttons wrap onto a second line at tablet widths while
  `.nav` kept a fixed height, spilling the wrapped row out below the header border), and the filters sidebar
  is collapsed by default on mobile/tablet behind `#filtersToggleBtn` (≤900px, same breakpoint) instead of
  always being expanded and pushing the list far down the page. The Clerk org-switcher/user-button divs are
  DOM children of `#tabs` (not siblings after `.searchwrap`) so they collapse into the hamburger for free. The
  org-switcher itself only mounts when `Clerk.user.organizationMemberships.length > 0` — mounting it
  unconditionally gave every individual user a second, redundant profile-picture button; users without an org
  can still create one from the `UserButton`'s "Manage account" modal (Clerk adds an Organizations section
  there automatically once Organizations are enabled). The upgrade sheet (`#shPay`) mounts Clerk's own
  `PricingTable` (`Clerk.mountPricingTable`) instead of a hardcoded price card + a button that opened the
  generic account-settings modal — picking a plan opens Clerk's checkout drawer directly.
- `?e2e_bypass=1` (checked first thing in the `window.addEventListener('load', ...)` handler) skips Clerk
  entirely and shows the app shell under the `dev_admin` identity — same fallback identity `/api/jobs` and
  friends already default to for any unauthenticated caller, so this doesn't widen what's actually reachable,
  it just makes the already-open app shell visible without a real Clerk session. Exists purely so Playwright
  can reach the authenticated UI (`tests/test_full_ui_e2e.py`, `tests/test_ui_filters_e2e.py`) — real Clerk
  sign-in isn't automatable without seeded test credentials. Don't remove it without replacing the E2E
  coverage that depends on it.
- **Two paid features were fully built server-side and had no UI at all** (ADR 013), while the upgrade sheet
  sold both. `/api/job/<id>/referral-contacts` (+ `referral_finder.py`) is now wired into the job detail pane
  behind a "Find referral contacts" button, loaded on demand. Telegram alerts got the route they never had
  (`POST /api/user/telegram`, + `telegram` in the `/api/user/profile` response) and a control in the Profile
  screen. When adding a server capability here, check it has a caller — the route/UI diff (`path ==` in
  dashboard.py vs `fetch(` in the template) is cheap to re-run.
- User-facing counts must come from `/api/stats/live`, not be hardcoded. "92,000+ open positions" sat in three
  places in the template while the index held ~42k; the `.live-jobcount` spans are populated from the real
  `total_jobs` now. Same principle as the fabricated per-job metadata that was already removed. **The daily
  rate and the target count were hardcoded too** and are now `.live-dailycount` / `.live-targetcount`, driven
  from `scraped_24h` / `total_targets`. The rate claim is the one a visitor can least verify and we can least
  defend, so it comes from the endpoint or it does not get made.
- **`jobs.posted_at` is TEXT, not a timestamp, and holds four different formats** — ISO date, ISO datetime
  (sometimes with an offset), epoch seconds, and epoch **milliseconds**. `dashboard.parse_posted_at` takes all
  four and returns `None` for anything else, including a date in the future, which is a parsing artefact
  rather than a fact. 98% of rows carry a usable value, which is why this is worth doing properly.
- **The age badge is on the employer's clock, `checked_mins` is on ours, and the card must never blur them.**
  `mins` used to be `scraped_at` unconditionally, so "7d ago" meant "we crawled this a week ago". That one
  substitution produced three separate complaints: a meaningless badge, "0 fresh matches" above a full feed
  (freshness was `mins <= 240` against a scrape clock), and two rows of the same role showing different ages
  because different scrape batches caught them. `posted_known` travels with the row so the badge can say
  POSTED or SEEN; a fallback presented as a posting date is the same class of error as fabricated metadata.
  Freshness has exactly one definition (`isFresh`, 24h) shared by the badge and the header count.
- **`total_count` is a `COUNT(*)`, never `len(scored_rows)`.** The scored list is capped by `LIMIT 1500`, so
  reporting its length made every broad filter say exactly "1500 jobs" next to city chips counting the whole
  index and reading 12,669. Neither figure was wrong; they answered different questions under one label.
  `build_scored_jobs` returns a `ScoredJobs` list subclass carrying `match_total` and `window_saturated` so
  no caller had to change and the UI can say "ranking the newest 1,500 of 12,669" rather than implying it
  weighed them all.
- **A refusal must never render as an absence, and a no-op must never render as a success.** Two paid
  features were reported as broken and neither was: `/api/job/<id>/referral-contacts` answers 402 with
  `upgrade_required` and carries no `referral_data`, so the client fell through to "No referral contacts
  found for this role" — for the exact capability the upgrade sheet sells on the same screen. And the
  Telegram test returned `True` with no bot token configured, so the UI said "test sent" and nothing was.
  Check the paywall branch *before* the empty branch, and keep "not configured" distinct from "failed".
- **`TELEGRAM_BOT_TOKEN` has to be in `deployment/docker-compose.yml`'s environment block.** It was not, so
  the token was always empty inside the container however the host `.env` was written — the feature had never
  worked in any deployment. Same allowlist trap as POSTHOG_KEY and SENTRY_DSN.
- **Each app screen has a real URL** (`/feed`, `/saved`, `/referrals`, `/feedback`, `/profile`), pushed by
  `go()` and served by `APP_SCREEN_PATHS` in `dashboard.py`. Three parts have to hold together and each fails
  differently: no pushState and Back leaves the site; no server route and a reload 404s (worse than the
  original bug, because it breaks a URL we invited the user to keep); no path read on load and every deep
  link opens the feed. `popstate` must use `replace`, not `push`, or Back traps the user in a loop.
  `tests/test_routing_e2e.py` runs its plain-HTTP and browser checks against separate server processes on
  purpose — sharing one made the HTTP checks hang after Chromium had driven the same process.
- **A client-side default that filters must be checked against what the field it filters on can actually
  contain, every time that field's meaning changes.** `FRESHMAX` (the default value of the "Posted within"
  slider) was 336 hours (14 days) and had been harmless for as long as `mins` was `scraped_at`-based —
  almost every row is "fresh" on that clock, so the default never excluded anything in practice. The moment
  `mins` started preferring `posted_at` (see the age-clock entry above), that same 336 became a real,
  aggressive cutoff nobody had touched: measured on a real onboarded feed, the server correctly returned 656
  matches and the client's own `visible()` filter (`j.mins > f.fresh * 60`) discarded 655 of them, because
  655 of 656 real, currently-open postings were simply put up more than 14 days ago. Reported as "the feed
  looks very random" and reproduced as literally "1 of 656 jobs" shown. `FRESHMAX` is now 8760 (a year,
  comfortably past the ~315-day maximum observed) and the `hrs` formatter reads "any time" at that value
  rather than an alarming day count. The general lesson: this codebase has fixed the "absent must never
  exclude" bug on `fields`, `kinds`, `cities`, `location_scope` and `categories` already, each time because a
  filter's default was implicitly relying on a property of the data (small values, a particular vocabulary)
  that a later change quietly broke. Any default worth calling "no restriction" needs a comment saying what
  data shape makes that true, so the next change to that data can check its assumption.
- **`state.profile.kinds` was declared, defaulted to `[]`, and never written again after the onboarding
  wizard's "kinds" step was replaced by "employment_types" — so every account onboarded since then saved a
  profile with `kinds: []`, and every real user has one.** Two consequences, in two different files, from
  one dead key: `suitability_scorer.score_job_match`'s seniority-matching block (`KIND_ROLE_MAP`, explicitly
  documented as weighted to dominate the TF-IDF term "on purpose", built to stop an internship-seeker being
  shown senior roles) silently stopped firing for anyone, because `wanted_roles` was always empty; and
  `dashboard.build_scored_jobs`'s SQL row-budget pushdown (the fix for "a user whose only preference was
  Internship spent their whole 1500-row window on senior/mid postings") stopped narrowing anything for the
  same reason. Both read `EMPLOYMENT_TYPE_ROLE_MAP` now, a second table mapping `taxonomy.EMPLOYMENT_TYPES`'
  richer vocabulary (`trainee`, `campus_hire`, `new_grad_program`, ...) onto the same `role_type` values, unioned
  with whatever `kinds` still holds so neither UI's write can shadow the other. Reported live: a student with
  Business never selected among their categories saw a Business "Transport Executive" role scoring 91% —
  partly the dead-`kinds` bug (no seniority signal being applied at all to break the tie), and partly the
  FRESHMAX bug above narrowing the visible pool down to almost nothing, so whatever survived looked highly
  ranked by default. `tests/test_kind_preference_scoring.py`'s new `TestEmploymentTypesReachTheSameScoring`
  pins both the scorer and the SQL-pushdown half so a third onboarding rewrite can't repeat this silently.
- **`education/school_teaching` was a flat leaf while `healthcare/physician` (13 specialties) and
  `legal/counsel` (5 practice areas) were already nested** — the same specialty-axis pattern this taxonomy
  already uses elsewhere, just never applied to teaching. Added six curriculum-board children (IB, IGCSE/
  Cambridge, CBSE, ICSE, American/AP, State board), each written as *plain literal phrases* for
  `_KW_INDEX`/`_phrase_hits` — this file's keyword strings are never regex, whatever they look like, and a
  short acronym that is genuinely ambiguous elsewhere in English ("IB" as investment banking, "AP" as
  accounts payable) must stay glued to a word that only occurs in a curriculum context rather than being
  matched bare. `PYP`/`MYP` (IB's own programme names) and `CBSE`/`ICSE` are safe as bare tokens; `IB`, `AP`,
  `DP` and `ISC` are not. A title that interposes the subject between the board and "teacher" ("IB Hindi
  Teacher") can still resolve to the parent rather than the specific board when the title also independently
  matches two of the parent's own keywords (e.g. "homeroom" and "teacher" both firing) — accepted as within
  the same tolerance `category_affinity` already designs for everywhere else (a parent match still surfaces
  the row, just ranked below an exact one), not chased further. Also added 7 real international-school
  employer targets (GEMS, Cognita, Inspired Education, Dwight, UWC, Nord Anglia, GIIS) — teaching had *zero*
  dedicated sources before this (the closest existing entry was an ed-tech company tagged for its own
  software engineering hiring, not teacher hiring), so the taxonomy had nothing to classify. `finance` was
  checked for the same asymmetry and does not have it — it already has 13 second-level categories, more than
  legal's 4, so no changes were made there.
- **Work authorisation is the one onboarding answer that seeds a feed filter.** Everything else the wizard
  collects is a preference and only affects ranking — copying preferences into hard filters is what once hid
  roles people were eligible for over a single mis-tagged field. Authorisation is a legal fact the user
  stated explicitly, and leaving the chip on "Anywhere" showed a tester roles in a country he had no way to
  work in. It stays visible, one click from "Anywhere", defaults only when a country was named, and
  "Where I can work" keeps remote and unspecified-location roles.
- **When it is not known whether someone has onboarded, ask.** A failed `/api/user/profile` lookup used to
  render the feed and stop, silently skipping the wizard — and right after sign-up is exactly when that
  lookup is most likely to fail. Showing the wizard twice costs a click on Skip; skipping it leaves a user
  with no profile and an unranked feed.
- **Skills come from `taxonomy.SKILL_GROUPS`, not from arrays in the template.** They were four hardcoded
  software lists, so a mechanical engineer was offered twelve programming languages and nothing that
  described them. 13 disciplines, 167 skills, with the groups matching the user's chosen categories opened
  first via `SKILL_GROUP_FOR_CATEGORY`. Keep the labels in step with `suitability_scorer.SKILL_DICTIONARY` —
  a skill offered here that the scorer cannot match contributes nothing to a score.
- **A `Cascade` shows the children of every selected parent, not just the open one.** `this.open` is a single
  path, so picking Design and then Engineering left Design's specialities unreachable without navigating
  back — a tester reported exactly that. The narrow-down block below the columns is grouped per parent, and
  the chosen-so-far chips carry a heading, without which they read as a stray coloured box.
- **A `Cascade` root node that exists only to navigate must set `nav: true`, or it becomes a selectable
  "skill".** Caught by screenshotting the skills cascade before shipping it: the area node ("Programming
  languages") rendered with its own checkbox and, unmarked, one click would have written the area's own name
  into the user's skill list as a false answer. `nav: true` is the same flag the location cascade's continent
  nodes already use — it still opens the children, it just skips the toggle-into-`selected` half of a click.
- **Skills come from `taxonomy.SKILL_AREAS` (25 areas, ~380 skills), a two-level tree walked by the same
  `Cascade` component as categories/work-auth/location** — not a wall of chip-row groups. `SKILL_GROUPS` (13
  areas, 167 skills, flat chips) covered the shape of the problem but not its size: HR, teaching, government,
  every trade and half of media had nowhere to live in it. A cascade is what makes covering all 15 top-level
  categories tractable without the step outscrolling the roles it describes. `SKILL_AREA_FOR_CATEGORY` opens
  the branch matching the user's chosen category (longest-prefix-first, mirrored on the client in
  `skillAreaForCategories`) — nothing matching leaves the cascade collapsed rather than guessing.
- **Onboarding cards are sorted by how often real users actually pick them**, most-picked first, stable-sorted
  so an all-zero cold start changes nothing. One table (`onboarding_option_clicks`, step+option_key+clicks,
  upserted via `POST /api/onboarding/click`, read via `GET /api/onboarding/popularity`) backs every flat list
  and every cascade level in the wizard. `trackOnboardingClick` is gated on the wizard actually being open
  (`#obWrap.on`), not on `state.ob` existing — `state.ob` is always a plain object whether the wizard is open
  or not, and filter-panel clicks share the same `data-multi`/`data-pick` event delegation with different key
  names. A deselect is never tracked as a pick, or popularity would understate exactly the options people keep.
- **Work authorisation now defaults to "Where I can work", not "Anywhere" — but only once a country is
  named.** A tester was shown roles in a country he had no way to work in, because `state.f.auth` stayed on
  its "Anywhere" default even after he'd just finished telling onboarding where he's authorised. Everything
  else the wizard collects stays a preference (ranking-only, per ADR — copying preferences into hard filters
  is the mistake that once hid roles people were eligible for); work authorisation is a legal fact the user
  stated explicitly, which is why it alone gets a default filter value. `defaultAuthMode()` checks
  `authCountries().length` before switching it, so a user who skipped that step still sees everything.
- **Telegram's "Manage alerts" panel has to preserve the chat ID across an enable/disable toggle.** The old
  single chat-ID-field contract read "no chat_id in this request" as "clear it", so disabling alerts also
  forgot who to message — turning them back on demanded a fresh @userinfobot round trip. `POST
  /api/user/telegram` now distinguishes "chat_id omitted" (preserve what's stored) from "chat_id sent empty"
  (an explicit `disconnect: true`), and the response echoes the resolved chat_id so a toggle-only request can
  still render the connected status without a second round trip. The instruction text also had to grow a
  second step: Telegram refuses to message a chat that has never pressed Start on the bot, which
  @userinfobot's own instructions don't mention.
- Two routes exist in `dashboard.py` whose business logic already lived, fully written and imported, in
  `security_engine.py` but were never wired to an HTTP path: `GET /api/pricing/ppp` (→
  `verify_ppp_eligibility`) and `GET /api/admin/users` / `POST /api/admin/manage-user` (→
  `admin_manage_user`) — the latter backs the `/admin` portal's user table, which 404'd on every load before
  this. `/api/pricing/ppp` still has no real GeoIP lookup wired up (accepts `country`/`timezone`/`language`
  query params from the client, defaults to India) — that's the next real gap there, not a route to add.
- `/api/jobs`'s expensive step (`build_scored_jobs()` — TF-IDF scoring every active job against the caller's
  résumé/prefs) is cached in `RESPONSE_CACHE` for 20s, keyed on `(clerk_id, resume_text, user_prefs)`, and
  skipped entirely for text-search requests (search narrows the underlying SQL row set, so it isn't safe to
  serve from a cache keyed only on user/résumé/prefs). Domain/role-type/location filtering and sorting still
  run fresh on every request against the cached-or-fresh scored list — those are cheap, no need to cache them.

### Database (Postgres)
- **Every `user_preferences` column must be mirrored as an `ALTER TABLE … ADD COLUMN IF NOT EXISTS`, not just
  declared in the `CREATE TABLE`** (ADR 013). `CREATE TABLE IF NOT EXISTS` is a no-op on an existing table, so
  a column added only to the CREATE block never lands on any database that already exists — the
  `telegram_*` columns were declared for months and existed nowhere, and the Telegram feature failed with
  *column telegram_chat_id does not exist* the first time anything wrote to it. The `jobs` table has this right
  via `db_schema.py`'s migrations block; `user_preferences` now mirrors all of its columns too.
- `jobs` table shape lives in **`db_schema.py`** (`JOBS_TABLE_SQL`/`JOBS_TABLE_MIGRATIONS_SQL`/
  `JOBS_INDEXES_SQL`/`JOBS_FULL_SCHEMA_SQL`), imported by both `scraper.py`'s `DB.__init__` and `dashboard.py`'s
  `init_db_schema()` — these used to be two independently hand-copied `CREATE TABLE`/`ALTER TABLE` blocks that
  had already drifted (different types/defaults for the same columns; whichever process started first against
  a fresh DB silently won the actual shape). Edit `db_schema.py`, not either caller, when the `jobs` table
  needs a new column. Columns: `id`, `fingerprint`, `target_id`, `company`, `title`, `url`, `location`,
  `job_id`, `posted_at`, `scraped_at`, `reviewed`, `applied`, `notes`, `role_type`, `is_active`, `last_seen_at`,
  `industry_domain`, `yoe_min`, `grad_year`, `tech_stack`, `education_req`, `clearance_req`, `employment_type`,
  `certifications`. No `suitability_score` column (see above).
- Also `users`, `user_preferences`, `active_sessions`, `subscriptions`, `referrals`, `admin_users`,
  `feedback_ideas`.
- Local dev: `postgresql://admin:admin@localhost/job_alerts`. Edge-node: Tailscale `100.109.10.43`
  (= LAN `192.168.1.200`) running the `job-scraper-dashboard` container on `:8050`, publicly routed at
  `https://jobs.guaqai.me`. Adjust `DATABASE_URL` per environment — don't hardcode one over the other. See
  `docs/deployment/edge_node.md` for the full host layout.

### Data quality
`scraper.py`'s `JobPosting.__post_init__` and its main scrape loop are the single choke point every scrape
source (all ATS classes, `playwright_html`, Reddit, RSS aggregators) funnels through before a row reaches
Postgres — fix scraped-data-quality bugs there once rather than per-source:
- `clean_job_title()` strips the location/company/date/salary text `playwright_html` targets mash into the
  title (first line only, plus leading ISO dates, `Location:`/`Office:`/`Salary:` markers, trailing
  `"N days ago"` / `"· 8/6/2026"` / `"Posted …"`). Its run-of-spaces split is guarded on the first segment
  containing a role noun — otherwise `"New College Grad   - HBM Analog Verification Engineer"` loses the half
  that names the job. Only ever shortens, never below 3 chars.
- Jobs whose `url` isn't a real, specific job link are dropped (`is_valid_job_url`) — rejects missing/empty
  urls, JS-handler placeholder anchors (`javascript:;`, `#`) from targets that bind "Apply" to a JS handler
  instead of a real `href`, and bare landing-page links (site root, `/careers`, `/jobs`, ...) some targets
  return for every posting instead of a per-role URL.
- `is_probably_a_job_title(title, url)` is **two-tier, and the tiering is load-bearing** (see ADR 010). A row
  on an ATS's own host (`_ATS_HOST_RE`: greenhouse/lever/workday/smartrecruiters/…) is a real posting by
  construction and only has to clear the boilerplate blocklist. Anything else was scraped off a generic
  company page and must positively name a role (`_ROLE_NOUN_RE` / `_CJK_ROLE_RE`). Do **not** apply the
  role-noun bar to ATS rows "for consistency" — it's English-biased and rejected ~7% of structured-API rows,
  almost all of them legitimate Korean/Japanese/Portuguese/German postings. The old version was an exact-match
  blocklist only, which is why 65.7% of the live feed was things like "Overview", "Neck Creams" and
  "1-800-MY-APPLE". Non-English role nouns are in the regex too, so the untrusted tier still works for a
  German or Brazilian careers page.
- **Order matters: clean, then validate.** `__post_init__` calls `clean_job_title` at construction, long
  before the ingest choke point calls `is_probably_a_job_title` — so validation always judges the value that
  will actually be stored. Validating the raw title instead lets `'“ … 2 days ago'` pass and then clean down
  to a bare `'“'` shown as a job (this exact bug happened in `purge_junk_listings.py`, which now matches the
  scraper's order).
- These run at insert time only, so they don't reach rows already in Postgres, and `purge_stale_target_listings`
  only ages out rows a target *stops* returning — a careers page that still links "Neck Creams" keeps
  re-serving it. **`purge_junk_listings.py` retro-applies the gate** to existing rows: soft-deletes
  (`is_active = FALSE`, same mechanism as stale rows), dry-run by default, `--apply` to write, and every run
  writes a `purge_undo_*.json` that `--restore FILE` reverses. Re-running converges at 0.

`dashboard.py`'s `/api/jobs` response intentionally ships **only** fields that are actually scraped or reliably
derived from scraped text (title/location/company/domain classification). It used to also fabricate a `pay`
estimate (a hardcoded lookup table keyed on title keywords — not real salary data), a `cgpa` cutoff (hardcoded
to 8.5 for two companies, 0 for everyone else), a static per-job "requirements checklist" (`need`/`has`,
identical for every job), a `closing` "closing soon" flag (based on scrape age, not a real deadline), and a
`city` fallback of `"Bangalore"` for jobs with no scraped location. All of that got cut — don't add fabricated
per-job metadata back; if a field can't be reliably scraped, leave it out rather than guessing. (The user's
*own* profile pay/CGPA preference, entered during onboarding, is real and unrelated — that's still there.)

- **The UI must send its filter chips to the server.** The chips used to filter client-side over the
  already-fetched newest-1500 — ADR 010's starvation bug reintroduced one layer up. Measured: design_media
  3,276 rows in the DB but 20 in that window, law_policy 3,330 -> 5, hardware_engineering 4,964 -> 8,
  india 16,950 -> 27, cn 3,893 -> 0. `/api/jobs` takes `fields`/`domains`/`role_types`/`location_scopes`/
  `cities` as comma lists, all applied in SQL before the LIMIT and all part of the response-cache key.
  The refetch is debounced (250ms) with a sequence guard, and **silent** — it keeps the current list on
  screen instead of blanking, so the client-side pass still gives instant narrowing while the round trip
  only widens the pool.
- **City filtering is substring + synonyms, never equality.** `location` is free scraped text, so
  `f.city.indexOf(j.city)` matched almost nothing: "Bangalore" equals 613 rows but is a substring of 4,510,
  and another 3,050 are spelled "Bengaluru". `CITY_SYNONYMS` in `dashboard.py` is authoritative and mirrored
  as `CITY_ALIASES` in the template for the in-flight view.
- **`location_scope` had no UI at all** despite being a stored, SQL-filterable column — geography was only
  reachable through the broken City chips. The Location group's options come from `/api/domains` and only
  include scopes with >=25 live jobs, so no chip can return zero. "European Union" expands to member scopes
  via `LOCATION_GROUPS`.
- **Don't generalise the country-named-town rule in `classify_market_location_scope`.** Tried and reverted:
  "any country name before any US state token is a city" changed 646 live rows and most were regressions —
  328 Indian offices became US because the address carried a floor number (`FL 7` reads as Florida),
  `USA - New York - Malta` became Malta, `US, New Mexico, Albuquerque` became Mexico (suffix widening emits
  `mexico` from `new mexico`), `Brazil, PA, Juruti` became US (Pará shares an abbreviation with
  Pennsylvania). The shipped rule is an explicit `US_TOWNS_NAMED_AFTER_COUNTRIES` set, consulted only when
  the immediately following **segment** is a US state. Check adjacency against the pre-widening segment list,
  not `toks` — the widened suffixes are appended at the end, which made `Tijuana, Baja California, Mexico`
  read `california` as the token after `mexico`.

- **The tagger reads the WHOLE job description, and the scraper fetches one when the source doesn't
  provide it.** Nearly every eligibility signal — sponsorship, clearance, degree, real YOE, skills — is
  stated in the description, not the title. Only 12 of 30 scrapers passed a description; Workday alone is
  43% of the index and its list endpoint returns just title/location/path, so those rows could only ever be
  tagged from a title. `scraper.py`'s `backfill_descriptions()` fetches the posting for rows that arrive
  without one (Workday via its CXS detail endpoint — one request, clean JSON, no HTML parsing; otherwise the
  posting's own page). Measured on a live Workday target: education known 0/25 -> 13/25, tech_stack 0 -> 8,
  work mode 3 -> 19, and `yoe_min` became *parsed* values (0,2,5,7,10,18) instead of the three the seniority
  proxy could emit.
- **Never cap the description scan.** A cap silently decides which of a user's filters can work, and it
  always chooses wrongly for signals stated as closing boilerplate (sponsorship, clearance, EEO terms) — a
  `[:8000]` head-only cap is why `visa_supported` was NULL on 186,236 of 186,250 rows. It is affordable
  because the cost was never the text length, it was one pattern group: **`PRIMARY_DOMAINS` is 170-210ms of
  a ~250ms total** and the domain is decided by the title anyway (title hit = 10 points, description hit =
  1), so domain matching reads only `DOMAIN_SCAN_CHARS` of the description while every full-text regex sits
  behind a `_has_any()` substring pre-filter (0.16ms for six checks vs 8ms+ for the regexes). Measured on a
  38KB posting: 353ms -> 43ms with strictly more signal. `test_description_extraction` pins the budget.
- **The description fetch is bounded to postings not already in Postgres.** A known posting keeps the tags
  it was ingested with, so steady-state cost is proportional to new listings rather than catalogue size —
  re-fetching everything every 8h would be six figures of requests to learn nothing. Rows stored before this
  existed are handled out-of-band by `python backfill_descriptions.py --apply` (resumable, `--limit`,
  `--method`, dry-run by default). Descriptions are never stored, only the signals derived from them.
- **`tech_stack` is `text[]`, `certifications` is `jsonb`.** Passing `Json()` for tech_stack fails with
  *malformed array literal*; a bare list adapts to the array. Both `retag_jobs.py` and
  `backfill_descriptions.py` document this because it has now bitten twice.
- **Don't write to Postgres from inside `asyncio.gather(..., return_exceptions=True)`.** A psycopg2
  connection isn't safe across coroutines, and that gather swallows the errors — the first backfill run
  reported 1,540 successful fetches and 0 rows updated. Fetch concurrently, write serially afterwards.

- **Onboarding `kinds` (Internship / New grad / Full time) must reach both the SQL row budget and the
  score.** Reported from production: a user whose only preference was Internship got a Best-match feed topped
  by "Machine Learning Engineer, Perception" at 98%, with a real internship at 90% and a senior role on the
  same page. The *tagging was correct* (mid/yoe 3, internship/yoe 0, senior/yoe 5) — nothing read it.
  `fields` got a scorer bonus *and* a SQL pushdown; `kinds` got neither, and the scorer's seniority signal ran
  off `yoe_min` with bands (`<=1` bonus, `>3` penalty) that left every mid-level role completely unscored.
  `KIND_ROLE_MAP` now lives in `suitability_scorer.py` and is imported by `dashboard.py`, so the filter and
  the score cannot disagree about what "Internship" means. Measured after: 538 rows, 100% internships.
- **The kind/seniority weights deliberately dominate the TF-IDF term.** `dashboard.py` always passes
  `job_description=""` (descriptions aren't scraped), so similarity is computed over a ~4-word title and is
  weak, noisy signal — measured, "Machine Learning Engineer, Perception" scored 69 against a python/ML résumé
  while "Intern, AI Engineering" scored 14, purely on which title happened to repeat résumé keywords.
  Seniority is explicitly stated by the user, reliably classified, and a hard eligibility fact. Don't
  "rebalance" these down without first giving the scorer real description text to work with.
- `job_meta` passed to `score_job_match()` must include **`role_type` and `location`** — both were missing,
  and the scorer reads both. Without `location` the city and work-mode preference bonuses read an absent key
  and could never fire at all.

`dashboard_template.html`'s `finishOnboard()` used to copy the user's onboarding preferences (fields, cities,
modes, kinds) straight into the feed's hard filters (`state.f`), so completing onboarding silently narrowed
the feed to an exact-match AND of every axis — hiding roles the user was genuinely eligible for over one
non-matching filter (often a misclassified `field`/`city`). Preferences now only feed the server-side match
score; filtering the visible list stays opt-in via the filter panel.

`/api/org/hiring-intel` (the B2B PE-intelligence view) used to ship a hardcoded `avg_time_to_fill_days: 4.2`
and permanently-empty `top_in_demand_skills`/`ats_market_share` — same "fabricated metadata" problem as the
job cards, just on the B2B side. All three are now real: `avg_time_to_fill_days` is a genuine average of
`(last_seen_at - scraped_at)` over roles that actually went inactive in the last 90 days (`null`, not a fake
number, when there isn't enough closed-posting data yet); `top_in_demand_skills` aggregates the real
`tech_stack[]` column; `ats_market_share` joins live `jobs.target_id` counts against `targets.json`'s
per-target `ats` field via the new `get_target_ats()` (module-level `target_ats` dict, loaded alongside the
existing `target_tracks`).

### Job taxonomy, seniority and profile matching (`taxonomy.py`)
`industry_domain`'s 18 buckets stay — right granularity for a coarse Field chip, and the
whole index is tagged with them — but they cannot express what people search on: Anthropic
has ~10 teams under "AI", JPMC ~10 under finance, Narayana Health ~20 clinical departments.
`taxonomy.py` adds a **226-node tree** stored per posting as `jobs.category_path`
("engineering/software/backend"), so a parent filter is a SQL prefix and reaches every
child *plus* the parent's own misc roles (dropping those is how a category filter quietly
loses real jobs).
- **Matching is n-gram dict lookup, not a big alternation regex.** ~1,800 keywords in one
  compiled alternation is measurably slow on a description and gives no longest-match
  guarantee. Longest-phrase-wins-and-consume is the entire disambiguation strategy and is
  what resolves the real naming traps: "IT Support" vs "Customer Support", "Solution
  Architect" (software, despite the name), "Security Guard" vs security engineering. Put
  the specific phrase on the specific node; you never need a negative lookahead.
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
  role noun — "Staff Memory Circuit Design Engineer"). `hierarchical_tagger.EXP_LEVELS` had
  the identical bug and calls the same function; do not add a second copy.
- **Rank and leadership are separate passes.** One table forced an impossible precedence:
  the generic "manager" rule above "senior" made "Senior Product Manager" mid, below it
  made "Engineering Manager" an IC. `leadership` ('ic'/'manager') is orthogonal to the rung
  — a Staff Engineer and an Engineering Manager sit on the same one and are different jobs
  — and deliberately stays *unknown* for Product/Program/Project/Account Manager, which are
  normally ICs. Asserting otherwise hides every PM from anyone filtering for IC roles.
- `EMPLOYMENT_TYPE_PATTERNS` lives here because onboarding offers these as choices and the
  feed filters on them. The tagger knew only internship/contract/full-time, so Part time,
  Apprenticeship, Trainee, Fellowship, Postdoc and Volunteer were all offered and all
  matched nothing. `EMPLOYMENT_TYPE_ALIASES` keeps the ~200k rows spelling it "full-time"
  reachable — a filter that only knows the new id silently loses the whole existing index.
- `is_campus_url()` flags postings from student/early-careers boards, and
  `discover_campus_boards.py` finds the *separate* boards employers run alongside their main
  site (higher.gs.com/campus, /students-and-graduates). Those roles are frequently absent
  from the board we scrape, and no amount of parsing recovers a posting never fetched. It
  probes only hosts a target already names and keeps only boards that verifiably list roles
  — the discipline that separates discover_targets.py from the generators of ADR 015.
- `org_type` is decided by explicit text first ("founding engineer", "Fortune 500"), then by
  how many roles the employer's board returned — free, already counted, and a better signal
  than any title: a board with 400 open roles is not a startup whatever its copy says.

### Profile-driven eligibility (`dashboard.py`)
Every axis the onboarding collects gets **both** a SQL pushdown and a scorer term. `fields`
once had a scorer bonus and no pushdown for months, which is how a preference becomes
something nothing acts on.
- `categories` push down as a path prefix; `work_auth` gates roles outside the user's
  authorised countries on an explicit sponsorship statement; new-grad postings are hidden
  from students more than `NEW_GRAD_HORIZON_MONTHS` (18) from graduating.
- The scorer ranks exact category > generic parent > sibling, own graduation cohort >
  generic early-career, and named city > same country elsewhere. Matching city and country
  at the same weight collapses the "parent country still visible, ranked lower" requirement.
- **Absent must never exclude, but an explicitly clicked chip may narrow strictly.** The
  first rule governs a saved preference applied to every request; the second governs a
  filter the user just clicked. ORing unknowns back into `org_type` was tried and made
  "Startup" and "Large company" both return the entire feed.
- **The free tier is enforced by not sending the rows** (`FREE_TIER_ROWS`, default 15). It
  used to ship every row and hide the tail with `list.slice(0, 8)` in the browser, which
  put the paid product one devtools Network tab away. `tier_allows()` is the single gate;
  the referral finder is Ultimate-only and its endpoint previously checked nothing at all.

### Billing (`dodo_payments.py`)
Two bands: INR 199/799 and USD 19/79. **Client-side or IP-based band detection cannot be
made foolproof** — a $3 VPN defeats it — so the split is enforced by Dodo's localized
pricing with `pricing_mode = by_country`, which resolves from the billing country of the
payment method. Our own band is *display only*, derived from Cloudflare's `CF-IPCountry`
(added by our edge, so a client cannot set it), with hosting/VPN networks resolving to the
high band and an unknown country falling back to the high band. The old `/api/pricing/ppp`
took `country` straight off the query string — anyone could ask for Indian pricing by
typing `?country=IN`.
- `create_checkout()` takes a **tier name**, never a product id or an amount: if the browser
  could name either, it could name a cheaper one.
- The webhook is the only thing that may change `plan_tier`. Dodo and Clerk both implement
  Standard Webhooks, so there is one HMAC routine (`security_engine.verify_standard_webhook`)
  rather than a second hand-copied security control that can drift.
- Run `python dodo_payments.py --setup --apply` once after creating the products, or
  `by_country` has nothing to resolve to and everyone silently pays the base price.
- Set `DODO_API_KEY`, `DODO_WEBHOOK_KEY`, `DODO_PRODUCT_PRO`, `DODO_PRODUCT_ULTIMATE`,
  and `POSTHOG_KEY` in the deployment `.env`. Unset, payments and analytics both degrade to
  "not configured" rather than failing — PostHog in particular ships no script at all.

### Probabilistic signals (`inference.py`)
The explicit extractors answer "what does this posting say". For most eligibility signals
the answer is "nothing", and that is not an extraction bug — it is how postings are
written. `visa_supported` is stated on 0.2% of the live index. A feed gated on the literal
statement showed a candidate **three roles**; the same feed on inferred likelihood shows
**63,844**.
- **Sponsorship is a country prior, not a keyword.** An Indian role advertised to Indians
  has no reason to mention a visa. A US posting usually only mentions it to *refuse* it,
  because the H-1B lottery makes it expensive — so silence there leans negative (prior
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
  rule — and it landed on exactly the people an education filter exists to serve.

### Observability and payments configuration
- **`telemetry.py` (Sentry)** and **PostHog** are both no-ops unless their key is set, so
  local dev, CI and the Playwright suites ship no third-party script and send no events.
  PostHog's key is substituted into the template at serve time (`get_dashboard_html`);
  the literal `__POSTHOG_KEY__` placeholder is what the page's `PH_ON` check tests for.
- **Sentry init is version-tolerant on purpose.** The container had sentry-sdk 2.20, which
  rejects `enable_logs` and fails the *entire* init over one unknown keyword — losing all
  error reporting. It now drops an unsupported option and retries. `_scrub` removes
  credentials and `resume_text` before any event leaves the process.
- **`scraper/deployment/docker-compose.yml`'s `environment:` block is an allowlist, not a
  pass-through.** A variable not named there never reaches the process however it is set
  in `.env`. Compose also reads `.env` from the *compose file's* directory, so the edge
  node needs `docker compose --env-file ../.env up -d --force-recreate` — without the
  flag every `${VAR:-default}` silently takes its default. Both of these cost an afternoon:
  POSTHOG_KEY and SENTRY_DSN were in `.env` and still unset inside the container, and the
  deployed compose file was additionally stale, still pinning the `SCRAPE_ROLE_TYPE=both`
  coverage ceiling because `deploy.ps1` does not ship `deployment/`.
- **Dodo's API is behind Cloudflare, which rejects urllib's default agent** with "Error
  1010: Access denied — blocked based on your browser's signature". Not auth, not rate
  limiting: the request never reaches Dodo. `dodo_payments._api` sends a browser UA. Same
  class of trap as the Darwinbox WAF.
- Verified against the live test account that the price band is decided by **billing
  country**, not by our IP guess: an Indian billing address resolves to the ₹199 localized
  price, a US one to $19, and a US address sending an INR currency hint still charges the
  US amount. INR is not enabled as a billing currency on the account, so checkout presents
  the low band as its USD equivalent ($2.09) — the amount is right, the symbol is not, and
  `pricing_table()`'s note says so rather than letting the page overstate it.

### Data-quality traps that have already shipped
- **A regex written through a shell heredoc turns `` into an actual backspace byte
  (0x08).** The file parses, the pattern compiles, and it matches nothing. Found in
  `scraper.py` (24 bytes), `hierarchical_tagger.py`, and two test files — one a live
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
  construction". `_NOT_A_POSTING_RE` applies to both tiers and is deliberately narrow —
  "Talent Acquisition Partner" and "Community Manager" are real jobs.
- **The feed's quality ceiling is description coverage, not the filters.** Audited across
  12 personas: zero false positives, but three feeds were starved — Hyderabad new-grad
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
  2,352 configured targets and every ghost counted as a broken source — the report said 59%
  of targets were erroring when the real figure was 4.5%. A full scrape run prunes them now
  (only a full run: `--target`/`--methods`/`--sample` scrape a subset).
- **`discover_targets.py` is the highest-yield coverage lever, by a distance.** It reads ATS
  URLs out of already-ingested postings, so more scraping produces more targets. One run
  added 585 verified boards (2,352 -> 2,937) including NVIDIA, Cisco, Barclays, Philips.
  `repair_targets.py` is worth running too but its probes get throttled — 172 of 200 came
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

### Auxiliary scripts
`referral_finder.py` / `referral_dorking.py` / `referral_autofill.py` — find and prefill employee-referral
contacts per company/domain. `telegram_bot.py` — self-serve Telegram alert delivery (chat ID configured in the
UI, not `.env`). `levels_fyi_benchmark.py` — pulls comp benchmarks. `audit_targets_coverage.py` /
`verify_multi_domain_coverage.py` / `classify_all_targets.py` — coverage/consistency checks over `targets.json`.
