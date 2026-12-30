---
type: note
title: "employed"
---

# Employed by Guaq AI (jobs.guaqai.me)

```yaml
id: employed
org: guaq_ai
role_held: Founder and sole engineer. Every part of scraper/, the plugins and the infrastructure (AI coding agents did much of the typing; architecture, ADRs and debugging calls are mine)
period: 2023-10 -> present (665 commits; product rebuilt as a SaaS through Aug-Oct 2026)
public: true
links:
  live: https://jobs.guaqai.me
  repo: https://github.com/buddywhitman/resume-cv (scraper/)
  plugins: https://github.com/Guaq-AI/employed-plugins
  npm: https://www.npmjs.com/package/employed-mcp
  mcp: https://jobs.guaqai.me/mcp
tracks: [swe, backend, data-eng, search, platform, full-stack, ai-eng, product, founding-engineer, devops, security]
tier: S
```

## 0. The 30-second version

A live job index read **directly from employers' own applicant-tracking systems** instead of
aggregators. Today: **616,381 live postings** (566,198, or 92%, re-confirmed in the last 7 days),
**14,395 configured employer boards**, **49 source scrapers** across ~35 ATS/board types, every
row tagged deterministically against a large taxonomy. On top of it: a B2C product (Clerk auth,
onboarding with résumé import, an in-memory feed engine that answers in ~0.1 s, application
tracker, alerts, referral finder, paid tiers via Dodo Payments in six currency bands), a B2B
hiring-intelligence portal, a public `/v1` API, a CLI and a **remote MCP server** (OAuth 2.1 +
PKCE + DCR) shipped to Claude, ChatGPT, Copilot, Cursor, Gemini and the MCP Registry. Runs on a
self-hosted edge node behind Cloudflare. ~98K lines of Python, 2,683 test functions, 30 ADRs.

## 1. Mission and the principle that shaped everything

"Completeness **with accuracy**, not volume." Every person should find every live role they're
eligible for, and only those. Fabricated metadata, a mis-resolved employer, or a stale posting
counted as fresh are treated as **worse than a missing row**. That principle produced the hard
calls below: verify before adding, URL identity, `unspecified` instead of guessed defaults,
"likely" visa as an inference and never a fact, and not selling it as a web crawler.

## 2. Architecture

```mermaid
flowchart TB
  subgraph Discovery[Coverage growth: 4 mechanisms]
    D0[discover_ats_tenants.py<br/>vendor tenant directories / sitemaps<br/>JazzHR 7,073 · HiringThing 4,575]
    D1[discover_targets.py<br/>ATS URLs inside ingested rows]
    D2[repair_targets.py<br/>migrations, --workday-scan]
    D3[verify_targets.py<br/>live/empty/malformed/mismethod/gone/error]
  end
  Discovery -->|verified live only| T[(targets.json · 14,395)]
  T --> S[scraper.py · 8-hourly cron in job-scraper-worker<br/>SCRAPE_CONCURRENCY=12 · DNS pre-check · httpx retries=3<br/>TARGET_TIMEOUT 90 s · MAX_JOBS_PER_TARGET 1200<br/>per-vendor gates JazzHR · Playwright fallback]
  S --> J[JobPosting.__post_init__<br/>clean_job_title → URL validation → role-noun gate<br/>enrich: domain · category tree · role_type · yoe · location_scope<br/>work_arrangement · visa tri-state · employment_type · tech_stack]
  J --> PG[(PostgreSQL 16<br/>jobs: fingerprint = sha1 URL<br/>target_health · target_repairs · user_preferences…)]
  S --> H[record_target_health → classify_health_status<br/>ok/empty/error/timeout/degraded + backoff]
  H --> T
  PG -->|COPY + pyarrow<br/>full 30 min, delta 60 s| FI[feed_index.py LiveIndex<br/>numpy columns ~540K rows ~150 MB]
  FI --> DASH[dashboard.py · ThreadingHTTPServer<br/>/feed · /api/* · /v1 · /mcp · /oauth · /blogs]
  DASH --> CL[Clerk auth]
  DASH --> DODO[Dodo Payments<br/>webhook-only plan writes]
  DASH --> RISK[risk_engine: 0-100 score → 5 tiers]
  DASH --> OBS[Sentry · Axiom · PostHog]
  DASH --> MCP[Remote MCP · OAuth 2.1 PKCE DCR<br/>widget for Claude / ChatGPT]
  CF[Cloudflare edge<br/>CF-IPCountry] --> DASH
```

**Process model:** a stdlib `http.server.ThreadingHTTPServer` with a custom `DashboardHandler`
(no web framework), plus `dashboard_template.html` (one large SPA document with inline
scripts). Two containers since 2026-09-28: `job-scraper-dashboard` (web) and
`job-scraper-worker` (idle `sleep infinity`; cron `docker exec`s the scrape into it), so a deploy
restart no longer kills a scrape mid-flight. Measured before the split: 8 deploys interrupted
scrapes.

## 3. Ingestion: every rule I'd be asked about

| Topic | Detail |
|---|---|
| Source of truth | `targets.json` (~2 MB): `id`, `tier`, `track`, `ats`, `scrape_url`, `scrape_method` (+ `ref_num` for Phenom) |
| Sources | 49 scraper classes: Greenhouse, Lever, Ashby, Workday (CXS API), SmartRecruiters, Eightfold, Phenom, iCIMS, SuccessFactors, Taleo, BrassRing, Darwinbox, Oracle Cloud HCM, Workable, JazzHR, HiringThing, Zoho Recruit, Keka, PeopleStrong, Recruitee, Zwayam, Zappyhire, Kula, NEOGOV, USAJOBS, NHS Jobs, Teaching Vacancies, Jibe, TalentBrew, Amazon, Google, Microsoft, TCS iBegin, Infosys, GreyOrange, Cohesity, generic JSON feed, Playwright HTML fallback, plus aggregator/community feeds (HN Who's Hiring, GitHub issues, Reddit, RemoteOK, Remotive, WeWorkRemotely, Arbeitnow, Naukri, Unstop, LinkedIn India, SpeedyApply) |
| Mix | JazzHR 7,073 · HiringThing 4,575 · custom 1,342 · Greenhouse 226 · SmartRecruiters 204 · Workday 157 · SuccessFactors 87 · Ashby 61 · NEOGOV 48 · Lever 32 · Zoho 27 · Workable 24 · Phenom 15 · Oracle 14 · iCIMS 9 · Eightfold 9 … Workday alone is ~601 employers / ~252K jobs, ~65% of the index |
| Role ceiling removed | `SCRAPE_ROLE_TYPE=all` default (ADR 011). Upstream queries used to be built from early-career keywords only, a hard ceiling that kept senior SREs and staff nurses out entirely. A deployment `.env` and the crontab both still pinned `both`, a config-precedence trap I documented |
| Concurrency | `SCRAPE_CONCURRENCY=12` (ADR 014): a full pass went **~7 h → much less** (same 60 targets: 4m08s → 53s, 4.7×). Sequential runs had left 68% of the catalogue unrefreshed for 15-18 days |
| Per-vendor politeness | JazzHR: module-level `_vendor_gate()` semaphore (`JAZZHR_CONCURRENCY`, `JAZZHR_DELAY`) across *all* JazzHR targets, because 7,600 same-vendor targets × 12-wide ≈ 23 req/s at one host |
| Timeouts | `TARGET_TIMEOUT_SECONDS=90` (was 45), `WORKDAY_PAGE_DELAY=0.4s` (was 2s); Workday pages cap at 20, so deep tenants timed out with zero rows. After: Boeing 705, Cadence India 572, Broadcom 360 (all previously 0) |
| Robustness | httpx `AsyncHTTPTransport(retries=3)`: 1 in 6 cold TLS handshakes to careers.cisco.com failed and dropped ~1,175 roles. Any unregistered `scrape_method` falls back to Playwright |
| DNS pre-check | ADR 016: skip on definitive NXDOMAIN only (a resolver timeout isn't evidence); 80 targets 44.9 s → 24.6 s |
| Failure detection | `ScrapeWarningCapture` via a ContextVar on the logger, so each concurrent task collects only its own warnings. A zero-row run that logged a warning is `error`, not `empty`, with no error channel threaded through 25+ scraper classes |
| Health | `target_health` (status, jobs found/inserted, consecutive failures, last error). `classify_health_status` adds **`degraded`** when the dominant apply-link host changes (majority vote) or post-gate yield falls under 40% of the historical max. Caught Microsoft's ATS migration, which had reported `ok` with one stray Bing URL for weeks |
| Backoff, never disable | 0-2 failures every run; 3-5 → 16 h; 6-11 → 48 h; 12+ → weekly; a success resets to 0 (tested) |
| Dedup | `fingerprint = sha1(url)` (ADR 020), query string kept (`?gh_jid=`). Removed 6,429 duplicates across 5,850 URLs; title-based keys would have deleted 10,077 real requisitions (Cisco: 31 "Software Engineer, Bangalore" rows across 30 distinct URLs) |
| Liveness | postings not seen in the latest scan → `is_active = FALSE` via `last_seen_at` (soft, not deleted) |
| ATS gotchas solved | SuccessFactors has no JSON (two server-rendered layouts, `?startrow=N`); iCIMS JSON lives on the employer host at `/api/jobs?page=N&limit=100` (200 → 422) with a `data` wrapper; Darwinbox's WAF fingerprints the **client** (urllib 200 vs httpx 403) so it uses stdlib on a thread with Origin/Referer; Phenom needs `ref_num` and the `/widgets` endpoint (8/11 were silently empty); JazzHR `https?` scheme bug (zero rows on some boards); row splitting on start markers to survive nested `<ul>`; "Inactive Career Page" lapsed-tenant detection; HiringThing names from `og:title`, stopword-blob descriptions never shown, salary fields only written as a full set |
| Workday discovery | `--workday-scan`: CXS errors tell you **404 = right datacentre, wrong site; 422 = wrong datacentre / unknown tenant**, so ~10 requests locate a tenant; found 20 boards unattended |
| Known gaps (measured, documented) | Indian IT majors (TCS, Infosys, Cognizant, Mphasis, …) run bespoke portals with no readable ATS; three approaches tried and failed, documented so nobody repeats them |

## 4. Coverage growth without fabrication (the core story)

1. **ADR 015:** the Playwright scraper looked broken at "6% ok". In fact the targets were
   invented by bulk generators (`global-enterprise-2394.com`, `10x-genomics.com`): **3,335 of 4,962
   hostnames didn't resolve**. `prune_dead_targets.py` repairs before removing (de-hyphenating
   recovers ~40%) and never removes a target that has ever produced a job.
2. **ADR 022:** the cleanup kept being undone. `target_resolver.sync_targets()` ran at the start
   of every scrape and guessed `https://{company}.com` or the first Yahoo result, creating targets
   like `https://new folder (3).com`. Removed every guessing path; resolution returns `None` and
   identity-checks anything external. A 200 isn't proof (redirect to apple.com), a slug isn't
   proof (SmartRecruiters 200s every slug), and a search hit isn't proof (`felxport` → Flexport).
   `stems_match` is deliberately containment-based, not fuzzy.
3. **ADR 019:** `discover_targets.py` mines ATS slugs from already-ingested URLs: 321 verified
   live boards on the first run (Cisco, GE Aerospace, Logitech, Marvell, Postman, Renesas).
4. **Seedless:** `discover_ats_tenants.py` reads the tenant directories vendors publish. JazzHR:
   0 of 386,014 live rows came from `applytojob.com` while its directory listed **7,600 tenants /
   ~115K roles**. 91% verified live on the first batch and 34 lapsed tenants were refused.
   HiringThing is white-label across **55 registrable domains** (prismhr-hire 1,463,
   hiringthing.com 246): hosts read from 2,823 child sitemaps, so guessing isn't possible. Names
   come from the board's own JSON-LD / `og:title`, never inferred.
5. **Lessons pinned in tests:** don't use Certificate Transparency (wildcard certs; path-per-tenant
   vendors have no hostnames); verify on posting links, not CSS; retry connection errors once
   (2,955 "unreachable" were actually 30/30 live on a sample); never probe the bare first word as
   a slug (`us-bancorp` → greenhouse `us`, `fi-money` → lever `fi`, `knight-swift` → `knight`);
   don't widen TLD guessing (`drdo.se`); `verify_targets` only removes `gone` AND never-produced,
   refuses to run with fewer than 500 proven targets (`MIN_PROVEN_TARGETS`), never truncates JSON
   before parsing, and treats 403/429/5xx as "not evidence".
6. **`--vendor-gaps` census:** counts apply-link hosts in *distinct employers* to find vendors
   with no reader (it surfaced BrassRing).

## 5. Classification (deterministic, no LLM in the data path)

- **Runs at ingest** in `JobPosting.enrich()` (ADR 011). Before that fix, 12.4K rows from four
  days were 100% tech / 100% yoe 0 / 100% empty stack.
- **Seniority ladder:** internship / **new_grad** (distinct from junior, ADR 012) / junior / mid /
  senior / lead_exec / founding_engineer. `EXP_LEVELS` dict order = precedence. Grade numerals
  ("Engineer II" → mid, "III" → senior), with grade I left to entry patterns. 152 live "New College
  Grad" rows had been filed as mid. "Trainee" and "fresher" map to new_grad (Indian GET/MT
  programmes). `_HIRING_FUNCTION_RE` excludes "Campus Recruiter". An explicit title level beats a
  description's YOE; years in the title beat description minimums.
- **Eligibility signals persisted** (ADR 017): `work_arrangement`, `visa_supported`
  (**tri-state**: sponsors / refuses / never said), `relocation_supported`, `education_req`,
  `clearance_req`, `employment_type`, `grad_year`, `yoe_min`. "Defaults masquerading as findings"
  removed: 99.3% "Onsite" was a substring artifact, now `unspecified`.
- **Location scope** (ADR 016): explicit country → US state / CA province → stated remote →
  unambiguous city, otherwise `unspecified` (never `remote`). Two-letter codes like `CA`/`IN`
  resolved by position. Before: 32.8% "remote" (wrong both ways), Cambridge MA read as UK. After:
  US 38.6%, remote 5.4%, only 1.8% non-empty-but-unparsed. Persisted and filtered in SQL, which
  fixed the starvation bug where post-LIMIT Python filtering hid 19.5K non-tech jobs.
- **Domains:** 8 primary domain matchers shared between `sector_adapters` and
  `hierarchical_tagger` (they had drifted when copied); ties broken by earliest title position
  ("Sr. Counsel, Datacenter…" is legal). 18 industry domains in the API; **category tree** in
  `taxonomy.py` (3,305 lines; documented as 226 nodes, ADR 025).
- **Description-only claims audited on 604K live rows:** `reconcile_domain` fixed 14,028 rows,
  e.g. a chef filed as law because of a legal footer. 25,647 mid/senior roles had been typed
  internship. 1,253 "Mobile Catering Assistant" rows had been filed as software/mobile.
- **Visa inference** (`inference.py`): probabilistic priors with stated confidence; "likely" is
  an inference and never displayed as fact. A float gotcha: `visa_likelihood REAL` vs the 0.45
  threshold.
- **Matching:** `suitability_scorer.py` (TF-IDF + kind/seniority weights that dominate);
  `skill_syncer.py` promotes real user-typed skills into `dynamic_skills.json` (it was dead code
  until wired in at the end of every scrape).
- **Backfills:** `retag_jobs.py` builds a real `JobPosting` so backfill and ingest can't drift
  (tested); flags for `--title-years`, `--student-types`, `--domains`, `--rejoin-levels`.

## 6. Data quality gate

`JobPosting.__post_init__`: clean the title first, then validate (order matters); URL
validation; two-tier role-noun check; parked/squatted-domain detection; "Join Our Talent
Community" filtering; `purge_junk_listings.py` retro-applies the gate with an undo file; the
whole description is scanned (never capped) and fetched only for postings not already stored;
`tech_stack text[]` vs `certifications jsonb` typing; no Postgres writes inside
`asyncio.gather(return_exceptions=True)`; backfills run in chunks. A heredoc once turned a
regex `\b` into a backspace byte; it's now a known trap with a test.

## 7. Feed engine (`feed_index.py`)

- **Model:** the profile is the exact set; filter chips narrow their own section for one visit.
  OR within a section, AND across sections. Results show exact matches first, then "closest"
  bands (off by one filter, related fields, nearby places), each with a `why`.
- **Engine:** all active jobs in **numpy columns in-process (~540K rows, ~150 MB peak at build)**.
  Full build every 30 min via `COPY` + pyarrow (~5 s on a core; ~50 s on the edge including
  warm-up), delta every 60 s (~1-2 s). `Engine.run` computes eligibility, exact set, loosening
  order, `why` and facets in **~50-200 ms**; Postgres is read only for the page's cards by primary key.
- **Measured:** **2.2 s SQL → ~0.1 s per feed request; search 9 s → 0.04 s**; a chip click
  updates in ~0.35 s including a 150 ms debounce. Parity audit: identical eligible sets row for
  row vs the SQL path across 18 persona/route/search cases (`feed_index_parity.py`). The SQL path
  remains the fallback (`?engine=sql`).
- **Prod pitfalls fixed:** vocabulary-sized tables carried into a grown vocabulary (IndexError, so
  every request fell back to SQL); warm-up tables evicting city tables from a 48 MB budget (2.5 s
  first feeds).
- **Search:** `/api/search/suggest` over titles, employers, fields and cities with abbreviation
  synonyms (blr → Bengaluru, bpo → customer support, WFO, telecaller, walk-in); no external
  search service needed.
- **Correctness rules:** `total_count` is a `COUNT(*)`, never `len(scored_rows)` (the list is
  capped at `LIMIT 1500`); the free tier is enforced by **not sending rows**
  (`FREE_TIER_ROWS=15`) instead of hiding them in the browser. Every onboarding axis needs both an
  SQL pushdown and a scorer term (ADR 025: preferences were collected and ignored three times).
- **Analytics:** `filter_changed` / `feed_served` (PostHog, with engine ms), `apply_events`
  (Postgres, per surface), `feed_daily`, `/api/admin/usefulness`.

## 8. Product surfaces

Onboarding with **résumé import** (`resume_parser.py`, 905 lines: skills in the picker's
spelling, career stage, field of study; scored against the real vault of PDFs and .tex files by
`score_resume_corpus.py`), saved jobs, application tracker with history, a referral finder
(Ultimate tier; `referral_finder.py` + dorking/autofill scripts), Telegram alerts
(self-serve chat id), email via Resend, company pages / job hubs for SEO, **B2B**
`/api/org/hiring-intel` (KPI shell) plus a PE/hiring-intelligence portal (`intel.py`, 1,149
lines; `entities.py` with a curated ticker registry of listed issuers), and `market_export.py`
writing per-ticker hiring features into market-os (`marketos.features`) with a read-only
backtest (`hiring_backtest.py`).

## 9. Security and abuse

- **Clerk** auth (production instance `clerk.guaqai.me`; Google/Apple sign-in pending OAuth
  approval). `resolve_clerk_id`; `ENABLE_DEV_BYPASS=false` in prod (`?e2e_bypass=1` only in
  dev/E2E). Email verification moved to `email_code` only (email links broke in a different
  browser, cross-tab).
- **`risk_engine.py`** (ADR 023): scores every `/api/*` request **0-100** across five tiers
  (allow / monitor / verify / restrict / block), and the tier sets `requests_per_min` and
  export/bulk access. `RESTRICT` still allows the feed (20/min). Invariants with tests: **no single
  signal can reach BLOCK** (every weight < 85) and **nothing is permanent without a human**
  (deny entries expire). The gate **fails open**. `stable_device_id()` hashes only stable
  hardware traits; volatile ones (UA, timezone, canvas) are compared by `device_similarity()`.
  It replaced a never-called two-device rule that would have suspended users after a Chrome
  update.
- Flat limiter 120 req/min public / 15 req/min sensitive; hosting/VPN networks detected via
  reverse DNS on a background thread.
- **Verified from outside** (2026-10-05): `/.git/config`, `/.env` and debug routes 404; admin and
  observability 401; no CORS for foreign origins. **Open:** Cloudflare strips HSTS/CSP (handoff
  blocker); CSP rollout plan is report-only first.
- **CI secret scan** job.

## 10. Billing (`dodo_payments.py`)

Six price bands: `low` INR 199/799, `eur` €19/79, `gbp` £19/79, `cad` C$19/79, `aud` A$19/79,
`high` USD 19/79. The displayed band comes from Cloudflare `CF-IPCountry`, with VPN/hosting
networks shown `high`. The **charged** price is enforced by Dodo localized pricing by the
**billing country of the payment method**, so a $3 VPN can't game it. The old `?country=IN`
loophole was removed. Checkout takes a **tier name only**, never an amount or product id. **The
webhook is the only writer of `plan_tier`**, and `apply_dodo_event` re-reads subscription state
instead of trusting the event body. Idempotent checkout prevents double subscriptions
(double-click, two tabs); the return-URL `status` is a UI hint, not proof; webhook-before-redirect
and redirect-before-webhook both converge; UPI only as `upi_intent`. Products are synced by
`--setup` (dry run unless `--apply`) and are tax-inclusive. Pro includes 500 API calls/day.
Dodo's API sits behind Cloudflare, which blocks urllib's default UA, so we send a custom UA.

## 11. Remote MCP server, OAuth and agent distribution

- **`/mcp`** (`mcp_transport.py`): tools `search_jobs`, `count_jobs`, `get_job`,
  `list_companies`, `company_profile`, `market_signal`, `api_meta`, plus account tools (profile,
  feed, tracker, alerts, follow companies). Each tool has a title, a "use this when"
  description, input **and output** schemas and annotations. Unauthenticated POST → 401 with
  `WWW-Authenticate: Bearer resource_metadata=…`; notifications → 202; GET → 405; protocol
  version negotiation. `export_jobs` exists only on stdio, since it writes to a path.
- **OAuth** (`oauth_flow.py`, 642 lines): authorization code + **PKCE S256**, **RFC 7591 dynamic
  client registration**, refresh, revoke, protected-resource and authorization-server metadata,
  plus a separate OpenID configuration and `/oauth/userinfo` (ChatGPT's "Add custom MCP server"
  failed without them). Tokens and client ids are **HMAC-signed and stateless**, so deploys don't
  disconnect anyone; only 5-minute auth codes and the revocation list live in memory. Client
  secrets are derived as `HMAC(client_id)` with no storage. Consent signs in with Clerk in the
  browser and POSTs the session token. **Security fix (2026-10-13):** a reported consent-phishing
  path via a self-registered client is closed: website callbacks show as "Unverified app", can't
  claim product names, and are rate-limited to 10 registrations per IP per hour.
- **Result widget** for MCP Apps and the ChatGPT Apps SDK (`mcp_widget.py`).
- **Distribution:** `plugins/` is one source tree generating manifests for Claude
  (marketplace + plugin), OpenAI/ChatGPT, GitHub Copilot, Cursor, Gemini extension, Kiro,
  Microsoft 365, MiniMax, Smithery and the MCP Registry, mirrored to the public
  `Guaq-AI/employed-plugins`. It ships 5 skills, 2 agents and 3 slash commands.
  **`employed-mcp` on npm** (a thin Node launcher; its `py/` is regenerated from the stdlib-only
  Python client, CLI and MCP server on every pack; published from a GitHub Release): **620
  downloads in 30 days**.
- **Public `/v1` API** (`public_api.py`) with API keys and plan quotas; free-plan trial of 50
  calls until 2026-11-12.

## 12. SEO / GEO

33 Markdown articles compiled by `build_blogs.py` into `blog_data.py` (deterministic, no
dependencies; ADR 029). Serves `/blogs`, `/blogs/<slug>`, `.md` variants, RSS, a JSON index,
dynamic `sitemap.xml`, `llms.txt` / `llms-full.txt`, JSON-LD (`BlogPosting`, `BreadcrumbList`,
`FAQPage`), and IndexNow pings. Lighthouse SEO 100. A scheduled blog publisher runs on the edge
runner.

## 13. Infrastructure, CI/CD and observability

- **Edge node:** a self-hosted Linux box on the home LAN (`192.168.1.200`) / Tailscale
  (`100.109.10.43`); the same Intel i5-6300U / 7.6 GB machine used for the hft-engine
  benchmarks. Served behind Cloudflare. Shared Postgres with `pg_stat_statements`; `pg_backup.sh`
  and `backfill_tick.sh` crons; `ops/edge-node/bin/maintenance.sh` daily profile.
- **Deploy:** `deploy.ps1` / `deploy_manual.sh` hot-swap the files the entrypoints import into
  the running container (`docker cp` + restart in under 2 s), keeping `.prev` copies,
  smoke-testing `/healthz`, `/v1` and `/api/pricing`, and rolling back on failure.
  **`test_deploy_manifest.py` derives the file list by walking imports through the AST**
  (including in-function imports), because the list drifted three times and a stale resolver ran
  in prod. Gotchas documented: hot-swaps don't survive `docker rm`; env vars are baked at container
  creation; the compose `environment:` block is an allowlist.
- **CI (`scraper-ci.yml`, ADR 027/028):** a parallel DAG. `unit-tests` (1,957 tests, 145
  modules, ~25 s, no DB, ~35 s feedback), `integration-tests` (Postgres 16 service), `browser-e2e`
  (Playwright cached, ~50 s saved), then `deploy` on a **self-hosted runner on the
  edge node** (no SSH secrets). Concurrency cancels superseded PR runs and never cancels `main`.
  After hitting 80% of the Actions quota (188 runs a week, ~8 billed minutes each), PRs run only
  unit tests (secret scan folded in; a standalone scan runs free on the self-hosted runner), and
  push/PR triggers are path-filtered after October 2026 used 2,935 of 3,000 minutes. E2E state isolation (a shared dev_admin profile) is encoded in step order.
- **Observability:** Sentry (10% traces, version-tolerant init), Axiom (per-route server time,
  worker logs; noisy httpx lines silenced, previously 72% of events), PostHog (web vitals, product
  events), all no-ops until keys are set. Cloudflare settings tuned (ETags dropped on uncached
  HTML; Email Obfuscation, SSE and HTTPS rewrites off because they broke things).

## 14. Metrics

| Metric | Value | Grade | Source |
|---|---|---|---|
| Live postings | **616,381** | V | Employed API, 2026-10-26 |
| Re-confirmed live in 7 days | 566,198 (92%) | V | `seen_after=2026-10-19` |
| India postings | 50,283 | V | API |
| Employer boards | 14,395 | V | `targets.json` |
| Source scrapers | 49 classes, ~35 ATS/board types | V | `scraper.py` |
| Code | ~98K lines Python + 16.7K HTML/JS; `dashboard.py` 13.8K, `scraper.py` 8.9K, `taxonomy.py` 3.3K, `feed_index.py` 2.1K | V | wc |
| Tests | 225 modules / 2,683 test functions; fast tier 1,957 in ~25 s | V | |
| ADRs | 30 | V | |
| Feed latency | 2.2 s → ~0.1 s; search 9 s → 0.04 s | R | `dashboard.md` |
| Scrape throughput | 4.7× (4m08s → 53s on 60 targets) at concurrency 12 | R | ADR 014 |
| Fabrication removed | 3,335 / 4,962 non-resolving targets | R | ADR 015 |
| Duplicates removed | 6,429 rows | R | ADR 020 |
| Seedless discovery | +7,073 JazzHR, +4,575 HiringThing employers | V | `targets.json` |
| npm downloads | 620 / 30 days | V | npm API |
| Web traffic (90 d) | 1,029 visitors, 1,287 sessions, 5.6 min avg session, 25% bounce | V | PostHog |
| Lighthouse mobile | SEO 100, A11y 96, Best practices 58, Perf 69 (LCP 4.2 s) | R | handoff |
| Signups, paid users, MRR, API keys, MCP calls/week | **collect** | U | Clerk / Dodo / PostHog / Axiom |

### ROI / value framing (P)
- **For a job seeker:** hours saved = boards they would otherwise check × minutes per board.
  With 14K boards behind one feed, the realistic claim is coverage: "roles from employers no
  aggregator lists" (JazzHR/HiringThing SMB long tail).
- **Infra cost:** a single owned edge node plus Cloudflare, versus managed scraping/search
  (no Typesense/Algolia, no headless-browser SaaS). State it as "~$0 marginal hosting", P.
- **Engineering leverage:** a 0.1 s in-memory engine instead of 2.2 s SQL means ~22× more feed
  requests per CPU-second at the same hardware.

## 15. Bullet bank

**SWE / backend / data**
- `[2-line]` Built and run a live index of 616K+ job postings read directly from 14,395 employer applicant-tracking boards through 49 source integrations, with 92% re-verified live each week.
- `[2-line]` Found that most of the early target list was fabricated (3,335 of 4,962 hosts didn't resolve) and traced it to a resolver that guessed URLs on every run. Rebuilt discovery to verify before writing, growing verified coverage from 2.1K to 14.4K employers.
- `[1-line]` Added seedless coverage by reading ATS vendors' published tenant directories, adding 11.6K small-business employers (JazzHR, a white-labelled HiringThing across 55 domains) that no aggregator lists.
- `[1-line]` Made the apply URL a posting's identity, removing 6,429 duplicates without deleting real requisitions (title-based keys would have deleted 10,077).
- `[1-line]` Parallelized scraping 4.7× with per-host socket caps and per-vendor rate gates, DNS pre-checks and retrying transports, so a full catalogue refresh fits in an 8-hour cycle.
- `[2-line]` Added drift detection: a source that still runs but changed meaning (dominant apply host changed, or yield below 40% of its max) is marked degraded and fed into an audited auto-repair loop. It caught a silent ATS migration at a Fortune-50 employer.

**Search / ranking / performance**
- `[2-line]` Replaced per-click SQL with an in-process columnar feed engine (numpy + pyarrow COPY, ~540K rows, 60 s deltas): feed responses 2.2 s → 0.1 s and search 9 s → 0.04 s, with row-for-row parity on 18 persona audits.
- `[1-line]` Designed deterministic, auditable classification for seniority, eligibility (visa tri-state, work mode, education, clearance) and location scope, and fixed classes of mislabels across 600K rows (e.g. 25.6K senior roles typed as internships).

**AI / platform / agents**
- `[2-line]` Shipped a remote MCP server with OAuth 2.1 (PKCE, dynamic client registration, stateless HMAC tokens, OpenID discovery) and a result widget, distributed to Claude, ChatGPT, Copilot, Cursor, Gemini and the MCP Registry, plus an npm CLI with 620 monthly downloads.
- `[1-line]` Closed a reported OAuth consent-phishing vector in a public MCP authorization server (unverified-callback labelling, product-name spoofing blocked, per-IP registration rate limits).

**Security / product / payments**
- `[2-line]` Built composite abuse-risk scoring (0-100 across five tiers that set per-caller limits; no single signal can block; fails open; nothing permanent without a human). It replaced a never-wired device cap that would have suspended paying users after a browser update.
- `[1-line]` Built billing in six currency bands where only the payment webhook can change a plan and the charged price follows the card's billing country, closing a query-string PPP loophole.

**DevOps**
- `[1-line]` Built CI/CD as a parallel DAG (1,957 unit tests in 25 s, Postgres integration, cached Playwright E2E, secret scan) deploying through a self-hosted runner, with an AST-derived deploy manifest that ended a recurring stale-file production bug.

**Founder**
- `[1-line]` Founded and solo-built a B2C + B2B SaaS covering product, pricing, payments, growth (SEO/GEO, agent marketplaces) and operations, documented in 30 architecture decision records.

## 16. Keyword map

| Track | Keywords |
|---|---|
| Data eng | web scraping, Playwright, httpx, asyncio, ETL, ingestion, idempotent upsert, dedup, data quality, backfill, schema migration, PostgreSQL, COPY, pyarrow |
| Search | faceted search, ranking, TF-IDF, relevance, taxonomy, classification, synonyms, suggest, in-memory index, numpy |
| Backend | Python, http.server, REST, OAuth 2.1, PKCE, RFC 7591, OpenID, webhooks, rate limiting, risk scoring |
| AI | MCP, Model Context Protocol, agent plugins, tool schemas, ChatGPT Apps SDK, skills, LLM integrations |
| Infra | Docker, self-hosted runner, GitHub Actions, Cloudflare, Tailscale, Sentry, Axiom, PostHog, pg_stat_statements |
| Product | 0→1, onboarding, résumé parsing, pricing, PPP, Dodo Payments, Clerk, SEO, llms.txt, growth |

## 17. Interview drill

- **Pitch:** see section 0, then the fabrication story (section 4) as the "hardest problem".
- *Why no LLM for tagging?* Cost per row × 600K × every 8 h; determinism; failures fixable in a
  diff and tested. LLMs serve the agent surface.
- *How is liveness defined?* Re-seen on the latest scan → active; otherwise soft-deactivated.
  `seen_after` filters expose it.
- *Why not Elasticsearch/Typesense?* At 540K rows an in-process columnar index answers in tens of
  ms with no extra service; the SQL fallback remains. Upgrade path: shard by location scope, or a
  dedicated search node.
- *What breaks at 10×?* The single edge node and memory for the index (~150 MB now, ~1.5 GB at
  10×); Playwright CPU; per-vendor politeness budgets. Next steps: worker fleet, object storage
  for descriptions, read replica.
- *Biggest mistake?* Trusting generated targets and an auto-resolver. The fix was a rule: nothing
  enters the catalogue without proving it's live and belongs to the named employer.
- *AI-assisted code risk?* Features written but never wired (device cap, `skill_syncer`, referral
  routes). Caught by diffing what's imported against what's called, plus "is it actually wired"
  E2E tests (`test_risk_gate_e2e`, `test_record_target_health_drift`).
- **Weaknesses to own:** small user base so far; bus factor of one; security headers stripped
  at the edge; one machine at home; Lighthouse performance 69.

## 18. Progression (first → last commit), see `../progression.md` §2
- Verified employer boards **2,143 → 14,395 (6.7×)** in 9 weeks, after purging an inflated 4,962 list (V).
- Live index **~42.9K → 616K postings (~14×)** (08-23 → 10-26); stale share 68% → 8% (R → V).
- Feed 2.2 s → 0.1 s (22×), search 9 s → 0.04 s (225×), scrape 4.7× faster, CI feedback ~7 min → ~35 s (R).
- Test cases 480 → 2,683 (5.6×) and scrapers 19 → 49 while all of that shipped (V).
- Bullet: `[2-line]` Grew the verified index ~14× in nine weeks (42.9K → 616K live postings; 2.1K → 14.4K employer boards) while cutting feed latency 22× and scaling the test suite 5.6× to 2,683 tests.
