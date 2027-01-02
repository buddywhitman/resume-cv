> Part of scraper/ architecture. Index: [CLAUDE.md](../CLAUDE.md) · pipeline overview: [docs/ARCHITECTURE.md](ARCHITECTURE.md).

# Dashboard (`dashboard.py` + `dashboard_template.html`)
- `dashboard.py` is a single-file `http.server.BaseHTTPRequestHandler` app (`DashboardHandler`), no web
  framework - but it's now purely the REST API + template server. Routes are dispatched by string-matching
  `self.path` inside `do_GET`/`do_POST` (grep `elif path ==` to find endpoints, e.g. `/api/jobs`,
  `/api/stats/live`, `/api/user/profile`, `/api/user/onboarding`, `/admin`).
- The frontend (vanilla JS/HTML/CSS, no build step) lives entirely in `dashboard_template.html` - a single
  ~90KB file covering the marketing landing page, the guided onboarding wizard, the main app shell (feed/saved/
  referrals/feedback/profile), and the B2B org hiring-intel shell, toggled via `display:none/block` on their
  `#view-*` containers. `dashboard.py` reads it off disk (cached in-process for 60s) rather than embedding HTML
  strings - edit the template file directly for UI changes, not `dashboard.py`.
- Auth is Clerk; profile data (status, college, branch, CGPA, YOE range, skills, fields, cities, pay range) is
  persisted server-side in Postgres `user_preferences` via `/api/user/onboarding` and `/api/user/profile`, not
  `localStorage` - sessions are meant to carry across devices. (`localStorage` is still used client-side for
  incidental UI state like saved-job ids and filter panel open/closed, not as the source of truth for profile.)
- In-memory sliding-window rate limiter (`security_engine.py`): 120 req/min public endpoints, 15 req/min
  sensitive ones (auth, admin, feedback voting). It still backstops static/template requests, but `/api/*`
  is governed by the risk gate below, which sets the budget per caller instead.
- **`risk_engine.py` scores every `/api/*` request for abuse and sets that caller's limits** (ADR 023). It
  replaces `security_engine.enforce_device_session_limit`, a max-2-devices rule that **permanently suspended
  the account on a third device** - and that *had never been called from anywhere*, so it had never once run.
  It would have been wrong if it had: its fingerprint hashed the full User-Agent, so a Chrome auto-update
  burned a device slot and a one-line header change evaded it entirely, while the actual threat (one account,
  one device, 9,000 req/hr) never tripped it because behaviour wasn't a signal.
  - `DashboardHandler.risk_gate()` is the choke point, called at the top of `do_GET`/`do_POST`. Signals sum
    to 0-100 across five tiers - allow / monitor / verify / restrict / block - and the tier sets
    `requests_per_min` plus export/bulk access. **`RESTRICT` deliberately keeps the feed readable** (20/min):
    a suspected account that turns out to be a real user must not lose the product while a human looks.
  - **Two invariants have tests and must survive any weight change.** (1) *No single signal reaches BLOCK* -
    every weight is < 85, so a block always needs independent corroboration; `test_no_single_signal_can_block`
    asserts this over the whole `W` table, which is what keeps a travelling user or an office NAT out of the
    ban list. (2) *Nothing is permanent without a human* - deny-registry entries carry an expiry, and only an
    admin passing `days=0` can make one permanent; automated scoring cannot.
  - **The gate fails open**: any exception scores nothing and the request proceeds. A bug in abuse detection
    must never take the product down. Localhost is exempt, same as the flat limiter, or the E2E suites
    throttle themselves.
  - `stable_device_id()` hashes only platform/GPU/cores/memory/screen - things that survive a browser
    update. Volatile parts (UA, timezone, language, canvas) are stored separately and compared with
    `device_similarity()`. Don't fold a volatile component back into the stable hash; that's the exact bug
    the old fingerprint had.
  - ASN/datacentre detection is **reverse DNS, not a paid feed** - hosting providers name their PTR records
    after themselves (`ec2-….compute.amazonaws.com`). Resolved on a background thread and cached, because a
    cold resolver can take seconds and this sits on every request.
  - Set **`RISK_HASH_SALT`** in the deployment `.env`. Deny-registry identifiers are salted hashes (no raw
    email/IP/card token is stored); changing the salt later invalidates every existing entry.
  - Payment signals (`card_country`, `distinct_cards`, `chargeback_count`,
    `card_seen_on_banned_account`) are scored but **nothing populates them yet** - Clerk Billing would have to
    surface BIN and dispute data first. They contribute nothing until then; that's known, not an oversight.
  - Callers: `POST /api/security/device` (browser posts fingerprint components, server derives the id),
    `POST /api/security/signup-check` (pre-signup, bypassable) with the `user.created` webhook branch as the
    non-bypassable backstop, and `GET /api/admin/risk` / `POST /api/admin/risk-action` backing the review
    queue in the `/admin` portal.
- **Clerk runs on the production instance.** The page and the server both use
  `clerk.guaqai.me` (`pk_live_…`, derived from that host; see `dashboard.py`). Google and Apple
  sign-in stay off until their OAuth apps are approved. Local development must set
  `CLERK_PUBLISHABLE_KEY` and `CLERK_FRONTEND_API` to its own dev instance. The defaults never
  point at a dev instance (`tests/test_production_defaults.py` enforces that).
  - **The dev instance's own config was the direct cause of a real, reported signup bug.**
    `auth_email.verification_strategies` had both `email_code` and `email_link` enabled
    together, `auth_username.required_for_sign_up` was `true`, and `user_model.last_name.
    required` was `true` - none of `username`/`lastName` are read anywhere in this codebase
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
    `sign_in_strategies` (keep `email_code` alone - no cross-tab problem, since the code is
    entered in the same tab/session that requested it), set `auth_username.
    required_for_sign_up = false`, and set `user_model.last_name.required = false` (kept
    `enabled` for anyone who wants to add it, just not gating signup). Re-run `clerk config
    pull` after applying to confirm, and re-test the exact reported sequence (fill the
    modal, receive the code, verify, land on the feed) before considering this closed -
    this analysis was not accompanied by a live re-test of the *applied* fix.
- **Auth is real, not just cosmetic** (see ADR 008 for the full writeup - this used to have no server-side
  verification at all). `DashboardHandler.resolve_clerk_id(claimed_id)` is the gate every identity-sensitive
  route (`/api/jobs`, `/api/user/profile`, `/api/user/onboarding`) calls: a valid
  `Authorization: Bearer <clerk session token>` (verified via `security_engine.verify_clerk_session_token` -
  Clerk's public JWKS, RS256, no secret key needed) always wins; without one, a claimed identity other than
  the anonymous `dev_admin` is refused unless `ENABLE_DEV_BYPASS` is on. **`ENABLE_DEV_BYPASS` now defaults to
  `false`** (it used to default to `true`, silently granting `is_pro=True` to every user in any deployment
  that never explicitly set it - set it explicitly in local `.env`/CI, never in a real deployment). The
  frontend's `authFetch()` helper in `dashboard_template.html` attaches `Clerk.session.getToken()` to every
  call to those routes.
- `/admin`, `GET /api/admin/users`, and `POST /api/admin/manage-user` require HTTP Basic Auth
  (`DashboardHandler.require_admin_auth()`) against `ADMIN_EMAIL`/`ADMIN_PASSWORD` - previously wide open to
  anyone who found the URL. No hardcoded password fallback: an unset `ADMIN_PASSWORD` generates and logs a
  random one per process start instead of reusing a committed default. `/api/dev/bypass-pro` (grants `is_pro`
  to any clerk_id, no verification at all) 404s unless `ENABLE_DEV_BYPASS` is on.
- **`POST /api/webhooks/clerk`** (see ADR 009) is the only thing that syncs Clerk Billing upgrades/downgrades
  into Postgres `users.is_pro`/`plan_tier` - without it, checking out in Clerk has zero effect on the platform.
  Gated by `security_engine.verify_clerk_webhook()`, a stdlib (no `svix` package) HMAC-SHA256 implementation of
  Svix's signature scheme, checked against `CLERK_WEBHOOK_SIGNING_SECRET`. `dashboard.py.parse_body_json()`
  stashes the exact raw request bytes on `self._raw_body` for this route, since Svix signs those bytes
  verbatim - a re-serialized `json.dumps(json.loads(...))` body would fail verification. Register the endpoint
  in Clerk Dashboard → Webhooks (subscribed to `subscription.created/updated/active`,
  `subscriptionItem.canceled`) and set `CLERK_WEBHOOK_SIGNING_SECRET` in the deployment `.env` - neither step
  can be done from this repo. Org (B2B) seats/tiers now live in `organizations.py`'s `organizations`/
  `organization_members` tables, but this webhook doesn't touch them - B2B has no self-serve checkout
  (`dodo_payments.py` defines no org-tier product), so a subscription event naming one never arrives. Orgs are
  provisioned by hand via `/api/admin/orgs` (`create`/`seats`/`tier`, admin-auth gated) until B2B billing ships.
- **Two separate B2B surfaces exist, at different maturity.** `/api/org/hiring-intel` (`view-org`'s basic KPI
  cards, shown on a real Clerk organisation switch) is the simpler one - see ADR 007/008 (007's
  `/api/admin/competitors`/`/api/admin/tech-investments` were never actually built under those paths; this
  single endpoint is the real implementation). `/api/intel/{overview,company,vendors,technologies}`
  (`signals.py`/`market_panel.py`/`vendors.py`) is the fuller analyst workspace - market structure, per-company
  drill-down, ATS/vendor share, a daily point-in-time panel for real time series - reached via
  `window.enterIntel()`, gated server-side on `platform_role` (`member`/`analyst`/`admin`, resolved in
  `resolve_clerk_id`-style fashion, never trusted from the client) rather than on an org context. `analyst`
  seats are the ones `/api/admin/orgs` `seats` provisions. `?e2e_bypass=1&view=intel` reaches it without a real
  Clerk organisation, which is what let `tests/test_intel_workspace_e2e.py` exist at all. The market panel's
  time series only has history from the day `market_panel.write_daily_snapshot()` started running at the end
  of every full production scrape - a fresh deployment reads "no snapshots yet" honestly until that accrues.
- **The cross-user "who applied here and what happened" aggregation (interview questions/outcomes pooled
  across applicants, Glassdoor/Levels.fyi-style) does not exist.** `user_job_applications` (dashboard.py) is
  the private, per-user application tracker (status pipeline + remarks) that a future aggregation would read
  from - nothing currently reads it across users, and building that (moderation, anonymisation, abuse
  resistance) is a distinct, unscoped feature, not a B2B-intel gap.
- Card-tile and header-wordmark markup both used to share a `.logo` CSS class with conflicting rules (a
  46×46px fixed-size tile rule clobbered the header wordmark). The job-card avatar tile is `.co-tile`; `.logo`
  is the header wordmark only (`.emp-box` = the stylized "E" mark, `.emp-text` = "mployed"). Keep that split -
  reintroducing a shared class here silently wrecks the header again.
- **The app's real filter sidebar's id is `appFilters`** (`<aside class="pane filters" id="appFilters">`).
  There's a *second*, unrelated `id="filters"` on a landing-page marketing section further up the file - a
  past `renderFilters()` wrote into `$("filters")` instead of `$("appFilters")`, so the entire Type/Work
  mode/Field/City/Source/Match/Posted-within/eligible-only filter panel silently rendered into a hidden
  `display:none` landing-page element instead of the visible app sidebar. The sidebar rendered as a
  permanent 0×0 box and **no filter has ever actually been usable in production**. If the sidebar ever goes
  visually blank/zero-size again, check for an id collision like this one before anything else - it's an
  easy one to reintroduce by accident (e.g. copy-pasting a `group(...)` block near the landing page).
- **CSS cascade order matters here in a way that already caused a real bug twice.** The `@media (max-width:
  900px){.filters{position:static;...}}` override used to sit *above* the base `.filters{position:sticky;...}`
  rule in the file - same selector specificity, so source order decides, and the base rule (coming later)
  always won regardless of viewport width. The filters sidebar stayed permanently `position:sticky` and
  visually overlaid the job list on mobile. Fixed by moving all three `.shell`/`.filters`/`.detail`
  `@media` overrides to *after* their base rules (see the comment block above them in the CSS). If you add a
  new responsive override for an existing base rule, it must go after that base rule in the file, not before.
- **Specificity is the other half of that, and it has now bitten the same element twice.** `.btn.wide` is
  (0,2,0); a bare `.filters-toggle-btn` is (0,1,0). Source order never enters into it and **media queries add
  no specificity**, so `.filters-toggle-btn{display:none}` lost at *every* width and the mobile-only Filters
  control rendered as a full-width bar across the desktop layout for as long as it has existed. The identical
  trap had already been found on the same element for `width` and is documented in a comment a few lines
  away - the `display` rule was just missed. Any rule targeting a `.btn`-classed element must carry the same
  classes the `.btn` rule does (`.btn.wide.filters-toggle-btn{...}`), and both the hidden and shown halves
  must be written at matching weight so one cannot drift. `tests/test_feed_counts_and_age.py` pins both.
- **In dark mode the offset shadow has to be far quieter than its light-mode twin.** It was cream at `.85`
  alpha behind ~44 shadowed elements, on a theme whose borders are *also* cream, so every card carried a
  bright outline and a bright block behind it. A light mark on a dark ground advances much harder than a dark
  mark on a light one, so the same geometry that reads as depth in light mode reads as glare - which is what
  "even night mode is very overstimulating" was describing. Same offsets, `.22` alpha.
- **The company avatar tile palette (`COMPANY_COLORS`) is deliberately not restricted to the brand palette.**
  Those colours are employer identity, not product chrome; the "mustard and pink" complaint was about the
  product's own surfaces, and `--pink`/`--yellow` are retired from those (see the token block).
- Mobile/tablet nav is a real hamburger menu now (`#navHamburger` toggles `#tabs.open`, ≤900px - widened from
  700px because `.tabs`'s own `flex-wrap` let tab buttons wrap onto a second line at tablet widths while
  `.nav` kept a fixed height, spilling the wrapped row out below the header border), and the filters sidebar
  is collapsed by default on mobile/tablet behind `#filtersToggleBtn` (≤900px, same breakpoint) instead of
  always being expanded and pushing the list far down the page. The Clerk org-switcher/user-button divs are
  DOM children of `#tabs` (not siblings after `.searchwrap`) so they collapse into the hamburger for free. The
  org-switcher itself only mounts when `Clerk.user.organizationMemberships.length > 0` - mounting it
  unconditionally gave every individual user a second, redundant profile-picture button; users without an org
  can still create one from the `UserButton`'s "Manage account" modal (Clerk adds an Organizations section
  there automatically once Organizations are enabled). The upgrade sheet (`#shPay`) mounts Clerk's own
  `PricingTable` (`Clerk.mountPricingTable`) instead of a hardcoded price card + a button that opened the
  generic account-settings modal - picking a plan opens Clerk's checkout drawer directly.
- `?e2e_bypass=1` (checked first thing in the `window.addEventListener('load', ...)` handler) skips Clerk
  entirely and shows the app shell under the `dev_admin` identity - same fallback identity `/api/jobs` and
  friends already default to for any unauthenticated caller, so this doesn't widen what's actually reachable,
  it just makes the already-open app shell visible without a real Clerk session. Exists purely so Playwright
  can reach the authenticated UI (`tests/test_full_ui_e2e.py`, `tests/test_ui_filters_e2e.py`) - real Clerk
  sign-in isn't automatable without seeded test credentials. Don't remove it without replacing the E2E
  coverage that depends on it.
- **Two paid features were fully built server-side and had no UI at all** (ADR 013), while the upgrade sheet
  sold both. `/api/job/<id>/referral-contacts` (+ `referral_finder.py`) is now wired into the job detail pane
  behind a "Find referral contacts" button, loaded on demand. Telegram alerts got the route they never had
  (`POST /api/user/telegram`, + `telegram` in the `/api/user/profile` response) and a control in the Profile
  screen. When adding a server capability here, check it has a caller - the route/UI diff (`path ==` in
  dashboard.py vs `fetch(` in the template) is cheap to re-run.
- User-facing counts must come from `/api/stats/live`, not be hardcoded. "92,000+ open positions" sat in three
  places in the template while the index held ~42k; the `.live-jobcount` spans are populated from the real
  `total_jobs` now. Same principle as the fabricated per-job metadata that was already removed. **The daily
  rate and the target count were hardcoded too** and are now `.live-dailycount` / `.live-targetcount`, driven
  from `scraped_24h` / `total_targets`. The rate claim is the one a visitor can least verify and we can least
  defend, so it comes from the endpoint or it does not get made.
  Each count must mean what its label says (fixed 2026-12-08, YC review): `total_targets` is employer boards
  (`target_id`, aggregators excluded) with a live posting, not distinct company names (21k names vs ~13.9k
  boards); `scraped_24h` is live postings re-read in 24 h (`last_seen_at`), not rows inserted in 24 h
  (`scraped_at` is set once, so that was "new", labelled "checked"); `fresh_jobs` keeps the new-in-24h count.
  The template formats them in the page's language (`currentLang()`, re-run by `applyLang`), never a fixed
  locale, and every "N positions across M career pages" line (`.live-stats`) stays hidden until both numbers
  arrive: static pages reuse the landing footer and never fetch, so a placeholder there read as a live count.
  MCP instructions/tool descriptions (`guaq_mcp.py`) carry no board count: directories cache them.
- **`jobs.posted_at` is TEXT, not a timestamp, and holds four different formats** - ISO date, ISO datetime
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
  found for this role" - for the exact capability the upgrade sheet sells on the same screen. And the
  Telegram test returned `True` with no bot token configured, so the UI said "test sent" and nothing was.
  Check the paywall branch *before* the empty branch, and keep "not configured" distinct from "failed".
- **`TELEGRAM_BOT_TOKEN` has to be in `deployment/docker-compose.yml`'s environment block.** It was not, so
  the token was always empty inside the container however the host `.env` was written - the feature had never
  worked in any deployment. Same allowlist trap as POSTHOG_KEY and SENTRY_DSN.
- **Each app screen has a real URL** (`/feed`, `/saved`, `/referrals`, `/feedback`, `/profile`), pushed by
  `go()` and served by `APP_SCREEN_PATHS` in `dashboard.py`. Three parts have to hold together and each fails
  differently: no pushState and Back leaves the site; no server route and a reload 404s (worse than the
  original bug, because it breaks a URL we invited the user to keep); no path read on load and every deep
  link opens the feed. `popstate` must use `replace`, not `push`, or Back traps the user in a loop.
  `tests/test_routing_e2e.py` runs its plain-HTTP and browser checks against separate server processes on
  purpose - sharing one made the HTTP checks hang after Chromium had driven the same process.
- **A client-side default that filters must be checked against what the field it filters on can actually
  contain, every time that field's meaning changes.** `FRESHMAX` (the default value of the "Posted within"
  slider) was 336 hours (14 days) and had been harmless for as long as `mins` was `scraped_at`-based -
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
  wizard's "kinds" step was replaced by "employment_types" - so every account onboarded since then saved a
  profile with `kinds: []`, and every real user has one.** Two consequences, in two different files, from
  one dead key: `suitability_scorer.score_job_match`'s seniority-matching block (`KIND_ROLE_MAP`, explicitly
  documented as weighted to dominate the TF-IDF term "on purpose", built to stop an internship-seeker being
  shown senior roles) silently stopped firing for anyone, because `wanted_roles` was always empty; and
  `dashboard.build_scored_jobs`'s SQL row-budget pushdown (the fix for "a user whose only preference was
  Internship spent their whole 1500-row window on senior/mid postings") stopped narrowing anything for the
  same reason. Both read `EMPLOYMENT_TYPE_ROLE_MAP` now, a second table mapping `taxonomy.EMPLOYMENT_TYPES`'
  richer vocabulary (`trainee`, `campus_hire`, `new_grad_program`, ...) onto the same `role_type` values, unioned
  with whatever `kinds` still holds so neither UI's write can shadow the other. Reported live: a student with
  Business never selected among their categories saw a Business "Transport Executive" role scoring 91% -
  partly the dead-`kinds` bug (no seniority signal being applied at all to break the tie), and partly the
  FRESHMAX bug above narrowing the visible pool down to almost nothing, so whatever survived looked highly
  ranked by default. `tests/test_kind_preference_scoring.py`'s new `TestEmploymentTypesReachTheSameScoring`
  pins both the scorer and the SQL-pushdown half so a third onboarding rewrite can't repeat this silently.
- **`education/school_teaching` was a flat leaf while `healthcare/physician` (13 specialties) and
  `legal/counsel` (5 practice areas) were already nested** - the same specialty-axis pattern this taxonomy
  already uses elsewhere, just never applied to teaching. Added six curriculum-board children (IB, IGCSE/
  Cambridge, CBSE, ICSE, American/AP, State board), each written as *plain literal phrases* for
  `_KW_INDEX`/`_phrase_hits` - this file's keyword strings are never regex, whatever they look like, and a
  short acronym that is genuinely ambiguous elsewhere in English ("IB" as investment banking, "AP" as
  accounts payable) must stay glued to a word that only occurs in a curriculum context rather than being
  matched bare. `PYP`/`MYP` (IB's own programme names) and `CBSE`/`ICSE` are safe as bare tokens; `IB`, `AP`,
  `DP` and `ISC` are not. A title that interposes the subject between the board and "teacher" ("IB Hindi
  Teacher") can still resolve to the parent rather than the specific board when the title also independently
  matches two of the parent's own keywords (e.g. "homeroom" and "teacher" both firing) - accepted as within
  the same tolerance `category_affinity` already designs for everywhere else (a parent match still surfaces
  the row, just ranked below an exact one), not chased further. Also added 7 real international-school
  employer targets (GEMS, Cognita, Inspired Education, Dwight, UWC, Nord Anglia, GIIS) - teaching had *zero*
  dedicated sources before this (the closest existing entry was an ed-tech company tagged for its own
  software engineering hiring, not teacher hiring), so the taxonomy had nothing to classify. `finance` was
  checked for the same asymmetry and does not have it - it already has 13 second-level categories, more than
  legal's 4, so no changes were made there.
- **Work authorisation is the one onboarding answer that seeds a feed filter.** Everything else the wizard
  collects is a preference and only affects ranking - copying preferences into hard filters is what once hid
  roles people were eligible for over a single mis-tagged field. Authorisation is a legal fact the user
  stated explicitly, and leaving the chip on "Anywhere" showed a tester roles in a country he had no way to
  work in. It stays visible, one click from "Anywhere", defaults only when a country was named, and
  "Where I can work" keeps remote and unspecified-location roles.
- **When it is not known whether someone has onboarded, ask.** A failed `/api/user/profile` lookup used to
  render the feed and stop, silently skipping the wizard - and right after sign-up is exactly when that
  lookup is most likely to fail. Showing the wizard twice costs a click on Skip; skipping it leaves a user
  with no profile and an unranked feed.
- **Skills come from `taxonomy.SKILL_GROUPS`, not from arrays in the template.** They were four hardcoded
  software lists, so a mechanical engineer was offered twelve programming languages and nothing that
  described them. 13 disciplines, 167 skills, with the groups matching the user's chosen categories opened
  first via `SKILL_GROUP_FOR_CATEGORY`. Keep the labels in step with `suitability_scorer.SKILL_DICTIONARY` -
  a skill offered here that the scorer cannot match contributes nothing to a score.
- **A `Cascade` shows the children of every selected parent, not just the open one.** `this.open` is a single
  path, so picking Design and then Engineering left Design's specialities unreachable without navigating
  back - a tester reported exactly that. The narrow-down block below the columns is grouped per parent, and
  the chosen-so-far chips carry a heading, without which they read as a stray coloured box.
- **A `Cascade` root node that exists only to navigate must set `nav: true`, or it becomes a selectable
  "skill".** Caught by screenshotting the skills cascade before shipping it: the area node ("Programming
  languages") rendered with its own checkbox and, unmarked, one click would have written the area's own name
  into the user's skill list as a false answer. `nav: true` is the same flag the location cascade's continent
  nodes already use - it still opens the children, it just skips the toggle-into-`selected` half of a click.
- **Skills come from `taxonomy.SKILL_AREAS` (25 areas, ~380 skills), a two-level tree walked by the same
  `Cascade` component as categories/work-auth/location** - not a wall of chip-row groups. `SKILL_GROUPS` (13
  areas, 167 skills, flat chips) covered the shape of the problem but not its size: HR, teaching, government,
  every trade and half of media had nowhere to live in it. A cascade is what makes covering all 16 top-level
  categories tractable without the step outscrolling the roles it describes. `SKILL_AREA_FOR_CATEGORY` opens
  the branch matching the user's chosen category (longest-prefix-first, mirrored on the client in
  `skillAreaForCategories`) - nothing matching leaves the cascade collapsed rather than guessing.
- **Onboarding cards are sorted by how often real users actually pick them**, most-picked first, stable-sorted
  so an all-zero cold start changes nothing. One table (`onboarding_option_clicks`, step+option_key+clicks,
  upserted via `POST /api/onboarding/click`, read via `GET /api/onboarding/popularity`) backs every flat list
  and every cascade level in the wizard. `trackOnboardingClick` is gated on the wizard actually being open
  (`#obWrap.on`), not on `state.ob` existing - `state.ob` is always a plain object whether the wizard is open
  or not, and filter-panel clicks share the same `data-multi`/`data-pick` event delegation with different key
  names. A deselect is never tracked as a pick, or popularity would understate exactly the options people keep.
- **Work authorisation now defaults to "Where I can work", not "Anywhere" - but only once a country is
  named.** A tester was shown roles in a country he had no way to work in, because `state.f.auth` stayed on
  its "Anywhere" default even after he'd just finished telling onboarding where he's authorised. Everything
  else the wizard collects stays a preference (ranking-only, per ADR - copying preferences into hard filters
  is the mistake that once hid roles people were eligible for); work authorisation is a legal fact the user
  stated explicitly, which is why it alone gets a default filter value. `defaultAuthMode()` checks
  `authCountries().length` before switching it, so a user who skipped that step still sees everything.
- **Telegram's "Manage alerts" panel has to preserve the chat ID across an enable/disable toggle.** The old
  single chat-ID-field contract read "no chat_id in this request" as "clear it", so disabling alerts also
  forgot who to message - turning them back on demanded a fresh @userinfobot round trip. `POST
  /api/user/telegram` now distinguishes "chat_id omitted" (preserve what's stored) from "chat_id sent empty"
  (an explicit `disconnect: true`), and the response echoes the resolved chat_id so a toggle-only request can
  still render the connected status without a second round trip. The instruction text also had to grow a
  second step: Telegram refuses to message a chat that has never pressed Start on the bot, which
  @userinfobot's own instructions don't mention.
- Two routes exist in `dashboard.py` whose business logic already lived, fully written and imported, in
  `security_engine.py` but were never wired to an HTTP path: `GET /api/pricing/ppp` (→
  `verify_ppp_eligibility`) and `GET /api/admin/users` / `POST /api/admin/manage-user` (→
  `admin_manage_user`) - the latter backs the `/admin` portal's user table, which 404'd on every load before
  this. `/api/pricing/ppp` still has no real GeoIP lookup wired up (accepts `country`/`timezone`/`language`
  query params from the client, defaults to India) - that's the next real gap there, not a route to add.
- `/api/jobs`'s expensive step (`build_scored_jobs()` - TF-IDF scoring every active job against the caller's
  résumé/prefs) is cached in `RESPONSE_CACHE` for 20s, keyed on `(clerk_id, SHA-256 of resume_text, user_prefs)` (a digest, so the cache and the
  feed engine's LRU never hold the résumé itself), and
  skipped entirely for text-search requests (search narrows the underlying SQL row set, so it isn't safe to
  serve from a cache keyed only on user/résumé/prefs). Domain/role-type/location filtering and sorting still
  run fresh on every request against the cached-or-fresh scored list - those are cheap, no need to cache them.
  `RESPONSE_CACHE` is a bounded LRU (`RESPONSE_CACHE_MAX`); it was an unbounded dict keyed per user, which
  is a slow OOM on a public launch. Both sorts interleave companies within a tie band (score for "match",
  hour-of-discovery for "fresh") so one tenant's batch scrape cannot fill page one.

## Public numbers (2026-12-07)

Every headline count a visitor or an AI host reads comes from `scraper/public_numbers.py`. Before
this, the blog hub said "460k+ live jobs", the MCP server and every plugin listing "about 5,000
employers", the marquee "4,962+ career pages" and the landing markup "42,000+" / "4,000+", all
true once and none dated.

- **Live set**: `public_numbers.build(cur)`, served as `numbers` in `/api/stats/live` (cached
  15 minutes, never a fallback number on a failed read). The landing caption, footer, stat
  tiles, eyebrow and marquee read it, and stay hidden until it reports a positive figure.
  - `live_postings`: active rows.
  - `employers`: distinct employer names among them.
  - `boards_live`: targets whose last successful read is within 7 days.
  - `ats_families`: distinct scrape methods among those.
  - `countries`: distinct codes in `location_scopes`.
  - `checked_24h`: active rows confirmed on their board (`COALESCE(last_seen_at, scraped_at)`) in 24 hours.
  - `as_of`.
- **Dated set**: `public_numbers.SNAPSHOT`, for copy that cannot query: the b2b `FACTS` headline
  counts, the connector page, the blog hub, `guaq_mcp.py` (stdlib-only, so a literal pinned
  by test) and `plugins/scripts/build.py`. Each sentence is built with `boards_phrase()`, which
  rounds down and carries the month, so a reader can tell a dated figure from a live one.
  Refresh SNAPSHOT from `build()` when the copy is re-cut, then `python plugins/scripts/build.py write`.
- **Locale**: numbers format in the chosen UI language, or the browser's locale on English.
  They were hard-coded `'en-IN'`, so a French visitor read "6,82,152".
- **Guard**: `tests/test_public_numbers.py` greps the template's visible text and script strings,
  the blog hub, the connector page, the MCP text and every plugin listing for an undated count.

## Sign-in before Apply (D6, #448, 2026-12-16)

Signed-out visitors can browse the map and the `/jobs` and `/map` pages freely; the in-app
feed already needs an account. The one place a signed-out visitor could open an employer's
application was a map role's Apply link, and that now asks them to sign in (free) first:
`jobmap.js` remembers the role in `sessionStorage` (`guaq.pendingApply`), sends them to sign
in, and after sign-in the app offers it again with one tap (`resumePendingApply`; never an
automatic tab, which pop-up blockers stop). Kill switches: the PostHog flag
`apply-signin-gate` in the app (on unless loaded and off) and `APPLY_SIGNIN_GATE=0` for the
`/map` pages. The decision's rule: move the gate to Save and alerts if fewer than half pass
(`apply_gate_passed` / `apply_gate_shown`) over at least 400 gate views, per traffic source.

## `/jobs` hub rendering under crawler load (2026-12-16)

About 5,200 `/jobs/...` hubs get ~18,000 hits a day, mostly crawlers. A hub is read from the
database only when no saved copy exists: the last render of every hub is kept in memory (400)
and gzipped on disk (`scraper/.cache/hubs/`, survives restarts), and an expired one is served
while one background thread re-renders it. At most `HUB_COLD_RENDERS` (2) hubs read the
database at once, each query under `HUB_STATEMENT_TIMEOUT_MS` (15 s). A visitor to a hub with
no saved copy waits up to `HUB_COLD_WAIT_S` (6 s) for a slot, then gets a 503 with
`Retry-After: 120` and a page that reloads itself. Why: on 2026-12-14 hub renders ran up to
189 s, and a burst of them held enough connections that `/api/jobs` took 10 s and the Axiom
p95 monitor fired. A person's feed must never queue behind a crawler.

## Public-page SEO rules (Bing Webmaster guidelines, 2026-10-13)

Every public page (landing, `/docs`, `/connectors`, `/support`, legal pages, `/blogs*`,
`/jobs*`, `/map*`, `/demo*`) must keep: exactly one `<h1>` (the app views share the landing
document, so their headings are `<h2>`); a `<title>` of 60 characters or fewer, built with
`job_hubs.fit_title` (most specific candidate that fits, " | Employed" only when there is
room); a meta description of 25-160 characters (`job_hubs.fit_description` for generated
pages, `seo_description` for blog posts); a self canonical; no horizontal scroll at 390px
(site pages share the blog's phone header rules). Sitemap `lastmod` only where the date is
real (blog posts, hubs, watch pages), never a deploy timestamp. Videos are indexed only on
watch pages: `/demo` and `/demo/assistant` (`WATCH_PAGES`, `VideoObject` JSON-LD, video
sitemap entries); the landing hero stays a muted loop. Microsoft Clarity (project
zy20d3rnq1) rides in `_GTM_HEAD` and the template head. Check with
`python scripts/audits/seo_audit.py` (prod) or `--base http://127.0.0.1:<port> --all` (local);
it exits 1 on any finding.

## Employer pages: `/jobs/at/<employer>` (job_hubs.py, 2026-12-20)

"<Employer> jobs" is the commonest job search there is, and the answer is the employer's own
board, which is what the index holds. Every employer with a live direct
role gets a page in the `/jobs` family: open roles, roles opened and closed on its board in
the last 7 days (`company_flow`: first seen / `closed_at`, docs/liveness.md), where and in what
it hires (place chips link to the `/jobs/<place>` hub), stated visa sponsorship, the newest 50
roles linked to the employer's own application page, an FAQ built from those numbers, and
links to the biggest other employers. Same cache, template, sitemap and IndexNow as the other
hubs; the slug is `slugify(company)` and when two spellings share one the bigger board keeps
it. The sign-up link carries `company=<name>` (D3 intent, `links.intent_query`), so the first
feed opens on that employer. `/jobs` lists the 60 biggest employers. Tests:
`tests/test_employer_hubs.py`.

## Visa sponsorship by field: `/jobs/visa-sponsorship/<place>/<field>` (job_hubs.py, 2026-12-20)

A person who needs a visa searches by field and country ("data science jobs with visa
sponsorship in Germany"), not for every sponsored role in a country. Each place x field with
one live direct role that states sponsorship in the posting
(`visa_supported IS TRUE`, never the inferred prior) gets a page, kind `vfield`. The counts come
from the same `INDEX_SQL` pass as the other hubs (`index["vcell"]`), so the index costs no extra
query. Links run both ways: the country visa page and the field page (`/jobs/<place>/<field>`)
link down to it; it links up to both, to the place's other sponsored fields and to the same
field's sponsored roles in other places. The sign-up link carries `visa=1` with the place and
field. Tests: `tests/test_visa_field_hubs.py`.

## The no-onboarding page: `/now` (instant_feed.py, 2026-12-24)

For reel, story, DM and Instagram traffic, which arrives on a phone inside an app's browser.
**Nobody is redirected yet**: the page is reachable only at `/now`. With `NOW_REDIRECT=1`,
`/` answers 302 to `/now` for a signed-out visitor with a reel/DM UTM, an instagram.com
referrer or the Instagram user agent (`instant_feed.wants_now`; `?full=1`, `?ref=`, `?view=`,
`?plans=` or any other UTM keeps the home page).

- Country and city come from Cloudflare's visitor-location headers. Early-career roles by
  default, one-tap field chips, no form, no sign-in: Apply goes through `/go/<id>?s=instant`.
- **Never fewer than ten roles** while the index has them: city, then the rest of the country,
  then remote, then other fields, more experience and finally elsewhere, each under a heading
  that says so. At most three roles per employer; aggregator re-posts are left out.
- `noindex` (it differs by visitor). Rows are cached ten minutes per place and field.

## Ops console pipelines (ops_crm.py, 2026-12-24)

The `#pipelines` view holds the team's sales, marketing, fundraising, grants and partnership
rows (`ops_leads`): stage, next action and date, owner, source link. Rows due today or overdue
are counted on each pipeline. CSV import is all or nothing; export neutralises spreadsheet
formulas. A tracking-link form there builds campaign links with `links.build`. Admin only; JSON
writes only. **Rows live in Postgres and never in this repository.** A demo builder with
document upload is not built.

## Public job maps: `/map` (map_hubs.py, 2026-12-08)

The visual, shareable twin of the `/jobs` hubs, made for links that travel (reels, DMs,
chats): `/map`, `/map/<country>`, `/map/<country>/<city>`, `/map/<country>/<field>`,
`/map/<country>/<city>/<field>`, `/map/visa-sponsorship/<country>`,
`/map/entry-level/<country>`. Each page is a server-rendered SVG (dotted land from
`geo.land()`, a dot per city sized by sqrt(roles), labels drawn greedily so none overlap)
plus a crawlable city/country list, the top employers, related maps, a link to its `/jobs`
twin (the listing layer, so the two sets never duplicate each other's content) and a CTA to
`/feed?view=map` (the feed honours `?view=` and remembers it).

**What search engines index (owner, 2026-12-29): every page, however small.** A page is served while its place, field
or employer has one live role (`job_hubs.HUB_MIN`), and is put in the sitemap and IndexNow from five
(`HUB_LIST_MIN`). With none today it sends the visitor to its parent with a 302 (`resolve` returns a `redirect`), so an
address Google knows never becomes a 404 because a few postings closed; an address that means nothing is still a 404.
The second sitemap file, `/sitemap-more.xml`, takes what does not fit in the first (`SITEMAP_MAX`).

What happened: impressions fell about 95% on 2026-12-20 and indexed pages from about 13,000 to 3,800 by the 22nd, with no
release in between, no manual action and the pages answering normally. The map pages said how many roles a place had,
listed none of them, and repeated one country's city list on every page. From 24 to 29 December the small pages also carried
`noindex` and `robots.txt` closed `/map/*/*/*`, which kept them out; both are gone. A map page now lists its own roles
(`page_data`, from the live feed index), says who is hiring, answers questions from its own numbers, names its nearest
cities, and with fewer than `THIN` roles adds roles within `NEAR_KM`. Zeros are left out of sentences, never announced.

- **Placement is `geo.job_place`, the feed map's own rule:** a role is on the map only when
  its location names a city resolving to one country that agrees with its stored scope.
  Remote, several-city and unplaceable roles stay off, and each country page says how many.
- **One aggregate, no SQL per page:** `INDEX_SQL` groups live direct rows by (location,
  scope, root field, company) through a named cursor, rebuilt every 6 hours off the request
  path (stale-while-refresh, like `job_hubs`). Pages and images are cached per build.
- **Cities** are merged by point and named by what postings most often call them; every
  other spelling 301s to that name (`/map/india/bengaluru` -> `/map/india/bangalore`).
  A map exists from one role (above).
  Fields are depth-1 only.
- **Share image:** `/og/map/<path>.png`, 1200x630, drawn with the standard library (zlib +
  struct, no Pillow: the image needs no rebuild), set as `og:image` with
  `twitter:card=summary_large_image`. No text in the image; the card prints `og:title`.
- **Discovery:** every page is in `/sitemap.xml` with its real lastmod and goes to IndexNow
  once a day from production only (`job_hubs._indexnow_enabled`); the shared footer links
  `/map` under Platform ("Job map", 16 languages).
- **Land:** `data/land_mask.json`, Natural Earth 1:50m coastlines (public domain) rasterised
  offline by `scripts/maintenance/build_land_mask.py` at 2 and 0.5 degrees. Frames up to
  120 degrees wide (`FINE_MAX_W`: countries, cities) draw the 0.5-degree grid clipped to the
  frame, a few KB of path; the world map draws the 2-degree grid. Rings are unwrapped across
  the antimeridian and Antarctica is closed through the pole; a cell holding a coastline
  vertex counts as land, so city-states are not lost between cell centres. The share image
  uses the same runs. `/api/map/land` serves the 2-degree grid; `geo.land(fine=True)` is
  the other.
- **Known limits:** creator/reel attribution rides on UTM parameters on the shared link (`utm_source=instagram&utm_campaign=<reel>&utm_content=<creator>`),
  which PostHog and GTM already read; the canonical tag strips them for search.

### The interactive map (`/map` pages and the feed's Map view)

`scraper/jobmap.js` is one map used by both: MapLibre GL (cdnjs, pinned 4.7.1) drawing OpenStreetMap vector tiles from OpenFreeMap (`tiles.openfreemap.org`, free, no key), so countries, states, counties, cities and areas are named at every zoom. Our pins sit on top as DOM markers: MapLibre's built-in clustering merges overlapping pins into count bubbles that split recursively as you zoom. The viewer's browser fetches tiles directly, so OpenFreeMap sees their IP (a sub-processor entry in docs/compliance). Attribution is shown by the style. Employers sharing a city point are spread on a small spiral so they separate at high zoom; named offices use their real points. Geolocation needs `Permissions-Policy: geolocation=(self)`.

- `map_pins.py` builds, off the request path every 6 hours (warmed at startup), one pin per city and, per city, one pin per employer. `/api/map/pins` is identical for everyone (gzip, ETag, `s-maxage=3600`, stale-while-revalidate a day), so a viral link costs the database nothing. `/api/map/place?k=` is one city's employer pins, fetched only when the viewer zooms in (z >= 6.5) and cached the same way. `/api/map/jobs` lists the roles behind a pin and is the only per-visitor call.
- Limits: logged-out visitors see 3 roles per pin then "Find roles for you"; free accounts see up to 15 distinct roles across pins (`FREE_TIER_ROWS`), then the upgrade modal; Pro and Ultimate page through everything. The limits are applied in `/api/map/jobs`, never in the pins.
- A role naming several places (`;` or `|` separated) is pinned in each. Named offices (`company_offices`, bulk-loaded with `scripts/maintenance/import_offices.py`) split one employer's campuses into separate pins when a posting's location text contains the office label.
- **Filters.** `parse_filters` takes closed lists; `EXTRA` (field, seniority, type, visa, first seen, skill) needs an account. Every pin carries
  its roles split by facet inside the city's compressed entry, so `/api/map/place?k=..&field=data` recounts the employers with no query, and an
  employer with no match has no pin. Skills are on no facet: `_skill_cities` reads the feed's in-memory index and places rows by the same rules as
  `build` (compared with a database build over 400 cities: identical). The skills offered are the ones in the person's profile.
- **A click finds the nearest pin** (`nearest_pin`). A pin without a street address is drawn beside its city's point, and the map reports rounded
  points; comparing them exactly opened an empty list (Nov to Dec 2026).
- **Real buildings, not the city centre.** Offices come from two places: the `company_offices` table and `scraper/data/offices_osm.json`, built by `scripts/maintenance/fetch_osm_city_offices.py`. That script makes one Overpass request per city for every named office, office/industrial building, works and industrial site. It matches each one to the employers the map has in that city: name, operator or brand starting with the employer's name or its stem, followed by a word break. Shops, couriers and showrooms are dropped. It needs no database: the employers come from `/api/map/place`. Run it off the edge node; it resumes per city. Data (c) OpenStreetMap contributors, ODbL.
- **Which pin a role goes to** (`map_pins.build`), best evidence first:
  1. the office whose label the location text names;
  2. the employer's offices within 6 km of a district the text names (`data/localities.json`);
  3. every office the employer has within 40 km of the city point. We cannot tell which team sits in which building, so each building shows all of the employer's roles in the city;
  4. the named district, else the city point.
  A pin shared this way carries `of` (how many offices share it) and `w` (`n / of`). The map's clusters add `w`, so a role is counted once however many buildings show it, and the city total counts it once.
- An office more than 40 km from the city point is never used for that city: a Hyderabad campus never receives a Bengaluru posting.
- `/map/<country>/<city>` pages open the interactive map centred on the city; the root page asks the browser for the visitor's location (remembered if declined). The CTA goes to `/feed?view=map`, which stores the Map view, so someone who signs up from the map lands on it after onboarding.

## Account, organisation and secret modules

| Module | What it does |
|---|---|
| `account_deletion.py` | Deletes a signed-in account and tombstones the row, so a returning sign-in does not revive old data. |
| `clerk_oauth.py` | Reads the signed-in user's own profile from the social provider they signed in with, server-side, with the token Clerk holds. |
| `clerk_orgs.py` | Clerk Organizations through the Backend API. Clerk owns membership and invites; `organizations` and `organization_members` mirror it for access checks. |
| `secret_box.py` | Encrypts secrets that must be read back (for example a user's Telegram bot token) with the `SECRETS_ENC_KEY` Fernet key. |
| `campus_report.py` | The campus pilot's cohort report and weekly email: aggregates only, small cells suppressed. |
| `mem0_store.py` | Agent memory (mem0) in its own `mem0` schema on the edge Postgres, with local embeddings; configured by `MEM0_DATABASE_URL`. |

**Open tabs and releases.** A tab left open keeps the old app script. When it comes back into
view it asks `/api/build` for the script name now served: after 30 minutes away it reloads, else
the next screen change is a full page load (`checkBuild` in `src/app.js`).

## Identity and write rules (pre-v1 security pass)

**Ops console sign-in (`/admin`).** Either the admin email and password, or an Employed
account whose verified role is `admin`: the sign-in page loads Clerk, and `POST
/admin/clerk-login` exchanges the Bearer session for the same `adm_session` cookie (2026-12-24;
before this the page ignored an existing Clerk session and always asked for the password).
- **A request-supplied email is never identity.** `platform_role`, account merges and org-seat binding all
  read `users.verified_email` (from Clerk webhooks, else the Clerk Backend API via `verified_email_for`).
  Previously setting your profile email to the admin's address made you admin, and merge-by-email let
  anyone absorb another account.
- Synthetic identities (`dev_admin`, `_anonymous`) never read or write a user row. Every user-data write
  route calls `refuse_anonymous_write` first → 401 `{"code": "auth_required"}`; the template's `authFetch`
  turns that into a "sign in again" toast instead of a silent no-op.
- Org seats bind by email only while `clerk_id IS NULL` - a bound seat cannot be re-claimed.
- `user.deleted` runs `erase_user_data` (savepoint per table, `_ERASE_BY_CLERK_ID`/`_ERASE_BY_USER_ID`);
  add new per-user tables there.
- 5xx bodies are generic plus a `ref` that is also in the log line. `get_client_ip` trusts
  `CF-Connecting-IP`/`X-Forwarded-For` only from a Cloudflare, loopback or private-network peer (the compose network). Admin login and Basic
  auth lock an IP after 5 failures / 15 min.
- `/healthz` is 200 only when `SELECT 1` succeeds (503 otherwise) - CI's post-deploy smoke test and
  rollback key off it.
`GET /admin/login` redirects to `/admin`, because the form posts to that address and a refresh after a refused password
asks for it. Each view opens on the panel named in `LEADS` (the page's script); the others start closed, and Refresh
keeps every panel as it was left.

## Profile-driven eligibility (`dashboard.py`)
Every axis the onboarding collects gets **both** a SQL pushdown and a scorer term. `fields`
once had a scorer bonus and no pushdown for months, which is how a preference becomes
something nothing acts on.
- `categories` push down as a path prefix; `work_auth` gates roles outside the user's
  authorised countries on an explicit sponsorship statement; new-grad postings are hidden
  from students more than `NEW_GRAD_HORIZON_MONTHS` (18) from graduating.
- The scorer ranks exact category > generic parent > sibling, own graduation cohort >
  generic early-career, and named city > same country elsewhere. Matching city and country
  at the same weight collapses the "parent country still visible, ranked lower" requirement.
- **Eligibility excludes; preferences and chips rank.** Only a stated requirement the person
  fails removes a role; every preference orders the feed (`feed_rank_sql`), and the feed pages
  through the whole eligible set. See ARCHITECTURE.md §8.1.
- **The free tier is enforced by not sending the rows** (`FREE_TIER_ROWS`, at least 15). It
  used to ship every row and hide the tail with `list.slice(0, 8)` in the browser, which
  put the paid product one devtools Network tab away. `tier_allows()` is the single gate;
  the referral finder is Ultimate-only and its endpoint previously checked nothing at all.
- **Feed freshness & role count guarantee**: `posted_within` (hours) is pushed down to `/api/jobs`
  query parameter and filtered before slicing the free-tier cap (`FREE_TIER_ROWS = 15`). A fallback
  ensures users receive at least 15 roles whenever candidate roles exist in the index. The filter slider
  triggers debounced `scheduleFilterRefetch()` on commit.
- **API keys & usage quotas**: Consumer tiers provide 500 calls/day on Pro and 2,000 calls/day on
  Ultimate (matching credits configured in Dodo Payments), while org/enterprise tiers have unlimited access.
  Usage is tracked in `api_usage` and resets at 00:00 UTC. The profile tab displays a daily API usage
  meter with visual progress and reset notices.
- **Company alerts & nested fields**: `tracked_companies` supports per-company `fields TEXT[]`
  filtering (`Software`, `Data & AI`, `Design`, `Hardware`, `Product`, `Operations`). New alerts from
  tracked employers only trigger if the role matches the selected fields.
- **Responsive navigation & Dark mode styling**:
  - In mobile viewports, the dark mode toggle moves into the collapsible hamburger menu next to the
    language selector to prevent header row wrapping.
    - Dark mode contrast is softened with 1.5px borders and `rgba(255, 249, 236, 0.30)` line tokens,
      removing harsh stark-white 3D bevels.
  - Feed card badges and facts flow inside a unified flex row container to prevent wrapping overflow.
  - Referral rewards display strictly INR (₹99) for Indian visitors and USD ($1) for international visitors.



## The feed and the filter pane (issue #129, Oct 2026)

**Model.** The profile is the permanent answer; the filter pane narrows it for one visit.

- **Eligibility excludes, nothing else does**: a stated degree above the person's, stated years or level above their range, entry level only while studying, work-authorisation routes, sources they turned off, and the search box. Everything else they can apply to is in the feed.
- **Exact matches = every profile section AND-ed**: field, place, level + hours, work mode, company type, pay, posted within. A chip replaces the profile's answer for **its own section only**, so chips narrow and every untouched section keeps the profile's answer. Unanswered sections use defaults: full time AND permanent for anyone past study (`feed_index.FT_AND_PERMANENT`), no hours constraint while studying, paid roles (unless they asked for volunteer work), the countries they may work in when they named no place. Signed out (nothing answered): no exact line.
- **Level + hours**: internships, OR (the other picked levels AND the hours). Once a Level chip is picked only those levels count; saved hours never re-admit other levels (the first loosening draft lost internships for students who saved Internship + Full time).
- **Field**: profile picks plus the family of a leaf pick; a focus area ranks above its speciality. **Place**: any named city or country, or a remote role open to them; a city ranks above the rest of its country; a city inside a picked country replaces it (and the reverse), like the field tree.
- **Best match favours fresh roles**: inside a group, rank is match points minus a posting-age penalty (`_RECENCY_DAYS`/`_RECENCY_PTS` in `feed_index.py`: 0 within 3 days, up to -48 past 120), then newest first. The card's match percentage loses up to 22 points too (`suitability_scorer.age_penalty`), still capped 5-98; age never adds points, and a role still live at the source ages all the same. Age is the employer's posting date, else our first sighting. Until Dec 2026 the age tie-break was clipped to one constant, so a feed's top stayed the same for weeks; `tests/test_feed_recency.py` pins it.
- **Under the card, closest first**: band 1 (off by one filter, their other picks, related fields, nearby places) then band 2 (unrelated fields, far places), where rows using the person's skills (tags or a title word) come first. Each card carries `why` (`feed_index.WHY`). The browser draws the similar-jobs card at row `exact_total` and a "Further out" divider at the band step. Header: "Y of X jobs"; pane footer: "Y exact matches (was N) · X you can apply to".
- **Chips are not saved**: a reload starts from the profile; the old `guaq.filters` localStorage blob is removed. Picking every option of a section clears it with a dismissible banner (the same as the profile). Routes offer only the profile's routes; with no work authorisation the group is an overlay to add it, and with only "where I can already work" an overlay "Want to work abroad?" runs the location question then (if needed) the routes question (`state.ob.chain`). Location with nothing answered is an overlay to the location question.

**The same index answers every repeated count: `live_query.py`.** Public headline numbers, `/jobs` pages, city and country options and `/v1/jobs`, `/v1/jobs/count` and `/v1/companies` filter the snapshot in memory and read only the rows they show, by primary key. SQL stays as the fallback (index not built, or a filter it does not hold: `target_id`, `active=false`, `grad_year`, `seniority`, `campus`). On 24 Dec 2026 these scans were most of ~20,000 s of database time a day, and /v1/jobs ran at a p95 of 80 s. `tests/test_live_query_parity.py` compares both paths on Postgres: a new filter or page kind goes in both, or it must return None there.

**No public page or link walks the jobs table for a visitor (1 Jan 2027).** `tests/test_pages_answer_from_memory_e2e.py` opens every public page, the `/jobs` and `/map` pages of its own roles and the feed's filters three times: first, again, and with `utm_` tags. A repeat or tagged visit to a page may run no query at all; a first visit to a place may read its listed roles by id only; and no statement that ran for a visitor may read `jobs` without an id or an employer. Add a new public page to `PAGES` there. How each answer is kept:

- `/map/*` and `/jobs/*`: counts and the choice of roles from `live_query.py`, the listed rows from `_LISTED` (`job_hubs.ListedRows`, 30,000 roles for six hours). Only an employer's page asks Postgres, for the roles it closed this week. Places are looked up by checksum (`feed_index._Vocab.find`): walking 350,000 location strings was three quarters of a map page (65 ms to 5 ms on a million roles; crawlers open 200,000 map pages a day).
- `/api/stats/live`, `/api/landing/sample`, `/api/taxonomy`: `_KEPT_PUBLIC`, always answered from memory and renewed behind the reply. The dated figures of `/intel/*` and `llms.txt` (`refresh_b2b_facts_soon`) and the `/campus` market block (`_intel_soon`; the page asks again after 6 s) work the same way.
- The lists behind `/jobs`, `/map` and the pins (`_page_lists`) are written to `.cache/lists` when they are made and read at the next start: 0.02 s instead of 28 s of walks over 810,000 roles. They are served at any age up to three days and renewed behind the pages after six hours; the file name carries a checksum of the code that made them. Not kept with `ENABLE_DEV_BYPASS` (tests) unless `PAGE_LISTS_DIR` is set.
- `/now`, `/api/companies/search` and the engagement and source chips: `live_query.place_rows`, `companies_like`, `employment_counts`, `source_counts`.
- `/go/<id>`: one read by id, and at most 0.9 s for the employer's own site (docs/liveness.md).


**Engine: `feed_index.py`, not SQL per click.** Every active job lives in numpy columns in the dashboard process (~540k rows, ~150 MB peak in build): `LiveIndex` builds it with COPY + pyarrow (5 s on a full core, almost no dashboard CPU), adds new rows and drops closed ones (`FEED_INDEX_DELTA_S`), and takes over the full build the worker makes after each scrape (`build_index.py`, see docs/database.md, "The index is built once"). Each full build is written to `scraper/.cache/feed_index.pkl` (`FEED_INDEX_SNAPSHOT`), and a restart serves that copy at once, then applies a delta, instead of leaving the feed on the SQL fallback for the 5-10 minutes a full build takes on the edge (see "Restarts and the snapshot" below). `Engine.run` computes eligibility, exact set, loosening order, `why` and facet counts in ~50-200 ms; Postgres is read once per page for the cards, by primary key (`_card`, shared with the SQL path). Measured on a prod snapshot: eligible sets identical row for row to `build_scored_jobs` for 18 persona/route/source/search cases (`scripts/audits/feed_index_parity.py`); 2.2 s SQL vs ~0.1 s index per request, search 9 s vs 0.04 s; a chip click in the browser updates in ~0.35 s including the 150 ms debounce. The SQL feed stays as the fallback (index not built yet, `?engine=sql`, `?exact=1`). The older one-value filters (`?work_mode=remote`, `domain`, `role_type`, `location_scope`, `visa`, from saved links) are strict matches the index answers too (`STRICT_COLUMNS`): until 2027-01-01 each one scanned the whole table for 7 to 12 s.

- **One employer does not fill the screen** (2027-01-02): among rows equally close to the profile (same tier, band and closeness), each employer's rows come `FEED_EMPLOYER_RUN` at a time (default 3; 0 turns it off): every employer's first three, then every employer's next three (`feed_index._spread_employers`). Rows never leave their closeness group and an employer's own rows keep their order. PersonaBench: one employer held 4.8 of a feed's top 20 on average, 3.9 after, with nDCG and Leak@50 unchanged. Only the "Best match" order; "Newest" and "Lucky" are untouched.
- Gotcha: `visa_likelihood` is a REAL; Postgres compares it to the 0.45 threshold in double precision, so rows stored at exactly 0.45 fail the sponsored route. The index compares in float64 to match.
- Gotcha: `wireRanges` paints once on setup and reports it as a committed change. Refetching on that sent a duplicate feed request after every chip click (prod logs, Oct 2026); refetch only when the value changed.
- Gotcha: `.feed-nudge` once used undefined `--card`/`--border`, giving black text on a fixed dark fill in light mode. Use theme variables only.
- Analytics: `filter_changed` (PostHog, browser: group, value, on, exact_before, exact_after, engine_ms, client_ms) and `feed_served` (server: chips, exact_total, engine, engine_ms, duration_ms).
- **OR within a section, AND across sections.** Two fields in a profile mean "either field", three countries mean "any of them"; it is the sections that must all hold (a role in one of your fields AND one of your places AND at one of your levels). A chip narrows its section to a subset of the profile's options, never adds one.

### Who can realistically be considered (Oct 2026)
Eligibility is pragmatic, not only the stated degree level:
- **Level:** anyone past study with a year or more of experience never sees internships (keyed on `still_studying`, not `stage == "professional"`). Anyone still studying never sees a title stating seniority (`SENIOR_TITLE_SQL` / `feed_index.SENIOR_TITLE_RE`: senior, sr, principal, director, VP, chief, "head of", lead (not "lead gen"), staff + an engineering-ladder noun (not "Staff Nurse")), whatever `role_type` the row carries.
- **Field of study** (`feed_index.STRICT_GATES`, `SOFT_GATES`): strict fields (physician, nursing, pharma, biotech, veterinary, counsel/litigation) need the matching study field; soft fields (engineering, data/AI, IB/markets/finance, accounting, tax) need it OR proof of work (two of the person's skills in the posting, or one at a startup); everything else (design, media, sales, ops, people, hospitality, IT support...) is open to all. A gate applies only when the row's requirement is real (`education_field` inferred, or a stated education level), never to a field the person picked, and not when the profile has no field of study. Off in the SQL-parity audit (`field_gates=False`). `gated` in the response and `feed_served` counts what was held back.

### Job-board re-posts yield to the employer's own posting (D1, #443, 2026-12-22)

`FeedIndex.agg_twin_mask` marks aggregator rows (LinkedIn, Unstop, ...) that we also hold from the
employer's own board, and `eligibility` drops them, so a re-post can never outrank or duplicate the
employer's page. A twin is the same employer and title after normalising (`_norm_company` drops
legal suffixes and punctuation; `_norm_title` drops brackets, requisition ids and long numbers),
in the same location scope, or any scope when the re-post states none. A re-post with no direct
twin stays, labelled "via a job board" (`via_board`): it is how employers we cannot read directly
(India's graduate employers) reach the feed. Only employers that have re-posts are examined; the
normalised text is memoised on the shared vocabularies, so a refresh only normalises new values.
`sync_alive` clears the cached mask, so when the employer's own posting closes, the re-post comes
back. Public numbers were already direct-only (`LIVE_DIRECT`). Tests:
`tests/test_feed_aggregator_twins.py`.

### Search
- `/api/search/suggest?q=`: titles, employers, fields, cities and what an abbreviation stands for ("blr" -> Bengaluru, "bpo" -> customer support), ranked by live-role counts, prefix matches doubled (`feed_index.suggest`). The box debounces the server search to 350 ms (Enter runs it at once) and shows suggestions after 120 ms, with keyboard navigation.
- Misspellings: `correct_query` replaces a word seen in fewer than 20 live roles (and not the start of a common word, a skill, company, city or synonym) with the closest common title word by rapidfuzz ratio (>= 80), and a rare real word with a 100x more common neighbour ("analist" -> "analyst"). The response carries `search_corrected`; the feed says "Showing results for ...".
- `feed_search.SYNONYMS` holds regional and colloquial spellings (BPO, telecaller, walk-in, WFO, fresher terms, city codes like BLR/GGN/BOM). No third-party search service is needed at this size: the index answers in tens of milliseconds; Typesense already runs on the edge if typo-tolerant full-text over descriptions is ever wanted.
- Common title words are pre-warmed after every full build; search tables are extended (not rebuilt) by each delta.

### Caching
- Index snapshots and their caches (feed_index.py): full build every 2 h (COPY + pyarrow; 400-650 s on the edge in December 2026 with ~770k rows and a busy Postgres, 90-100 s when the host is quiet), delta every 60 s (new rows per row, active ids via COPY + pyarrow, ~1-2 s). A delta carries over every lookup table whose vocabulary did not grow (`_vlens`, `_TABLE_VOCAB`), the city store (`_cities`, outside the byte budget), the search columns (`_pa`, extended) and sparse text tables (extended), and the suggestion vocabulary (`_sv`); row-dependent tables are rebuilt by `dashboard._warm_rows` before the delta goes live. The full-build warm-up (`_warm_feed_index`) builds pyarrow columns, every live city, every category, the 200 commonest title words, the 25 busiest countries, the employer index, and runs one throwaway feed + search so no user pays first-use costs.
- Restarts and the snapshot (2026-12-10). Each deploy restarts the dashboard. Before the snapshot, the index was then missing for 400-650 s, every feed request went to the SQL feed, and with 3 build slots (`FEED_BUILD_CONCURRENCY`) and 45 s of waiting (`FEED_BUILD_WAIT_S`) /api/jobs answered 503 "Busy" or 409 "superseded": 36 503s in the 14 minutes after one restart, and about 15 restarts that day. Now `LiveIndex.restore()` loads the last full build from disk (refused if it is older than `FEED_INDEX_SNAPSHOT_MAX_AGE_S`, 6 h, or was written by a different `feed_index.py`), serves it at once, applies a delta, then warms the caches. The browser also retries a 503 or 409 up to 5 times (honouring `Retry-After`) and a timeout once before it shows "Couldn't load jobs", and the onboarding match count sends `lane=ob` so it no longer cancels the feed's own request on the SQL path. Tests: `tests/test_feed_index.py` `SnapshotSurvivesRestart`.
- Pitfalls found on prod (Oct 2026): carrying vocabulary-sized tables into a grown vocabulary (IndexError, every request fell back to SQL, #136); the warm-up's dense search tables evicting the city tables from the 48 MB budget (2.5 s first feeds, #143); Python loops in the delta holding the GIL (requests stalled each minute, #141). Measured after #143: every feed 115-205 ms in the engine, first feed after a build 174 ms.
- Server: per-feed result LRU (bytes-bounded) in the engine, table cache per snapshot, response cache 60 s.
- Engine time (December 2026): production p50 was 517 ms, p95 1.5 s on 810,000 roles. Copies of a posting are now found once per snapshot (`FeedIndex.copy_groups`), a person's skill counts are kept per snapshot (`skill_counts`), and sorting uses numpy's vectorised sort with ties repaired (`_stable_argsort`). On 810,000 synthetic rows: 419 to 216 ms signed out, 297 to 159 ms for a US engineer, 162 to 79 ms for a student in India, with the same rows in the same order.
- Browser: answers per request URL for the visit, 10 minutes, dropped when the server's `index_version` changes (new build: new and closed roles) or the profile changes (`feedCacheClear` on onboarding/profile edits). The default feed's first page is kept in localStorage (`guaq.feedSnap`, 6 h) and painted instantly on the next visit, then replaced by the live answer. Roles only change with the index (scrapes every ~8 h, refresh passes, closings), so this is safe; eligibility changes come only from profile edits, which clear it.

### Analytics
- `filter_applied` (server, Axiom only): each pane change (`x_chg`/`x_val`/`x_on`/`x_prev` on the request) with exact matches before/after, the chips in force, and the profile's shape (`_profile_shape`: counts of fields/countries/cities/skills, stage, study family, routes; no content). `feed_served` carries the same shape plus engine, timings, `gated`, `search_corrected`. Both are Axiom-only (`analytics.AXIOM_ONLY_EVENTS`) to keep PostHog volume down. Axiom dashboard "Filters" (uid `filter-overview`) and monitor "feed index falling back to SQL".
- **Apply clicks and tracker updates (`apply_tracking.py`, Oct 2026).** Written because a user got an interview from a role and nothing we stored said which role or from where (the digest email linked straight to the ATS; the in-page `apply_clicked` only covers the feed and dies with an ad blocker).
  - `apply_events` (Postgres): one row per Apply click from any surface: `feed_exact` / `feed_similar` / `feed_search` / `feed_lucky` / `feed_newest` (from `doApply` via `recordApply`, fetch keepalive to `POST /api/events/apply`), `tracker` (the Tracker tab's Visit link), `digest_email` / `digest_telegram` / `role_alert_email` / `role_alert_telegram` (links go through `GET /go/<job_id>?s=&c=&t=&r=`, HMAC-signed per person + job + surface; redirects only to the job's stored URL, never one from the query, so no open redirect; an unsigned link still redirects, and is recorded as anonymous only when the browser says a link was followed (`Sec-Fetch-Mode: navigate`, `apply_tracking.counts_open`): named crawlers and bots posing as browsers are not counted, and `feed` / `swipe` opens are left to `recordApply`). Each row has section (exact / similar), similar band, rank, match, the feed's exact and total counts at click time, how many exact / similar cards were on screen, and local hour + weekday (browser UTC offset; email clicks use the last offset seen in `feed_daily`, else IST).
  - `feed_daily`: per person per local day, feeds served and the largest exact / total counts. `/api/jobs` only notes it in memory (`FEED_DAILY.note`, page 0, no search); `_flush_feed_daily_forever` writes once a minute off the request path. Never a per-request write.
  - Tracker history entries carry `source` (`APPLICATION_SOURCES`: apply_click, tracker_dropdown, why_dialog, save_button, apply_prompt, apply_return, connector, other); `application_status_updated` (PostHog) has `from_status`, `source`, `manual`; the browser also sends `tracker_status_changed`.
  - `GET /api/admin/usefulness?days=30[&include_admins=1]` (admin only; admin accounts and dev_admin excluded by default) feeds the admin console panel "Applications & usefulness" (Growth view): clicks by surface, exact vs similar, similar band, local hour, weekday, card rank p50/p90, the tracker funnel (opened, confirmed applied, interview, offer, decided not to), and per person (clicks exact / similar / from messages, largest exact and total feed shown, feeds served, tracker updates, furthest stage).
  - `apply_clicked` (PostHog) now also carries `surface`, `section`, `band`, `rank`, `exact_total`, `feed_total`, `local_hour`.
- **API key card guide** (`mcpGuideHTML`): "Use Employed inside your AI assistant": the remote MCP address for Claude / ChatGPT connectors (OAuth sign-in, no key), a copyable setup prompt for coding agents (key filled in when just created), and three example asks. Open until any key has been used.

### Onboarding follow-ups (issue #132)
- **Engagement step**: Level / Hours (full, part) / Contract (permanent, contract, freelance, volunteer; fellowship and postdoc behind "More options") are three sections. Full time + permanent start ticked for anyone working; a student starts with everything that fits alongside a degree (internship, apprenticeship, part time, freelance, contract, and in the final year the first-job shapes), never unpaid volunteering. Defaults apply once per run, to an empty answer (`ensureEmploymentDefaults`). A chip with fewer than `MIN_ROLES_FOR_ENGAGEMENT_CHIP` (10) live roles is not offered (`/api/taxonomy` carries `employment_counts`, built by `_live_employment_counts`, stale-while-revalidate like the city options; a thin index offers everything).
- **Cascades** (`Cascade`): `rowSelectFrom` makes a row click select (and open) from that level down, only the checkbox deselects; `parentSelect` makes choosing a child choose its parents (never a `noParent` node such as "would need sponsorship"); `narrow: false` removes the "Narrow down" chip block (places: the City column is enough). Categories select from the speciality level, field of study from the broad field, work authorisation and places from the country. The field step has a search box over it (`#obFieldQ`, `GET /api/taxonomy/find?q=`, `taxonomy.find_fields`): a typed job title goes through the classifier, so "phleb" or "gram sevak" finds its field.
- **CV flow**: the summary lists every row; rows the CV did not answer say "Not found, we will ask" and are exactly the screens that follow (`resumeBlankSteps` snapshot in `_resumeImport.blank`, `resumeQueue`), then the referral screen on a first onboarding only (`referralStillUseful`: not onboarded and the account under 24 h old). Edit on a row is a one-screen detour (`state.ob.detour`) back to the summary, not a walk through the remaining list. No "Skip this question" on the summary. Work authorisation is a guess (`work_auth_guess`, one country with dated work or study, or an explicit statement; cancelled by "require sponsorship"), shown as its own row, never written as `work_auth` by the parser. Several countries on the CV: no remote-or-relocate question.
- **Parser** (`resume_parser.py`): skills in the picker's spelling; "graduated, looking for my first job" (degree finished in the last two years, at most internships, `inferred: ["stage"]`); field of study inferred from work only for non-licence-gated fields; graduation month from the country's academic calendar when only the year is stated; experience is month-aware, merges overlaps, ignores study and gaps, and is not returned for students. `inferred` lists what was guessed and the summary labels those rows "our best guess".
- **Mobile**: stage and degree are separate screens on a phone (`isMobileWizard`), "What are you studying?" being its own; desktop keeps the merged screen.
- **Profile tab**: every onboarding screen has a card; the Résumé card's "Re-upload" runs the CV flow (`state.ob.reupload`) and returns to the profile; no referral card or screen after a first onboarding. Saving payout details re-renders the Profile card ("Not added yet" no longer sticks).

## Hiring intelligence suite for organisation seats (issue #78, 2026-10-14)

The org workspace (`#view-org`) has twelve tabs: Overview, Watchlist, Compare, Movers, Sectors,
Geography, Visa & labour, Skills & vendors, Role explorer, News, Data & API, Settings
(`IA_TABS` in the template must list every name in `intel.TABS`; a test checks it). Back end: `scraper/intel.py`; routes
`GET /api/intel/<sub>` and `POST /api/intel/settings` in `dashboard.py`.

- **Access**: `DashboardHandler.intel_role()` - staff roles, or an `org_admin`/`analyst` seat
  (the same rule `/api/user/profile` uses to open the workspace). Clerk's organisation switchers
  are mounted with `hidePersonal: true`, so a seat is never a way into the personal product.
- **Data**: everything over time reads `company_daily` (one row per company per day, written by
  `market_panel.write_daily_snapshot`), never a per-click scan of `jobs`. Since 2026-10-15 the
  snapshot also stores `by_visa` and `by_country_visa` (stated sponsorship only).
  "Latest" always means the newest *measured* day (`intel.LATEST_OBSERVED_SQL`, `WHERE observed`):
  the 06:30 IST maintenance backstop writes today's rows before today's crawl, all `observed = false`,
  and taking plain `MAX(snapshot_date)` emptied movers, sectors and the screener every morning
  (2026-12-03). The coverage banner names the measured day and says when today's is still pending.
- **Visa structural breaks (#78 item 6)**: `intel.visa_breaks` (`/api/intel/visa_breaks`,
  `/v1/intel/visa_breaks`, MCP `intel_visa_breaks`, Visa tab "Shifts in stated
  sponsorship"). Per country (or `country=*` for the market) it reads the stated-sponsorship share
  from `by_country_visa` / `by_country` over a same-store panel: employers observed on at least 90%
  of the window's days, minus boards added or repaired inside it. One mean shift per series: sup-F
  over dates at least `BREAK_MIN_SEG` (7) days from either end, or the F test at `at=YYYY-MM-DD`
  (a known policy date). The p-value comes from an AR(1) sieve bootstrap (499 draws, seeded per
  series) because the daily share is persistent: Andrews critical values with a Newey-West variance
  flagged 14 of 20 pure AR(1) series as breaks at n=45 (`tests/test_visa_breaks.py` keeps that
  guard). Stated only; inferred likelihood never enters. Our own coverage and re-tags also shift
  the share, so every row carries `coverage: {coincides, events}`: coverage event days within
  `COVERAGE_NEAR_DAYS` (2) of the break. An event day (`intel.coverage_event_days`) has at least
  twice the window's median, with floors of 100 / 20, employers on newly read boards or doubling /
  halving overnight, or is a re-tag / tagging break. The median matters: boards are added almost
  daily (median ~300 employers a day on prod). `coverage_overlay.share_of_days_near_event` gives the
  base rate. The scan costs about a minute on prod, is memoised per snapshot date
  (`market_coverage_events`, 6 h) and is paid by the warm loop.
- **Same-store index**: a day's change counts only companies observed on both days, then chains.
- **The whole market is read once per day, not once per click** (`intel._market_rows`). `series` with no
  entity keeps each day's sums in `market_series_daily` with a signature of what they came from: the
  version of that day's `company_daily` rows, the version of the day before, the boards that first
  appeared between the two, and the SQL itself. Triggers on `company_daily` move `panel_versions` on any
  write, so a repair of a past day recomputes that day and the next one and nothing else. The scan of
  `jobs` for new boards runs once per panel version; boards from today are read live. On a 1.3 million
  row panel a 97-day read went from 5.8 s to 15 ms warm and 0.14 s after a new snapshot.
  `series(..., direct=True)` reads the panel itself; `tests/test_market_series_store.py` compares the two
  over random panels, five dimensions and every way the past can change.
  Two coverage events are left out of the chain and out of Movers by default, because they are
  our reading changing, not the employer hiring: the day a company's careers board first produced
  postings (`new_boards`), and any overnight change that doubles or halves a company's open roles
  with at least `intel.STEP_MIN` (50) moving (`coverage_steps`). Days the corpus was re-tagged are
  drawn as dashed lines (`IA_ANNOT` in the template).
- **Tickers**:
  - `T:NVDA` resolves through curated `company_entities` rows only (entities.py never guesses a
    merge). `P:<parent>` rolls up a curated parent. Anything else is an exact company name.
  - The stored ticker is a symbol unique across exchanges: US and NSE bare, every other exchange
    with its Yahoo suffix (`SIE.DE`, `BA.L`, `0700.HK`). `HAL` is Hindustan Aeronautics and
    Halliburton is `HAL.US`.
  - `T:sie` works through `entities.resolve_symbol`, which accepts a bare ticker only when one
    listing has it.
  - The issuers come from `entities.py` plus `data/listed_issuers.json`: index constituents, each
    reviewed against the employer's board. See `scripts/audits/ticker_registry/README.md`.
- **Caching**: `intel_cached()` keys each answer by its normalised query (identity excluded) with
  per-endpoint TTLs (`INTEL_TTL`: 30 min for panel views, 2 min for the role explorer), single-flight
  per key; `_warm_intel_forever` precomputes the landing views 5 minutes after a start and then daily, leaving kept answers under 20 h old alone, so a deploy does not make them all again (`INTEL_WARM_QUERIES` must match the browser's keys exactly, `tests/test_visa_breaks.py`; warmed entries live at least `INTEL_WARM_MIN_TTL` so short-TTL views are not cold between passes); responses carry
  `Cache-Control: private, max-age=120`; the browser module keeps every promise for 5 min and aborts
  superseded requests. News is Google News RSS cached in `intel_news_cache` for 3 h (DTDs refused).
- **Settings** (`intel_user_settings`, validated by `intel.clean_settings`): default tab, windows,
  normalisation, surge threshold, minimum base, density, news topic, hidden cards, up to 20
  watchlists of 50 entities, up to 50 saved views.
- **Dark mode**: the global `table` rule sets `color:var(--ink)`, and `--ink` stays dark in both
  themes. Workspace tables set `color:var(--text)` and workspace borders use `var(--line)`; a
  primary button is `var(--text)` on `var(--bg)`. Before 2026-11-13 every workspace table was
  dark on dark.
- **Charts** use the dataviz reference palette, validated against the card surface in both themes
  (light slots 3-5 are under 3:1, so every chart has direct labels and a Table view).

### Skill and vendor momentum (`/api/intel/skills`, #78 item 7)

`intel.skill_momentum` takes `skills=aws,azure,gcp` (panel keys, lowercase, up to 8; optional
entity scope and `days`) and returns, per skill, the chained same-store `index` of postings
mentioning it and `share_pct` of all open roles on the same observed set. Order is by index;
a key with no mentions is listed in `missing`. Use the index for change and the share for
size: a share can move because our coverage moved.

### Emerging and declining skills, vendor share (`/api/intel/skill_trends`, Skills & vendors tab)

`intel.skill_trends` compares two snapshots on the same employers (read on both days, minus
the window's new boards and coverage steps). Each skill's measure is its share of all skill
mentions, so a description re-read that adds mentions everywhere cancels out. Rules that keep it
honest:

- The base day is never earlier than the last tagging break: detected density jumps
  (`tagging_breaks`) plus the re-tags we know we ran (`RETAG_DAYS`).
- If the newest day is itself a break, the window steps back to the last comparable day and
  says so in `warning` (re-tags ran on consecutive days in Oct 2026, so it loops).
- A skill nobody in the panel was tagged with on the base day is a word the tagger learned,
  not demand: it goes to `vocabulary_added` and is left out of the rows AND the denominator.
  Counted, a vocabulary push of ~300 skills read as python and go collapsing.
  `intel.mix_rows` drops the same words before a name's skill shifts are computed (`_learned_skills`), so
  adding a word to `vendors.py` needs no entry in the change log.
- `new` is only a skill these employers did not name at the base though the panel already did.
- `category=<vendor category>` (from `vendors.CATEGORY_MEMBERS`) returns `vendors`: each
  vendor's share of the category's mentions. The tab shows it beside `/api/intel/vendors`
  (share of employers hiring for the category that name the vendor, live postings).

The tab also has a skill explorer (`/api/intel/skills`, `mention_share_pct` rebased to 100 at
`momentum_valid_from`) and saved views.

### Data & API tab

`/api/intel/data` returns `INTEL_API_DOCS` and the dataset catalog summary. The tab shows the
seat's plan (from `GET /api/user/api-keys` entitlements: tier, calls today, intel history cap,
datasets), lists and creates keys (`POST /api/user/api-keys {name}`, revoke with `{revoke:id}`;
the plaintext is shown once), and gives copyable snippets for curl, the Python client, the CLI,
polars, DuckDB and pandas.

### Posting lifecycle (`/api/intel/lifecycle`, #78 item 4)

For one entity (`entities=T:NVDA`): median and quartile days open for postings that closed in
the window, the share closed within 14 days, the repost rate (same company, title and location
back within 30 days of a close), and the age of what is open now. No schema change: it uses
`scraped_at` (first seen), `last_seen_at` and `is_active` on `jobs`. Time open is a lower bound
quantised by scrape cadence, so call it "time open", never "time to fill". The Compare tab's
"Posting lifecycle" card shows it for every compared entity. Skill series are
measured from the last tagging regime break (`tagging_breaks`), because a description re-read
changes mention density without any hiring change.

### market-os export (`market_export.py`, #78)

One `employed_hiring` row per exportable ticker per observed day goes into `marketos.features`
(same Postgres instance, database `marketos`, derived from `DATABASE_URL`; `MARKETOS_EXPORT=0`
turns the write off). Symbols are bare US and bare NSE (`X.US` maps back to `X`); other
exchanges are skipped because market-os has no prices for them. `asof_ts` is the snapshot day,
`knowledge_ts` is when we computed it, and backfilled rows carry `backfilled: true`, so a
backtest never sees a number before it existed. A row settles the morning after its day; replacing it
later takes `--backfill --revise`, which raises `revision`. Rules: no first row below 10 open roles, and a
published ticker that falls below keeps a `below_floor` row without percentages; no row
whose chained index collapsed to 1 or below, the 28-day change is blank when a coverage step
or new board falls inside the window. A `_employed` broadcast row carries market, US, India
and engineering indices. The daily step runs after `panel_snapshot` in `ops/edge-node/bin/maintenance.sh`
(the host copy is installed by hand). `scripts/audits/hiring_backtest.py` runs every price
test (method and results in docs/signals.md); its price cleaner drops market-os's weekend
carry-forward and spike rows.

**`idx_same_store` is chain-linked across rows (since 2026-11-13).** Each daily run chains a
fresh 35-day window that starts at 100, so before this fix every row sat on its own base (AMD
read 100.3, 127.5, 97.4 on three days with 294 roles throughout) and differencing the index
across rows was meaningless. `link_rows` now carries the newest earlier stored row forward by
the ratio of today's to that day's index in the current chain. Rows written before the fix
were rewritten by a `--backfill` run. The per-row `chg_7d_pct`/`chg_28d_pct` were always
internally consistent; prefer them to differencing the index.

**Firm size (#78).** `company_entities.market_cap_usd/cap_band/employees/employee_band/
founded_year/size_as_of`, filled by `entities.refresh` from `data/issuer_size.json` (built by
`scripts/audits/ticker_registry/build_size.py`: Yahoo Finance quote for market cap converted to
USD and full-time employees, Wikidata P571 inception matched on exchange + ticker for founding
year; 711 of 711 symbols on 2026-11-27; monthly on the edge runner via
`.github/workflows/issuer-size.yml`, which deploys the file at once and opens a PR into `beta` for the next release). Bands: cap mega >= 200B,
large 10-200B, mid 2-10B, small 300M-2B, micro 50-300M, nano < 50M USD; employees 1-10 .. 10,001+.
Listed issuers only. Keys
`M:<cap band>` / `E:<employee band>`; `sectors(level=cap_band|employee_band)` and `movers`
`group=cap_band|employee_band`; the Sectors tab and Movers expose both; `tickers()` and the
`company_daily` / `entity_map` datasets carry the columns.

**Funding stage, private employers (#78).** `company_entities.funding_stage/funding_last_round/
funding_last_round_on/funding_total_usd/funding_source/funding_as_of`, filled by `entities.refresh`
from `data/startup_funding.json` for employers with no ticker. Built by
`scripts/audits/ticker_registry/build_funding.py` from vendor rows (Crunchbase through its MCP
connector, or a Crunchbase CSV export; PitchBook/Dealroom exports once their columns are mapped). A
vendor row is kept only when its site's registrable domain is exactly one target's own domain AND
its name normalises to that target's name; subdomain/path hits (`x.substack.com`), name mismatches
(our "Ada" vs the vendor's "Ada Health") and listed issuers go to REVIEW. The file is keyed by the
employer's raw name, never by `normalize()`, so "Zip" or "Linear" cannot lend funding to a namesake.
Stages: Seed, Early-stage venture, Late-stage venture, Private equity. No valuation: the vendor
plan exposes none. 62 employers on 2026-11-27, 125 on 2026-12-02 (employers with their own unique domain).
Key `F:<stage>`; `sectors(level=funding_stage)`, `movers group=funding_stage`; Sectors and Movers
tabs. The owner confirmed on 2026-12-02 that the Crunchbase licence allows display, API and
redistribution, so the `company_daily` / `entity_map` datasets carry the funding columns too (with a
Crunchbase attribution line in docs/datasets.md); shown to organisation seats with the source named. Crunchbase plan limits: 100k
data tokens a month, 15 rows a search, no paging: partition searches by stage and date.

**Sectors and industries (#78).** `company_entities.sector/industry/sector_source`, written by
`entities.refresh` (daily). Order: sourced (`data/issuer_sectors.json`, built by
`scripts/audits/ticker_registry/build_sectors.py` from index constituent pages: GICS for S&P
500/400/600, KOSPI 200, OMXS30, CAC 40, S&P/TSX, S&P/ASX 200; ICB or NSE labels mapped onto a
GICS sector otherwise; 636 of 710 symbols on 2026-11-13), then a listed parent's
(`parent:<scheme>`), then two conservative rules labelled `inferred:name` (bank, insurance,
hospital, pharma, university, hotel, airline, law firm/LLP, government words in the employer's
own name) and `inferred:roles` (70%+ of 20+ live roles in life_sciences or law_policy). Inferred
rows add two non-GICS sectors, "Education & Research" and "Government & Public Sector".
Entity keys `S:<sector>` / `I:<industry>` (append `|sourced` to drop inferred) work in every
intel view; `movers` groups by `sector`/`industry`; `/api/intel/sectors` (and `/v1/intel/sectors`)
lists them with same-store change and sourced/inferred counts; the Sectors tab draws them. Point-to-point
changes there and in `tickers()` leave out employers whose board we added or repaired inside
the window (`_new_board_companies`), as the chained series and Movers do: on 2026-11-12 one
repaired board (Cushman & Wakefield, 11 to 2,006 roles) read as Real Estate +54% in a week.
`tickers()` and `sectors()` count a change only where the newest row was actually read
(`observed`): a row the running scrape has not reached carries yesterday's count forward.
A reviewer's sector (reviewed_by set) survives refresh. Rebuild sectors with the ticker registry
(quarterly; README in that directory).

**`/v1/intel/*` (#78 item 8).** Every workspace read except `settings` over an API key with
the `signals` entitlement (organisation seats): `dashboard.intel_api` -> `intel_cached`, so the
API and the workspace share one cache and one answer. `organizations.TIERS[*].intel_history_days`
clamps `days` (trial 30, paid unlimited); `datasets` gates the bulk panels. Every `/v1/intel` and `/v1/signals`
answer carries `data_note` (`dashboard.DATA_NOTE`): open postings, not headcount or hires. Clients:
`Guaq.intel()`, `guaq intel <name>`, and the MCP `intel_*` tools (stdio and, since plugin
1.3.0 on 2026-11-16, the hosted connector: 19 tools).

**Hiring before earnings (#78 item 3).** `market_export.earnings_study()` behind
`/api/intel/earnings` (1 h cache, read-only connection to `marketos`) and the Compare tab card
"Hiring before earnings reports". Report dates come from market-os's `earnings_calendar`
family; a date that moved between snapshots (LMT 10-20 to 10-22) is one report, the newest
snapshot wins. For each report inside our panel it shows the ticker's 7d/28d change as
published the day before the report, the median of every other exported ticker that day, the
difference, coverage events, and the price move to the next close and to the fifth close.
Upcoming reports show the same numbers as of today. It is descriptive: with a handful of
reports no z-score or significance is claimed. LMT has a calendar but no hiring row (its board
gives us too few roles).

### Persona analytics (`labour_market.py`, `/api/intel/lm_*`, 2026-12)

Universities, government, investors and markets share one backend module. Spec:
[b2b-personas.md](b2b-personas.md); the response contract the frontend builds on:
[b2b-personas-api.md](b2b-personas-api.md). Sixteen endpoints (`lm_meta`, `lm_breakdown`,
`lm_skills`, `lm_concepts`, `lm_curriculum`, `lm_employers`, `lm_flow`, `lm_region`, `lm_regions`,
`lm_fdi`, `lm_clusters`, `lm_coverage`, `lm_portfolio`, `lm_peers`, `lm_screener`, `lm_market_map`, `lm_radar`)
route through `dashboard._intel_compute` -> `labour_market.compute`, so they share `intel_cached`,
`/v1/intel/lm_*`, `openapi.json` (enum checked against `INTEL_API_DOCS`), `guaq intel --param` and the MCP `intel_*` tools with everything else.
`tests/test_b2b_docs_sync.py` fails when an endpoint is missing from the MCP enum (or its named alternative tool), `openapi.json`, `/docs`, `llms.txt`/`llms-full.txt` or `docs/b2b-personas.md`; `test_audience_access` fails when it is not classified; `test_help_pages` fails when no guide lists it (or it is on its skip list). `/v1/meta` also returns `freshness` (`freshness.get`, cached 2 min); `/docs` and `openapi.json` describe it and the `audience_forbidden` / `workspace_pending` 403 bodies.

* **Live views never touch `jobs` per request.** `labour_market.Ctx` derives per-row dimensions
  (country, resolved city, function, level, yoe bucket, employer attributes) once per FeedIndex
  build (lazily, ~50 ms for 700k rows), and every answer is numpy group-bys over those columns
  plus a skill inverted index. Warm answers on ~700k synthetic rows measured 10-300 ms (the
  slowest: all concept presets at once and `lm_peers`).
* **The only SQL**: `company_daily` for same-store growth (`growth_map`, reuses
  `intel._new_board_companies`; a flagged employer gets `growth_flag`, never a number), one weekly
  first-seen aggregate over `jobs` (`query_flow`, 26 weeks, aggregators and each careers board's
  first 7 days left out, cached 12 h, also warmed by `_warm_intel_once`), salary medians (6 h) and
  `company_entities` (1 h).
* **Honesty rules.** `new_30d` is first seen by us, never posted-on, and skips an employer's first
  week in our index (`Ctx.cofirst`, `GRACE_DAYS`). Sourced `hq` and inferred `home` are separate
  objects with a `basis`. `listed` is `private` only when funding data says so. Unknown filter
  values match nothing and are echoed in `ignored`. Forecasts (Holt damped trend, 80% interval) are
  refused under 8 weeks of history, which is also what trial seats get (their `weeks` is clamped in
  `cap_intel_query`; the 90-day portfolio window is withheld when the cap is below 90).
* **Presets** (`CONCEPTS`, `PROGRAMMES`) use `taxonomy.SKILL_AREAS` spellings or title phrases; a
  keyword the skill dictionary lacks (vllm, deepspeed) matches by title and `lm_concepts` reports
  `via: none` when nothing matches at all. `tests/test_labour_market.py` pins them to real vocabulary.
* Settings keys `persona`, `persona_prefs`, `tours_done`, `taught_skills`, `concepts` and the 16
  persona tab ids are validated in `intel.clean_settings` / `intel.TABS`.

## Audience lock and help (2026-12-07)

Org seats are locked to the audience staff tagged on the organisation; see
`docs/b2b-personas.md` ("Audience tagging, enforcement and help"). In `dashboard.py`: `intel_gate`
returns `audience` and `seat=True` for a seat (staff get `seat_ent=None`), `audience_access.decide`
runs before any `/api/intel/*` read and in `intel_api` for `/v1/intel/*`, and `/api/help`,
`/help*` and `/help/center.js` are served. `dashboard_template.html` carries only the lock
(`iaAudienceLoad`, `iaAudienceApply`, `iaHelpLoad`); the help layer is the separate script.

## B2B page and org tier enforcement (2026-11-16)

**URL (2026-12-13):** the page is canonical at `/intel` (and `/intel/<audience>`). `/hiring-intelligence[/<audience>]` still answers 200 with the same page and a canonical tag pointing at `/intel`, so existing links keep working; `/b2b` and trailing-slash forms 301 to `/intel`. The market index will live at `/index`.
- **`/hiring-intelligence`** (`scraper/b2b_pages.py`, rendered by `render_b2b_page` in `dashboard.py`): the public B2B page. Figures live in `b2b_pages.FACTS`/`DATASETS`/`VENDORS` and mirror the private `gtm/metrics-ledger-*.md`; each is dated on the page, refresh both together. `/b2b` redirects to it. It is in `robots.txt`, `sitemap.xml` and `llms.txt` (`b2b_pages.llms_section`). It deliberately makes no statement about robots.txt handling, user agent or an availability figure (see `docs/compliance/`). Checkout is manual: the sales contact is the same email and phone as the landing page's Hiring intelligence card, which links here. `tests/test_b2b_page.py` pins the plan table to `organizations.TIERS`.
- **Org tiers** (`organizations.TIERS`): `trial`, `research` (same entitlements as `team`, lower price), `team`, `enterprise`. A `trial` organisation works for `PILOT_DAYS` (15; organisations older than 25 Dec 2026 keep 30) from creation or `trial_ends_at` (admin `POST /api/admin/orgs/extend-trial`); after that API keys and workspace seats get a 403 "trial ended" (`api_keys._refuse_expired_trial`, `DashboardHandler.intel_gate`). Trial seats in the web workspace are held to the same 30-day history as `/v1/intel` (`organizations.clamp_days`); previously only the API clamped it. Datasets and bulk export stay off for trial.

## Intel load protection and testing (2026-12-03)

- `INTEL_CONCURRENCY` (default 2) cold intel computes at a time; others queue 20 s, then get 503 `busy`.
  Each runs under a 150 s `statement_timeout`.
- An expired answer up to 24 h old is served at once while one background thread rebuilds it.
- `/hiring-intelligence*` pages are rendered once per audience per day.
- Staff test every audience from their own account at `/?view=intel` (switch with the audience pills).
  To see real seat behaviour (trial caps included), run `python .agent/e2e-open.py [edu gov vc quant]`.

## Intel workspace caching and request budget (2026-12-09)

Incident: Postgres at ~190% CPU while the B2B workspace was in use. Measured read-only on prod (`pg_stat_activity` sampling,
`pg_stat_user_tables`; `pg_stat_statements` was not loaded yet, it is since then: docs/observability.md) and with a signed-in Playwright run of every tab of every audience
(`.agent/e2e-open.py` sign-in, GETs only).

**Findings**
- Every page load fetched 7-13 `/api/intel/*` calls, including six public-markets-only ones (`tickers`, `sectors`, `overview`,
  `flow`, `technologies`, `vendors`) for university, government and private-markets seats too (`tickers` came back 403, `sectors`
  took 14 s). 278 requests across the 31 tabs; 47 more when switching back to a tab.
- `_new_board_companies` (a `company_daily` self-join plus a scan of `jobs` by a company list, seconds each) ran inside nearly
  every series/movers/sectors/tickers/compare/geography read and was never memoised: several copies of the same statement were in
  flight together on prod. `company_daily` was seq-scanned 601 times (660 M tuples read), `jobs` 11 k times.
- Cache keys carried `org`/`workspace`, so one answer was cached once per organisation; the shared response cache held 256 entries
  (intel views x audiences x variants did not fit, so LRU eviction made warm views cold); stale answers lived 6 h and only 15 views
  were warmed, every pass recomputing all of them.
- The 5-minute client cache did not survive reloads, and `intelFetch` bypassed it entirely.

**Changes**
- Batching: `iaGet` collects cards asked for in the same tick into ONE `GET /api/intel/batch?r=<sub?qs>&r=...` (<= 24 cards; each
  goes through `intel_seat_checks`). Cached cards are answered without a DB connection (`intel_peek`); cold ones run in parallel
  under `INTEL_SLOTS`, at most `INTEL_SEAT_MAX` (6) per batch, and anything still running after 8 s returns `202 pending` and is
  re-asked alone. Response: `{items: {<r>: {status, cache, data}}}`.
- Client cache: 10 min in memory (survives tab switches), 30 min in `sessionStorage` (first paint on reload from the last answer,
  quiet revalidation behind it), same-slot supersede, 429 retry. `intelFetch` routes through `iaGet`.
- Boot loads only what the audience shows: ticker/sector pickers and the classic overview cards load for public-markets only.
- Server: canonical keys (`org`, `workspace`, `api_key`, empty values dropped; one canonical query feeds key and compute),
  `RESPONSE_CACHE_MAX` 1200, stale answers 24 h, lm_* TTL 30 min, `_new_board_companies` memoised 30 min (single-flight),
  `ETag`/304 plus `Cache-Control: private, max-age=300, stale-while-revalidate=1800`, `X-Intel-Cache: hit|stale|miss|fast` on
  every intel response, per-identity in-flight cap (`INTEL_SEAT_MAX`, 429 `busy`), warm loop covers every default card of the
  four workspaces (`INTEL_BOOT_VIEWS`, 41 cards) every 15 min and skips keys that are still fresh.

**Numbers** (prod census = before; local = same code on a copy of the beta database: 720 k active jobs, 2.6 M `company_daily`
rows, one laptop CPU shared with Postgres)

| | before | after |
|---|---|---|
| `/api/intel` requests per page load (prod census, 31 tabs) | 7-13 (278 total) | 1 batch (+ settings) |
| requests when switching back to a tab | 0-7 (47 total) | 0 (client cache) |
| 20 users x 2 passes over their audience's tabs, local | 410 requests, 425 s wall, request p95 59.8 s, 159 failures | 115 requests, 3.4 s wall, request p95 1.5 s, 0 failures |
| Postgres work in that run (`pg_stat_database` delta) | 245 transactions, 71 M tuples returned, 6.9 M buffer ops | 2 transactions, 130 tuples, 259 buffer ops |

Caveats: "after" was served from a warm cache (the warm loop does this on prod after a deploy), "before" started cold; the load
script counts unique cards per tab, so its old per-tab figure is understated against the prod census. Not yet measured on prod
after deploy: read `X-Intel-Cache` hit rates then.
Cold compute is still the expensive part. Slowest default cards locally (cold): `series` 134 s, `lm_skills` 87 s, `technologies`
82 s, `skill_trends` 66 s, `compare` 16 s, `lm_programme` 9 s, `movers` 8 s. Where they run is what changed:
- **Snapshots** (`intel_snapshots` table, created on first use): every warm-loop result is also written to Postgres; a fresh process
  loads answers up to 36 h old into the stale store at start (`load_intel_snapshots`), so the first visit after a deploy is served
  at once and rebuilt in the background. The heavy aggregates are therefore computed by the warm loop (every 15 min, only what is
  missing or expired, one slot) and never on a visitor's request.
- **Lazy cards**: the classic public-markets overview cards (flow, technologies, vendors) load when they near the viewport
  (`iaLazy`, `IntersectionObserver`, 300 px margin); the tab-level cards of the four workspaces ride the one batch.
- The SSRF finding on `coverage_worker.py` was already fixed on main (#490, `public_host` + `follow_redirects=False`). A
  resolve-then-connect (DNS rebinding) window remains; pin the vetted IP in the reader's transport if that becomes a concern.
Not measured on prod yet: read `X-Intel-Cache` hit rates after deploy.

Regression test: `tests/test_intel_bootstrap.py` (client budget run under node: one tab open <= 2 requests, switching back 0,
reload paints from `sessionStorage`; canonical keys; batch without a connection; seat cap; new-board memo; every default card in
`tests/data/intel_boot_views.json` is warmed).

## Email budget (Resend 100 a day and 3,000 a month, Brevo 300 a day, both free)

Account mail, alerts, digests and exports go through Resend. Campaigns use `email_alerts.send_marketing`
(Brevo when `BREVO_API_KEY` is set, else Resend). Reminders and come-back letters share one budget,
**`mail_budget.py`** (2027-01):

- **Room.** Brevo less `MAIL_BREVO_RESERVE` (100, for outreach), then Resend less `MAIL_RESEND_RESERVE` (35, for account
  mail, alerts and outreach). Both are read from the provider, so mail sent by hand counts. Unreadable means full.
- **Growth.** A day carries at most 1.5 times the busiest of the last seven, 40 at first (`MAIL_RAMP_START`).
- **Brake.** Nothing goes out while Brevo's last seven days show two or more complaints above 0.3%, or more than 5% dead addresses.
- **Who is left alone.** Brevo's blocked list is copied into `email_suppressions` and the unsubscribes before each run.
- **Too soon.** Four days between any two letters. After three letters since they were last here, 14 days; after six,
  nothing until they come back.

| Mail | Cadence |
|---|---|
| Role digest | Free quarterly, Pro monthly, Ultimate weekly. At most `DIGEST_DAILY_EMAIL_CAP` (default 30) emails per daily run, paid then most overdue first; the rest roll to the next day. |
| New-role alerts (email) | Ultimate weekly, Pro monthly. Telegram and in-app still after each scrape. |
| Company-alert digest (`email_alerts.py`) | Ultimate weekly, Pro monthly. |
| Watchlist surge (`intel_alerts.py`) | At most weekly per user. |
| New roles on a `/jobs` page (`hub_alerts.py`) | 11:20 IST. For visitors without an account who typed their address on a place, field, visa or entry-level page and opened the confirmation link. At most one email a week, only when that page has new roles; stopping deletes the address. Not on company pages (alerts for a chosen employer are part of Pro). |
| Application reminders (`reminder_email.py`) | 11:30 IST. "Did you apply?" 3 days after an unanswered Apply, saved roles after 7 days, follow-ups after 10. One email per person every two weeks, at most `REMINDER_DAILY_CAP` (60) and half of the day's room. |
| Come-back letters (`activation_email.py`) | 11:50 IST, every plan, staff and organisation members excepted. One of: `paused` (a paid plan on hold after a failed renewal, twice ever, docs/billing.md), `tracker` (kept roles still open), `limit` (free and past what the plan shows or allows, monthly, twice ever), `profile` (never said what they look for), `first_apply` (never opened a role), `new`, `dormant` (14 quiet days), `weekly` (new roles for people who are around and have no weekly digest). `--dry-run` counts them. |
| Outreach (#227) | Sent by hand, from the reserves. |

## Intel pickers and search index (2026-12)

`lm_search.py` builds an in-memory prefix/word index per kind from the FeedIndex derived dims, `company_entities`
and `targets.json` names, rebuilt when the index generation changes (`lm_jd.py` holds the partial description-mention
store). In the template, `iaCombo`/`iaSearchFn(kind)` render every picker; selection applies at once. Portfolio mode
lives in the `vc_home` tab (`iaPostLm` posts long lists). Shared `iaSkillBrowser`, `iaConceptPreview` and
`iaConceptBuilder` are generic so other tabs can adopt them.

## Responsive intel workspace (2026-12)

- The page is the only vertical scroller. `#intelScreen` used to be `max-width:1280px; height:100vh; overflow-y:auto`
  (the scrollbar that appeared mid-screen on wide monitors); it is now full width and the sticky filter bar and
  sidebar offset by `--ia-hh` (measured header height, `iaMeasure`). The sidebar is sticky only on tall viewports.
- Generic components, no tab wiring: a MutationObserver (`iaCcInit`) upgrades every `.ia-card` to a collapsible card
  (`.ia-cc`, toggle button first in the header, `aria-expanded`, header click also toggles, state per user in
  `localStorage["guaq.ia.cc"]` keyed `tab.card-id`, "Collapse all / Expand all" on sections with 3+ cards) and labels
  every `table.ia-table` cell with `data-label`. `iaTable` shows the first 15 rows with "Show all N" (`opts.all` for
  server-paged tables, `opts.limit` to change N). First table column is sticky; wide tables scroll inside their card.
- At 900px and below: off-canvas section drawer (`#iaDrawer`, opened from `#iaBurger`) replaces the old select,
  with the current tab in the top bar (`#iaMbar`); `iaLayer()` is the single modal layer (drawer or bottom sheet) with
  focus trap, Esc, backdrop and focus return. Global filters and the role explorer form become bottom sheets with
  Done/Reset and an active-filter count; the role explorer shows active and quick filters as one scrolling chip row.
  At 640px and below tables stack into labelled cards (`.ia-heat` and `.ia-keep` tables keep scrolling).
- Test: `tests/test_intel_responsive_e2e.py` (widths 1280/1440/1920 and 375/430, light and dark, screenshots to `$SHOT_DIR`).
### Universities workspace: upload, taxonomy, caching (2026-12-07)

* `POST /api/intel/syllabus/parse` (dashboard.py `parse_syllabus_upload`): org-seat gated before any parsing, 21 MB body cap, 15 MB file cap, `syllabus_rate_limited` (8 per 10 min per seat),
  `SYLLABUS_SLOTS` (2 concurrent parses), parsed once per (seat, SHA-256) in `_SYLLABUS_CACHE` (24 entries, 1 h; a hit skips the rate limit and the semaphore), nothing stored but the confirmed
  `edu_programmes` setting (`intel.clean_edu_programmes`).
* Catalogue: `scraper/data/programmes.json` is generated by `scripts/maintenance/build_programmes.py` from `programme_catalogue_spec.py`; run it after editing the spec (`--check` is a unit test).
  Sources are regulator nomenclature only; never add an institution's name or list to the spec, data, UI or fixtures.
* Endpoints in `labour_market_edu.py` (`lm_programmes`, `lm_programme`, `lm_programme_compare`, `lm_unit`, `lm_unit_compare`, `lm_match`, `lm_skill_groups`) have `INTEL_TTL` entries (900 s, catalogue 3600 s,
  skill groups 1800 s), `INTEL_API_DOCS`, the `/v1/intel` mirror, the MCP enum, `openapi.json` and warm queries (`lm_programmes`, `lm_skill_groups`, `lm_programme` for `cse` and `mba`).
* Front end (EDU block of `dashboard_template.html`): shared patterns `iaCollapseCard` / `iaCollapsible` (collapsible cards), `iaTableCards` (tables collapse below 600 px), `iaFiltersButton` /
  `iaBindFilterButtons` (secondary controls behind Filters on phones), `iaCombo`/`iaChipField` (the one picker: adds on choose; `options`/`suggest` for local lists, `kind` for remote `lm_search`; the university city and region fields use `kind: "location"`, values `city:<key>` / `country:<key>`, bare keys still read as cities), `iaMatchPanel` (how a term is matched).

## The free tier's ten roles (free_reveals.py)

**Free accounts (2026-12-24).** Every feed, table and swipe list is its own best `FREE_TIER_ROWS`
(at least 15) matches; the gate is on Apply (`FREE_APPLY_LIMIT`, 10 different roles a day; see
docs/billing.md). Only the map keeps a ledger of shown roles, so its pins cannot be walked one by
one: signed-in accounts are keyed by account, anonymous visitors by a salted hash of the address
(not the user agent, which is one header from a fresh ledger). Public `/jobs` hub pages are SEO
pages and are not part of the product's free allowance.

**Map scope rule (specific first, general last).** A posting's roles appear at the most specific place the evidence supports, and only the general ones are shared: (1) the office its text names; (2) the employer's offices near a district it names; (3) every office the employer has in the named city; (4) for a posting that names only a country (`geo.names_only_a_country`), every office the employer has in that country (`map_pins._country_targets`, run after all specific placements; an office needs a placed city within 40 km to belong to a country). A posting that names a town we have no point for is on no pin (150,000 towns have one: `geo.town`, looked up once the country, and in the US the state, is known). It used to fall under (4), and a chain's far-away roles stood on each of its shops: in Dec 2026 the map's counts added up to 5.7 million for 810,000 roles, with Saint-Malo ahead of London. Clicking an office pin lists that building's roles plus the general ones, never another building's: `/api/map/jobs?k=&co=&lat=&lng=` filters with `map_pins.row_targets`, the same rule `build()` uses.


## Campaign and persona links (D3, #445, 2026-12-16)

A link from a reel, DM, ad or campaign carries UTM codes and the visitor's intent (`place`, `city`,
`field`, `level`, `visa`, `company`, `q`, `view`). `links.py` builds, validates and parses them;
`scripts/marketing/utm_link.py` is the only way to make one (guide: `utm-links.md` in the private business repository,
agent skill: `.claude/skills/campaign-links`).

- The link lands on the most specific live `/jobs` or `/map` hub. Hub pages' app links are marked
  `data-carry`. They already hold the hub's own intent (`job_hubs._cta_link`, `map_hubs._feed_link`),
  and `links.carry` adds the request's validated UTM and intent per request, after the page cache.
  A `/map` alias redirect keeps the query string.
- `src/app.js` reads the intent before the router rewrites the URL (`LANDING_INTENT`, kept 14 days in
  `guaq.intent`). `applyLandingIntent` applies it once to the first feed after onboarding, as
  filter-pane chips the profile's feed offers (cities or places, level, field, `sponsored` route,
  search, view). It skips the rest and shows a banner with "Show my whole feed".
- Decision D3 option (b): `reelHero` swaps the landing hero's video for the place's live map image,
  and points "Browse live jobs" at the map hub, for reel, story, DM and bio traffic only.

## Campus pilot demo (BL-22 slice 1, 2026-12-16)

`/campus` (`campus.py`, rendered in the site shell by `render_campus_page`) is the page a placement officer
sees first. They pick graduating year, degree, branch and batch size and get the dashboard their team
would have, from `GET /api/campus/sample`. **Every number there is sample data**: `campus.sample()` makes it
up deterministically from the inputs, reads no database, and the page says so above the dashboard. It
also shows the weekly email the placement officer would get. Eligibility is graduating year, degree and
branch only, never CGPA or backlogs, and no institution is named in code or copy.

"Start a 15-day pilot" posts to `POST /api/campus/pilot-request` (public, honeypot field, same phone and
college within a day bumps `times` instead of adding a row) and stores a lead in `campus_pilot_requests`.
Nothing is provisioned from it: the founder reads `GET /api/admin/campus-pilots` (admin only) and replies.
The page has no price; the pilot terms are sent after the call. Events: `campus_demo_viewed` and
`pilot_requested` (docs/observability.md). Slice 2 (invite link, student seats, batch dashboard, weekly
email) is specified in the private campus pilot spec (`bl-22-campus-pilot.md`).


Slice 2 part A (2026-12-22): invite links `/campus/join/<token>`, student seats and the pilot
entitlement (`campus_seats.py`): a running seat makes the feed, map, alerts and paywalls Pro without
touching `plan_tier`. Detail: the private campus pilot spec (`bl-22-campus-pilot.md`), "Slice 2, part A".

Page v2 (2026-12-20): role switch (placement head, HoD, provost), three-way skill gap
(employers vs syllabus vs resumes), per-apply prep steps, readiness by school and an opt-in
white-label placements preview, all from `campus.sample()` (still sample data). The first
sample renders from inline JSON (`window.CP_FIRST`), so the dashboard is there on load without a
fetch. Detail: the private campus pilot spec (`bl-22-campus-pilot.md`), "Page v2".

## Weekly Hunt Plan (BL-16, and BL-13's remainder, 2026-12-16)

`hunt_plan.py` holds the rules; the tracker draws the same plan in the browser
(`buildPlan`/`renderPlan`, `#weekPlan` above the tracker list) and the digest email carries it
as a "Your plan this week" block above its roles (`digest.render(..., hunt=)`), linking to
`/saved?utm_content=plan`. Four steps, each only when there is something to do:

1. **Apply** to the best exact matches not yet tracked: 5 on Pro and Ultimate, 3 on free.
   Done when that many applications are marked applied this ISO week.
2. **Confirm** roles opened from Apply but never confirmed (tracker status `visited`), with
   the tracker's own Yes / No buttons. This is BL-13's "roles opened but not confirmed appear
   in the weekly plan".
3. **Follow up** on applications marked applied 7 or more days ago with no change since; each
   has a Done button (kept per week in the browser).
4. **One résumé line** for the field most of the week's exact matches are in.

Free accounts see the first three steps that apply; the rest are named without a price.
Constants are checked against the browser's in `tests/test_hunt_plan.py`.

The plan is not a separate weekly email: the Resend free tier (100 a day, 3,000 a month) cannot
carry a weekly send to every account, so it rides on the digest (weekly for Ultimate, monthly
for Pro, quarterly for free). A weekly plan email for Pro is an owner decision on email budget.

## Hiring Index (`/index`, 2026-12-13)

`scraper/hiring_index.py` builds one snapshot (same-store index series, movers, countries, cities, skills,
vendor shares) from `intel.py` off the request path (see Static below) and renders `/index`, `/index.json` and `/index.md` from it. Commentary is deterministic text over the
numbers; wording is "advertised roles", never layoffs or forecasts. No snapshot yet: 503 with Retry-After.

**The chart (`index_chart.py`, 2026-12-15).** The index series is drawn as one wide card at the top of `/index` (TradingView-style): wheel or pinch to zoom around the pointer, drag to pan, double-click or `0` to reset, arrow keys and `+`/`-` for keyboard users, and a crosshair readout with the date, index value, roles, day change and change since the first day in view. The y-axis re-fits to what is in view with a dashed base-100 line. The server renders a static SVG of the full series first, so the page is complete without JavaScript, and the script takes over in place. Each distinct gesture sends `index_chart_used` with its `action` to PostHog once per page view. The 7d, 30d, 90d and movers cards sit below it in a 4-up row (2-up under 900px).

**Change windows (`hiring_index.change_over`).** The 7, 30 and 90 day changes run from the newest reading on or before that many days earlier. A missing day may push the base back by at most `BASE_SLACK_DAYS` (3); otherwise the change is null and the page says n/a. Every change is published with its base date and base value (`change_base` in `/index.json`, the `base_date` column in `/index.csv`, the text of the page and `/index.md`), and `series` always reaches the 90-day base, so any reader can recompute them. Until 2026-12-25 the rule was `gap >= days - 7`, which made them 1, 23 and 83 day changes; `CORRECTIONS` holds that dated note and prints it in the method text and the JSON. Published daily rows were not rewritten. A saved snapshot is recomputed on load, so a deploy corrects the page at once.

**Track record (`hiring_index_published`).** Each refresh writes the day's headline and every completed month's issue (at least 20 panel days) with `ON CONFLICT DO NOTHING`, so a published value is never rewritten. `/index/archive` lists them and `/index/<YYYY-MM>` is one frozen issue; the issue is computed from the index series alone (open, close, change, high, low), never from a later re-read. Not covered by a live DB test here: publish() is tested against a fake cursor.

**Static, refreshed once a day.** Nothing on the index is computed per request. The snapshot is rebuilt once a day by the cache warmer, the first pass after `HIRING_INDEX_REFRESH_HOUR_UTC` (default 3, our quietest hour), and saved as the one overwritable row (`kind='snapshot'`) in `hiring_index_published`, so a restart serves it at once instead of rebuilding. Requests only read memory: the finished HTML of `/index`, `/index/archive` and each issue is built once per snapshot (`_ix_html`), and all `/index*` responses carry `Cache-Control: public, max-age=3600`. A cold process with no saved row answers 503 with Retry-After while one background build runs. `/intel` shows the teaser only when a snapshot is already in memory.

**Section pages.** `/index/skills`, `/index/sectors` and `/index/vendors` (`hiring_index.render_section`) are built from the same cached snapshot as `/index`, so they add no database work. They are listed in the sitemap (`issue_urls`) and linked from the main page.

**Head-to-head pages.** `/index/vs/<a>-vs-<b>` (`hiring_index.render_vs`) compares two products in the same vendor category, for example `/index/vs/snowflake-vs-databricks`. Pairs come from `vs_pairs`: both products need at least `VS_MIN_MENTIONS` (50) mentions on the snapshot date, and the canonical slug leads with the larger share. The reversed slug answers 301 to the canonical one, so each pair has one URL. Slugs spell `c++` as `cpp` and `c#` as `csharp`. Each page carries two share cards, a one-sentence answer, the whole category table, links to the other pairs in the category, and BreadcrumbList and FAQPage JSON-LD. The URLs join the sitemap through `issue_urls`, and each vendor section on `/index/vendors` links its top four pairs. Rendered pages share the `_IX_HTML` cache (400 entries).

**The market dashboard (2026-12-13).** `/index` is "the job market today": daily risers and fallers across every field we tag, for job seekers and as a shop window for `/intel`.

- **Two kinds of measure**, labelled per row (`hiring_index.measure`):
  - *Open roles, same employers* come from `intel.movers` on company_daily. They cover employers, countries, cities (country comes from `city_resolver`), role families (top of `category_path`), levels and stated-sponsorship employers.
  - *Share of mentions* comes from `skill_trends`. It covers skills, and vendors within each of the 12 `vendors.CATEGORY_MEMBERS` stacks, stored as `stacks[cat][window] = {adopting, moving_away}`.
  - *New postings* come from `flow_snapshot`. They cover every other tagged field: sub-role, work arrangement, employment type, education, industry domain, years-of-experience band and stated sponsorship. The count is by the employer's own `posted_at`: last 7 or 30 days against the window before it.
- **`flow_snapshot`** is one scan of `jobs` with `GROUPING SETS` (overall, per country for the top 12, per level). It runs with a 120s statement timeout, once a day at the refresh hour on the edge node. `_flow_rows` drops thin moves (a 7-day floor of 15 roles, a 30-day floor of 40) and caps each scope.
- **Where the rows go.** `board_rows` plus `_flow_rows` make one flat list, ranked by the size of the move, largest first. It is served at `/index/board.json` and memoised per snapshot like the HTML. Each compact row is `[kind, name, window, before, after, delta, pct, stack, country, scope_country, scope_level]`.
- **The page.**
  - KPI tiles, then a strip for strategy teams that links to `/intel`.
  - A sticky tab bar with 12 views and a 7/30-day switch.
  - An overview of 12 tiles, each showing its top three risers and fallers.
  - One shared explorer table. Filters cover search, direction, type, stack, country, level and minimum size. Columns are sortable, rows load 50 at a time, and state lives in the URL hash so any view can be linked.
  - The JS (`MK_JS`) lazily fetches `board.json`. The server-rendered HTML already carries the tiles, so the page reads without JS.
- **Older snapshots.** A snapshot saved before these keys existed still renders: `stacks_view` falls back to the legacy `vendors` key as the 30-day stack view, and every new key is read with `.get`.
- **Dark mode trap.** The landing CSS has a global `table{min-width:660px;color:var(--ink)}`. That rule made rows invisible in dark mode and pushed tables off a phone screen. `.ix-t` and `.mk-t` override it with `min-width:0` and `color:var(--text)`. Do not drop those overrides.
- **Header theme toggle.** The site header has a theme toggle (`#legalThemeBtn`) to the left of Sign in. Hub pages follow the system theme when nothing is saved in `guaq.theme`.

### Being the page answer engines quote (2026-12-16)

The goal: anyone asking a search engine or an AI assistant "is hiring slowing", "which skills are in
demand", "which countries are hiring" or "which companies sponsor visas" gets `/index` quoted, whether or
not they are job seekers. What does it:

- **Quick answers** (`hiring_index.quick_answers`): one dated, sourced, self-contained sentence per
  question, built from the snapshot only. A question with no data today is left out, never guessed. The
  same sentences appear as a visible "Quick answers" section, the `FAQPage` schema (Google requires the
  two to match; the test checks it), `/index.md`, `/llms-full.txt`, and the first four in `/llms.txt`.
- **Schema**: `Dataset` with `temporalCoverage`, `spatialCoverage`, `variableMeasured`,
  `measurementTechnique`, `isAccessibleForFree`, `citation` and four `DataDownload`s (for Google Dataset
  Search), plus a `WebPage` with `speakable` pointing at the summary and the answers.
- **Licence (owner decision 2026-12-16): CC BY 4.0** on the index data, not on job postings (those are
  the employers' text). It is declared everywhere a machine reads: `Dataset.license`, `<link rel="license">`,
  a visible "Licence" line (`#licence`), `license`/`attribution` keys in `/index.json`, a `license` column in
  `/index.csv`, `<copyright>` in the RSS feed, the "Cite and reuse" section of `/index.md` and `/llms.txt`.
  `hiring_index.LICENSE_URL`, `LICENSE_NAME` and `ATTRIBUTION` are the one source. Highwire
  `citation_*` meta tags make the page read as a citable source for Google Scholar-style parsers.
- **Citing**: a "How do I cite this data?" answer that asks for the date and a link.
- **`/index.csv`**: the board as plain CSV (the licence in a column, never a `#` comment line, which
  spreadsheets and pandas read as the header). A `text/csv` `DataDownload` in the Dataset schema.
- **Alternates**: `<link rel="alternate">` to `/index.md`, `/index.json` and the RSS feed.
- **IndexNow**: `hiring_index.submit_indexnow` sends `/index`, `/index.md`, `/index.json`, the archive,
  sections and monthly issues once per build day, from production only (`job_hubs._indexnow_enabled`).
  Before this the index pages were only in the sitemap and in the blog workflow's sitemap-wide ping.
- **Google, and so Gemini**: Google ignores IndexNow. Its push channel for feeds is WebSub: `/index/feed.xml`
  and `/blogs/feed.xml` name `https://pubsubhubbub.appspot.com/` as their hub (`<atom:link rel="hub">`),
  `hiring_index.announce` pings the hub once per build day from production, and `blog-publish.yml` pings it
  after each publish. Search Console sitemap submission is an owner step (the sitemap ping is retired).
- **Claude**: Claude's web search reads Brave's index (no submission API) and fetches pages with ClaudeBot,
  Claude-SearchBot and Claude-User, all allowed in `robots.txt`. What helps is what helps any crawler: the
  answer near the top of the HTML, a clean Markdown copy, and `llms.txt`.
- **robots.txt** also names `Googlebot`, `GoogleOther` and `Google-CloudVertexBot` (Vertex AI grounding) in the
  AI group, next to `Google-Extended`.
- **The site stylesheet is one cached file** (`/assets/site-<sha1[:12]>.css`, a year's cache, `SITE_CSS_TAG`).
  Every marketing page, hub, blog post and `/index` used to inline the same ~210 KB of CSS before its `<h1>`,
  so a crawler that reads the first bytes of a page saw only CSS. `tests/test_global_header.py` keeps it out.

## Template sources (restructure slice 6)

`scraper/dashboard_template.html` is a **generated** file. Its sources are in `scraper/src/`:

| File | Holds |
|---|---|
| `src/shell.html` | the markup, with `/*@include app.css*/` and `/*@include app.js*/` where the big `<style>` and `<script>` content goes |
| `src/app.css` | the shell stylesheet (home of the design tokens) |
| `src/app.js` | the shell script |

Edit those, then run `python scripts/build_template.py` from `scraper/` and commit both. `--check` fails
if the committed template is stale; `tests/test_template_build.py` runs it, so CI catches a hand edit to
the generated file. The server and the 100-odd tests that read the template are unchanged: they still
read `dashboard_template.html`, and `dashboard.py` still serves the script as its own hashed file.

This is what the tokens work needed: stylelint can run on a real `.css` file, `node --check` on a real
`.js` file, and a diff of one no longer scrolls through a 1.4MB HTML file.

### Design tokens

`src/tokens.css` is built in front of `src/app.css`. It holds the theme variables, the `--c-*` colour constants
(never redefined by a theme, so swapping a literal for one cannot change dark mode) and the type scale
`--fs-11 ... --fs-24` plus four display sizes. `tests/test_design_tokens.py` is a ratchet: raw hex, raw
`font-size: Npx` and inline `style=` counts may only fall. Raw font sizes are at 0, raw hex fell from 163
to 33, inline `style=` attributes fell from 321 to 127: repeated and one-off styles became `u-*` utility classes at the end of
`app.css`. `display` stays inline on purpose (the script toggles it and reads `style.display === "block"`), and utilities on
properties the script writes through `el.style` are not `!important`, so those writes still win. The served HTML also drops
CSS comments (`dashboard._strip_style_comments`, ~54KB), which keep living in `src/app.css`.

## Asks breakdown on the card (D2, #444, 2026-12-16)

The card's "Meets N of M asks" badge is a button with an info icon. Hover (on devices that hover), focus or tap
opens a small column listing every ask the person set: a tick for met (`asks.hit`), a cross for a posting that
says otherwise (`asks.missed`), and a dash for a posting that does not say (`asks.silent`, never counted as a
miss). Escape or another tap closes it; tapping it never opens the role underneath. `asks_met` in
`suitability_scorer.py` returns `hit` alongside the counts. `asks_breakdown_viewed` measures how often people
look.

## Today's list, why this role, odds proxy (BL-15, 2026-12-16)

- **Today's list** (`renderToday`, `#todayList` above the feed in the cards, table and swipe views; over the swipe deck on a phone it starts folded to one line):
  up to five exact matches first seen or posted in the last two days that the person has not
  saved, tracked or skipped, best match first. It is drawn from `visible()`, so filters, a
  search and the free plan's rows apply exactly as they do to the feed (no free-tier leak:
  it can only show rows the feed already shows). Hidden for the day with "Hide";
  `todays_list_viewed` fires once per local day with `days_seen`.
- **Why this role** (`whyLine`): the asks the role meets, in the role's own words (level,
  city, field, work mode, "sponsors visas", "your batch"), plus the strongest shared term: a
  profile skill the title names, matched on word boundaries. Nothing is said that the asks
  check or the title does not show. It shows on Today's list and in the detail pane.
- **Odds proxy** (`oddsProxy`): from posting age and `opened`, the number of people on
  Employed who pressed Apply on the role in the last 14 days (`apply_tracking.OPENS`,
  recounted every ten minutes by the background flush loop, never on the request path;
  `dev_admin` excluded). Early applicant (3 days or less and 3 opens or fewer), Older or popular
  (over 21 days or 15 or more opens), otherwise Some interest. The chip shows only that; what it
  rests on, and that applicant counts are not public, is in its tooltip and under More.

## Work evidence on the profile (`work_evidence.py`, 2026-12-24)

The first slice of the claim-to-evidence passport. The profile's "Your evidence" card reads the person's own public
GitHub work with the token of the account they signed in with or connected through Clerk (no typed usernames, so
nobody can attach someone else's work). Ownership is the numeric account id, because logins can be renamed and reused.

| Work | Backs a skill when |
| --- | --- |
| Pull request | merged, author id equal, and the repository is someone else's or another account merged it |
| Own repository | commits dated in 4 or more weeks and over half of the last 300 non-merge commits |
| Fork | it has commits of theirs on one of its first 20 branches |

A skill is backed only by files the person changed in that work: the file type, plus imports and dependencies in the
lines they added. Lockfiles, vendored, generated and minified files are left out. Topics, descriptions and a
repository's main language no longer count. Unlinked commit emails and thin history are stored as `unknown`, shown as
"could not tell", and never count against anyone. Each fact stores its page, the check version and when it was read.
Merge dates are GitHub's. Commit dates are set by the author's machine, so the text says "dated in N weeks".

One refresh makes at most 60 requests (`MAX_REQUESTS`). When GitHub fails, the last result stays with its date.
Stored in `work_evidence`, shown only to the person, removed with the account.

## Shifts they can work (#81, 2027-01-03)

`user_preferences.shifts` holds some of day, evening, night, rotating (`shift_tags.CLOCK`; weekend and PRN are not asked). The question
sits on the "What kind of role?" screen and is shown only for fields where work comes in shifts (`SHIFT_FIELDS` in `app.js`) or to someone who
has answered it. Most postings say nothing about shifts, so the saved answer moves only roles that state other hours out of the exact
matches (`shift_tags.clashes`; `feed_index.sections`, `feed_exact_sql`, and minus 15 in the scorer). The chip in the filter pane is stricter:
it keeps only roles that state one of the shifts picked, and it wins over the saved answer. All four, or none, mean any.

## Work history (`work_history.py`, #49 and #77, 2027-01-02)

The jobs a person has had: `{title, employer, start, end, category}`, at most 20 (a date is `YYYY-MM`, or `YYYY`
when no month was given), in `user_preferences.work_history` (one JSON
column, so account deletion and the data export cover it without a second list). Three ways in: a résumé or LinkedIn export
(`parse`, a dated line with no job title is dropped), the editor behind "Work history" on the profile and on the résumé summary,
and `update_my_profile` / `POST /v1/me/profile`. It is not an onboarding question. `clean` runs on every save and works the
category out from the title; a client's own category is ignored. A save without the key keeps what is stored, `[]` empties it.

It only orders. `feed_index` adds up to 6 points for a role in a field they worked in (3 under a year or with no dates; a
top-level category such as `engineering` earns nothing), half as much for work next to it (a security architect's years count for
the rest of security), and 2 more when such a role is at a former employer. A former employer alone earns nothing, and a role is
lifted only where it is already in the fields they asked for. Together that is no more than one matched skill. Eight profiles on
4,151 real roles (2 January 2027): no role entered or left any feed, and nothing moved for people with no history or one in
another field. The card's asks list says why: "You have worked as ..."
or "You have worked at ...", in the person's own words.

The browser leaves the history out of `/api/jobs` (`feedUrl`), because addresses are logged; `with_work_history` reads it from
the saved profile. `WORK_HISTORY_SCORING=false` turns the ordering off and keeps the data.

A file that keeps jobs in fields of their own is not read from its text: `resume_parser.structured_history` takes title, employer and dates
as written from a LinkedIn export's `Positions.csv` or a JSON Resume, and the years of experience are added up from those jobs alone. Of eight
awkward ones, reading the text lost two, named four wrong employers and took two certificates for jobs.

A JSON Resume file (`.json`, jsonresume.org) is a fourth way in: `extract_text_from_json_resume` lays it out as the lines the
parser already reads and leaves out the email, phone, address and links.

Skills come from `listed_skills`: a phrase, or a name with its own capitals, anywhere; an ordinary word ("Statistics", "R") only
as an item of a list. Before 2 January 2027 a comma after a skill hid it, and 1,313 of the 1,819 skills we offer were not read
from a comma-separated line; 7 are missed now (one- and two-letter names with no second skill beside them).

Measured before it was switched on, eight profiles, with and without history: the same set of roles every time. On 4,151 real
roles from 40 boards, six top tens were unchanged, a backend engineer's top ten was reordered by one role, and an account executive's went from
accounting and facilities roles (all filed under business) to ten account executive roles. On 810,000 roles the time per feed did not change.

## Hub pages built ahead of crawlers (2026-12-24)

A `/jobs` page with no saved copy is built on request, `HUB_COLD_RENDERS` at a time, and the rest answer 503.
Search Console counted 43 server errors and Bing reported limited crawl capacity. `prewarm_hubs()` builds every
listed page that has no saved copy, one every `HUB_PREWARM_PAUSE_S` seconds, never waiting for a render slot, at
start-up plus ten minutes and every six hours after.

## Stand-in fonts and the old `auth` parameter

`src/app.css` names a resized Arial after each web font (`Bricolage Fallback`, `Hanken Fallback`). Without them the
landing headline is first set in Windows' wide weight-800 face: two lines, then one, and the buttons move 86px. Desktop
layout shift was 0.37 at the 75th percentile in December 2026; reproduced at 0.23 to 0.44 and 0.005 with the stand-ins.
A new `font-family` that names a web font needs its stand-in too (`tests/test_landing_paper.py` checks).

`/api/jobs?auth=national|international` is turned into `routes` on arrival, so the in-memory index answers it. It used
to fall through to the SQL feed, up to 28 s on 810,000 rows.
