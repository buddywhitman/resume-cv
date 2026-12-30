---
type: note
title: "019 target acquisition from ingested urls"
---

# 019 - Target Acquisition: the Boards Were Already in Our Own Data

Date: 2026-08-23

## Context

After ADR 015 established that two thirds of `targets.json` was fabricated, the honest
target count is ~1,780. Reaching "every company that matters" needs *acquisition*, and the
obvious approaches all have problems: buying a company list, crawling ATS directories that
don't publish indexes, or - the approach that created this mess - generating plausible
names and guessing their URLs.

There is a better source, and we were already sitting on it.

Aggregator scrapers (RemoteOK, Remotive, WeWorkRemotely, HN Who-is-hiring, speedyapply,
LinkedIn) hand us individual postings, and those postings link **straight at the
employer's own ATS**:

```
https://job-boards.greenhouse.io/canonical/jobs/7123456
https://jobs.ashbyhq.com/snowflake/...
https://crowdstrike.wd5.myworkdayjobs.com/en-US/crowdstrikecareers/job/...
```

Each slug in those URLs is a *whole company board*. We were storing the single job an
aggregator happened to surface and discarding the address of every other role that
employer has open.

Measured against the live index: **399 boards we could scrape and don't** - Canonical,
Snowflake, Supabase, CrowdStrike, Logitech, Airbus, Capgemini, Virgin, H&M Group, Renesas,
SanDisk, Intuitive among them.

| ATS | slugs seen | already configured | new |
|---|---|---|---|
| workday | 197 | 0 | **197** |
| greenhouse | 120 | 58 | 62 |
| ashby | 82 | 27 | 55 |
| lever | 54 | 21 | 33 |
| workable | 38 | 0 | 38 |
| smartrecruiters | 15 | 2 | 13 |

## Decisions

`discover_targets.py` mines ingested job URLs for ATS slugs, skips anything already
configured, and adds the rest as full targets.

**Every discovered board is verified before it is written.** The board must answer its
ATS API *and* return a non-empty list of roles. This is the entire difference between this
mechanism and the generators that produced `targets.json`: those invented plausible URLs
and never checked, which is why 3,354 hostnames don't resolve. A board that 404s or is
empty is simply not added - it costs nothing to rediscover it from a fresh URL next time.

Workday is handled separately because it needs tenant + datacentre + site rather than one
slug, and the CXS URL is assembled in the form the existing scraper expects (including the
`/en-US/<site>/` segment whose absence made every Workday apply link a 404 in ADR 012).

**This is self-improving by construction.** Every scrape ingests more jobs, which surfaces
more ATS URLs, which yields more boards, which yield more jobs. It needs no external list,
no purchased data, and no guessing - and it compounds rather than decaying.

## Consequences

- Discovered targets carry `"discovered_from": "ingested_job_urls"` so their provenance is
  visible and they can be audited or rolled back as a group.
- They enter at `tier: 3` / `track: general`; nothing about them is asserted beyond what
  was verified (the board exists and has roles).
- Run order matters: prune first, then discover. Discovery reads the live `jobs` table, so
  it benefits from a recent scrape; pruning first keeps the file from growing while it
  still holds thousands of dead entries.
- Not automated into the scrape loop yet. It makes network calls to verify every candidate
  and should be run deliberately, not on every 8-hour cron - a weekly cadence matches how
  fast new aggregator URLs actually appear.
