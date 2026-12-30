---
type: note
title: "013 unreachable features and dead scraper integrations"
---

# 013 - Unreachable Features and Dead Scraper Integrations

Date: 2026-08-22

## Context

A deliberate hunt for things that are *presented* but don't work, on both sides of the
stack. Two audits drove it:

- **Route/UI diff.** Every server route matched against every `fetch()` in the template,
  and every interactive element matched against its handler.
- **A stratified scrape** of 220 targets across every `scrape_method`, reading the new
  `target_health` table (ADR 011) rather than guessing which sources work.

Both found live defects that had been invisible because nothing failed loudly: features
had no caller, and dead integrations recorded themselves as "empty" - indistinguishable
from an employer with no openings.

## Findings and decisions

### Sold but unreachable: employee-referral contacts

`/api/job/<id>/referral-contacts` and `referral_finder.py` are complete and work -
3 contact categories per job with real LinkedIn/Google search URLs and cold-DM templates.
**Nothing in the UI ever called them**, while the upgrade sheet sells "Cold DM hiring
contacts" as a paid benefit. Users could pay for a feature with no way to reach it.

Wired into the job detail pane, loaded on demand (it's a per-job lookup, not something to
fetch for every card).

### Sold but unreachable: Telegram alerts - and a whole class of schema bug

Same shape: `telegram_bot.py` is complete, `user_preferences` declares
`telegram_chat_id` / `telegram_enabled`, CLAUDE.md documents "chat ID configured in the
UI", the upgrade sheet sells "instant Telegram alerts". There was **no route and no UI**.

Adding them surfaced the deeper bug: `POST` failed with *column telegram_chat_id does not
exist*. Those columns were only ever in the `CREATE TABLE` block, and
`CREATE TABLE IF NOT EXISTS` is a no-op on an existing table - so **any column added to
the CREATE block after a database was first created never lands**. The later columns
(status, cgpa, skills…) worked only because someone had also written matching
`ALTER TABLE … ADD COLUMN IF NOT EXISTS` lines.

Every `user_preferences` column is now mirrored as an idempotent `ALTER`. This wasn't one
missing column; it was 18 columns that could never exist on any real deployment.

### Dead integration: Ashby, 0 of 8 targets

Ashby renamed its response shape - `jobPostings` → `jobs`, `locationName` → `location`.
The scraper read only the old names, so **every Ashby target returned zero rows** and
reported "empty". Clay alone had 68 open roles. Both shapes are now accepted, unlisted
drafts are skipped, and `descriptionPlain` (which Ashby returns and the scraper was
discarding) is passed to the tagger.

### One flaky TCP handshake was costing an employer's entire catalogue

Every scraper `break`s on the first exception. Against `careers.cisco.com`, 1 in 6 cold
connections failed with an empty `ConnectError` - and that single blip dropped **all
~1,175 Cisco roles** and recorded the target as broken. This is a general robustness gap,
not a Cisco one, and the edge node's networking is known to be flaky.

Fixed at the transport layer (`httpx.AsyncHTTPTransport(retries=3)`), which retries
connect-level failures only. No scraper changes, and it covers future ones for free.
Cisco went 0 → 1,174 roles, stable across three consecutive runs.

### A `scrape_method` with no implementation

`successfactors_api` is configured for 9 large employers (Wipro, HCLTech, Moody's,
Halliburton…) and **has no scraper class and no dispatch entry** - "Unknown method",
zero rows, for ever. Their `scrape_url`s are ordinary careers pages.

Rather than write a one-off scraper for a method whose targets aren't even pointed at a
SuccessFactors API, an unregistered method now falls back to the generic Playwright path.
That is what the fallback is for, and it also covers a typo'd method in a hand-edited
target. Wipro: 0 → 139 roles.

### Scrapers disagreed on how to report failure

The Playwright fallback only triggered when a scraper returned `None`. Several return
`[]` after logging a warning - Google's careers API has been fully 404 for a while and
that target simply produced nothing, silently, every run.

"No rows **and** a warning was logged" now also counts as failure, reusing
`ScrapeWarningCapture` from ADR 012. Google: 0 → 52 roles via the fallback. The fallback
also accepts `scrape_url` when `careers_url` is absent.

### Overstated catalogue size

"92,000+ open positions" was hardcoded in three places while the index held ~42k. Same
class of problem as the fabricated per-job metadata this codebase already removed, and
trivially checkable by any user who scrolls. Driven from the real `total_jobs` count now.

### Filters that could never match

The UI offered "Data", "Marketing" and "Product" field chips that **no domain could ever
produce**. `marketing` had no matcher at all despite ~1,100 live marketing roles;
`data`/`product` were legacy aliases. A filter that always returns nothing reads as
"there are no jobs in this field" - a lie about the catalogue. `marketing` is now a real
domain (837 rows) and the chip list derives from the domains the classifier can emit.
All 11 remaining chips return results.

### Tooling

`--methods` and `--sample` were added to `scraper.py`. A stratified sample across scrape
methods is the only practical way to check every integration without a multi-hour run -
it is how the Ashby breakage was found, and it is worth keeping for re-checking one ATS
after an outage.

## Consequences

- `target_health` is the entry point for this kind of work now: run
  `python scraper.py --sample 220`, then `python target_health_report.py --status error`.
- Two of the fixes (transport retries, unknown-method fallback) change behaviour for
  *every* target, so the next full run should be watched - more targets will now do real
  work, and the run will take longer.
- Tests added in `tests/test_source_integrations.py` cover the Ashby shape (both old and
  new), unlisted-posting filtering, description pass-through, the retry transport, and
  the subset flags. The UI filter suite now reads the live chip vocabulary instead of a
  hardcoded list, and asserts no offered chip is permanently empty.
- Deliberately not fixed: Reddit sources return HTTP 403 (blocked at the platform level,
  not something a code change reaches) and `github_api` targets scrape issue trackers for
  bounties rather than jobs. Both are recorded honestly in `target_health` as errors.
