---
type: note
title: "read cadence"
---

> Part of [deploy-and-ci.md](deploy-and-ci.md). Index: [CLAUDE.md](../../CLAUDE.md).

# How often each board is read, and how to see it

**Rule: every reachable board is read at least once a day.** Only a board that cannot be
reached (error/timeout, repeated) is backed off, and never past a week.

## What was measured (2026-12-06, read-only SQL on production)

| fact | value |
|---|---|
| targets | 14,684 (JazzHR 7,069, HiringThing 4,575, Playwright 1,141, everything else ~1,900) |
| read in 24 h (first snapshot, mid-run) | 4,308 (29%); JazzHR 14%, HiringThing 22% |
| median age of last read | JazzHR 49 h, HiringThing 49 h, API ATSs (Workday, Greenhouse, SmartRecruiters, Lever, Ashby) 1.6-3 h |
| run length | each of the two shards finishes in about 3-3.5 h of its 8 h slot |
| first-seen postings per day | 7.6k-28.8k (a run lost to a stalled shard shows as the 7.6k day) |

The same 24 h window re-measured after a day of runs showed 86% read, median age 10.5 h, p90 37 h,
so the cadence is bursty rather than steady; the long tail is what this change targets.

## Root cause

Capacity was not the limit (runs end 4-5 h before the next slot). The schedule was:

1. `quiet_interval_hours()` returned **48 h** for any board with no new posting for 30 days or
   with no history, and 24 h for 7-30 days. The JazzHR/HiringThing catalogue is almost all quiet
   single-employer boards, so ~79% of targets were read every other day at best.
2. `backoff_hours()` treated a board that **answered with zero openings** (`status = empty`) as a
   failing source: after 12 empties it was read weekly. 2,399 targets are `empty`
   (average 10.9 "failures"). A live board with no openings today can post tomorrow.
3. A shard that stalls (one run sat ~16 h at 1,076 of 4,956 targets) holds `flock -n
   /tmp/job_scraper.lock`, so the next cron tick is a silent no-op and a whole cycle is lost.

## Changes

* `MAX_READ_INTERVAL_HOURS` (default 24): ceiling for the quiet interval and for the backoff
  of `empty` boards. Genuinely failing boards keep 16 h / 48 h / 168 h.
* `RUN_DEADLINE_HOURS` (default 7.5): after this a run starts no new targets, so the lock is free
  before the next slot (twice a day since 2026-12-10, 15:00 and 23:00 UTC; see edge_node.md, "CPU budget"). Unread targets are the oldest and are first in line next run.
* `interleave_by_priority()`: tier 1/2 employers, boards with Indian offices or an Indian
  market/region tag go first (each half still vendor-interleaved), so a run cut short never
  leaves the India-heavy and high-churn boards unread.
* Cost: JazzHR and HiringThing reads average 3.6-6 s at concurrency 6, so reading all 11.6k of
  them once a day is about 2-3 h of one shard spread over three runs. No cron change.

## Seeing it

* `/v1/meta` now carries `freshness` (`as_of`, `last_read_at`, `share_read_24h`,
  `median_age_hours`, `p90_age_hours`, `postings_first_seen_24h`, `first_seen_per_day`, and a
  per-source list with each ATS family's `last_read_at` and median age). Cached 120 s
  (`freshness.py`).
* Ops console, Ingestion health panel: "Board reads" and "Postings first seen per day". The
  KPI formerly labelled "Added 24h" is "First seen 24h": it counts `jobs.scraped_at`, the insert
  time, which is correct and is not the same as "boards read today".
* `python scripts/audits/city_coverage.py --psql-cmd "..."` prints the same numbers plus
  per-city coverage and the gap list (see docs/ingestion.md, "City coverage").
