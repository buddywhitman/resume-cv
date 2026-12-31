> Part of [deploy-and-ci.md](deploy-and-ci.md). Index: [CLAUDE.md](../../CLAUDE.md).

# Heavy work off the edge node, inside GitHub's Free plan

Three machines, three roles:

| machine | always on? | strength | does |
|---|---|---|---|
| **edge node** | yes | limited (home link, shared with Postgres and the dashboard) | database, dashboard, the 8-hourly scrape, deploys; the *ends* of every offloaded job (a read-only export, a small write) |
| **laptop** | intermittently | strong | bulk, resumable, non-urgent work whenever it is online: `ops/laptop/drain.py` |
| **GitHub-hosted runner** | on demand, metered | fast network | only short, time-critical bursts, under a monthly ceiling |

Nothing important depends on the laptop being on, and nothing spends hosted minutes without checking
the month first.

**Standing order (owner, 2026-12-08, #456):** nothing resource-intensive runs on the edge node beyond the
rows above: no ollama or other local LLM, no LLM annotation (PersonaBench gold labels), no persona simulators.
Those go to the laptop (`ops/laptop/drain.py`) or to hosted runners inside the budget below.

## The budget

GitHub Free gives **2,000 hosted minutes a month** for private repositories, shared by CI and everything
scheduled (check the billing page; this is the number the design assumes). Hosted jobs bill per job,
each rounded **up** to a whole minute. Self-hosted jobs are free on the plans today; GitHub announced a
$0.002/min fee for them in December 2025 and postponed it, so keep self-hosted jobs small and keep a path
that needs no Actions at all (the laptop script).

Measured (resume-cv, `scripts/hosted_budget.py`, 2026-12-01): **635 hosted minutes since 1 November**,
after the October trims. October, before them, was 2,935 (see deploy-and-ci.md). So CI fits; scheduled
work gets what is left, and yields when CI is burning the month.

| consumer | where | worst-case hosted min / month |
|---|---|---|
| CI (unit on PRs, full suite on pushes to `main`) | hosted | ~650 measured (Nov), up to ~1,500 in a busy month |
| liveness sweep, 2 runs/day | one hosted job, 8-minute timeout | ≤ 480, and only while month-to-date < 1,200 |
| description refresh | manual, one hosted job, 15-minute timeout | 0 unless dispatched |
| PersonaBench | edge runner or laptop | 0 |
| bulk re-read, bench, liveness backlog | laptop | 0 |

### The governor

`scripts/hosted_budget.py` adds up this month's hosted job minutes (repo-read token only) and compares
`used + need` with a **ceiling** (default 1,200 of 2,000; env `HOSTED_SCHEDULED_CEILING`). Above it,
scheduled hosted work does not start, so CI keeps the rest of the month. It fails open (an unreadable API
means "allow") because a broken check must not stop a sweep; each job's own timeout caps the damage.

```bash
python scripts/hosted_budget.py --need 8     # JSON; exit 1 = "do not start a hosted run"
```

## Workflows

| workflow | trigger | shape |
|---|---|---|
| `liveness-sweep.yml` | 06:17 and 18:17 UTC | `plan` (edge, free): export candidates + budget check → `probe-hosted` **or** `probe-edge` (low concurrency, when the budget is spent) → `apply` (edge, free) |
| `description-refresh.yml` | manual only | export (edge) → one hosted fetch job, 15-minute cap → ingest (edge) |
| `persona-matrix.yml` | Mondays 03:43 UTC | one hosted job, about 2 minutes: 210 feeds of people outside tech, read from production like a browser does |
| `personabench.yml` | manual only | edge runner, read-only, nice'd |

All are gated on `vars.EDGE_RUNNER_ONLINE == 'true'`. **With the edge node offline nothing starts**, which is
correct (there is no database to read) and free: a job skipped by `if:` bills nothing. The fetching never
touches the database and the database never touches GitHub, so no credential lives in GitHub. Files pass
between steps as artifacts (2-3 day retention; Free also caps artifact storage at 500 MB) and through
`scraper/relay/` on the edge node.

### CI

`browser-e2e` (the 5-minute job) on a push now runs only when the push touched the page, the server, the
feed engine, taxonomy, assets or tests (read from the push payload, zero cost). An empty or unreadable
file list runs it, and `workflow_dispatch` and `full-ci` PRs always do. The integration suite still runs on
every push. Trade-off, stated plainly: a pipeline-only push (scraper, evidence, liveness) deploys without
the browser suite. If a change there could alter what the UI shows, dispatch the workflow or label the PR.

## Laptop

`ops/laptop/drain.py` (see `ops/laptop/README.md`): when the laptop is online and can reach the edge node's
Postgres, it runs, in order and inside a time budget, the liveness backlog, bulk description re-read
(resumable via `refreshed_at`), and a weekly PersonaBench with a research-ledger entry. It exits quietly when
the database is unreachable and refuses to run twice. It can be started by hand or by the OS scheduler on login.

To hand the bulk re-read from the edge to the laptop: `touch ~/ops/state/refresh-offloaded` on the edge node;
`backfill_tick.sh` then stops its local loop instead of restarting it.

## Not moved

* **The 8-hourly scrape stays on the edge node.** It runs for hours, so it cannot fit hosted minutes at all.
  Moving part of it to the laptop is possible with the existing `--methods` filter (Playwright-heavy vendors are
  the natural candidates), but a full run also writes the market panel, resume state and a health-row prune
  that assume one process saw the whole catalogue. Splitting it needs a lease so two machines never scrape
  one vendor at once, and a change to those full-run assumptions, to be tested against the live database,
  which is offline. Left alone on purpose.
* **Feed serving** stays beside Postgres (the in-memory index).
