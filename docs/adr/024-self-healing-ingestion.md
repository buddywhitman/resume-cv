---
type: note
title: "024 self healing ingestion"
---

# ADR 024 - Drift detection and unattended target repair

Date: 2026-08-25
Status: Accepted (repair cron pending operator confirmation - see Rollout)

## Context

The catalogue keeps growing more autonomously than it first looks:

- **New companies**: `target_resolver.py` runs at the start of every scrape and
  backfills target entries from the reference vault, and `discover_targets.py` mines
  ATS slugs straight out of already-ingested job URLs - an aggregator posting linking to
  `boards.greenhouse.io/some-co` is a whole board nothing had configured yet.
- **New skills**: `skill_syncer.py` fuzzy-clusters real user-entered skills against
  `SKILL_DICTIONARY` and promotes new canonical terms into `dynamic_skills.json`, which
  `suitability_scorer.py` loads as an extra skill category.
- **Locations, domains, seniority**: all regex-classified at ingest in
  `JobPosting.enrich()`, so every scrape reclassifies against the current rules with no
  batch step and no stale cache to invalidate.
- **Dedup**: `fingerprint = sha1(url)`, so re-scraping a company already covered by a
  second board (an acquisition, an aggregator overlap) never doubles a role.

None of that is "NLP similarity scoring" in the literal sense - it's regex + exact-URL
dedup, deliberately (see ADR 011: no LLMs anywhere in the classification path) - but the
practical effect the user described (the index gets bigger and better-tagged on its own
with every cycle) is real and already running unattended, every 8 hours, with no code
here.

**What was missing** is the other half: sources that were working stop meaning what they
used to, and nothing noticed. Two failure shapes, both already hit in production:

1. **Silent vendor migration.** Microsoft moved its careers platform to Eightfold. The
   configured `playwright_html` target kept running without throwing and kept returning
   `status = 'ok'` - with exactly one row, a stray Bing search result - for weeks,
   because `ok` meant only "the scraper didn't raise", never "this still means what it
   used to". `repair_targets.py`, `discover_targets.py` and `prune_dead_targets.py`
   already exist and already handle exactly this class of problem - new-tenant discovery,
   ATS re-detection, identity-checked repair - but none of them had ever been run
   unattended. The cron ran only `scraper.py`.
2. **No feedback loop.** A repair applied by hand had no record of whether it actually
   helped. `targets.json.bak-repair-*` backups exist, but nothing compared job counts
   before and after, so a repair that quietly made things worse (attributed the wrong
   board, picked a lower-coverage endpoint) had no way to surface itself.

## Decision

### 1. Detect drift, not just failure (`scraper.py`, `db_schema.py`)

`target_health.status` gains a fifth value, `degraded`, alongside
ok/empty/error/timeout. `classify_health_status()` (pure function, in `scraper.py`)
reclassifies a mechanically-`ok` run using two independent signals, either sufficient on
its own:

- **Apply-host drift**: this run's dominant apply-link host (`dominant_apply_host()`,
  majority vote over the batch so one outlier URL can't trigger it) differs from the host
  recorded last time, *and* the target has enough history (`jobs_found_max >= 10`) that a
  host change means something rather than being the target's first-ever data point.
- **Job-count collapse**: jobs surviving the quality gate (`jobs_kept`, counted
  independent of whether they were new-vs-duplicate, so a stable catalogue with heavy
  dedup doesn't look like a collapse) fall under 40% of the historical max
  (`jobs_found_max`).

  **Amended 2026-10-15:** `jobs_found_max` records the peak of `jobs_kept` (it recorded the raw
  pre-gate count, so a target that always returns 70 links and keeps 2 read as degraded once any
  run had seen more), and a collapse is only flagged when the peak is at least
  `DEGRADED_COUNT_MIN_HISTORY` (10): 3-9 role boards fluctuating were ~1,200 of 2,236 degraded rows.

`consecutive_failures`/`last_ok_at` still key off the *mechanical* status, not the
classified one - a degraded target is reachable and should keep being scraped at full
frequency, not backed off like a dead host. `target_health` also now tracks
`jobs_found_max`, `apply_host`/`prev_apply_host` (one-run lag, so drift is always visible
against the immediately preceding state) and `degraded_reason` (human-readable, feeds the
repair audit trail below).

### 2. Feed `degraded` into the existing repair tooling (`repair_targets.py`)

`repair_targets.py --status` now defaults to `degraded,empty,error` instead of
`empty,error`. `load_broken()` no longer filters degraded rows to `jobs_found = 0` - that
would exclude every case the status exists to catch, since a degraded target by
definition still returns some rows.

Every applied repair now writes a row to a new `target_repairs` table (target id,
trigger status/reason, `prev_config`/`new_config` JSON, `jobs_before`, `outcome`) before
`targets.json` is mutated. `repair_targets.py --update-outcomes` closes the loop: for
every `pending` row whose target has a newer `target_health.last_run_at`, it compares
`jobs_after` to `jobs_before` and marks `improved` / `no_change` / `reverted`. This is
what makes it safe to let this run unattended - a bad repair is visible in the DB as data,
the same principle `target_health` itself was built on.

The identity-verification machinery this relies on (fuzzy name match against a real
board's own metadata, exact/de-hyphenated-only slugs where no name is exposed, the
acquirer-redirect guard) was already built and already has the empty/error case covered;
this only widens what feeds it.

**Known gap, deliberately not built now**: `find_board()` probes
Greenhouse/Lever/Ashby/SmartRecruiters/Workable, and `find_workday_board()` covers
Workday specifically. A target already routed to Eightfold/Oracle/Phenom/iCIMS/
SuccessFactors/Darwinbox that later drifts (its own tenant renamed, say) has no automated
re-detection path yet - those still need a manual `msfind.py`-style browser probe like
the one that found Microsoft's move. Building six more vendor-specific re-detectors is
real work; flagged here rather than done speculatively, since `degraded` on those methods
is currently rare (they're the newest integrations).

### 3. Rollout - needs an operator decision

None of this runs unattended yet. The mechanism (detection + repair + audit) is real and
tested; the missing piece is a cron entry, which is a standing change to production
infrastructure and not something to add without asking. Proposed, for confirmation:

```cron
# Weekly, ahead of the existing Sunday maintenance block. All three tools already run
# safely no-op if there's nothing to do; --apply is safe because of the audit trail above
# and because targets.json is bind-mounted (no docker cp / restart needed - the very next
# 8-hourly scrape picks up the change).
0 1 * * 0 docker exec job-scraper-dashboard python repair_targets.py --update-outcomes >> /home/buddywhitman/job-alerts/repair_cron.log 2>&1
15 1 * * 0 docker exec job-scraper-dashboard python repair_targets.py --status degraded,empty,error --apply --limit 500 >> /home/buddywhitman/job-alerts/repair_cron.log 2>&1
30 1 * * 0 docker exec job-scraper-dashboard python discover_targets.py --apply --limit 300 >> /home/buddywhitman/job-alerts/repair_cron.log 2>&1
```

`prune_dead_targets.py` is deliberately left out of the unattended loop - it already
refuses to run against a database with under 500 proven targets, but removal is
harder to walk back than a repair, and CLAUDE.md already treats it as a container-side,
deliberately-run tool. `--render`/`--workday-scan` are also left for manual runs: they're
respectively slow (full Chromium page loads) and worth watching the first few times
against a wider status set.

## Consequences

- `target_health.status` consumers (the admin portal, `target_health_report.py`) need to
  treat `degraded` as its own bucket, not fold it into `ok` or `error` - it means neither
  "no action needed" nor "the scraper is broken".
- A repair applied automatically and later marked `reverted` by `--update-outcomes` is
  not automatically rolled back - that action stays a human's call, same principle as the
  risk engine's deny-registry permanence (ADR 023). The audit row makes that call cheap:
  the previous config is right there in `prev_config`.
- `DEGRADED_JOB_COUNT_RATIO` (0.40) and `DEGRADED_HOST_DRIFT_MIN_JOBS` (10) are tuned to
  catch a vendor-migration-sized collapse without flagging ordinary hiring-freeze noise;
  revisit only with measured false-positive/negative data, not by feel.

## Clerk

Reviewed while this ADR was written, not part of the mechanism above:

- (Resolved 2026-10-06.) The key was `pk_test_…` (a **dev** Clerk instance). The
  production key is now the default, derived from `clerk.guaqai.me`.
- `POST /api/webhooks/clerk`'s `user.created` branch (added this session, for the
  signup-risk backstop) needs `user.created` added to the event subscription list in
  Clerk Dashboard → Webhooks; the signature verification code accepts any event type
  already, only the subscription is missing.
- B2B org billing sync remains unbuilt (no `organizations` table) - already known, not
  addressed here since it's a standalone feature, not a wiring gap.
