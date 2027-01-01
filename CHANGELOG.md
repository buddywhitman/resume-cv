# Changelog

Every production release, newest first. Generated from each promotion pull request (docs/releasing.md); edit the PR body, not this file.

## [1.9.5] - 2027-01-01

**A field for every kind of work, free for everyone**

Pick from 720 fields and specialities, on any plan. Remote, hybrid and country details now come from the employer's own answer more often, so more of what you see is open to you.

### Features

- **720 fields and specialities** — up from 236, with a new area for farming, environment and natural resources. You can pick dairy farming, intensive care nursing or sign language interpreting and get those roles.
- **Field filter on the free plan** — filter your matches by field without paying. Free lists still show your top 15.
- **Type a job to find its field** — when you set up your profile, type "cabin crew" or "boulanger" and the matching fields appear.
- **"Did you apply?" when you come back** — returning from an employer's page brings up one quick question, so your tracker stays right.
- **Turn a paused plan back on** — if a renewal fails, we tell you the likely reason, and you can restart the plan from your profile.
- **Public markets workspace** — paste up to 50 tickers or employers and see what changed, with the postings behind each number.
- **Official vacancy figures** — the government workspace shows published figures for the US, Canada and 31 European countries beside ours.
- **Access by role for hiring teams** — an admin chooses which roles each person sees, and interviewers see each other's notes only after writing their own.

### Bug fixes

- **Hybrid jobs shown as remote** — many office and hybrid roles were listed as remote. We now use the employer's own answer where their system gives one.
- **Remote roles limited to one country** — roles open only to people in the US or the Philippines, for example, reached everyone. New roles are read for this as they arrive, and stored ones a few hundred a day.
- **Jobs open in several places** — we kept only the first place, so a role in San Francisco and Bengaluru never showed up in India.
- **Roles without a country** — about 61,000 had none and could be missed. Most places such as "USA VA Arlington" are now read.
- **Security clearance** — people who cannot hold a clearance were shown roles that need one.
- **Roles in the wrong field** — a cardiology nurse was filed as a cardiologist, and client managers at AI companies as AI roles.
- **Large employers that stopped updating** — some, such as Applied Materials and T-Mobile, had brought in no new roles since about 10 December. Their boards are now read in parts, so new roles can come in again.

### Improvements

- **Quicker lists and pages** — the feed, map pages, employer search and saved links answer from memory.
- **A steadier home page** — the page no longer jumps while it loads on a computer, and its fonts come from us instead of Google.
- **42 more employers in fields that had few roles** — childcare, museums, mining, farming and others, and job titles in ten more languages find their field.
- **Emails that fit where you are** — one reminder at most, such as a saved role that is still open. You can switch them off.
- **Skills filter for the API and assistants** — search by skill, and read the employer's own sentence on visas.

### Under the hood

- **Apply clicks count people, not bots.**
- **Dataset days are final once written; revisions are listed beside them.**
- **Nightly maintenance reports each step to the logs.**
- **The ops console opens each view on its main panel and can prepare a demo from a prospect's document.**
- **A new server waits for its page lists before it takes over from the old one.**

## [1.9.4] - 2026-12-30

**Smaller towns count in the hiring workspaces**

The workspaces for organisations knew 788 cities, so a region of smaller towns could look empty. They now know the same 150,000 towns as the map.

### Features

- **Towns in the hiring workspaces** — roles in places like Middlesbrough or Hartlepool now count for their town, in every city list and region.

### Bug fixes

- **Cities with the same name** — Portland in Maine counted as Portland in Oregon, and London in Ontario as London in England. Each is its own place now. A filter on the plain name still covers all of them.
- **Links that open on several places** — a demo link for more than one city showed nothing, or only the first. It now opens on all of them.
- **Your work permission stays out of our server logs** — a copy of it was written there. It is still in your account, where you can change it.

### Improvements

- **Coming back is quicker** — a repeat visit downloaded the whole app page again. Now it only checks whether something changed.

### Under the hood

- **A spare database can take over public pages while the main one is slow or locked. None is connected yet.**
- **The price test gives no confidence interval on fewer than eight dates.**
- **Cloudflare's rules check visitors that pretend to be a known crawler or a browser.**

## [1.9.3] - 2026-12-30

**No more frozen pages, and each role once**

Pages froze for minutes at a time four times on 29 and 30 December, because the database made every reader wait during updates. We took that waiting out, and the server now does far less work to stay current.

### Features

- **Each role once** — the same role found on a job board and on the employer's own site is one role, kept from the employer's site. Your applications and saved roles stay as they were.

### Bug fixes

- **Pages that froze for minutes** — releases and background jobs no longer hold up everyone who is reading.
- **A gap at each release** — the database is made ready while the site still answers. The last release failed requests for about five minutes.
- **Restarts from lack of memory** — the job index is built outside the web server.

### Improvements

- **Employer and city pages change when their roles do** — a role that opens or closes refreshes the pages it is on within minutes. Pages where nothing happened load at once.

### Under the hood

- **Reading an unchanged board writes one row instead of rewriting every role on it: 40 MB of database log became 0.01 MB in a test of 40 boards.**
- **Migrations run once per deploy, and a failed one puts the old files back.**
- **Heavy reads can go to a database replica, and return to the main database when it falls behind. None is set up yet.**
- **The site can be served through Cloudflare or Vercel in front of the server.**
- **Two months after a role closes, its text moves from the database to the archive.**
- **Mail jobs run beside the scraper, not in the web server, and logs no longer hold personal settings.**

## [1.9.2] - 2026-12-30

**The map tells the truth, and the site stays up when crawlers come**

Bots reading our new city pages slowed the site and restarted it several times on 29 December. They now get a fixed share of the server, and people keep the rest. The map counts each role where it really is.

### Features

- **150,000 more towns on the map** — roles in smaller towns now have a pin and a place page. Before, nearly half of the US roles had neither.
- **Filter the map by your skills** — pick from the skills in your profile. Employer pins stay on the map while filters are on, each with its own count.
- **The map in 15 languages** — search, filters and messages are translated.
- **Demo workspaces for organisations** — a private link opens a read-only hiring workspace on live data, with no account. Demos run apart from customers' workspaces and cannot see any account.

### Bug fixes

- **Employers that opened an empty list** — clicking an employer without a street address showed a title and no roles. It now shows its roles.
- **Map filters that did nothing on a computer** — date, visa, seniority, job type and field work there too, not only on phones.
- **Roles counted where they are not** — a chain's roles in other towns stood on each of its shops, so small towns showed twenty thousand roles.
- **Slow pages and short outages** — crawlers can no longer take the server from people. City and field pages are built seven times faster.
- **Emails to addresses that bounced** — digests, reminders and alerts stop going to them.

### Improvements

- **Less memory and fewer background jobs** — the job index is rebuilt twice a day instead of twelve times.

### Under the hood

- **The health check answers under full load, so a busy server is no longer restarted.**
- **Preview images for map pages are one per country.**
- **New blog posts go live once a day, after the last slot.**
- **Staff make and end demo links in the ops console.**
- **Beta holds one employer in ten.**

## [1.9.1] - 2026-12-29

**Swipe up and the employer's page opens**

Swiping up on a role now takes you to the employer's application page, on every device. City, field and employer pages now list their own roles, and small ones are open to search engines again.

### Features

- **Swipe up to apply** — swiping up opens the employer's application page straight away. Where a phone refuses a new tab, it opens in the same one. You apply on that page.
- **Place and field pages list their roles** — each city, field and employer page shows its newest roles, who is hiring and the nearest cities. A place with no open roles today sends you to its nearest wider page.
- **A full-screen public map** — the map fills the window. Scroll down for the roles, counts and links.
- **Shared programmes for universities** — everyone in a university workspace sees the same programmes, with who changed what. Two people editing at once see both versions side by side.
- **Cohort totals and report links** — a university sees the totals of its own student cohort, and an admin can close an open report link.

### Bug fixes

- **Swipes counted without opening anything** — on iPhones, swiping up could open no page and still use one of the day's 10 free applications.
- **Application pages opening behind** — the employer's page now opens in front.
- **Short outages** — on two mornings the site was unavailable for a few minutes while emails were being sent.
- **Apply links in non-Latin scripts** — some employer links showed an error.
- **Sign-in from Instagram** — continuing in your own browser opens the sign-in form, not the front page.
- **Hiring workspace address** — clicking a blank part of a card no longer loses your place when you refresh.

### Improvements

- **Steadier pages** — the feed no longer jumps when Today's list appears, and the hiring index uses larger text.

### Under the hood

- **The feed index returns memory after each build; the web worker was being killed for memory.**
- **A failed webhook is processed again when it is redelivered.**
- **The server leaves a Wi-Fi network that has no internet.**
- **The beta database copy loads rows before triggers and keeps demo links.**
- **The pull request gate waits for the whole test run.**
- **Search: thin-page blocks removed, breadcrumbs on every page, a second sitemap.**
- **Blog posts merge and go live by themselves, without a redeploy.**

## [1.9.0] - 2026-12-25

**Free account tools and rebuilt hiring workspaces**

Free accounts can use their profile, feed and tracker from Claude or ChatGPT, and organisations get rebuilt hiring workspaces for five kinds of team. Pages and search answers are faster, and more New Zealand employers are covered.

### Features

- **Free account tools in Claude and ChatGPT** — your profile, feed, tracker and alerts work on the free plan, 5 requests a day. The reply says when the limit resets.
- **Rebuilt hiring workspaces** — separate workspaces for universities, government, public markets, private markets and employers.
- **Full history in pilots** — organisation pilots see the whole panel and run for 15 days.
- **Where our users have interviewed** — the front page names employers our users reached interviews at.
- **More employers** — 14 more New Zealand employer boards and two in north-east England.
- **Résumé privacy** — when you add a résumé we keep a copy of its text with your name and contact details removed, to improve how résumés are read. The Privacy Policy explains it.

### Bug fixes

- **Account names in analytics** — the names sync now ships with each release and finishes its backfill.

### Improvements

- **Faster counts, job pages and search** — answered from memory instead of the database, and the job seeker page loads a smaller script.

### Under the hood

- **Posting texts are archived in compact form.**
- **Releases deploy with no manual server steps; a running scrape is no longer interrupted.**
- **The server uses working DNS resolvers, which removes a three-second delay on some requests.**
- **Browser tests run in four parallel parts.**
- **Read-only demo links for the hiring workspaces, on the beta site only.**

## [1.8.9] - 2026-12-25

**A full-screen map on phones, with many more filters**

The job map now fills a phone screen with floating controls, and signed-in people can narrow it far further. The assistant plugin no longer operates a browser.

### Features

- **Map on phones** — the map fills the screen, with city search, filter chips and cards that float over it.
- **More map filters** — signed in, filter by field, seniority, job type, stated visa sponsorship and when a role was first seen. Employer logos are hidden while filters are on.

### Improvements

- **Assistant plugin 1.5.2** — the browser auto-apply skill is removed. The plugin finds roles and drafts documents; you apply on the employer's page.
- **Privacy wording** — the policy and cookie banner say what analytics records, including your name and email on your account's record and calls from AI assistants.

### Under the hood

- **Hosted MCP tools take optional intent and conversation fields; calls group into sessions.**
- **Daily step names people and organisations in PostHog. PostHog SDK 8.20.1.**

## [1.8.8] - 2026-12-24

**A campus demo, full-screen maps and Back that remembers**

Universities can try a campus demo, and job seekers get full-screen public maps, a Resources tab and better navigation.

### Features

- **Campus demo** — `/campus` covers 13 disciplines and their specialisations, with separate placement, HoD and leadership views. It opens on the HoD view and uses sample data.
- **Universities page** — View live demo is now the main button, beside the walkthrough film and a trial button that opens the contact form.
- **Full-screen maps** — country and city maps fill the screen when you are signed out, with See jobs for you and Share.
- **Resources** — a new tab with guides picked from your profile.
- **Evidence from your work** — back up skills with your own public GitHub work. Only you see it.
- **For employers** — `/employers` introduces evidence-backed applicant review and a budgeted AI assessment, open to design partners.

### Bug fixes

- **Back** — going back now returns you to the same place, including with a job open or after leaving the site.
- **Profile** — the cards line up in pairs and the weekly plan shows one row per role.
- **Campus on phones** — the page no longer scrolls sideways.

### Improvements

- **Films** — organisation films start when fully in view.
- **One section nav** — every organisation page carries the same links.
- **Analytics** — Google Analytics and Google Tag Manager are removed.
- **Search engines** — only map and job pages with enough roles are listed, and listed pages are prepared ahead of visits.

### Under the hood

- **Gmail application tracking through the Google sign-in is built and switched off until `GMAIL_TRACKER=1`.**
- **The daily datasets export gets 90 minutes.**
- **Edge node jobs run less often.**

## [1.8.7] - 2026-12-24

**The map answers a pin click quickly and shows progress**

This release fixes slow and silent map pins, stale listings at the top of the feed and sign-up on getemployed.me.

### Bug fixes

- **Slow map pins** — opening a busy city took seconds with nothing on screen. Roles now come from an ordered index, a progress bar shows while they load, and a failed load offers Try again.
- **Old listings first** — old postings no longer lead Best match.
- **Sign-up on getemployed.me** — choosing Sign up did nothing. It now takes you to sign-in.
- **An open tab after a release** — a tab left open kept running the old version. It now picks up the new one when you come back to it.
- **Today's list** — Hide and Show work again.
- **Your asks in dark mode** — the card that appears on hover was black on black. It is readable now.

### Improvements

- **Filters button** — it sits before the result count, where your eye starts.
- **One word for freshness** — listings say when they were last checked on the employer's source.
- **Privacy policy** — it now names Brevo, which sends some of our emails.

### Under the hood

- **A /now page is built for testing. Nobody is redirected to it.**
- **Operations console: account sign-in and pipeline views.**
- **Search and agent discovery changes, plugin bundle 1.5.1, blog posts for 25 to 27 December.**
- **Database index for the feed's active roles, dependency updates, a steadier performance check.**

## [1.8.6] - 2026-12-24

**Free accounts see 15 matches and apply to 10 a day**

This release is about the first session: free accounts get the roles they were promised, onboarding asks less, and applying takes one gesture. It also reaches people who drifted away.

### Features

- **Today's list and a weekly plan** — the feed opens with a short list and says why each role is there; the tracker suggests what to do this week.
- **Swipe to apply** — swiping up, or Apply, opens the employer's own application page. A short hint shows the four swipes the first time.
- **Search for skills** — during onboarding, type to find a skill instead of hunting through the tree.
- **Full-window map** — the map fills the screen with the header and panels floating over it, and places more employers in their tech park.
- **Email that brings you back** — reminders about roles you saved that are still open, and your new matches if you have been away.
- **Sign up from any job page** — job and employer pages have a clear button to see which roles fit you, and visa sponsorship is listed by field.
- **Prices side by side** — monthly and yearly are shown together on every paid plan; the five-year plan is no longer sold.
- **For organisations** — campus batch reports and pilot invites, shareable briefs, and a view of who just started hiring for a tool.

### Bug fixes

- **Free matches** — some new free accounts saw one or two roles. Every list now shows your top 15, with 10 applications a day.
- **Onboarding** — no referral screen, no work-permit question for places where it did not apply, and the landing page no longer flashes after sign-in.
- **Matching** — short courses no longer read as degrees or internships as experience, and test engineering roles are no longer offered as data roles.
- **Filters on phones** — a "Show jobs" button closes the panel; the confusing Refresh button is gone.
- **Sign-in** — in-app browsers get a way through, an early tap now opens the form, and Sign out always leaves.
- **Consent** — the banner is a thin, translated bar, and analytics sets no cookie before you accept.
- **Account safety** — payout details are encrypted, deleting an account clears your verified email, and the device limit is checked first.
- **Readability** — better contrast, a minimum 12px type size, and clearer keyboard focus.

### Improvements

- **Faster job pages** — they answer from the last render while a fresh one builds, so crawlers cannot slow your feed.
- **Your language** — more of the app is translated, including cards, the map and every short message.
- **Calmer screens** — profile, referrals, feedback and the organisation workspace are tidier, mainly on phones.

### Under the hood

- **Connector tool calls recorded in PostHog MCP Analytics; `auth_opened` on every sign-up tap.**
- **Performance budgets, query-plan and docs-drift checks, a light and dark visual sweep, and browser suites that wait for their server.**
- **Dashboard template split into source files; design tokens.**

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
