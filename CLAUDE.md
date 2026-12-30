---
type: note
title: "CLAUDE"
---

# CLAUDE.md

**Job hunt / career work:** start at `.agents/handoff/README.md` (state, handoff chain, where every packet lives).
**Tailoring rule (owner standing order):** every résumé, cover letter, outreach or answer for a role draws on a sweep of ALL of `career-kb/` (ledger, derived, legacy-extra, entries, every bullet, taxonomy, answers, dossiers, catalog, progression, rankings, sources, company files), never on `bullets.yaml` alone: run `python jobhunt/kb_sweep.py` (automatic inside `tracker.py packet` for deep and forced packets) and read its `kb_sweep.md`. See `.claude/skills/jobhunt-deep/SKILL.md` step 0.
**Named contacts rule (owner standing order 2026-12-08):** every deep prep names real people (at least 2, with public source and a personalised note each); never finish on `<first name>` placeholders. Comb papers, commits, talks, blogs, CVs, LinkedIn, Apollo/Clay if signed in.

**One jobhunt branch (owner standing order 2026-12-15):** job-hunt mirror and docs changes go on the single persistent branch `jobhunt` (created from `beta`), never a new branch per run. PR `jobhunt` into `beta` (squash, Conventional Commit title `docs(jobhunt): ...`); `beta` reaches `main` only through the normal release. Working state stays on `jobhunt-state` via `tracker.py sync`. The pluggable career-kb product design lives in [docs/career-kb/](docs/career-kb/README.md).
**Patch releases only (owner standing order 2026-12-13):** every release is the next patch (v1.8.0, v1.8.1, v1.8.2, ...), infrequent, accumulating beta's work; never a minor and never a major without the owner's explicit approval (we are far from v2 = all open issues closed). A breaking title is flagged in the notes, not bumped.
**Releases (owner standing order 2026-12-10):** `main` only takes a release from `beta`, versioned by SemVer from PR titles. PRs into `beta` use Conventional Commit titles (`feat(map): ...`, `fix: ...`); the release PR body is features first, then bug fixes, in the shape in `.claude/skills/release-notes/SKILL.md`. It becomes the in-app changelog and the GitHub Release. Process: [docs/releasing.md](docs/releasing.md).

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.
It's an index, not the full context - each `## Architecture` entry below is a one-line summary with a link to the doc that has the real detail (measurements, gotchas, ADR pointers). Read the linked doc before touching that area; don't rely on the one-liner alone.

## What this repo is

Two unrelated things live side by side:

1. **`scraper/`** - the only real codebase: **"Employed by Guaq AI"**, a commercial multi-tenant SaaS (jobs.guaqai.me) built around a 24/7 off-campus job-ingestion engine (see below). It's grown past "personal scraper with a UI" - Clerk-authenticated B2C accounts, referral payouts, a paid tier, and a B2B org-facing PE/hiring-intelligence portal all sit on top of the same ingestion pipeline. Everything else in this section is about `scraper/`.
2. **Everything else** - a personal job-search reference vault, not code:
   - `personal` - one nested folder per target company/program, used to track applications. Mostly empty placeholder dirs; don't treat them as something to build out.
   - `master/` - LaTeX résumé sources (`*.tex`) for different tracks (swe, embedded, hardware, data, devops, etc.), compiled with `pdflatex <file>.tex`.
   - `career-kb/` - career knowledge base for résumé tailoring: `catalog.yaml` (every repo across orgs, scored, tiered, with evidence-graded metrics), rankings by role track, dossiers. Never put a metric graded `U` on a résumé.
   - `docs/adr/` - architecture decision records for the scraper platform; check these for *why* before changing ingestion, tagging, or dashboard auth/payment logic.
   - `docs/ARCHITECTURE.md` - the whole pipeline end to end with mermaid diagrams: where targets come from, every decision gate in a scrape run, the exact regex the quality gate applies, the enrichment order, fact-vs-deduction, the feed query's filter chain, and a table of invariants. Start here before changing ingestion or the feed.
   - `docs/deployment/edge_node.md` - details on the remote edge-node deployment target.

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
# Add ?e2e_bypass=1 to the URL to reach the authenticated app shell without a real Clerk sign-in (dev_admin identity) - real Clerk sign-in isn't automatable without seeded test credentials, so this is how both local manual testing and the Playwright suites below reach the feed/filters/tabs.

# Review queue
python scripts/maintenance/review.py --stats
python scripts/maintenance/review.py --applied 42
python scripts/maintenance/review.py --mark 37

# Tests - run from scraper/, either as "tests.xxx" (cwd=scraper/) or "scraper.tests.xxx" (cwd=repo root) both work.
# Fast unit tests (pure-function, regex, taxonomy, scoring, mock-based API tests - 0 DB dependency):
python tests/run_fast_tests.py                    # runs all ~3,560 unit tests across 299 modules in ~50s
python tests/run_fast_tests.py -v                 # verbose output
python tests/run_fast_tests.py <name>             # filter by module name (e.g. tagger, scorer, auth)
python tests/run_fast_tests.py --list             # list all covered unit modules
# Or run individual pure-function suites:
python -m unittest tests.test_e2e_flow tests.test_suitability_scorer tests.test_job_posting_title_sanitization tests.test_hierarchical_tagger tests.test_risk_engine tests.test_client_scripts

# Integration suites (needs a reachable Postgres: DATABASE_URL / .env):
python tests/run_integration_tests.py             # runs all 18 DB/server integration suites
python tests/test_multi_domain_ingestion.py       # plain script, writes to CI Postgres service
python -m unittest tests.test_e2e_all_personas     # spawns its own dashboard.py on a scratch port
python -m unittest tests.test_auth_security        # spawns dashboard.py with ENABLE_DEV_BYPASS=false - the real prod posture
python -m unittest tests.test_risk_gate_e2e        # asserts the abuse-risk gate is actually wired, not just written
python -m unittest tests.test_record_target_health_drift  # asserts drift classification is actually persisted
TEST_BASE_URL=http://127.0.0.1:8050 python -m unittest tests.test_comprehensive_e2e  # needs dashboard.py already running

# Browser E2E suites (Playwright):
python tests/run_browser_e2e.py                   # orchestrates all 15 Playwright browser E2E suites
python tests/run_browser_e2e.py <pattern>         # run specific suite (e.g. mobile, filters, contrast)

# Persona feed audit - builds the profile a real person would have after onboarding, asks /api/jobs for their feed, and checks EVERY returned row against what they are eligible for. Needs a populated database, so run it against production, not CI:
TEST_BASE_URL=https://jobs.guaqai.me python -m unittest tests.test_persona_feeds_e2e
# Feed integrity audit - junk listings, domain coverage, apply links, fabricated metadata.
# Spawns its own server; uses the DB as ground truth when reachable. Point it at prod to audit prod:
python -m unittest tests.test_feed_integrity_e2e
TEST_BASE_URL=https://jobs.guaqai.me python -m unittest tests.test_feed_integrity_e2e
# Retro-apply the data-quality gate to rows already in Postgres (dry-run by default):
python purge_junk_listings.py            # report
python purge_junk_listings.py --apply    # soft-delete + clean titles, writes purge_undo_*.json
```

See **[docs/deployment/deploy-and-ci.md](docs/deployment/deploy-and-ci.md)** for `deploy.ps1`, the edge-node hot-swap mechanics, the config-precedence gotcha (`.env` vs `docker exec -e`), and the CI/CD pipeline (`.github/workflows/scraper-ci.yml`; see [ADR 027](docs/adr/027-test-suite-consolidation-and-ci-simplification.md) and [ADR 028](docs/adr/028-ci-cd-parallelism-caching-and-concurrency.md)).

## The platform's actual mission - read this before "improve coverage" work

**The goal is completeness with accuracy, not volume.** Every person who could plausibly be job-hunting - any domain, any seniority, any geography, any visa situation - should find every live role they're eligible for, and only roles they're eligible for. A bigger number in `/api/admin/observability` is not the win condition; a bigger number of *correctly tagged, currently-live, ingested-from-a-real-ATS* roles is. Fabricated metadata, a mis-resolved employer, or a stale posting counted as fresh are all worse than not having the row at all - they cost trust, not time.

Coverage grows through four running mechanisms, not one: 
(0) seedless vendor-directory discovery (`discover_ats_tenants.py`)
(1) seed-based discovery from already-ingested ATS URLs (`discover_targets.py`/`repair_targets.py`/`verify_targets.py`)
(2) better deterministic tagging (`hierarchical_tagger.py`/`sector_adapters.py`/`taxonomy.py`/`skill_syncer.py`/`inference.py`)
(3) fixing what's already wrong (`target_health` + `classify_health_status`, ongoing not one-time). None of it is an LLM crawling the open web - it's a fixed, verified catalogue of employer boards
(15,078 in `target_health`, 14,129 with a live posting on 2026-12-09; see docs/ingestion.md for what each number counts), each independently proven live before being kept. Niche/non-tech verticals (hardware, legal, medical, mechanical, hospitality, ...) are first-class targets, not an afterthought.

Full mechanism-by-mechanism detail, measurements and the "don't sell this as a web crawler" framing live in **[docs/mission.md](docs/mission.md)**.

## Handoff and procedures (read before shipping or handing off)

- **[docs/plan/2026-12-roadmap.md](docs/plan/2026-12-roadmap.md)** - the Dec 2026 to Mar 2027 roadmap: workstreams W1-W9, decisions D1-D14 (each an issue labelled `decision`), milestones M0-M5, and the owner actions a session cannot do.

- **[docs/handoff.md](docs/handoff.md)** - current state (Clerk and Dodo run production; Google, GitHub, LinkedIn and Microsoft sign-in on; Apple off until OAuth approval; Axiom ships logs), verified production facts, and the performance and CSP rollout plan.
- **[.claude/skills/ship-and-verify/SKILL.md](.claude/skills/ship-and-verify/SKILL.md)** - before shipping to `main` (CI runs on push/PR again since 2026-11-05, path-filtered to deployable code and budgeted for Actions minutes - see docs/deployment/deploy-and-ci.md; a push to `main` touching `scraper/` deploys once green, `scripts/deploy_manual.sh` is the fallback): run CI's exact test steps, E2E state isolation, the local dev_admin profile trap, and post-deploy checks.

## Architecture

Each doc below is scoped to one area and self-contained - open only the one you need.

- **[docs/ingestion.md](docs/ingestion.md)** - `scraper.py`/`target_resolver.py`: `targets.json`
  as source of truth (and how ADR 015's fabricated entries got there), per-ATS scrapers
  (Greenhouse/Lever/Workday/SuccessFactors/iCIMS/Darwinbox/Phenom/JazzHR/niche ATS/`custom_site`/...), concurrency,
  DNS pre-check, backoff, `target_health`, discovery (`discover_targets.py`,
  `discover_ats_tenants.py`), `verify_targets.py`'s safety rules, dedup by URL fingerprint,
  and the known-gap list (India's unreadable graduate employers, TLD-guessing traps).
- **[docs/classification.md](docs/classification.md)** - regex/keyword tagging, no LLMs:
  `role_type` seniority ladder (`new_grad` vs `junior`, ADR 012), eligibility signals
  (`work_arrangement`/`visa_supported`/`education_req`), location scope classification
  (ADR 016), `sector_adapters.py`/`hierarchical_tagger.py`/`taxonomy.py`'s 236-node category
  tree, `suitability_scorer.py`'s TF-IDF matching, `skill_syncer.py`, and `inference.py`'s
  probabilistic visa-sponsorship priors (a deduction must never pass for a fact).
- **[docs/dashboard.md](docs/dashboard.md)** - the feed model (profile = exact set, filter-pane chips narrow their own section for one visit) and `feed_index.py`, the in-memory engine that answers every feed request without a per-click SQL query; `dashboard.py` + `dashboard_template.html`:
  routing, Clerk auth (`resolve_clerk_id`, `ENABLE_DEV_BYPASS`), `risk_engine.py`'s abuse
  scoring (ADR 023), admin/webhook routes, B2B intel surfaces, CSS/filter-sidebar bugs
  already fixed once (don't reintroduce), the `FRESHMAX`/dead-`kinds` onboarding bugs, and
  profile-driven eligibility (every onboarding axis needs both a SQL pushdown and a scorer term).
- **[docs/evidencerank.md](docs/evidencerank.md)** - the tagging/ranking redesign: phases, and what Phase 0/1 already change at ingest (`scraper/evidence/`: zones, negation/modality, never-tighten reconcile, typo rescue; descriptions stored in `job_descriptions` with an evidence trace via `description_store.py`).
- **[docs/liveness.md](docs/liveness.md)** - taking down what the employer took down: board diff, the per-posting sweep (`liveness.py`), the check at the Apply click (`/go/<id>`, `/api/job/<id>/live`), and what does and never counts as closed.
- **[docs/personabench.md](docs/personabench.md)** - the feed measured per persona (`scraper/personabench/`): grid, oracle, Leak@50 / recall / nDCG / inversions, gold labels (LLM annotator offline only). Run before shipping a tagging or ranking change.
- **[docs/deployment/beta.md](docs/deployment/beta.md)** - the beta channel: feature PRs go to `beta`, which deploys a separate container/database (public job index only, no live keys, never indexed) on :8051; `main` is promoted from it weekly and is the only branch that deploys production.
- **[docs/deployment/actions-offload.md](docs/deployment/actions-offload.md)** - the three machines (edge node, laptop, hosted runners), the Free-plan budget and its governor (`scripts/hosted_budget.py`), the liveness/refresh/PersonaBench workflows, `ops/laptop/drain.py`, and why the scrape stays on the edge. **[research/README.md](research/README.md)** - the publication program: studies, pre-registration, ethics, the experiment ledger (`scraper/research_ledger.py`). **[docs/deployment/repo-split.md](docs/deployment/repo-split.md)** - the move to `Guaq-AI/employed` (`scripts/split_to_employed_repo.sh`).
- **[docs/compliance/README.md](docs/compliance/README.md)** - 2026-11-16 audits: crawling conduct (robots.txt and User-Agent claims are NOT backed by the code yet), PII inventory, DPDP gap analysis, sub-processors, DDQ closure. Read before making any public statement about scraping conduct, privacy or availability.
- **[docs/reference/](docs/reference/public-surface.md)** - GENERATED, never hand-edited: the public surface (MCP tools, `/v1` + OpenAPI paths, plans/quotas/prices, datasets, public pages vs sitemap) and every environment variable the code reads. Run `python scripts/gen_reference.py` from `scraper/` after changing any of them; `tests/test_surface_sync.py` (fast suite) fails until you do, and also fails when a tool, endpoint, quota, dataset, page, new module or new setting is missing from the surfaces that must list it.
- **[docs/database.md](docs/database.md)** - Postgres schema rules: `db_schema.py` is the
  single source of truth for `jobs`, and every `user_preferences` column needs an explicit
  `ALTER TABLE ... ADD COLUMN IF NOT EXISTS` migration, not just the `CREATE TABLE` block.
- **[docs/data-quality.md](docs/data-quality.md)** - the `JobPosting.__post_init__` choke
  point every scraper funnels through (title cleaning, URL validation, two-tier role-noun
  check), `purge_junk_listings.py` retro-apply, no fabricated per-job metadata, plus the
  running list of shipped data-quality traps (control-byte regexes, parked-domain hosts,
  stale `target_health` rows, chunked backfill runs).
- **[docs/b2b-personas.md](docs/b2b-personas.md)** / **[docs/b2b-personas-api.md](docs/b2b-personas-api.md)** - the
  four-audience workspaces (universities, government, investors, markets) and the `lm_*` API
  (`labour_market.py`). A new endpoint or parameter also goes into `INTEL_API_DOCS`, `DOCS_HTML`,
  `openapi.json`, `guaq_mcp.py`'s `hiring_intel` schema and the `plugins/` skills.
- **[docs/billing.md](docs/billing.md)** - `dodo_payments.py`: tier-name-only checkout,
  webhook-only `plan_tier` writes, Cloudflare-country-based localized pricing display.
- **[docs/mcp-connector.md](docs/mcp-connector.md)** - the hosted remote MCP server (`/mcp`, `mcp_transport.py`, `oauth_flow.py`, `mcp_widget.py`): tool metadata rules, OAuth/PKCE/DCR, the result widget for Claude and ChatGPT, /connectors and /support pages, /.well-known files, OpenID discovery + `/oauth/userinfo` (ChatGPT needs them), the free-plan API trial (50 calls until 2026-11-12), the Cloudflare skip rule and robots/sitemap/llms.txt for AI crawlers, marketplace submission checklist and the env vars it needs.
- **[docs/datasets.md](docs/datasets.md)** - bulk point-in-time Parquet panels (`datasets.py`, `/v1/datasets`, Hive layout, R2 mirror and presigned downloads, tier gating).
- **[docs/observability.md](docs/observability.md)** - Sentry/PostHog no-op-until-configured
- **[docs/demo-videos.md](docs/demo-videos.md)** - `demo_videos.py`: `/intel/<audience>/demo` pages and landing-page video heroes; files live outside git in `scraper/demo_store/`.
- **[docs/blogging.md](docs/blogging.md)** - how a post reaches jobs.guaqai.me/blogs (hourly edge-runner publish), how to add one, troubleshooting.
- **[docs/plugins.md](docs/plugins.md)** - `plugins/`: the one source tree for every agent marketplace (Claude, OpenAI, Copilot, Cursor, Kiro, Microsoft 365, MiniMax, MCP Registry, ...), generated manifests, validation, and the mirror to the public `Guaq-AI/employed-plugins` repo.
  behavior, the `docker-compose.yml` environment allowlist trap, and Dodo's Cloudflare UA block.

### Third party tools and integrations (relevant CLIs, MCPs, plugins authenticated and available)
- Dodo Payments
- Clerk Authentication
- PostHog Analytics
- Sentry Error Tracking
- Axiom Logs
- Resend Emails

### Auxiliary scripts
`referral_finder.py` (imported elsewhere, stays at `scraper/` root) / `scripts/referrals/referral_dorking.py` / `scripts/referrals/referral_autofill.py` - find and prefill employee-referral contacts per company/domain.
`telegram_bot.py` - self-serve Telegram alert delivery (chat ID configured in the UI, not `.env`).
`levels_fyi_benchmark.py` - pulls comp benchmarks. `scripts/audits/audit_targets_coverage.py` /
`scripts/audits/verify_multi_domain_coverage.py` / `scripts/audits/classify_all_targets.py` - coverage/consistency checks over `targets.json`. `scripts/audits/ticker_registry/` - builds `scraper/data/listed_issuers.json`, the reviewed index-constituent tickers `entities.py` loads (procedure and symbol convention in its README). `labour_market.py` - persona analytics behind `/api/intel/lm_*` (docs/dashboard.md, "Persona analytics"; contract in docs/b2b-personas-api.md). `market_export.py` (daily, in `ops/edge-node/bin/maintenance.sh`) writes per-ticker hiring features into market-os's `marketos.features`, and `scripts/audits/hiring_backtest.py` is its read-only sanity backtest (docs/dashboard.md, "market-os export"). `scripts/audits/score_resume_corpus.py` - scores resume_parser's real-world hit rate across every .pdf/.tex in the personal vault (not synthetic fixtures) against a live `/api/onboarding/import-resume`; needs a checkout with the vault dirs, so it's a manual audit, not a CI test.
`scripts/maintenance/adopt_deduped_targets.py` / `scripts/maintenance/clean_reddit_for_hire.py` / `scripts/maintenance/fix_cross_board_employers.py` (re-attributes SmartRecruiters rows filed under another board's employer, see docs/data-quality.md) - one-off manual maintenance utilities, not wired into cron or CI. The scripts under `scripts/` are the only ones moved out of `scraper/`'s root so far - every other top-level file is either imported by `dashboard.py`/`scraper.py`, wired into `ops/edge-node/bin/maintenance.sh`'s production cron, or hardcoded in `deploy.ps1`'s manifest, so moving those would mean rewriting all of that at once; not attempted in this pass.

`guaq_client.py` / `guaq_cli.py` / `guaq_mcp.py` - the public `/v1` API's stdlib-only Python client, CLI and MCP server (downloadable straight from `/docs`). `scraper/npm/employed-mcp/` wraps them as an npm package (`npx employed-mcp`) - a thin Node launcher only, never hand-edited; its `py/` is regenerated from these three files on every `npm pack`/`publish`. See that directory's `README.md` and `PUBLISHING.md` for the release process (a GitHub Release, not a push to `main`, triggers the npm publish).

`scraper/content/blogs/*.md` / `scraper/scripts/maintenance/build_blogs.py` / `scraper/blog_data.py` / `scraper/scripts/maintenance/ping_indexnow.py` - zero-pip automated SEO/GEO blogging infrastructure ([ADR 029](docs/adr/029-automated-seo-geo-blog-infrastructure.md)).
Pre-compiles Markdown articles into deterministic Python data structures (`blog_data.py`), serving `/blogs`, `/blogs/<slug>`, `/blogs/<slug>.md`, `/blogs/feed.xml`, `/blogs/index.json`, dynamic `/sitemap.xml`, `/llms.txt`, and `/llms-full.txt` with JSON-LD schemas (`BlogPosting`, `BreadcrumbList`, `FAQPage`). Recompile with `python scraper/scripts/maintenance/build_blogs.py` whenever adding or editing articles.

`skills/employed-jobs/` & `scraper/skills/employed-jobs/` - Agent Skill teaching an LLM the `employed` CLI's filter vocabulary (installable via `npx skills add buddywhitman/resume-cv --skill employed-jobs`,
or via Claude Code Plugin Marketplace `/plugin marketplace add buddywhitman/resume-cv`, or agy via `.agents/plugins/employed/` - see `scraper/skills/employed-jobs/PUBLISHING.md`).
