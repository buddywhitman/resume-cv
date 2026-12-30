---
type: note
title: "014 concurrent scraping and config precedence"
---

# 014 - Concurrent Scraping, and the Config That Silently Undid ADR 011

Date: 2026-08-22

## Context

Two findings while chasing the last open item from ADR 010 (dead apply links). The link
problem turned out to be largely solved; what it uncovered instead was worse.

**Apply links are fine now.** A 250-row live sample: 93.6% verified HTTP 200 with a
role-specific final URL, 0 confirmed 404s, remainder bot-blocks (403) and transient 503s
- not dead links. ADR 010's ~10% figure was dominated by the Workday URL bug fixed in
ADR 012. Nothing to build here; the honest answer is that it no longer needs fixing.

**But 68% of the catalogue was stale.** 28,750 of 42,524 active rows had not been seen in
15–18 days. That is not an expiry problem - it means the scrape wasn't reaching them.

## Findings

### A full pass took ~7 hours against an 8-hour cron

From the production cron log:

```
Aug 21 02:30 start -> Aug 21 09:43 complete   (7h13m, 2251 new roles)
Aug 21 10:30 start -> Aug 21 10:30 complete   (2s - everything already "completed today")
Aug 21 18:30 start -> no completion logged
Aug 22 02:30 start -> no completion logged
Aug 22 10:30 start -> no completion logged
```

Targets were scraped strictly sequentially, one at a time, each with a per-target timeout.
~4,960 targets at even a few seconds each is hours. When a run doesn't finish,
`last_seen_at` never advances for the targets it never reached, so those rows sit active
and unrefreshed indefinitely - and `flock -n` means the next cron is skipped entirely
while the previous one is still going. The ADR 012/013 changes (retries, fallbacks, "all"
mode) all make each target do *more* work, so this was about to get worse.

### The config pinned `SCRAPE_ROLE_TYPE=both` in two places

ADR 011 made `all` the default so scrapers stop asking upstream only for early-career
roles. That default was never in effect in production: the edge node's `scraper/.env` had
`SCRAPE_ROLE_TYPE=both`, and the crontab passed `docker exec -e SCRAPE_ROLE_TYPE=both`.
Changing the repo's compose file did nothing. The coverage ceiling ADR 011 removed had
been quietly re-imposed by configuration the whole time.

## Decisions

**Scrape targets concurrently**, bounded by `SCRAPE_CONCURRENCY` (default 12). Targets are
independent - different hosts, different rows - so this is embarrassingly parallel. The
cap bounds sockets and concurrent Chromium pages; it is *not* a politeness limit, since
concurrency is across distinct sites rather than against one.

Measured on the same 60 targets, same results (41 productive targets either way):

| mode | wall clock |
|---|---|
| sequential (`SCRAPE_CONCURRENCY=1`) | **4m 08s** |
| concurrent (12) | **53s** |

4.7×, which turns the ~7h pass into roughly 1.5h and leaves real headroom inside the
8-hour window for the extra work "all" mode creates.

`asyncio.gather(..., return_exceptions=True)` so one unhandled target failure can't abandon
the pass - an abandoned pass is precisely what left the catalogue stale. State-file writes
and browser relaunch are serialised behind a lock; psycopg2 calls are synchronous and
cannot interleave mid-statement, so shared DB access stays safe.

**Warning capture had to become task-local first.** `ScrapeWarningCapture` (ADR 012/013)
collected every warning on the logger, which under concurrency would attribute one
target's failure to whichever target happened to be capturing - worse than not tracking
it, because `target_health` exists to name the broken source. It now routes through a
`ContextVar`, which asyncio copies per task.

That var hangs off the **logger object**, not module scope, because `scraper.py` is exec'd
more than once per process (`retag_jobs.py` and several test modules load it by path).
Each exec previously created its own ContextVar *and* attached its own handler to the same
shared logger, so one warning landed in every instance's sink and was counted repeatedly.
Handler attachment is now idempotent by class *name*, since a second exec defines a
different class object for the same logger.

**Config fixed at the source.** Host `.env` and the crontab both set to `all`; the cron
also pins `SCRAPE_CONCURRENCY=12`. The container was recreated so its baked default is
right too, rather than relying on the per-exec override alone.

## Consequences

- The next scheduled run is the first that will both finish *and* run in "all" mode. It
  should refresh `last_seen_at` across the whole target list and let
  `purge_stale_target_listings` finally age out genuinely-closed roles - expect the active
  count to move in both directions.
- Recreating the container reset it to the last built **image**, losing every `docker cp`
  hot-swap. Files had to be re-copied. This is worth remembering before any recreate; it
  is now called out in CLAUDE.md next to the deploy instructions.
- `SCRAPE_CONCURRENCY` is env-tunable. If the edge node struggles (it is a shared box, and
  Chromium is the heavy part), lower it rather than reverting to sequential.
- Not done: a periodic link-liveness sweep. The measured dead rate no longer justifies it,
  and `purge_stale_target_listings` covers expiry properly once passes complete - which is
  what this ADR fixes. Revisit if the verified-alive rate drops below ~90%.
