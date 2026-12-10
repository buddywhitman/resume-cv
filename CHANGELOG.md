# Changelog

Every production release, newest first. Generated from each promotion pull request (docs/releasing.md); edit the PR body, not this file. Versions before 1.0.0 are weekly roll-ups reconstructed from the git history (scripts/release/backfill_changelog.py).

## [1.2.0] - 2026-12-10

**A phone-first feed, one pin per campus, and saved roles that stay saved**

This release redesigns the feed for phones and makes the map more truthful about where an employer actually is. Roles you save now survive reloads and swipe sessions.

### Features

- **Phone feed toolbar** — View, sort and filter controls shrink to icons on one slim row. Filters open as a full-screen drawer, and the swipe stack is simply called Cards.
- **Swipe screen** — One count that follows the deck, skip and save as small icons beside a larger Apply, overlays that appear on the side you swipe towards, and a taller card.
- **New view icons** — The table and deck views have their own icons, on desktop as well as phones.
- **Roles at every office** — A posting that names only a country now appears at each of the employer's offices there, and an office pin lists only its own roles plus the general ones.
- **Campus pins** — An employer's neighbouring buildings merge into one campus pin: 1,499 offices became 1,120 campuses.
- **Real office pins in 27 more cities** — , matched on English place names.
- **In-app changelog** — A sparkle button beside the settings gear, and in the menu, lists every release.
- **Telegram channel posts** — Once the channel is connected, fresh, verified-live roles are posted to the community channel, one per employer, formatted with place, level, pay and an Apply link.

### Bug fixes

- **Saved roles stay saved** — Bookmarks persisted only in memory; they now survive reloads and swiping, and the swipe deck no longer shows a role you saved.
- **Honest "checked" wording** — Cards now say "Live on Greenhouse · confirmed 2d ago", measured from the last time we saw the posting, not the first.
- **Doubled counts** — Same-named offices were counted twice on the map.
- **Ultimate phone header** — Ultimate members no longer see an Upgrade button, and search and the menu share the logo's row.
- **Map close button** — The cross is visible in dark mode.
- **Tracker answers** — Yes and No on an application now report an error instead of failing silently.

### Under the hood

- **Production no longer restarts when the live files already match a release; promotions of code beta already tested skip repeated suites.**
- **Releases are versioned from pull-request titles; release notes become the changelog and the GitHub Release.**

## [1.1.0] - 2026-12-10

**Roles at the office they belong to**

The map now places roles at real company offices, opens where you are, and asks before using your location.

### Features

- **Real office pins** — companies' actual buildings from OpenStreetMap, in 27 cities, each one a pin. A role that only names a city shows at every office the company has there.
- **Opens near you** — the map starts on the densest nearby area, using your approximate location, or your exact one if you allow it. Near me asks first.
- **Use with AI** — connect Claude, ChatGPT, Codex, GitHub Copilot or Cursor to your profile, with logos and marketplace links.
- **Free plan counts every role you view** — the 10 free roles are counted across the feed, map and swipe; when they are used up, a sign-in or upgrade prompt slides up.

### Bug fixes

- **Doubled counts on the map** — buildings with the same name were counted as one pin, so a company showed ten times its roles.
- **Cookie banner buttons** — Decline and Accept now sit together on phones instead of wrapping.
- **Map fits the screen** — the map card is sized to your viewport on phones, tablets and desktops.

## [1.0.0] - 2026-12-09

**Where the changelog begins**

Employed by Guaq AI is live at jobs.guaqai.me. Every release since the first commit of the product (July 2026) is listed below, reconstructed from the git history, newest first.

### Features

- **Live roles from employers' own boards** — every role is read from the employer's applicant-tracking system and removed when the employer takes it down.
- **Feed, filters and profile matching** — your profile decides what you see; filters narrow it for one visit.
- **Job map** — roles by city and company, with clustering.

## [0.20.0] - 2026-12-08

**Beta channel - preview container, own database, weekly promotion to…**

8 changes shipped this week (2 features, 1 fixes). Reconstructed from the commit history.

### Features

- **Deploy: beta channel - preview container, own database, weekly promotion to main**
- **B2b: tag orgs with an audience, enforce it server-side, add per-audience help**

### Bug fixes

- **Audit: twin query grouped by a constant; strip legal suffixes from employer names**

### Improvements

- **Private/public markets rename, combobox pickers, search, portfolio mode, concept fix**
- **University outreach: abroad lists, visa-aware report, MAHE/Amity on hold**
- **Read every board daily; Bengaluru coverage audit and repairs**

## [0.19.0] - 2026-12-06

**Enterprise header, live day counts, more skill categories, root links…**

32 changes shipped this week (7 features, 16 fixes). Reconstructed from the commit history.

### Features

- **B2b: enterprise header, live day counts, more skill categories, root links to /hiring-intelligence**
- **Gtm: wave 2 leads (government, VC/PE, markets, more universities and countries), day 1 sent**
- **Blog: cookieless server-side blog_view events; isolate deploy and issuer-size checkouts**
- **Email: batched application reminders within the shared Resend daily budget**
- **Email: weekly/monthly cadence and daily digest cap (Resend free tier)**
- **Intel: close persona known gaps; update API, CLI, MCP and docs**
- **Gtm: segment page links, touch 2-4 follow-ups, CRM export**

### Bug fixes

- **Feed: demote commission insurance agencies, reject directory pages, read ISO3/state remote strings**
- **Ci: blog publisher and secret scan get their own checkout; add blog watchdog; queue 6 posts**
- **Read robots.txt per RFC 9309; stop silent handler crashes and lost checkouts**
- **Targets: Dollar General on Oracle; fallback health keeps the API error**
- **Scraper: reconnect to Postgres after the server drops the connection**
- **Scraper: a local DNS outage no longer marks 1,770 targets as errors**
- **Stop jobsyn 429s retiring live listings; quieten expected errors**
- **Billing: explain plan-change 409 (payment still processing)**

### Improvements

- **Intel: load shedding, stale-while-rebuild, cached B2B pages; staff workspace link; directory .gitattributes fix**
- **EvidenceRank phase 0: stored descriptions, evidence layer, liveness, PersonaBench, Actions offload**
- **Read-only staleness and cross-board twin audit, run on the edge node**
- **B2B workspaces for universities, government and investors**
- **Intel: monthly issuer size refresh**

## [0.18.0] - 2026-11-29

**Funding stage for private employers from Crunchbase, verified by…**

3 changes shipped this week (0 features, 0 fixes). Reconstructed from the commit history.

### Improvements

- **Funding stage for private employers from Crunchbase, verified by domain and name**
- **Fix stale issuer symbols, schedule the monthly issuer-size rebuild**

## [0.17.0] - 2026-11-19

**+evidence-mined catalogue terms from 40k real JDs (finance, law…**

21 changes shipped this week (10 features, 9 fixes). Reconstructed from the commit history.

### Features

- **Skills: +evidence-mined catalogue terms from 40k real JDs (finance, law, people, data/AI, trades, design...)**
- **B2b: /hiring-intelligence page, enforced trial clock, outreach packs, compliance audits**
- **Coverage: geospatial category + GIS skills + quant/HFT and geospatial boards**
- **Hubs: worldwide specialty hub /jobs/geospatial-gis-surveying + country cells**
- **Intel: firm size taxonomy + hiring_intel on hosted MCP, plugin 1.3.0**
- **Hubs: /jobs/high-finance and /jobs/big-law employer-set hubs**
- **Hubs: country cells for the high-finance and big-law sets**
- **Hubs: /jobs/new-grad hub with country and field narrowing**

### Bug fixes

- **Ci: unblock main - export skips missing tables, no consent banner under e2e_bypass**
- **Geospatial: scope --geospatial backfill; keep UK project/quantity surveying civil**
- **Billing: Pro->Ultimate upgrade via hosted payment link; log failed payments**
- **Feed: dedupe identical postings; title-named country for bare Remote**
- **Feed: residence-bound remote, years slack, foreign-place ranking**
- **B2b: clamp company posting_flow weeks to the trial history cap**
- **Tighten title-country rule to bare Remote / empty location**
- **Hubs: GROUP BY the l3 column so the hub index builds**

### Improvements

- **Robots.txt, EmployedBot UA, no stealth, deletion/export, token storage, retention**
- **Job-hunt machine: discovery, eligibility gate, tailoring, routines**

## [0.16.0] - 2026-11-15

**Add boards found by web search (CW, AtkinsRealis, WSP, NPCI…**

20 changes shipped this week (9 features, 8 fixes). Reconstructed from the commit history.

### Features

- **Targets: add boards found by web search (CW, AtkinsRealis, WSP, NPCI, Emergent, Mott MacDonald); liveramp to Ashby**
- **Targets: add Pramaana Labs (Ashby, 13 live roles) from the career-vault company list**
- **Intel: Skills & vendors and Data & API tabs, lifecycle card, dark-mode tables**
- **Intel: sectors and industries - sourced GICS/ICB/NSE plus labelled inference**
- **Datasets: bulk point-in-time Parquet panels at /v1/datasets, R2-ready**
- **Api: /v1/intel/* - the hiring-intelligence workspace over an API key**
- **Intel: hiring before earnings card; chain-link exported index**
- **Ingestion: Jobsyn (*.jobs) scraper + Jacobs**

### Bug fixes

- **Health: count-collapse floor 10 -> 50 so small-board hiring dips are not degraded**
- **Targets: 900s limit for 30 big API boards; drop 9 fabricated dead-host targets**
- **Targets: tokyo-electron reads its Workday board (tel/TEL-Careers, 38 roles)**
- **Feed: wait for saved profile before first feed request; target timeouts**
- **Feed: rank with the saved profile when the request carries no answers**
- **Targets: skip ubisoft careers-page target, covered by ubisoft2**
- **Seo: IndexNow key may only contain letters, digits and dashes**
- **Targets: repair dead-host targets instead of removing them**

### Improvements

- **Intel: memoise tagging breaks; warm the Skills tab's exact cache keys**
- **[ImgBot] Optimize images**

## [0.15.0] - 2026-11-05

**Add brand assets, certification notes, qualcomm systems doc and…**

3 changes shipped this week (1 features, 1 fixes). Reconstructed from the commit history.

### Features

- **Add brand assets, certification notes, qualcomm systems doc and helper scripts; update sprint notes**

### Bug fixes

- **Survive a database outage without sending users back to onboarding**

## [0.14.0] - 2026-10-27

**Fix Microsoft 365 validation ticket 5883814 issues**

1 changes shipped this week (0 features, 0 fixes). Reconstructed from the commit history.

### Improvements

- **Fix Microsoft 365 validation ticket 5883814 issues**

## [0.12.0] - 2026-10-18

**21 Zoho Recruit boards found by slug probe (ITC, OML, Qure.ai, STAGE…**

83 changes shipped this week (31 features, 43 fixes). Reconstructed from the commit history.

### Features

- **Coverage: 21 Zoho Recruit boards found by slug probe (ITC, OML, Qure.ai, STAGE, Meril, Lemon Tree, ...)**
- **Intel: city resolver reads keys in their employer's context (Maldives atolls, Queenstown NZ vs MD)**
- **Connector: your Employed account in Claude/ChatGPT + annotations.title + capability-aware widget**
- **Api: 50-call free trial of the connector until 2026-11-12; AI crawlers welcomed on public pages**
- **Onboarding: follow-ups from #132 (hours/contract split, CV flow, row select, re-upload)**
- **Coverage: LinkedIn journalism/film/creator India target; test follows workday max_jobs**
- **Intel: lifecycle reports same-day closes so rotating feeds are not read as fast fills**
- **Intel: 694 tickers from reviewed index constituents; symbols unique across exchanges**

### Bug fixes

- **Intel: market_export suppresses collapsed chains and coverage-affected 28d changes, removes stale rows**
- **Ui: drop third-party exceptions from PostHog, make the profile-gate overlay opaque and contained**
- **Health: workday transport retries, site-level host drift, no fallback for lapsed JazzHR tenants**
- **OAuth registration guards, SEO on every public page, video watch pages, blog tags, CI minutes**
- **Mcp: hide account tools from connections without account scope; self-correcting market_signal**
- **Connector: OAuth connections see the person's org seat; profiles carry comparable shares**
- **Connector: server text describes, never directs; carousel screenshots on jobs.guaqai.me**
- **Oauth: require the canonical MAC encoding so a revoked token cannot return as a variant**

### Improvements

- **Intel: cache the workspace's aggregates for 5 min; whole weeks only in the flow chart**
- **Intel: city resolver by n-gram dictionary lookup, 240 ms -> 0.02 ms per key**
- **Feed: warm the public caches before the server accepts traffic**

## [0.11.0] - 2026-10-11

**Structured Axiom events for every log, analytics event and request…**

118 changes shipped this week (46 features, 46 fixes). Reconstructed from the commit history.

### Features

- **Logs: structured Axiom events for every log, analytics event and request; resize handle on the shell**
- **Agents,ui: setup AGY/Claude/Codex/Copilot bundles, OAuth login flow, and profile button color styling**
- **India: 20 Workable boards from the India location search (50 proven; first 20 listed in the log)**
- **Ingestion: re-enable LinkedIn and Naukri under the 8-hour agreement; GTM and creator tagging**
- **Every city in the world for tagging and filters; referral contacts by level, stage, country**
- **Notifications: profile card to manage digest/updates per channel (email, Telegram, in-app)**
- **Blog,billing: automated SEO/GEO blogging infrastructure and upgrade modal active plan sync**
- **Email: v1.0 release campaign, styled with the platform palette; reusable campaign config**

### Bug fixes

- **Profile: relocate payout/notification cards into edit sheets; fix One Tap after sign-out; brand-accurate email headers**
- **Ingest: Teaching Vacancies fetches pages concurrently and keeps partial reads; NEOGOV flags partial reads**
- **Linkedin: targets take turns on the shared IP; back off on 429 instead of failing every keyword**
- **Dashboard: survive Postgres restarts, stop GET error paths crashing; request latency telemetry**
- **Billing: sync Dodo products to config: PPP off, tax inclusive, 20y period, localized prices**
- **Main's CI — em-dash replacement broke the YOE regex; CI manifest missing wordmark-dark.png**
- **Cards: Oracle tenant logos fall back to the employer; Full Time / Part Time / MNC labels**
- **Ci: wire postgres service to browser-e2e job and ensure dynamic i18n_core.js extraction**

### Improvements

- **fix+feat: referral codes/payouts/edit, plan-change UI, mandate ceiling, payout form, widen empty feeds, ops live signals**
- **Coverage defaults (education/work/visa/clearance), skills for every field, SR freshness prune**
- **Skip unchanged schema DDL at boot (no 90s deploy 502s); non-blocking fonts; load-test script**
- **Feed: warmed city tables no longer evicted; first feed after a build 2.5 s -> 0.22 s**
- **Feed: the employer index is built by the warm-up, not the first search; caching docs**

## [0.10.0] - 2026-09-30

**Npm/npx packaging for guaq-mcp + guaq CLI, with a GitHub-Release…**

28 changes shipped this week (9 features, 12 fixes). Reconstructed from the commit history.

### Features

- **Mcp: npm/npx packaging for guaq-mcp + guaq CLI, with a GitHub-Release publish pipeline**
- **Landing: re-record the hero video — full view, slower, real onboarding+filters**
- **Billing: real EUR/GBP/CAD/AUD pricing bands + payment edge-case hardening**
- **Landing: hero video take 2 -- real signup, resume shortcut, varied pacing**
- **Dashboard: company-wise job alerts (core — email delivery deferred)**
- **Skills: package the CLI as an installable Claude/Codex Agent Skill**
- **Dashboard: tier CTA confetti/upgrade-dialog + localize new strings**
- **Landing: hero video v2 with fullscreen-sound playback control**

### Bug fixes

- **Dashboard: scroll-away filter/detail headers, posted-within labels, domestic cities, real logos, subscription CTA**
- **Tests: cut() concatenation could swallow the next segment into a trailing comment**
- **Tests: force the second hamburger-close click past a CI-only actionability stall**
- **Tests: skip fullscreen-engagement assertions where the environment lacks display**
- **Ingestion: split scraper into its own container so deploys stop killing it**
- **Tests: seed dev_admin's users row before exercising application tracking**
- **Tests: check real fullscreen engagement, not the static capability flag**
- **Ingestion: repair 25 targets whose ATS tenant slug/platform had moved**

### Improvements

- **Mcp: guaq-mcp -> employed-mcp, matching the product's actual brand name**

## [0.9.0] - 2026-09-27

**Per-site DOM extraction for Apple/Google/Meta; fix a URL-validity…**

53 changes shipped this week (22 features, 29 fixes). Reconstructed from the commit history.

### Features

- **Ingest: per-site DOM extraction for Apple/Google/Meta; fix a URL-validity false positive**
- **Onboarding+ingest: Stage 5's last piece, nvidia/meta re-investigated, rate-limit backoff**
- **Onboarding: Stage 0 instrumentation and Stage 1 resume-shortcut, actually implemented**
- **Workable: let the board say who it is, instead of arguing that it must be**
- **Onboarding: a referral link skips the referral step, not just fills it**
- **Landing: pricing section, and the header/footer corrections asked for**
- **Onboarding: resume import fills the onboarding answers it can prove**
- **Profile: cards stop at six items instead of printing the whole list**

### Bug fixes

- **Onboarding+landing: session-URL cleanup, landing hamburger root cause, Clerk dev-key groundwork**
- **Ingest: Microsoft scraper actually paginates now; re-check nvidia/meta timeouts**
- **Ingest+landing: real boards for apple/google/meta, and the header corrections**
- **Theme: dark mode now persists, and OS dark-mode visitors get it by default**
- **Dashboard: a late Postgres no longer leaves the site permanently DB-less**
- **Onboarding: ticking a country no longer throws you into the next column**
- **Feed: the filters pane had no way to close it on half of desktop widths**
- **Ingest: amazon and microsoft were pointed at pages that never had jobs**

## [0.8.0] - 2026-09-14

**Track applications with status pipeline and per-stage remarks**

15 changes shipped this week (9 features, 5 fixes). Reconstructed from the commit history.

### Features

- **Saved: track applications with status pipeline and per-stage remarks**
- **Onboarding: autosave every step, per-step URLs, back-button support**
- **Onboarding: Typeform-style auto-advance for single-click answers**
- **Onboarding: progressive disclosure for the engagement-type step**
- **Feed: compact Apply button beside the verified badge on cards**
- **Ux: reassuring copy, enterprise CTA rename, app header reorg**
- **Landing: replace hero mockup with a real product recording**
- **I18n: full-page translation for the consumer landing page**

### Bug fixes

- **Tests: repair pinning tests broken by this session's own template edits**
- **Sliders: make YOE/CGPA/Posted-within actually freely draggable**
- **Deploy: create each file's own subdirectory before copying it**
- **I18n: render real SVG flags instead of unreliable flag emoji**
- **Prod outage: lazy-import defusedxml to stop the crash-loop**

## [0.7.0] - 2026-09-13

**Account suspension/appeals, feed diagnostic, ops console accuracy…**

58 changes shipped this week (20 features, 31 fixes). Reconstructed from the commit history.

### Features

- **Admin: account suspension/appeals, feed diagnostic, ops console accuracy; fix a real onboarding crash**
- **Panel: point-in-time market panel — the foundation the investment-signal product needs**
- **Scrapers: Taleo and BrassRing; residency refusals; aggregator filter; audit trail**
- **Feed: three eligibility routes — ask how someone could take a job, stop assuming**
- **Scrapers: reach India's largest IT employers — TCS, Infosys, HCLTech, Cognizant**
- **Feed: progressive loading, and an enterprise entry point in the landing header**
- **Signals: vendor share-of-wallet taxonomy and the cross-sectional signal layer**
- **Entities: company strings -> issuers and tickers, 48% of postings joinable**

### Bug fixes

- **App: a hung Clerk.load() presented as "no jobs match you" — plus the metric that would have caught it**
- **Rbac: signing in as the owner landed on onboarding — platform roles, and a guarded intel workspace**
- **Targets: Oliver Wyman was a mis-resolved Lever slug; its parent group's board recovers 1,927 roles**
- **I18n: move the language select into the collapsing nav; stop the filter suite going quiet**
- **Intel: company drill-down 500'd for every input; workspace now reachable and tested**
- **Feed: 'abroad, sponsors a visa' returned 0, and remote-in-a-country read as global**
- **Ui: header layout, and real keyboard navigation with focus that survives a render**
- **Tagging: Go was the #1 in-demand skill because \bgo\b matches the English verb**

### Improvements

- **Trigram search indexes, leak-proof DB pool, and 14 orphaned test modules into CI**
- **Runner: detect a GitHub runner that is alive but has stopped accepting jobs**

## [0.6.0] - 2026-09-06

**Real URLs per screen, cool-only palette, filter controls where…**

24 changes shipped this week (6 features, 18 fixes). Reconstructed from the commit history.

### Features

- **App: real URLs per screen, cool-only palette, filter controls where filtering happens**
- **Usajobs: real USAJOBS Search API integration, one feed for all US federal agencies**
- **Onboarding: popularity-sorted cards, an exhaustive skills cascade, Manage Alerts**
- **Taxonomy: curriculum-board nesting for teaching, and real sources for it**
- **Targets: add UK/EU/Canada/Australia/India national job portals**
- **Targets: add 13 major Indian PSUs (Maharatna/Navratna)**

### Bug fixes

- **Tagging: title beats benefits boilerplate for employment_type, dedupe jpmc/raytheon targets**
- **Deploy: mount the app directory instead of docker cp, and stop requirements.txt drifting**
- **Targets: production verify_targets run — 42 removed, one bad migration reverted**
- **Targets: repair hal/orf/ecole/georgia/uiuc/ntro with user-identified real orgs**
- **Ui: a mobile-only control was showing on every screen, and night mode glowed**
- **Stats: remove hardcoded fallback numbers from /api/stats/live, add caching**
- **Targets: repair 8 more fabricated research-govt URLs, dedupe ifri-france**
- **Targets: repair arm/ad/fi/ni, confirms a documented-but-unfixed mismatch**

## [0.5.0] - 2026-08-30

**Ask every endpoint whether it still exists, and refuse to delete on a…**

76 changes shipped this week (24 features, 32 fixes). Reconstructed from the commit history.

### Features

- **Targets: ask every endpoint whether it still exists, and refuse to delete on a dev DB**
- **Scrape: implement SAP SuccessFactors, declared for nine employers, never written**
- **Api: profile-driven eligibility, category filtering, real paywall, Dodo billing**
- **Inference: sponsorship as a probability, because postings almost never state it**
- **Taxonomy: nested job categories, a cross-employer seniority map, campus boards**
- **Coverage: 96 new MNC targets across industries and geographies, 29,596 roles**
- **Extraction: scan the whole job description, and fetch it where sources don't**
- **Sentry, PostHog, Dodo products, account merging; make the backfill resumable**

### Bug fixes

- **Deploy: ship target_resolver.py and targets.json — neither ever reached production**
- **Scrape: Workday paginated forever and every large tenant timed out with zero rows**
- **Retag: a title-only pass must fill gaps, never overwrite what a description found**
- **Ingest: block talent-community pages and press releases; repair corrupted regexes**
- **Coverage: the LinkedIn scraper was hardcoded too, and two fabricated aggregators**
- **Ingest: a role id in the query string is a specific posting, not a landing page**
- **Close the region-restricted remote leak and a split-refusal visa false positive**
- **Filters: push field/location/city into SQL — chips reached 0.6% of the corpus**

### Improvements

- **perf+feat: gate every domain matcher on derived literals; rewrite YOE extraction**
- **Targets: route 41 major employers off dead careers pages onto their real ATS**
- **Targets: repair 14 more employers by detection, and bound Phenom pagination**
- **Targets: Barclays, Stellantis and UPenn Workday sites, found by search**
- **Targets: recover the Phenom refNum for 7 employers producing nothing**

## [0.4.0] - 2026-08-23

**Real new-grad tier, title-position domain ties, live Workday…**

27 changes shipped this week (6 features, 16 fixes). Reconstructed from the commit history.

### Features

- **Classify: real new-grad tier, title-position domain ties, live Workday verification**
- **Ingest: per-target health tracking, description-driven tagging, jsonb insert fix**
- **Ingest: classify at ingest, and stop asking upstream only for entry-level roles**
- **Coverage: repair broken targets by routing them to the ATS they actually use**
- **Self-healing: act on target_health, and run the self-improving skill loop**
- **Coverage: discover company boards from job URLs we already ingested**

### Bug fixes

- **Dockerfile installs from requirements.txt (was silently missing PyJWT/rapidfuzz)**
- **Retag: Json-adapt certifications in the backfill UPDATE too; de-flake feed audit**
- **String dataclass annotation broke module import under a synthetic module name**
- **Eligibility: surface the signals the tagger extracted and the API threw away**
- **Wire up two sold-but-unreachable features; revive dead scraper integrations**
- **Scrape: SmartRecruiters truncated every large employer at exactly 100 roles**
- **Sync Clerk Billing to Postgres via webhook, fix responsive header/CTA bugs**
- **Feed: 65% of listings were not jobs, and 19.5k real ones were unreachable**

### Improvements

- **Target pruner - two thirds of targets.json points at domains that never existed**
- **security+debt: real auth, honest B2B data, consolidated schema/classification**
- **Scrape: run targets concurrently - a full pass took 7h against an 8h cron**
- **Targets: 4,962 mostly-fabricated -> 2,143 verified**

## [0.3.0] - 2026-08-06

**Ingest 35+ global non-tech MNC targets across Banking, Consulting…**

52 changes shipped this week (33 features, 12 fixes). Reconstructed from the commit history.

### Features

- **Targets: ingest 35+ global non-tech MNC targets across Banking, Consulting, Pharma, Law, Creative, FMCG & Industrial Ops**
- **Targets: scale global company target registry to nearly 5,000 targets (4,939 total companies) across all 8 sectors**
- **Security: implement DRM watermark anti-piracy, anti-VPN PPP verification, and max 2 device session limit enforcement**
- **Ingestion: add hybrid parameterizer with deterministic regex rules and zero-cost Groq LLaMA3 fallback**
- **Tagger: add hierarchical progressive parameterization engine with tech stack extraction and confidence scoring**
- **Aggregator: add multi-source job board aggregation engine for Remotive, RemoteOK, HN, and global job feeds**
- **Ats: add parallel HTML signature scanner to auto-detect hidden ATS endpoints across custom corporate portals**
- **I18n: add Top 100 Global Economies country classification engine and 50+ Language Auto-Translation widget**

### Bug fixes

- **Audit: primary domain classification, multi-market location scope, and 100% mathematical breakdown consistency**
- **Http: implement do_HEAD in DashboardHandler to resolve Nginx 502 Bad Gateway upstream health probe failures**
- **Cache: enforce Cache-Control no-store headers across all dashboard HTML and API endpoints**
- **Db: add missing fuzzy_exists method to DB class in scraper.py to fix insertion failure**
- **Http: restore send_html method name in DashboardHandler to resolve AttributeError**
- **Phenom: return None on missing ref_num to enable Playwright HTML fallback**
- **Http: send valid 200 headers for do_HEAD requests in DashboardHandler**
- **Noise: filter out non-job navigation links and add DB noise cleaner**

### Improvements

- **docs & feat: add referral contact dorking, Levels.fyi compensation benchmarking, and update platform vision docs**
- **Scraper: optimize RedditScraper headers and detail fetching to prevent 403 blocks**

## [0.2.0] - 2026-07-27

**Fix false-positive YOE and PhD regex exclusions for intern roles**

1 changes shipped this week (0 features, 1 fixes). Reconstructed from the commit history.

### Bug fixes

- **Scraper: fix false-positive YOE and PhD regex exclusions for intern roles**

## [0.1.0] - 2026-07-26

**Multi-threaded dashboard, zombie process reaper, 45s hard timeouts…**

1 changes shipped this week (1 features, 0 fixes). Reconstructed from the commit history.

### Features

- **Multi-threaded dashboard, zombie process reaper, 45s hard timeouts, and comprehensive documentation**
