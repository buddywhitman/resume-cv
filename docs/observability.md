> Part of scraper/ architecture. Index: [CLAUDE.md](../CLAUDE.md) · pipeline overview: [docs/ARCHITECTURE.md](ARCHITECTURE.md).

# Observability and payments configuration
- **`telemetry.py` (Sentry)** and **PostHog** are both no-ops unless their key is set, so
  local dev, CI and the Playwright suites ship no third-party script and send no events.
  PostHog's key is substituted into the template at serve time (`get_dashboard_html`);
  the literal `__POSTHOG_KEY__` placeholder is what the page's `PH_ON` check tests for.
- **Sentry init is version-tolerant on purpose.** The container had sentry-sdk 2.20, which
  rejects `enable_logs` and fails the *entire* init over one unknown keyword - losing all
  error reporting. It now drops an unsupported option and retries. `_scrub` removes
  credentials and `resume_text` before any event leaves the process.
- **`scraper/deployment/docker-compose.yml`'s `environment:` block is an allowlist, not a
  pass-through.** A variable not named there never reaches the process however it is set
  in `.env`. Compose also reads `.env` from the *compose file's* directory, so the edge
  node needs `docker compose --env-file ../.env up -d --force-recreate` - without the
  flag every `${VAR:-default}` silently takes its default. Both of these cost an afternoon:
  POSTHOG_KEY and SENTRY_DSN were in `.env` and still unset inside the container, and the
  deployed compose file was additionally stale, still pinning the `SCRAPE_ROLE_TYPE=both`
  coverage ceiling because `deploy.ps1` does not ship `deployment/`.
- **Dodo's API is behind Cloudflare, which rejects urllib's default agent** with "Error
  1010: Access denied - blocked based on your browser's signature". Not auth, not rate
  limiting: the request never reaches Dodo. `dodo_payments._api` sends a browser UA. Same
  class of trap as the Darwinbox WAF.
- Verified against the live test account that the price band is decided by **billing
  country**, not by our IP guess: an Indian billing address resolves to the ₹199 localized
  price, a US one to $19, and a US address sending an INR currency hint still charges the
  US amount. INR is not enabled as a billing currency on the account, so checkout presents
  the low band as its USD equivalent ($2.09) - the amount is right, the symbol is not, and
  `pricing_table()`'s note says so rather than letting the page overstate it.


## Performance telemetry (Oct 2026)
Where each latency question is answered, so nobody has to add a fourth tool:
- **Server time per route: Axiom**, `kind == 'http'` events carry `route` (ids collapsed to
  `{id}`), `duration_ms` (admission to status line) and `country`, unsampled, so p50/p95/p99 are
  exact. Dashboard **"Employed: latency & capacity"**; monitor **"/api/jobs p95 over 3s"**.
- **Traces: Sentry**, one `http.server` transaction per request (`telemetry.transaction`), 10%
  sampled. Before this, zero transactions were recorded: `BaseHTTPRequestHandler` isn't wrapped
  by any Sentry integration.
- **Real-user vitals: PostHog**, `$web_vitals` from posthog-js `capture_performance` (LCP, INP,
  CLS, FCP per page). It is the only collector; a hand-rolled one was removed (its "INP" was FID
  and its event never arrived). Query with `query-web-vitals` or HogQL on `$web_vitals`.
- **Database: `pg_stat_statements`** is loaded on the shared Postgres (`shared_preload_libraries`),
  with `track_io_timing` on and `log_min_duration_statement = 2s`.
- **Worker:** `job-scraper-worker` ships to Axiom as `service = employed-worker`. On the edge,
  `scraper/deployment/.env` is a symlink to `../.env`; without it a bare `docker compose up`
  gives the container empty secrets.
- A handler that raises answers 500 and logs the traceback (it used to drop the connection: an
  unlogged gateway 502). `checkout_failed` in PostHog records checkout answers that did not come
  from the app (status, `cf-ray`, `server`).
- Deliberate "retry shortly" 503s (`index_not_ready`, `Busy`) log as warnings, not errors.
  The client's `api_fetch_error` skips requests the page itself aborted (a newer filter click);
  the 20s feed timeout still counts.
- httpx/httpcore INFO lines are silenced in `axiom_sink.install()`. They were 72% of all events.

GA/GTM are not needed for performance: PostHog covers real-user vitals and funnels, Axiom covers
server latency, Sentry covers traces and errors. Cloudflare Web Analytics (RUM) is on as well.

Edge facts that shaped the frontend:
- Cloudflare drops ETags from uncached HTML on this zone (weak or strong, with every
  body-rewriting feature off), so the shell can't be revalidated. Instead its 560KB script is served
  as `/static/app.<hash>.js` (immutable, edge-cached) and the HTML preloads it. HTML: 240KB to
  57KB brotli.
- Email Obfuscation, Server-Side Excludes and Automatic HTTPS Rewrites are **off** (each rewrote
  every HTML body; there are no http:// subresources). WebP conversion is not available on the
  Free plan.
- Boot skips the schema DDL when its fingerprint (`schema_meta`) is unchanged. Before this, every
  deploy queued ACCESS EXCLUSIVE behind the scrape for ~90s of 502s. `FORCE_SCHEMA_INIT=1` forces it.

## Live ops view (ops console `#live`)

`/admin#live` shows a running scrape as a progress bar with ETA, outcome mix, in-flight and slowest targets, per-method averages, backfill coverage, running retag/backfill processes in the worker, and container CPU/memory. It polls `GET /api/admin/ops/live` every 4s while the view is open (and not at all otherwise).

- **Scrape progress**: `scraper.py` creates an `ops_progress.RunTracker` per full run and upserts one `ops_runs` row at most every 3s (`done`/`total` count targets however they finish, including DNS and rate-window skips). A `running` row not updated for 10 minutes is shown as `stalled` (process killed), not animated forever. Dry runs write nothing. ETA is a linear extrapolation over target count; the interleaved scheduling keeps that roughly honest, but the slow Playwright tail makes the last few percent slower than the average.
- **Containers and processes**: the dashboard container cannot see its siblings, so `ops/edge-node/bin/ops_stats_tick.sh` runs on the edge host (cron every minute, samples every 15s) and upserts `docker stats` plus the worker's process list into `ops_resources`. It is NOT deployed by `deploy.ps1`: copy it to `~/ops_stats_tick.sh` on the host and add `* * * * * /home/buddywhitman/ops_stats_tick.sh >/dev/null 2>&1`. Without it the panel says "no samples yet".
- **Retags and backfills**: only the re-read coverage (`refreshed_at`) and description coverage are measured from the database (cached 60s); retag runs are shown as running processes with elapsed time, not as a percentage, because `retag_jobs.py` does not report progress.
- New top-level module `ops_progress.py` is in `deploy.ps1` and the CI deploy list; tables are in `db_schema.OPS_PROGRESS_SQL`.

## Reel funnel (map)

Events, in order: `map_view`, `map_pin_open`, `map_filter`, `map_apply_click`, `map_upgrade_click`
(from `jobmap.js` through the host's `track`), `signed_in` (the dashboard, once per browser
session) and `plan_changed` with `direction=upgrade` (the Dodo webhook, server side, the only
place that knows money changed hands). The campaign and creator are the person properties
`landing_utm_campaign` and `landing_utm_content`, set once from the landing URL, so break the funnel
down by those. The referral code is never used for attribution.
