---
type: note
title: "018 self healing feedback loop"
---

# 018 - Closing the Self-Healing and Self-Improving Loops

Date: 2026-08-23

## Context

Two mechanisms existed and neither was connected to anything.

**`target_health` (ADR 011) observed failures but nothing acted on them.** A target that
had been broken for a month was retried every 8 hours forever, spending scrape budget on
sources that cannot work while healthy targets queued behind them. Observability without
a feedback loop is just a log nobody reads with extra steps.

**`skill_syncer` was dead code.** It clusters the skills real users type during onboarding
against `SKILL_DICTIONARY` and promotes recurring ones, which is the entire
"self-improving" half of the matching pipeline. Nothing had ever called it, so the
dictionary only ever knew the terms hardcoded into `suitability_scorer`.

## Decisions

### Backoff, never disable

`backoff_hours(consecutive_failures)` defers repeatedly-failing targets:

| consecutive failures | retry after |
|---|---|
| 0–2 | every run (transient noise - a blip, an ATS hiccup) |
| 3–5 | 16h (roughly every other run) |
| 6–11 | 48h |
| 12+ | 168h (weekly) |

The important property is that **it is never a permanent disable**. Even the worst
offender is retried weekly, so a source that comes back - an ATS outage ending, a careers
page returning, a domain finally being registered - heals itself with no intervention.
`record_target_health` already resets the counter to 0 on any success, so recovery is
immediate and total rather than decayed.

The alternative (auto-disabling chronic failures) would make coverage loss permanent and
invisible, which is worse than the problem: the whole point of ADR 013's work was that a
silently-dead source is indistinguishable from an employer with no openings.

Backoff state is loaded once per run (`DB.load_target_backoff`) rather than queried per
target.

### The self-improving loop runs

`sync_custom_skills` is now called at the end of every scrape - the process that already
runs on a schedule and already holds a DB connection. It is wrapped so a failure logs and
continues: a skill-dictionary problem must never fail an ingest. First live run clustered
18 real user-typed skills.

## Consequences

- Scrape budget shifts toward targets that can actually produce. With two thirds of
  `targets.json` pointing at domains that never existed (ADR 015), a large share of every
  run was being spent on guaranteed failures even after the DNS pre-check (ADR 016) made
  each one cheap.
- `target_health.consecutive_failures` is now load-bearing, not just diagnostic. Anything
  that writes it must keep the reset-on-success semantics or recovery breaks silently -
  there is a test asserting the SQL keeps `THEN 0`.
- Deliberately not built: alerting. There is nowhere to send it yet, and a notification
  channel nobody reads would be the same mistake as the log. `target_health_report.py`
  remains the way to look.
