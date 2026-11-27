> Part of [deploy-and-ci.md](deploy-and-ci.md). Index: [CLAUDE.md](../../CLAUDE.md).

# Heavy work off the edge node: "fetch in the cloud, write at home"

The edge node (a home box behind a home connection) holds Postgres and serves the site. The
network- and CPU-heavy jobs now run on GitHub-hosted runners instead, in three steps:

```mermaid
flowchart LR
  E["export: edge-node runner, one read-only query -> JSONL"] --> P["probe / fetch: ubuntu-latest x N shards, every HTTP request + re-tagging, no DB"]
  P --> A["apply / ingest: edge-node runner, writes rows"]
```

GitHub never holds a database credential and the edge node never makes the outbound requests.
Files pass between steps as workflow artifacts and through `~/guaq-ai/employed/scraper/relay/`
(bind-mounted at `/app/relay`).

| workflow | schedule | heavy part on GitHub | edge part |
|---|---|---|---|
| `liveness-sweep.yml` | every 12h | per-posting liveness checks | export candidates, apply closes |
| `description-refresh.yml` | every 6h | fetch posting pages + re-derive tags + evidence | export pending rows, write diffs + descriptions |
| `personabench.yml` | weekly (Mon 05:23 UTC) | (none: reads the whole index) | read-only benchmark |

All three are gated on `vars.EDGE_RUNNER_ONLINE == 'true'`, like the deploy job.

`description-refresh.yml` replaces the always-on `rb3.sh` loop: its first run touches
`~/ops/state/refresh-offloaded`, and `backfill_tick.sh` (re-install with `ops/edge-node/install.sh`)
then stops the local loop instead of restarting it.

## Actions minutes

resume-cv is private, so GitHub-hosted minutes count against the plan's allowance (2,000/month
free, 3,000 on Pro). Rough budget at the defaults: liveness ~4 x 8 min x 2/day = ~2,000
min/month; description refresh ~4 x 15 min x 4/day = ~7,000 min/month. That exceeds a Pro
allowance. Options, cheapest first:

1. Make the new `Guaq-AI/employed` repository public: standard GitHub-hosted runners are free
   and unmetered for public repositories. This also exposes the code.
2. Lower the schedules or the shard counts (`workflow_dispatch` inputs; edit the crons).
3. Buy minutes, or a larger-runner plan.

`scripts/actions_usage.py` reports what each workflow actually used.

## Not moved (yet)

* **The 8-hourly scrape** still runs on the edge node. It is the heaviest job, but it writes
  per target as it goes (dedupe against existing fingerprints, board diff, target health), so
  it needs the same export/ingest split around the scraper's DB calls. Next step after the repo
  split.
* **Feed serving** stays on the edge node by design (the in-memory index sits beside Postgres).
