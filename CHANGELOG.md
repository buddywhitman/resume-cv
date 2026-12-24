# Changelog

Every production release, newest first. Generated from each promotion pull request (docs/releasing.md); edit the PR body, not this file.

## [1.8.6] - 2026-12-24

**Intel: film player, transcript and video metadata on every landing pag**

Released 2026-12-24. 74 new feature(s), 59 bug fix(es).

### Features

- **Intel: film player, transcript and video metadata on every landing page**
- **Mcp: record connector tool calls in PostHog MCP Analytics**
- **Seo: title the cooling-period post with the words people search**
- **Landing: say what the button does, reassure underneath, and record every sign-in tap**
- **Seo: a sign-up button people can see on job hub pages, a phone bar and a follow-on link**
- **Email: remind people of roles they kept that are still open, and write to older quiet accounts**
- **Jobhunt: eligibility rejects required spoken languages and time-zone windows that exclude India**
- **Email: send new free accounts their matches when they stop coming back**
- **Campus: batch report page, syllabus skills and the weekly email (BL-22 slice 2, part B)**
- **Map: place employers in their tech park from published tenant lists**
- **Map: make the map the whole window, with the header and panes floating over it**
- **Hubs: track the /jobs pages in PostHog and offer Pro plans on them**
- **Billing: drop 5-year plans; show annual prices as set in Dodo**
- **Jobhunt: contacts, emails, eligibility and one publish procedure for the Apply Queue**
- **Intel: who just started hiring for a tool, at /intel/adopters/<tool>**
- **Campus: pilot invite links and student seats (BL-22 slice 2, part A)**
- **Feed: job-board re-posts yield to the employer's own posting (D1)**
- **Intel: make /intel the data-engine front door**
- **Hubs: visa sponsorship by field at /jobs/visa-sponsorship/<place>/<field>**
- **Index: product head-to-head pages at /index/vs/<a>-vs-<b>**
- **Briefs: shareable VC and placement briefs, weekly reel data pack**
- **Intel: cut the B2B pages to what each buyer needs to read**
- **Seo: an employer page for every employer with 10+ live roles**
- **Landing: cut the landing and /intel copy to what sells**
- **Campus: skill-gap telemetry page with role views, prep steps and white-label placements**
- **Links: campaign and persona deep links, map-first hero for reel traffic (D3)**
- **Campus: campus pilot demo page and pilot requests (BL-22)**
- **Intel: demo video pages and cinematic audience heroes**
- **Pricing: exit question, price survey and fake doors (BL-20)**
- **Tracker: Weekly Hunt Plan, with opened roles to confirm (BL-16, BL-13)**
- **Feed: Today's list, why this role and an odds proxy (BL-15)**
- **Onboarding: deadline and US work-status questions, experiment exposure (BL-17, BL-19)**
- **Index: CC BY 4.0 licence, CSV, WebSub push for Google, one cached site stylesheet**
- **Analytics: close the BL spec gaps (first touch, sign-in failures, referral contacts, visa labels, payer reconciliation)**
- **Feed: show which asks a role meets, behind an info icon on the "Meets N of M asks" badge (D2)**
- **Billing: monthly and yearly side by side on every paid plan; stop selling the 5-year plan (D7, BL-09)**
- **Index: make /index the page answer engines quote for job-market questions**
- **Map: sign in before Apply for signed-out visitors, with a kill switch (D6)**
- **Analytics: alert and digest funnel, from alert sign-up to send, open, click and return (BL-14)**
- **Analytics: restore server-side PostHog, billing and funnel events, consent-gated GA4/Clarity mirror**
- **Index: wide interactive Hiring Index chart with zoom, pan and point-in-time readout**
- **Feed: randomised rank swap to measure position bias (off by default)**
- **I18n: translate the remaining 27 toasts (every literal toast now goes through tl)**
- **Evidence: JobGraph propagation and rule ledger, offline (phase 4 groundwork)**
- **Evidence: additive IPS intent model, offline (phase 3 groundwork)**
- **Evidence: epistemic type per field, calibration, active-learning sampler (phase 2)**
- **I18n: translate 46 toasts**
- **Design: tokens.css, type scale, colour constants and a ratchet test**
- **I18n: translate static title and aria-label text via data-tl-attr**
- **I18n: translate posting-pay tooltips and chart-limit toasts**
- **Evidence: store category top-3, margin and basis in the evidence trace (EvidenceRank phase 2 start)**
- **I18n: translate card, map pane, swipe and toast text into 15 languages; map reuses the card share icon**
- **Docs: fold Docs into the shared public header**
- **Landing: one bold hero, then paper with a real posting as the product shot**
- **Site: one public header with job-seeker and organisation entry points**
- **Auth: theme Clerk sign-in in the site system and name its dialog**
- **Seo: job pages show phrase stat tiles and 32px link rows on touch**
- **Intel: one bar holds the time window and saved views across tabs**
- **Intel: empty tables say why they are empty and when they fill, with no headers or CSV**
- **Intel: "Workspace: X" switcher; the sidebar lists only that workspace's pages, in tour order**
- **Intel: entry-level weekly line and Cite on every figure; flow history starts on a well-read panel week**
- **Intel: audience choice inline above the data, pre-selected from the audience page**
- **Feedback: one 36px upvote toggle with the count inside, sorted by votes**
- **Referrals: the screen uses the app's quiet system, link and copy button first**
- **Profile: completeness line, impact order, one Add button per unset answer, upsell last**
- **Intel: phone header is logo, account and a menu; audience, workspace and organisation move into the drawer**
- **Onboarding: category, region and skill trees fill the column as two panes**
- **Onboarding: explanations are one plain sentence with a Why-we-ask toggle**
- **Onboarding: one sticky action bar with the live match count beside Next**
- **Intel: group sidebar into Explore and Account, fold saved views behind a disclosure**
- **Feed: pin Save/Apply in the detail pane, one Apply on desktop, plain-words visa estimate**
- **Feed: cards say "Meets N of M asks" instead of a bare match percentage**
- **Evidence: wire employer boilerplate into ingest, in shadow**
- **Map: real coastlines, and a 0.5-degree land grid for country maps**

### Bug fixes

- **Ci: browser suites wait for their server to listen and to exit**
- **Ci: wait for the test server to listen instead of sleeping three seconds**
- **Plugins: the public mirror ships only the icon and names no other image**
- **Ui: solid swipe stamp colours and a readable note under the lucky button**
- **I18n: language bar clears the translated consent banner**
- **Matching: a job under the degree line no longer marks it unfinished; keep crawlers off /cdn-cgi/**
- **Ui: readable swipe stamps and blog tables in both themes; the swipe hint cannot scroll the page**
- **Matching: courses are not degrees, internships are not experience, test roles stay test roles**
- **Filters: one clear way out of the phone filter pane**
- **Onboarding: quieter phone controls and type-to-find skills**
- **Onboarding: drop the referral screen, infer work authorisation, no landing flash on sign-in**
- **Billing: free accounts see their top 15 everywhere and apply to 10 roles a day**
- **Analytics: stop counting landing visitors as stuck on the résumé step**
- **Intel: precompute adopter tool pages, 503 instead of 404**
- **Scout: keep US in-office roles out of new-grad and forward-deployed searches**
- **Consent: translate the analytics banner and keep it readable in every language**
- **Feed: show Apply on cards at desktop widths**
- **Feed: widened-feed message is a closable line above the feed, not a toast**
- **Site: use the desktop's width for legal, docs, blog and index text**
- **Index: measure language share against every language, show real names**
- **Ci: keep demo videos across beta deploys**
- **Legal: bring the legal pages in line with the product; one-row topic filter on /blogs**
- **Perf: crawlers on /jobs hubs can no longer stall the feed**
- **Privacy: disclose email open and click tracking; drop an OAuth client secret from sprint notes**
- **Résumé links, in-app sign-in, signed-out checkout, paywall timing, jobs-first landing, UX rules in CI**
- **Intel: setup wizard focuses its heading so no suggestion list covers Finish; e2e settles lazy cards**
- **A11y: warning button contrast to 5:1**
- **Map: faster map, loading state and report/share in the roles pane; swipe stamps; pager for free accounts**
- **Privacy: PostHog sets no cookie before the analytics banner is accepted**
- **A11y: app type starts at 12px; no focus ring on programmatically focused headings**
- **A11y: landing main, footer and docs headings, account popover role, contrast**
- **Consent: the analytics banner is a thin bar on phones**
- **Intel: compare's starter set is an inline note, not a toast over the controls; ticker names title-cased**
- **Intel: an employer whose new board we just started reading is not a new entrant**
- **Intel: style the in-page report preview (heading, KPI tiles, tables) and keep table headers whole**
- **Intel: one toolbar row for collapse/expand/print, KPI tiles for the entry-level headline, Cite in the tile flow**
- **Intel: Cite buttons sized and placed for touch; print button no longer wraps the KPI grid**
- **Intel: honest growth baselines, visa tagging break, programme-scoped curriculum check**
- **Intel: readable organisation switcher in dark mode, narrower workspace picker on phones**
- **Intel: country names, phone header, seeded defaults for empty pickers, quieter print button, thesis scatter needs five points**
- **Onboarding: action bar is one 60px row; Skip and jobs-now move out of it**
- **Feed: one-line visa estimate; sponsorship nudge inline in the Visa group**
- **Filters: an unfilled profile section is one inline row, not a blurred lime gate**
- **Ui: empty states offer the next step as a button**
- **A11y: aria-current on selected cards, focusable code blocks, inert gate body, labelled table header**
- **A11y: main landmark, h1 and per-screen title in the app shell**
- **Copy: datasets count is seven and the free cap is ten**
- **Security: account deletion also clears users.verified_email**
- **Security: check the device limit before recording the device**
- **Security: encrypt referral payout details at rest and mask them in the data export**
- **Pricing: legacy PPP endpoint reports discounted countries as eligible**
- **Alerts: schedule the company-alert email run, which nothing ran**
- **Auth: Sign out always leaves the page, even on an expired session**
- **Security: salted admin password hash, no password in the log, no signing secret in source**
- **Oauth: a form-encoded token request is not logged as a broken JSON body**
- **Auth: a sign-in tap before Clerk loads opens the form when it is ready**
- **Onboarding: Skip saves the draft and moves the address like Next; Back keeps the address in step**
- **Api: the 10-key cap counts live keys, and a suspended organisation's keys stop**
- **Map: street map only, filters folded, attribution off the button**

### Improvements

- **Blog: AMD India jobs (24 Dec), India internships (25 Dec)**
- **Seo: job hubs serve their last render while a fresh one builds**
- **Intel: Overview holds every panel's height while it loads (CLS 0.42 to 0.007)**

### Under the hood

- **Onboarding: the multi-select hint is only on multi-pick screens; document the email settings**
- **Demos: GTM film for sales and marketing teams**
- **Demos: GTM story films, plus the demo fixes that missed #741**
- **Feasibility of updating the tracker from a job seeker's email**
- **Nothing pushes to protected main or beta; one shared data-PR action**
- **Research: sponsor-record match spike (BL-21)**
- **Gate: a job cancelled by a newer Scraper CI run on the same commit is pending, not failed**
- **Stop red PR gates on superseded commits; full CI on the full-ci label; scope area-only browser suites**
- **Jobhunt: single branch is jobhunt**
- **Ci: performance budgets, DB query plans, docs/surface drift guard**
- **Demos: re-record four B2B demos by role chapters; word-synced captions; tool tabs under More tools; news scene fix**
- **Ci: site-wide visual QA sweep in light and dark at four widths, plus the fixes it found**
- **Jobhunt: single jobhunt-mirror branch into beta; pluggable deterministic career-kb design**
- **Intel: scroll lazy cards into view instantly so they load on slow runners**
- **Intel: report waiting cards and unanswered reads when a tab never settles**
- **Intel: do not wait for lazy cards inside a collapsed card**
- **Intel: say which tab never settled in the responsive suite**
- **E2e: click the visible Apply button on wide desktop**
- **Referral: give the spawned server a test SECRETS_ENC_KEY; fix(intel): keep the phone org badge hidden**
- **Blogs: rebuild blog_data.py after merging beta**
- **Plan: ledger after slice 6, tokens, a11y, i18n and EvidenceRank phases 2-4**
- **Design: inline styles 321 -> 127 as utility classes; strip CSS comments from served HTML**
- **Intel: open the phone menu before reading the workspace picker**
- **Intel: open the drawer before using the workspace picker on a phone**
- **Dashboard: split template into src/shell.html, app.css, app.js (restructure slice 6)**
- **Voice: house copy rules, a test that guards them, and a measured claim in the landing CTA (16 languages)**
- **Plan: task ledger for the design brief and EvidenceRank**
- **Demos: overlay fixes reach batched /api/intel/batch answers; radar entrants approximate the new-board rule**
- **Demos: narration numbers checked against today's data; uncached calls get the overlay fixes too**
- **Always-running ci-gate check so auto-merge can arm on beta PRs**
- **Plan: ledger status for payouts, deletion, device limit and copy audits**
- **README and CLAUDE.md test counts, drop private address, ledger status**
- **Plan: task ledger status for security, monitoring and pricing fixes**

## [1.8.5] - 2026-12-13

**The job market today, on one public page**

The Hiring Index page now shows what is rising and falling across the whole job market each day. City search now finds a place under any of its spellings.

### Features

- **The job market today** — The index page shows the day's biggest risers and fallers across roles, skills, tech stacks, locations, experience levels, employers, work setup, education, industries and stated visa sponsorship. Each comes over the last 7 or 30 days, ranked by the size of the move. Tabs split the page by topic. An explorer table can be filtered by country, level, stack and direction and sorted by any column, and a view's link reopens it as you left it.
- **Light and dark mode on public pages** — A theme switch sits next to Sign in. Pages follow your device's setting until you pick one.

### Bug fixes

- **Rows looked empty in dark mode** — The index tables used dark text on a dark background and ran off the side of phone screens. They are now readable in both themes at any width.
- **City search missed other spellings** — In the API, CLI and AI tools, searching "Bangalore" missed every role listed as "Bengaluru": for one employer it found none of 121. In the feed, searching a nearby area such as Noida or Thane used to return its whole region. Other spellings and former names (Bombay, Calcutta, Gurgaon) now find the city, and nearby areas stay separate.
- **Referral copy** — The landing page promised cash and up to 50% off. Referrals earn coins worth up to 25% off your next payment, and the page now says so.

### Improvements

- **Five new guides** — VLSI and chip design jobs for freshers in India, how often postings state visa sponsorship (US, UK, Canada, Germany), NVIDIA India, Micron India, and Kolkata and Ahmedabad jobs for freshers.

### Under the hood

- **Index: daily `flow_snapshot` (one grouped scan, 120s cap), `/index/board.json`, `docs/dashboard.md` section.**
- **`taxonomy.city_spellings` is the one rule for city aliases (API, scorer, dashboard feed engine).**
- **Ingestion docs: refreshed the India graduate-employer gap list.**

## [1.8.4] - 2026-12-13

**index section pages, and public claims that now match the code**

Released 2026-12-13. 1 new feature, 4 bug fixes.

### Features

- **New Hiring Index section pages.** — `/index/skills` shows which skills employers are naming more and less (7 and 30 days, plus newly appearing ones), `/index/sectors` shows open roles and same-store change by sector, and `/index/vendors` shows each product's share of hiring demand within its category. They are built from the same daily snapshot as `/index`, so they add no database work, and each is in the sitemap and linked from the index.

### Bug fixes

- **The referral copy now says what we pay.** — The landing page promised "You keep 50% of everything a new user pays". Each friend who subscribes actually adds 99 coins in India or 1 elsewhere, taken off your next subscription payment, up to 25%. Fixed in all 16 languages.
- **The EmployedBot page is accurate about the browser.** — It said we use no headless-detection evasion. For a minority of sites that only render jobs in a browser we use a headless browser with an automation-masking plugin, which follows the same robots.txt and crawl-delay checks. The page now says so.
- **Session replay needs your consent.** — PostHog replay recorded every visitor from page load. It now starts only after you accept the analytics banner, which now mentions it. Event analytics are unchanged.
- **The index logs why a build fails.** — After a failed snapshot build it waits 5 minutes before the next attempt instead of retrying on every request.

### Under the hood

- **Visitors who decline or have not answered the banner are no longer recorded, so replay volume will drop.**

## [1.8.3] - 2026-12-13

**Index: static page, rebuilt once a day at a low-traffic hour, saved ac**

Released 2026-12-13. 1 new feature(s), 4 bug fix(es).

### Features

- **Index: static page, rebuilt once a day at a low-traffic hour, saved across restarts**

### Bug fixes

- **Accounts: merged accounts keep their tracker and followed companies**
- **Mcp: keep revoked OAuth tokens revoked across a restart**
- **Blog: the index reads more than 13,000 employer career sites, not about 5,000**
- **Index: a cold snapshot never holds a request; 503 with Retry-After while it builds**

## [1.8.2] - 2026-12-13

**Index: published track record, archive and frozen monthly issues**

Released 2026-12-13. 2 new feature(s), 1 bug fix(es).

### Features

- **Index: published track record, archive and frozen monthly issues**
- **B2b: live Hiring Index teaser on /intel**

### Bug fixes

- **Index: country names, skills ranked by share points, 90-day change with a short panel**

### Under the hood

- **Blog: how the Employed Hiring Index works**

## [1.8.1] - 2026-12-13

**Index: RSS feed and an llms.txt line for the Hiring Index**

Released 2026-12-13. 3 new feature(s), 2 bug fix(es).

### Features

- **Index: RSS feed and an llms.txt line for the Hiring Index**
- **Index: the Hiring Index at /index, with JSON and markdown twins**
- **B2b: serve the hiring-intelligence page at /intel (canonical), keep /hiring-intelligence**

### Bug fixes

- **Billing: price Dodo-unlocalizable countries in USD at their tier; high income never in the cheapest tier**
- **Targets: drop duplicate Amplitude board and stop repairs creating duplicates**

### Under the hood

- **Install commands point at the public Guaq-AI/employed-plugins mirror**
- **Release: releases are patches (1.8.0 -> 1.8.1); a minor or major needs the owner's approval**
- **Unit-tests run hosted by default; a self-hosted runner is opt-in via CI_SELF_HOSTED**

## [1.8.0] - 2026-12-13

**Office pins for far more employers, and a renewal email**

The job map now places many more roles at the employer's real office or tech park instead of the middle of the city, starting with India. A renewal that fails now tells you, with a link to fix your card.

### Features

- **Map: more roles pinned to the real office.** — About 1,500 offices for 580 employers in India (from OpenStreetMap), 797 tech parks, SEZs and industrial estates, and offices for about 4,000 employers in the US, UK, Germany, Canada, the Netherlands, France, Singapore, Ireland and the UAE. In a test over India's 25 largest cities, 17.6% of roles now land on an office (11.6% before) and 44.7% fall back to the city point (47.4% before).
- **Map: suburbs and neighbourhoods.** — A posting that names Koramangala, Gachibowli, Andheri, Hinjewadi or Noida Sector 62 now lands there, from 20,691 India place names. A name that could mean two different places stays at the city.
- **Map: head offices of private companies.** — For startups and private companies the maps miss, we now use the address the company itself filed: 157 US head offices from SEC filings, 55 UK registered offices, and 309 addresses from the global LEI register. An address is used only for a company's own premises, never a mailbox or a formation agent.
- **Billing: a renewal email.** — When a renewal payment fails, you now get an email that says the date your paid access ends and links to your card. If the payment still fails and the subscription goes on hold, you get a second email saying what is paused and how to restore it.

### Under the hood

- **Releases are the next minor only, at least 14 days apart. A major needs the owner's approval (`promote-beta.yml` `major` input).**
- **`unit-tests` takes its runner from the repository variable `CI_RUNNER`, so CI can run on the laptop or a cloud machine instead of the edge node, which serves production.**
- **The office, district and park data files were missing from both deploy manifests and are now listed.**
- **Tests: the tagging-cost guard is scaled by a reference workload, so a slower runner no longer reads as a regression.**

## [1.7.0] - 2026-12-13

**Maps that know the building**

### Features

- **Pins land on the tech park a role names.** — A location such as "Embassy Tech Village, Outer Ring Road" now puts the role on that park, not on the city centre. Tech parks, IT parks, SEZs and industrial estates come from OpenStreetMap, and the same park name in two cities resolves to the one nearby.
- **Whole-country office extracts.** — New hosted-runner jobs read every office, campus and plant of a country from OpenStreetMap and from Overture Maps places, India first, then 35 more countries. An office counts only when it is a real workplace of the employer, never an ATM, branch, shop or franchise agent.
- **Offices from employers' own postings.** — Where a job board publishes a posting's street address and coordinates (SmartRecruiters does), that address becomes one of the employer's offices on the map.
- **No more pins on every campus.** — When an employer has more than six campuses in a city and a posting does not say which, the role shows at the city or district instead of being copied onto every building.
- **Entry-level maps for each city.** — Big cities now have their own entry-level map page, linked from the city page.
- **Role cards on the map say what they don't know.** — Each role shows its work type and level, or "Work type not stated" and "Level not stated" when the posting does not say.
- **Clearer buttons under public maps.** — "Find roles for you" and "See the roles as a list" are now two separate buttons, stacked on phones.

### Bug fixes

- **The map's sign-in button no longer covers the map credits.**
- **"Warming up" instead of an error** — right after an update: the app says to try again in a few seconds rather than showing a failure.
- **Quieter crawler logs.** — A site's robots.txt refusal is logged once per site, not once per page.

## [1.6.0] - 2026-12-12

**Share a role, and your free ten always show**

### Features

- **Share any role.** — Every card and the detail pane have a share button beside Report. It copies the role's apply link and, on a phone, opens the share sheet with the same link.
- **Map filters in a side panel.** — Near me and "What can I apply for?" now live in a collapsible left panel, as in desktop maps, instead of sitting on top of the zoom buttons.
- **Digest notifications open your roles.** — A digest notice now has a See these roles button, and a tick over its icon marks it read.
- **Roomier detail pane.** — Tighter padding, more space around each section, smaller report and close buttons, and a width you can drag.
- **A friendlier 500 page** — , in the same voice as the 404.

### Bug fixes

- **Free accounts always see their ten roles.** — A free account could see "Nothing matches that yet" next to a count of hundreds when its day's roles had been spent elsewhere. The map now counts its own ten, and the feed moves on to the current list instead of showing nothing.
- **The map no longer covers itself.** — Every pin stays clickable; once your map roles are used, the pin's roles are blurred behind one upgrade prompt rather than a second banner across the map.
- **Account menu spacing** — and the theme and share icons now fill their row.
- **Docs, help and B2B pages use the full width** — instead of a narrow text column, and the footer community icons no longer overflow on phones.
- **Peer benchmark** — no longer fails with an internal error.
- **Removing a seat** — after an invite was accepted now removes the member from the organisation as well.
- **A failed payment notice** — no longer crashes the billing webhook.

## [1.5.0] - 2026-12-11

**The hiring map, now visible to AI assistants**

### Features

- **The hiring map is listed for AI assistants.** — Assistants that read our index now find the live hiring map next to the job pages, with a note that postings which do not state work arrangement or level are left out, never guessed.

### Bug fixes

- **Intel header** — no longer clips the audience pills or overlaps the logo on desktop.
- **Release promotion** — keeps working when the stored release token cannot write to the repository.

## [1.4.2] - 2026-12-11

**Find what you can apply for, faster first loads**

### Features

- **What can I apply for? on the map.** — Pick how you want to work (on-site, hybrid, remote) and how experienced you are, and the map re-counts every city for you. Postings that do not state either are left out rather than guessed.
- **Print or save any intel view as a PDF brief.** — Every B2B view can be turned into a one-page brief without its controls, with the method notes expanded, ready to forward to a committee.
- **Coverage stated where you read the numbers.** — Each B2B view now says how many employer boards and live roles it is drawn from, with aggregator copies excluded.
- **Try an example portfolio, and example peers.** — The empty Portfolio board and Peer benchmark each offer a one-click example.
- **A dot on your avatar** — for unread notifications and new releases.
- **A skeleton while your dashboard loads** — , with a few honest one-liners, and a friendlier 404 page.

### Bug fixes

- **No more landing-page flash** — when you are already signed in, and no ghost language picker in the phone header. Sign in now sits next to the menu button on phones.
- **The "by Guaq AI" byline is back** — in the header above phone width.
- **Remove on a saved role clears the bookmark** — as well as the tracker entry.
- **Intel workspace no longer stalls on cold views.** — A view that has to be built from scratch waits at most 25 seconds, then asks you to retry while it finishes in the background.

### Under the hood

- **The tech-park fetch tries Overpass mirrors, uses a longer timeout and fails loudly instead of recording an empty result.**
- **Added the December production saturation write-up to the deployment docs.**

## [1.4.1] - 2026-12-11

**Saving a role is instant**

### Features

- **Saved roles appear immediately.** — Saving a job now updates your tracker the moment you tap, then confirms with the server in the background.

### Bug fixes

- **Hung requests no longer freeze the app.** — Network calls now time out after 45 seconds instead of waiting forever, and a failed save rolls back cleanly.

### Under the hood

- **Added a Cloudflare Logpush to R2 script and runbook for long-term request-log retention.**

## [1.4.0] - 2026-12-11

**Tracker, upgrade and plans buttons stop freezing the site**

Buttons that open a sheet no longer lock the page, and the feed, account menu and cards are tidier.

### Features

- **Skip and report on cards** — on desktop each card has Save, Report and a close cross at the top right. Skip hides the role for this visit and the "X of Y jobs" count drops with it.
- **Account menu** — your profile, settings, what's new, notifications and docs sit in one dropdown, with dark mode and invite friends at its foot. On phones the profile entry expands inside the menu.
- **Newest and Best match beside the count** — the sort toggle sits right next to "X of Y jobs" on desktop.
- **Footer links** — Help and support, plus LinkedIn, Instagram, YouTube, Telegram, WhatsApp and Discord as icons.

### Bug fixes

- **Tracker, Upgrade and View plans froze the site** — the pop-up sheets were nested inside a hidden screen, so opening one blocked everything behind it. Fixed.
- **Newest roles now means newest** — the sort follows posting date, and the duplicate "related roles" banner is gone.
- **Free tier is 10 roles a day** — it was counted over 30 days.
- **Stale roles** — a role nobody has re-seen in 6 days no longer shows in the feed.
- **Plans sheet** — your current plan no longer repeats its own name in the card.
- **Map on desktop** — the grid and view names show correctly.
- **Slow B2B pages** — intel pages serve cached answers instead of waiting on slow queries.

### Under the hood

- **Zero-downtime reloads for the dashboard, blog publishing no longer restarts the container, and the liveness sweep plan job no longer fails on file permissions.**

## [1.3.0] - 2026-12-10

**A calmer header, denser cards, and a real changelog**

A tidier navbar with room to search, cards that show more roles per screen, and a release history that goes back to July.

### Features

- **Account menu and a wider search** — the theme toggle, settings, what's new and language now live in a menu under your avatar. Search takes the freed space, shows `⌘K` or `Ctrl K`, and that shortcut focuses it from anywhere.
- **"Use with AI" is the upgrade button for free accounts** — it sits next to your avatar without the sparkle, and opens the plans sheet if you are on the free tier.
- **Quieter navigation** — a dark "Use with AI" pill, borderless tabs, and the "by Guaq AI" byline moved out of the bar.
- **Denser cards** — less padding, Save next to Apply, and plain facts (type, field) as middot-separated text. Only the match percentage, new, visa and pay badges keep a box.
- **Filter panel cleanup** — the long explainer is now a "Matched to your profile · Edit" pill, and the two longest section names are shorter ("Visa & route", "Work mode").
- **Changelog timeline** — release notes are grouped by month with the latest release open, and history is filled in week by week back to July.

### Improvements

- **Map feels lighter** — marker rebuilds are throttled while you pan, and map pin data is cached for the tab.

### Under the hood

- **Browser suites updated for the avatar menu (profile, routing, onboarding).**

## [1.2.1] - 2026-12-10

**Faster recovery after updates**

A hotfix: after each update the site could take minutes to answer and the feed showed "Couldn't load jobs". It now comes back as soon as the server starts.

### Bug fixes

- **Pages and the feed recover right after an update** — while the server warmed up, every visitor who opened a jobs or map page triggered the same slow rebuild again, one after another. Pages waited up to two and a half minutes and the feed could fail to load. The rebuild now runs once and everyone waiting gets its result.

### Under the hood

- **Regression test that a cold /jobs, /map and map-pins index is built exactly once under concurrent requests.**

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

Employed by Guaq AI is live at jobs.guaqai.me. Releases before this one were not itemised; from here every production release is listed, newest first.

### Features

- **Live roles from employers' own boards** — every role is read from the employer's applicant-tracking system and removed when the employer takes it down.
- **Feed, filters and profile matching** — your profile decides what you see; filters narrow it for one visit.
- **Job map** — roles by city and company, with clustering.
