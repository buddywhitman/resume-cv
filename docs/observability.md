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
- **No frame locals reach Sentry** (`include_local_variables=False`, and `_scrub` drops any
  `vars` again). sentry-sdk sends them by default whatever `send_default_pii` says, and the
  values that matter have ordinary names (`u_row`, `body`, `text`, `data` in `/api/jobs` and the
  résumé import), so a key-name scrubber cannot catch them. Stack, exception and tags remain.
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
  `{id}`), `duration_ms` (admission to status line), where it went (`cpu_ms` our own work, `db_ms` and `db_queries` the
  database; the rest is waiting for the processor) and `country`, unsampled, so p50/p95/p99 are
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

## Which system is turning us away (ops console, Ingestion)

"Refused or out of time" counts, per system, the boards attempted in the last 48 hours whose read was refused (403, 429)
or ran out of time, with the median read. It reads what each read already wrote (`freshness.pressure`), so a vendor that
starts throttling shows the next day without searching logs. In the three days to 1 January 2027 Workday drew nearly all
of the 429s and Workable three, which is why there is no circuit breaker: `AdaptivePacer` already slows every board on a
vendor together.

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

## Product events (Dec 2026)

One event bus per side, so every destination sees the same names and nothing is counted twice.

**Browser** (`track()` / `identify()` in `scraper/src/app.js`):

| Destination | What it gets | When |
|---|---|---|
| PostHog | every event below, `$pageview`/`$pageleave`, `$web_vitals`, click autocapture, browser exceptions | always; cookieless (`sessionStorage`) until the visitor accepts the banner, replays only after |
| GA4 (through GTM's `dataLayer`) | the funnel events in `MIRROR_EVENTS`, primitives only, at most 24 parameters, strings cut to 100 characters; `user_id` = the Clerk id | only after consent (GTM is not loaded before) |
| Microsoft Clarity | the same events as `clarity("event")` recording markers; `clarity("identify")` with the Clerk id (Clarity hashes it in the browser) and `plan_tier`/`stage`/`onboarded` tags | only after consent (Clarity is not loaded before); identity is re-sent when consent arrives |
| Sentry | nothing from the browser: Sentry owns server errors, PostHog owns browser exceptions | - |

Throttled at the source so a double click, a re-render storm or a stuck button does not spend
free-tier quota: the same event with the same properties inside 1.5 s is dropped,
`TRACK_THROTTLE_MS` caps the noisy ones (`checkout_started` once per 30 s, BL-03), and a page view
sends at most 400 events. PostHog batches and sends on idle; GA4 and Clarity batch in their own
scripts; nothing waits on the network.

**Server** (`analytics.capture()` / `analytics.identify()` in `scraper/analytics.py`): no
consent gate (no cookie, nothing stored on the device), every event mirrored to Axiom as
`kind="event"` (identities as `kind="identify"`), and `feed_served`/`filter_applied` sent to
Axiom only (`ANALYTICS_AXIOM_ONLY`), because one per feed request is volume PostHog bills for.
Webhook events pass `insert_id` (the provider's delivery id) and the provider's own event time,
so a retried delivery is one event in PostHog, not two payments. Every SDK call uses keyword
arguments only: from 13 Oct to 15 Dec 2026 the positional `capture(event, distinct_id=...)`
raised on the pinned posthog 3.7.4 and every server event was silently lost
(`tests/test_analytics_sdk_contract.py` now binds the calls against the installed SDK, and a
failing call logs a WARNING once per error type instead of hiding at debug).

**Storage and retention.** Axiom's queue is bounded (`BUF_MAX` = 5,000 events; the oldest are
dropped and counted while Axiom is unreachable). `scraper.log` inside the worker rotates at
20 MB x 3; the cron logs in `~/ops/logs` rotate at 20 MB, newest four kept
(`ops/edge-node/bin/housekeeping.sh`); container stdout rotates through Docker's `json-file`
options in `deployment/docker-compose.yml`.

**Person properties.** Browser `identify()` sets (BL-04): `plan`, `plan_tier`, `onboarded`,
`stage`, `education`, `field_of_study`, `grad_year`, `exp_min`, `exp_max`, `categories_n`,
`top_category`, `countries`, `countries_n`, `cities_n`, `work_auth_n`, `employment_types`,
`routes`, `leadership_track`, `skills_n`, `ui_lang` - no college, no names, no free text. First
touch: `landing_utm_source`/`_medium`/`_campaign`/`_content`/`_term` (`register_once` plus
`$set_once`). Server sets from the webhooks: `billing`, `billing_interval`, `paid_at`,
`first_paid_at` (once), `cancelled_at`, `refunded_at`, `last_payment_failed_at`, `signup_at`,
`signup_method`, `email_kind` (`edu`/`personal`/`work`, never the address).

**Revenue.** The Dodo-to-event mapping is `scraper/billing_events.py` (pure, unit-tested in
`tests/test_billing_events.py`, which also drives the real webhook handler). `payment_succeeded` carries `revenue` (major units) and `currency`;
`refund_issued` and `dispute_lost` carry negative `revenue`. Point PostHog revenue analytics at
those three events with the `revenue` and `currency` properties.

### Event catalogue

Browsers reach PostHog through `POSTHOG_PROXY_HOST` when it is set (a PostHog managed reverse proxy on its own
subdomain, with a DNS-only CNAME; never the apex, which is the tunnel). The server always uses `POSTHOG_HOST`.

`tests/test_event_catalogue.py` fails when an event in the code is missing here, or an event
here no longer exists in the code.

| Event | Side | Fired when |
|---|---|---|
| `organization_member_synced` | server | daily names sync (`sync_posthog_people.py`) ties a member to their organisation group |
| `evidence_added` | server | a person added work evidence to their profile: `source` (`github`) |
| `resume_copy` | server | a résumé was added under the current privacy notice: `kept` (true when the nameless copy was stored, false when the scrubber refused); never any text |
| `gmail_connected` | server | a person connected Gmail to their tracker; no mail content is ever sent |
| `signed_in` | browser | first profile load of a browser session |
| `onboarding_step_viewed` | browser | an onboarding step is shown; carries the experiment variants for `resume-step` (BL-19) |
| `deadline_selected` | browser | "When do you want a job by?" answered (BL-17): `deadline` (`this_month`, `3_months`, `this_year`, `just_looking`) |
| `visa_status_selected` | browser | a US status is first picked on the work-authorisation step (BL-17): `country`, `status`, `clocked` (the status has an end date) |
| `clock_end_set` | browser | "When does your permission end?" answered (BL-17): `months_left`, `status` |
| `onboarding_step_advanced` | browser | the person moves past a step |
| `onboarding_completed` | browser | onboarding saved |
| `onboarding_abandoned` | browser | the wizard closed before the end |
| `feed_viewed` | browser | a feed renders for a new query (filters, search, view), with total, filters_n, sort, view (BL-07) |
| `empty_feed_shown` | browser | that feed was empty: `reason` = `no_match` or `free_locked` (BL-07) |
| `feed_scrolled` | browser | scroll depth through the list reaches 25/50/75/100%, once each per query (BL-07) |
| `job_opened` | browser | a role's detail opens, with its rank in the list (BL-07) |
| `todays_list_viewed` | browser | Today's list (up to five new exact matches from the last two days, above the feed in the cards, table and swipe views) is open on screen, once per local day: `n`, `days_seen` (distinct days this browser has seen it; the BL-15 success measure is a second day), `plan_tier` |
| `today_role_opened` | browser | a role in Today's list is opened: `job_id`, `rank` (BL-15) |
| `why_this_role_expanded` | browser | "More" on a why-this-role line opens the odds-proxy detail: `job_id`, `surface` (`today` or `detail`) (BL-15) |
| `filter_changed` | browser | a filter-pane control changes |
| `role_saved` | browser | a role is bookmarked |
| `role_shared` | browser | a role is shared |
| `apply_clicked` | browser | Apply was pressed or a card swiped up, and the employer's application page opened |
| `apply_tab` | browser | where that page opened: `outcome` (`front`: a new tab in front; `behind`: a new tab while ours stayed in front; `same_tab`: the browser refused a tab, as an iPhone does after a swipe, so this one went there), `surface` |
| `apply_asked` | browser | "Did you apply to X?" was shown on coming back from the employer's page: `job_id`, `minutes` since the click |
| `apply_confirmed` | browser | the person says they applied: `source` is `apply_return` (that question), `apply_prompt` (Saved tab) or `tracker_dropdown` (BL-13) |
| `apply_skipped` | browser | the person says they did not apply (BL-13) |
| `plan_viewed` | browser | the Weekly Hunt Plan at the top of the tracker is on screen, once per ISO week per browser: `week`, `steps`, `locked` (steps a free account does not see), `plan_tier` (BL-16) |
| `plan_step_done` | browser | a plan step is complete, once per step per week: `step` (`apply` when this week's applications reach the target, `confirm`, `follow_up`, `resume`), `week`, `plan_tier` (BL-16) |
| `apply_abandoned` | browser | the reason given in the "why not" dialog |
| `tracker_status_changed` | browser | any tracker status change made by the person |
| `paywall_shown` | browser | the plans sheet opens, with `trigger` (BL-03): `apply_limit` (the eleventh different role applied to in a day), `feed_gate`, `filter_gate`, `map`, `referral_contacts`, `company_alerts`, `api_button`, `api_card`, `api_trial`, `profile`, `tier_cta`, `account_menu` |
| `referral_redeemed` | browser | a code is applied from the profile, with `status` (accepted, invalid_code, self_referral, already_used, account_too_old) |
| `apply_blocked` | browser | a free account's Apply was stopped at the daily limit, with `surface`, `job_id`, `limit` |
| `paywall_dismissed` | browser | it closes without a checkout, with `trigger` and `open_s` (BL-03) |
| `survey_shown` | browser | a BL-20 question opens: `survey` (`exit` after "Maybe later" on the plans sheet, at most once a month per browser; `price`, the four Van Westendorp prices offered right after), `trigger` (what opened the plans sheet), `segment` (`in`, `us`, `other`) |
| `survey_dismissed` | browser | it closes unanswered: `survey`, `how` (`skip` or `empty`), `segment` (BL-20) |
| `survey_sent` | browser | an answer is sent: `survey`; for `exit` the `reason` (`price`, `not_yet`, `no_trust`, `could_not_pay`, `other`; the Other text is stored server-side only), for `price` how many of the four were `answered` (BL-20) |
| `fake_door_clicked` | browser | a fake-door tile on the tracker is pressed: `feature` (`sponsor_history` for the US, `introductions` for working people in India), `price_shown`, `currency`, `segment`. Shown after the first confirmed application, during the run `FAKE_DOOR_START` + `FAKE_DOOR_DAYS` (default 2027-01-11, 21 days), never to Ultimate, at most one tile a week (BL-20) |
| `pricing_opened` | browser | the landing pricing section scrolls into view (BL-03) |
| `interval_toggled` | browser | monthly/yearly switched on the landing table (BL-03) |
| `plan_selected` | browser | a plan's buy button is pressed, with `surface` and `trigger` (BL-03) |
| `checkout_started` | browser | the checkout request is sent; at most once per 30 s (BL-03) |
| `checkout_redirected` | browser | the browser is sent to Dodo (BL-03) |
| `checkout_error` | browser | checkout could not start, with `code` (BL-03) |
| `checkout_failed` | browser | the checkout request never reached our server (gateway error) |
| `checkout_returned` | browser | back from Dodo, `outcome` paid or failed, `away_s` (BL-03) |
| `landing_browse_jobs` | browser | a signed-out visitor takes the landing page's "Browse live jobs" door to /jobs instead of signing up (BL-05) |
| `checkout_auth_required` | browser | a signed-out visitor chose a plan; sign-up opens and the choice is kept for 30 minutes (BL-09) |
| `checkout_resumed` | browser | after signing up, checkout continues to the plan chosen while signed out, `wait_s` (BL-09) |
| `asks_breakdown_viewed` | browser | the "Meets N of M asks" breakdown was opened on a card (D2, #444), once per role per page view: `how` (`hover` or `tap`), `met`, `of`, `silent` and `job_id` |
| `apply_gate_shown` | browser | a signed-out visitor pressed Apply on the map and was asked to sign in first (D6, #448), with `surface` (`map`) and `company`. Kill switches: the PostHog flag `apply-signin-gate` in the app (on unless loaded and off) and `APPLY_SIGNIN_GATE=0` for the `/map` pages |
| `apply_gate_passed` | browser | that visitor signed in within 30 minutes and was offered the role again, with `wait_s`. Pass rate = passed / shown, per `via` |
| `alert_prompt_shown` | browser | an alert prompt is on screen, once per page load per `prompt`: `notifications_empty` (the empty Notifications tab), `telegram_off` (Telegram connected but switched off) (BL-14) |
| `return_visit` | browser | a visit on a later calendar day than this browser's last one, with `days_since` and `via` (the landing `utm_medium`: `email`, `telegram`, or `direct`) (BL-14) |
| `alert_created` | server | a person turns an alert on: `kind` `company` (followed a company, with `fields`), `company_alerts`, `telegram`, or a notification-pref category (`digest`, `role_alerts`, ...), with `channel` (BL-14, `notify_events.py`) |
| `email_sent` / `telegram_sent` | server | an alert or digest went out, with `topic` (`digest`, `role_alerts`, `company_alerts`) and `roles`; one per message (`insert_id`) (BL-14) |
| `email_opened` / `email_clicked` | server | Resend's `email.opened` / `email.clicked` webhook credited to the recipient through `email_deliveries.clerk_id`, with `topic` and, for clicks, `link_path` (never the signed query string). Needs open and click tracking switched on for the sending domain in Resend (BL-14) |
| `notification_clicked` | server | a role link from a digest or alert (email or Telegram) went through `/go/<id>`, with `topic`, `channel`, `surface`, `rank` (BL-14) |
| `plan_activated_seen` | browser | the page saw the new plan after a return, with `wait_s` |
| `resume_import` | browser | a résumé import finishes (`ok: true`, field names) or fails (`ok: false`, `status`, `kind`: gdoc, gdrive, dropbox, linkedin, other or file; never the link) |
| `resume_import_link_failed` | browser | a résumé link import failed (BL-06), with `status` and `kind`; never the link |
| `auth_opened` | browser | a button asked for sign-in or sign-up: `mode`, `section` (the part of the page the button sits in), `in_app` (in-app browser name, if any) |
| `$mcp_tool_call` | server | one hosted-connector tool call, in PostHog MCP Analytics' own shape: `$mcp_tool_name`, `$mcp_is_error`, `$mcp_error_type`, `$mcp_duration_ms`, client headers. No arguments or results |
| `$mcp_initialize` | server | an MCP client connecting: client name, version and protocol revision |
| `signin_failed` | browser | sign-in could not open (BL-08): `reason` is `clerk_not_loaded` (12 s without Clerk), `chunk_load` (a Clerk UI chunk failed three times) or `open_failed`, with `webview_app` |
| `referral_contacts_opened` | browser | an Ultimate user asked for referral contacts on a role (BL-12), with `job_id` |
| `referral_contacts_error` | browser | that request did not give contacts: `reason` is `upgrade_required`, `empty` or `failed`, with `status` and `job_id` |
| `visa_label_shown` | browser | the visa label on a role the person opened (BL-11), once per opened role: `label` (`stated`, `no_sponsorship`, `likely`) and `source` (`posting` for what the posting says, `prior` for the employer's sponsorship prior) |
| `language_changed` | browser | the interface language changes |
| `mcp_guide_copied` | browser | an MCP setup snippet is copied |
| `inapp_auth_notice` | browser | the "sign in from your browser" sheet in an in-app browser: `action` shown, open_browser, copy_link or continue (BL-08) |
| `auth_chunk_retry` | browser | a Clerk UI chunk failed to load during sign-in and was retried (BL-08) |
| `api_fetch_error` | browser | an API call failed in the browser |
| `api_latency_anomaly` | browser | an API call took far longer than usual |
| `map_view` | browser | the map opens (reel funnel) |
| `map_pin_open` | browser | a map pin opens |
| `map_filter` | browser | a map filter changes |
| `map_apply_click` | browser | Apply pressed from the map |
| `map_role_share` | browser | a role is shared from the map (a link back to the map) |
| `map_signin_click` | browser | sign-in pressed from the map; `from` says which button (bar, map, roles, filters, import) |
| `map_upgrade_click` | browser | upgrade pressed from the map |
| `workspace_action` | browser | a B2B workspace tab was opened or an action used: `tab` and `action` (`open`, `export`), never a company, ticker or filter value |
| `index_chart_used` | browser | the /index chart is zoomed, panned or hovered (once per action) |
| `user_signed_up` | server | Clerk `user.created`, with `signup_method` and `email_kind` |
| `user_deleted` | server | Clerk `user.deleted` |
| `apply_recorded` | server | an apply click recorded server-side |
| `survey_recorded` | server | a BL-20 answer stored in `user_surveys` (`survey`, `reason`, `segment`); answers are first-party and do not wait on consent |
| `waitlist_joined` | server | a fake-door waitlist entry stored in `feature_waitlist`, with the `price_shown` and `currency` that account saw (BL-20) |
| `application_status_updated` | server | a tracker status written |
| `upgrade_attempted` | server | a checkout request reached the server |
| `payment_succeeded` | server | Dodo `payment.succeeded`, `revenue` + `currency` (BL-02) |
| `payment_failed` | server | Dodo `payment.failed` / `subscription.failed` / `subscription.on_hold` (BL-02) |
| `subscription_started` | server | Dodo `subscription.active` (BL-02) |
| `subscription_renewed` | server | Dodo `subscription.renewed` (BL-02) |
| `subscription_cancelled` | server | Dodo `subscription.cancelled` / `expired`, with `reason` (BL-02) |
| `refund_issued` | server | Dodo `refund.succeeded`, negative `revenue` (BL-02) |
| `dispute_lost` | server | Dodo `dispute.lost` / `accepted`, negative `revenue` (BL-02) |
| `plan_changed` | server | the tier actually changed after a Dodo event |
| `support_ticket_created` | server | a support ticket opened |
| `support_ticket_replied` | server | staff replied to a ticket |
| `admin_user_action` | server | staff acted on an account |
| `scrape_run_completed` | server | a scrape run finished |
| `blog_view` | server | a /blogs request, cookieless, with agent type and referrer source |
| `campus_demo_viewed` | server | a /campus request (the campus pilot demo, BL-22), cookieless like `blog_view`, with agent type, referrer source and `utm_source` |
| `brief_viewed` | server | a /brief/<kind>/<slug> request (a shareable VC or placement brief, briefs.py), cookieless like `blog_view`, with agent type and referrer source |
| `pilot_requested` | server | "Start a 15-day pilot" on /campus stored a new request (a repeat within a day is not counted): `request_id`, `students`, `batch`, `degree`, `branch`, `utm_source`. Never the name, college, phone or email, which stay in `campus_pilot_requests` |
| `invite_link_created` | server | An admin created a campus pilot cohort and its invite link (`POST /api/admin/campus/cohorts`): `institution_id` (the cohort id). Never the institution's name |
| `dashboard_viewed` | server | a campus pilot batch report was opened: `institution_id` |
| `weekly_report_sent` | server | the weekly campus report email went out: `institution_id` |
| `seat_joined` | server | A signed-in student claimed a seat from a campus invite link (`POST /api/campus/join`): `institution_id`. Repeats by the same student update the seat and are captured again |
| `layout_shift` | browser | one layout jump of 0.1 or more without input, at most three a page: `value`, `at_ms`, `moved` (selectors with y/height before and after), `scrolled` |
| `reel_hero_shown` | browser | a reel, story, DM or bio visitor (`utm_medium` reel/story/dm/bio or a reel `utm_source`) saw the map-first landing hero instead of the product video (D3, #445): `place`, `utm_source`, `utm_content` |
| `landing_intent_applied` | browser | the first feed after sign-up opened on what the visitor's link asked for (D3): `applied` and `missed` (the intent keys the profile's feed could and could not honour), `keys`, `utm_source`, `utm_content` |
| `landing_intent_cleared` | browser | "Show my whole feed" on the intent banner |
| `hub_view` | server | a job hub page request, cookieless |
| `hub_alert_requested` | server | someone pressed "Email me new roles" on a `/jobs` page (never with the address): `hub_path`, `hub_type`, `outcome` (sent, already, just_asked, too_many_pages, day_full, suppressed) |
| `hub_alert_confirmed` | server | they opened the confirmation link: `hub_path` |
| `hub_alert_sent` | server | a weekly email from that page: `hub_path`, `roles` (how many were new), `via` (brevo, resend) |
| `activation_email_sent` | server | a come-back letter: `letter` (tracker, limit, profile, first_apply, new, dormant, weekly), `nudge` (how many of that letter they have had), `roles`, `plan`, `via` (brevo, resend). A click on a role in it is `notification_clicked` with `category` `come_back` |
| `hub_cta_clicked` | browser | a sign-up or "See Pro plans" link on a `/jobs` hub: `cta` (`free`, `plans`), `placement` (`top`, `middle`, `end`, `sticky` = the phone bar, `after_role` = under a role just opened), `hub_type`, `hub_path`, `open_roles` |
| `hub_role_clicked` | browser | a role on a `/jobs` hub opened on the employer's site: `hub_type`, `hub_path`, `open_roles` |
| `feed_served` | server (Axiom only) | one per feed request |
| `filter_applied` | server (Axiom only) | one per filter-pane request |

## Database time per request and query plans (db_timing.py, 2026-12-15)

- **Every request** carries `Server-Timing: total;dur=…, db;dur=…;desc="N queries"` (and `score;dur=…` on an `/api/jobs` answer that was
  ranked for this request rather than repeated from the last minute). The pool is
  built with `db_timing.TimedConnection`, so every cursor is measured, including explicit
  `RealDictCursor` ones. Browser devtools show it in the network panel's Timing tab. CI's perf
  suite fails a warm request that runs more than 6 statements or spends more than 150 ms in the
  database.
- **Slow statements** (over `DB_SLOW_MS`, default 500) are logged as `slow query <ms> on <route>:
  <shape>`, with literals replaced by `?`, so no personal data is logged. Axiom receives them with
  every other log line. A request that runs more than `DB_MANY_QUERIES` (default 25) statements is
  logged as `N queries … in one request`, the shape of a query per row.
- **CI query plans:** the integration and browser jobs set `QUERY_CAPTURE`, so every
  `dashboard.py` the suites start writes each distinct statement once, with its route.
  `tests/check_query_plans.py` then EXPLAINs every statement a request ran, with sequential scans
  switched off. A Seq Scan that survives on a table that grows (`LARGE`) means no index can serve
  it. That query is fine against CI's few rows and slow against production's millions, so the job
  fails. Background builders (the feed index, warmers) may scan; requests may not. Accepted
  exceptions are listed in `tests/query_plan_known.json`, each with a reason. First run fixes:
  - indexes on `LOWER(users.referral_code)`, `users.referred_by_code`,
    `referral_rewards.referral_code` and `reported_roles.reporter_clerk_id`
  - `/api/user/notification-prefs` went from 30 statements to 4
  - `/api/org/hiring-intel` aggregates now count live postings only (they used to count every row
    ever scraped), with a 15-minute cache

### Person properties added 2026-12-16 (BL-01, BL-04)

- `first_touch_utm_source`, `first_touch_utm_content`, `first_touch_referrer` (host only),
  `first_touch_webview_app` (`none` outside an in-app browser) and `landing_path`: set once, in the
  browser, from the URL the visit landed on.
- `apply_count` and `first_apply_at`: set server-side when an Apply click records a new application
  (`/api/user/applications`), so they count across devices.
- `plan_source`: `self_serve` on a Dodo payment in money, `coins` on one paid with referral coins
  (`billing_events.py`); `comp` for paid accounts with no subscription, and `is_internal`, are written by
  `scripts/audits/reconcile_payers.py --push`, which also prints the one payer number (external,
  self-serve). Internal accounts are listed in `INTERNAL_EMAILS` / `INTERNAL_EMAIL_DOMAINS`.
- `payment_succeeded` now also carries `coupon` and `source: webhook`.

### BL-17 and BL-19 (2026-12-16)

- `job_deadline`, `us_work_status` (the US statuses held, comma-separated), `permission_end` (`YYYY-MM`) and
  `permission_months_left`: set server-side on every onboarding save (`onboarding_person_props` in
  `dashboard.py`), stored in `user_preferences.job_deadline` / `permission_end`. Neither filters the feed.
  `job_deadline` also rides the browser's person properties.
- Experiments (BL-19) are PostHog multivariate flags, bucketed by PostHog's hash of the distinct id. The
  exposure points are `paywall_shown` (flags `paywall-copy`, `yearly-plan`) and `onboarding_step_viewed`
  (flag `resume-step`), listed in `EXPERIMENT_FLAGS` in `src/app.js`. Reading a flag sends PostHog's
  `$feature_flag_called`; the event carries `$feature/<flag>` and, with one flag, `variant`. A flag that
  does not exist adds nothing, so a new experiment is: create the flag in PostHog, branch on
  `posthog.getFeatureFlag(<flag>)` where the copy changes, and add the flag to `EXPERIMENT_FLAGS`.

## The B2B workspace: what a customer watches stays out

A fund's watchlist is close to its book, so the workspace (`#intelScreen`) is treated differently
from the rest of the app.

- **PostHog.** `wsClean` in `src/app.js` runs last in `before_send`. While the workspace is open it
  drops automatic events (clicks, rage and dead clicks, heatmaps, snapshots) and quoted names in
  exceptions; in every event, open or not, it cuts `#intel/<tab>?...` back to the tab and removes
  `entity`/`ticker` parameters. `get_current_url` does the same where the library reads the address
  itself, because the first URL of a visit also travels with feature-flag requests, which skip
  `before_send`. Session replay is stopped in the workspace even with consent; the root carries
  `ph-no-capture` as a second lock.
- **Clarity** is not loaded in the workspace and is stopped when someone enters it.
- **Sentry and Axiom.** `telemetry.redact_watchlist` keeps the endpoint and harmless parameters
  (`days`, `dim`, `group`, ...) of an `/api/intel` or `/v1/intel` URL and drops the rest.
- What we still count: `workspace_action`, by tab and action.

`tests/test_intel_privacy_e2e.py` opens a comparison and a watchlist against a stub analytics host
and fails if any request names a test ticker. Run it against the real library after a PostHog
upgrade: `POSTHOG_ARRAY_JS=array.js python tests/test_intel_privacy_e2e.py`.
