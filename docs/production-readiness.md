---
type: note
title: "production readiness"
---

> Part of scraper/ architecture. Index: [CLAUDE.md](../CLAUDE.md) · pipeline overview: [docs/ARCHITECTURE.md](ARCHITECTURE.md) · deployment: [docs/deployment/edge_node.md](deployment/edge_node.md).

# Production readiness - architecture, scale, portability, third-party config

Answers the "what am I actually running, how far does it scale, and how do I move it"
questions in one place, rather than scattered across chat history. Written 2026-09-29
from a full read of the live codebase - not aspirational, this is what's actually there.

## Architecture, in one paragraph

There is no separate frontend. `dashboard_template.html` is one server-rendered HTML
file with embedded CSS and a hand-written vanilla-JS SPA (no React/Vue, no bundler, no
build step) - a global `state` object, functions like `renderFilters()`/`renderList()`
that rebuild `innerHTML` and re-wire listeners. `dashboard.py` is a single Python process
subclassing `http.server.BaseHTTPRequestHandler` directly (no Flask/Django/FastAPI) -
routing is `if path == "/api/jobs": ...` string matching. It serves the HTML on `GET /`
and friends, and answers the SAME page's own `fetch()` calls as JSON on `/api/*`. One
file, one process, one port. `scraper.py` is a fully separate process (its own Docker
container, `job-scraper-worker`) that never talks to `dashboard.py` directly - Postgres
is the only shared state between them. Deployment is one physical/VM box (not a cloud
region, not a k8s cluster), fronted by Cloudflare for DNS/edge-cache/bot-mitigation; a
deploy is `rsync` the changed files into a bind-mounted directory + `docker restart`, not
an image rebuild.

## Concurrency / idempotency / rate limiting / security - current state, not aspiration

- **Concurrency**: threaded HTTP server (one thread per request), not an async event
  loop. Fine for I/O (DB queries); the feed's own TF-IDF suitability scoring (up to 1,500
  rows/request) is CPU-bound Python, effectively serialized across concurrent requests by
  the GIL regardless of core count. 40-100ms/request measured with no concurrent load.
- **Idempotency**: ingestion is genuine (`ON CONFLICT DO UPDATE/NOTHING` upserts on a
  content fingerprint). Dodo billing webhooks re-derive `plan_tier` from Dodo's live
  subscription state rather than trusting the event payload - the right instinct - but
  there's no explicit webhook event-ID dedup against Dodo's own retries. Most other POST
  endpoints aren't idempotency-key-protected; they're mostly upsert/append shaped so a
  retry is harmless, which is different from a designed guarantee.
- **Rate limiting**: only `api_keys.py`'s public-API surface has real per-key daily
  quotas (`X-RateLimit-*` headers). The browser-facing app has no general per-IP rate
  limiter of its own - `risk_engine.py`'s composite abuse score (device fingerprint + IP
  signals, ADR 023) is the closest thing, and it's a risk score gating specific actions,
  not a token bucket in front of every route. Cloudflare gives a baseline against blunt
  volumetric abuse regardless of app code.
- **Security**: Clerk auth is verified server-side against Clerk's JWKS on every request
  that needs identity (`resolve_clerk_id`) - a client-claimed identity is never trusted
  without it, confirmed repeatedly reading this code this session. Admin routes are
  separately gated. Secrets live only in `.env` (never committed; CI runs a regex
  secret-scan on every push). HTTPS terminates at Cloudflare. **Not done**: a formal
  pen-test, a CSP/security-headers audit, or dependency vulnerability scanning (no
  `pip-audit`/`npm audit` step in CI today).

## Realistic scale ceiling

Single Postgres, single threaded Python process, no read replica, no shared cache (the
in-process TTL dict cache - `get_cached_response`/`set_cached_response` - doesn't survive
a restart and isn't shared across processes, though there's only one process anyway).
This handles **low hundreds of concurrent users comfortably, plausibly low thousands of
daily active users** before the CPU-bound scoring path and single-threaded-Python ceiling
bind - not Postgres row count (the current ~500K-job catalogue is trivial for it).
Highest-leverage next steps, in order, before reaching for horizontal scaling: move
scoring off the request thread (worker pool / multiprocessing), add Redis for the
taxonomy/city/source option payloads (currently rebuilt in-process on a TTL), only then
consider running more than one app process (which needs a real load balancer and a
shared cache/session story neither of which exist today).

## Third-party integrations - where the config already lives

**`scraper/env.example` is already the config-portability document** - every variable
the app reads, what it's for, and (at the bottom) an explicit "TEST → LIVE SWITCH"
runbook for Dodo and Clerk. Don't duplicate it here; keep it current instead. Quick
index of what's configured and why:

| Service | Used for | Config lives in |
|---|---|---|
| **Clerk** | Auth (session, JWT verification) | `CLERK_PUBLISHABLE_KEY`, `CLERK_FRONTEND_API`, `CLERK_SECRET_KEY`, `CLERK_WEBHOOK_SIGNING_SECRET` |
| **Dodo Payments** | Billing/subscriptions | `DODO_API_KEY`, `DODO_ENVIRONMENT`, `DODO_WEBHOOK_KEY`, `DODO_PRODUCT_*` (6 product ids) |
| **PostHog** | Product analytics | `POSTHOG_KEY`, `POSTHOG_HOST` - no-op entirely when unset |
| **Sentry** | Error tracking | `SENTRY_DSN`, `SENTRY_ENVIRONMENT`, sample-rate vars - no-op entirely when unset |
| **Cloudflare** | DNS, edge cache, bot mitigation | Managed outside this repo (dashboard-only); `CF-IPCountry` header is the one thing the app code reads from it |
| **Telegram Bot API** | User-facing job alerts | `TELEGRAM_BOT_TOKEN` (BotFather) |
| **USAJOBS API** | One ingestion source | `USAJOBS_API_KEY`, `USAJOBS_USER_AGENT` |
| **GitHub Actions** (self-hosted runner) | CI + auto-deploy | `NPM_TOKEN` repo secret (for npm publish); runner registered on the edge node itself, see `docs/deployment/edge_node.md` |
| **npm** | `employed-mcp` package publish | `NPM_TOKEN` GitHub secret, set 2026-09-29 |

**Replicating this on a new Clerk/Dodo/Sentry/PostHog account**: create the new
project/account for each service, generate its keys the normal way, drop them into a
fresh `.env` per `env.example`'s own comments (it already tells you exactly which
dashboard screen each value comes from). Nothing about this codebase couples it to the
CURRENT accounts beyond those env vars - there's no hardcoded project ID anywhere outside
`.env`.

**No blob storage in use today** - résumé uploads are parsed in-memory (base64 in the
request) and only the extracted TEXT is persisted (`users.resume_text`, a Postgres TEXT
column). There's no S3/GCS integration to migrate, because there's nothing currently
stored as a file. If you want to keep the raw uploaded résumé file itself (not just its
extracted text) in the future, that's a new feature, not a migration.

## Database portability (including to Supabase)

**`scraper/db_schema.py` already is the portability mechanism** - it's plain, idempotent
`CREATE TABLE IF NOT EXISTS` / `ALTER TABLE ... ADD COLUMN IF NOT EXISTS` statements, run
at process startup by both `dashboard.py` and `scraper.py`. Supabase's database IS
Postgres (their whole pitch), so moving there is: create a Supabase project, take its
connection string, set `DATABASE_URL` to it, start the app once - `db_schema.py` builds
the entire schema from nothing. No dump/restore step is required for a fresh environment;
one would only be needed to carry over existing PRODUCTION DATA (a `pg_dump` /
`pg_restore` between the old and new Postgres, which `ops/edge-node/bin/pg_backup.sh` already
demonstrates the shape of).

## Keeping the codebase, prod env, and packaged surfaces from drifting apart

This is the practical answer to "how do we stop things going stale":

1. **`scraper/tests/test_deploy_manifest.py`** already asserts `deploy.ps1` and CI's own
   deploy step name the exact same files, and that every file `dashboard.py`/`scraper.py`
   import transitively is in that list - this is what catches "I added a new module and
   forgot to deploy it" before it ships.
2. **CI now actually gates deploy** (`EDGE_RUNNER_ONLINE=true`, turned on 2026-09-29,
   fixed forward from a multi-week-broken test job - see recent commit history). A push
   to `main` that fails any test no longer reaches the edge node at all; previously
   deploys were manual and could ship red.
3. **The npm package (`employed-mcp`) publishes only on a tagged GitHub Release**
   (`employed-mcp-v*`), never on a bare push - so an unrelated commit to `main` can never
   accidentally ship a new npm version. `scripts/sync-python.js` regenerates the
   package's bundled Python from the canonical `guaq_client.py`/`guaq_cli.py`/
   `guaq_mcp.py` on every publish, so the npm package can't drift from the source files
   by hand-editing - there's nothing to hand-edit.
4. **The Claude/Codex Skill** (`scraper/skills/employed-jobs/`) needs no separate publish
   step at all - it's read live from this repo's `main` branch on every install, so it is
   *definitionally* never stale (the tradeoff: it can't be pinned to an old version
   either).
5. **What's NOT yet automated**: there's no scheduled job that re-verifies the *deployed*
   app's behavior against the *repo's* test suite after the fact (i.e., a periodic "is
   prod still green" smoke test independent of the deploy pipeline) - worth adding if
   silent drift after a successful deploy becomes a real worry.

## Should we add Trigger.dev / Resend / Polar / Axiom?

Judged against what's actually missing today, not by default-adding tools:

- **Resend (or similar transactional email)** - yes, worth adding. This is the literal
  blocker on the one thing already explicitly deferred this session: email delivery for
  company-alert notifications (`company_alerts.py`'s own top-of-file comment names the
  exact hook point). Also solves account-related transactional email generally
  (receipts, password-adjacent flows) if any exist outside Clerk's own emails.
- **Trigger.dev** - maybe, not urgently. The current cron-based scheduling
  (`ops/edge-node/bin/maintenance.sh`, crontab on the edge node) works and is simple; Trigger.dev
  would buy retry/observability/backoff semantics cron doesn't have, which matters more
  once there's real background-job volume (e.g. once email sending exists and needs
  reliable delivery with retries). Reasonable to defer until that need is concrete.
- **Axiom (or similar log aggregation)** - worth it if debugging production issues from
  flat log files on one box becomes a recurring pain; not urgent at current traffic.
  Sentry already covers errors; Axiom would cover the "what led up to this" log-search
  gap Sentry doesn't.
- **Polar** - skip. It's a Dodo Payments competitor, not a complement; Dodo is already
  integrated end-to-end (checkout, webhooks, multi-currency bands). Adding Polar
  alongside it would mean maintaining two billing integrations for no functional gain.

## Growing target/company coverage and improving tagging - where to actually spend effort

See `docs/mission.md` for the full mechanism-by-mechanism breakdown (this is the
condensed version): coverage grows through four running mechanisms, not by hand-adding
targets one at a time - `discover_ats_tenants.py` (seedless vendor-directory discovery),
`discover_targets.py`/`repair_targets.py` (seed-based discovery from already-ingested ATS
URLs), better deterministic tagging (`hierarchical_tagger.py`/`sector_adapters.py`), and
fixing what's already wrong (`target_health` classification, ongoing). The realistic
highest-leverage move right now is running `discover_ats_tenants.py` against ATS vendors
this catalogue doesn't cover well yet (check `docs/mission.md`'s own gap list) rather than
manually curating individual companies - the whole design is built around NOT needing
that.

"Every role you're eligible for, and only those" is the suitability scorer
(`suitability_scorer.py`, TF-IDF) plus the hard eligibility gates (visa/education/
location, applied in SQL before scoring - see `docs/classification.md`). The two
concrete levers to improve it further: (a) richer signal extraction per posting (more of
what `hierarchical_tagger.py` currently regexes for, expanded - e.g. finer seniority
signals, more precise tech-stack extraction) since the scorer can only match on what got
extracted; (b) tightening the 226-node category taxonomy (`taxonomy.py`) where it's
currently too coarse, since suitability scoring quality is bounded by how precisely a
role and a person's stated interests both land in that tree. Neither needs an LLM in the
loop - this platform is deliberately regex/keyword classification end to end (see
`docs/mission.md`'s "don't sell this as a web crawler" framing), and that choice is what
keeps classification cheap enough to run at the current scale.
