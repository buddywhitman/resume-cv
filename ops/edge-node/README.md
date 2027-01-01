# edge-node: where everything lives

`buddywhitman@edge-node` (192.168.1.200, Tailscale 100.109.10.43). This file is installed at
`~/ops/README.md`; its source is `ops/edge-node/` in the `resume-cv` repo. Reorganised
2026-11-05; everything removed from the home root then is listed in
`~/ops/state/cleanup-20261105-MANIFEST.txt` (the archive itself was erased).

## Home directory map

| Path | What it is | Owner |
|---|---|---|
| `~/guaq-ai/` | The company stack. `docker-compose.yml` here runs Postgres, Redis, MariaDB, Portainer, Watchtower, Autoheal | guaq-ai |
| `~/guaq-ai/employed/` | **Employed** (jobs.guaqai.me): `scraper/` is the deployed code (bind-mounted into both containers), `scraper.new`/`scraper.prev` are the deploy's staging and rollback copies, `targets-sync/` is the sparse clone that pushes discovered boards back to git | Employed |
| `~/guaq-ai/main/` | guaqai.me website (blog rebuilt hourly by cron) | guaq-ai |
| `~/guaq-ai/clients/` | Client apps (events: `clients/events`, API on :4000) | guaq-ai |
| `~/guaq-ai/scripts/` | Postgres first-init files, bind-mounted by the compose file. **Do not delete**: Postgres will not start without them (2026-11-05 outage) | guaq-ai |
| `~/ops/` | **Everything cron runs**, its logs and state (this folder) | ops |
| `~/backups/` | Database dumps only: `postgres/{daily,weekly}`, `postgres-events/`, `mongo/`, one-off pre-change dumps | ops |
| `~/projects/` | Side projects that are not part of guaq-ai: `market-os` (its two containers run from here), `hft-engine` | personal |
| `~/ssot/` | SSoT stack configs (Seafile, Immich, search, ingest). Documented in `/mnt/nas/shared/infra/` | SSoT |
| `~/logs/` | Logs of the SSoT system services (notion-sync, lightrag, paperless export) | SSoT |
| `~/actions-runner/` | GitHub Actions self-hosted runner for `resume-cv` (runs the deploy job). Path is baked into its registration | GitHub |
| `~/filebrowser.db` | Database of `filebrowser.service` (system unit points here) | SSoT |
| dot-folders | Tool configs and caches (`.config`, `.claude`, `.nvm`, ...). Not touched by this layout | tools |

## ~/ops

```
~/ops/
├── README.md     this file
├── crontab       the installed crontab (source: ops/edge-node/crontab)
├── bin/          every script cron runs
├── logs/         every log cron writes (rotated by housekeeping.sh at 20 MB, 4 kept)
└── state/        small state files and crontab backups
```

| Script | When | Does | Log |
|---|---|---|---|
| `bin/cpu_budget.sh` | sourced | `host_busy_pct`, `wait_for_headroom` for batch steps (docs/deployment/edge_node.md, "CPU budget") | - |
| `bin/backfill_tick.sh` | 09:40 daily and boot | restarts the in-container description refresh loop (`rb3.sh`) if it died | `employed-backfill.log` |
| `bin/maintenance.sh daily\|weekly\|monthly` | 06:30 / Sun 06:45 / 1st 07:15 | discovery, repair, retag, panel snapshot, market export; pushes `targets.json` back to git via `~/guaq-ai/employed/targets-sync` | `employed-maintenance.log` |
| `bin/ops_stats_tick.sh` | only while the ops console is open (`bin/ops_stats_on_demand.sh`, unit `ssot-ops-stats`) | container CPU/memory samples for the ops console | (writes to Postgres) |
| `bin/pg_backup.sh` | 02:30 | `pg_dump` of `job_alerts`, 3 daily + 1 weekly | `backup-postgres.log` |
| `bin/events_db_backup.sh` | 02:45 | dump of the events database | `backup-events.log` |
| `bin/watchdog.sh` | every 30 min | `/healthz`, fresh jobs in 26h, backup age, disk; emails on a change of state | `watchdog.log`, state `state/watchdog.state` |
| `bin/housekeeping.sh` | 03:17 daily and boot | catch-up backup if the newest is over 26h old, prunes `.env` backups and old audit rows, rotates `~/ops/logs`, writes `state/backup-status.txt` | `housekeeping.log` |
| `bin/runner_watchdog.sh` | 09:20 daily and boot | restarts the Actions runner if it died or stopped polling | `~/actions-runner/watchdog.log` |
| `bin/blog_tick.sh` | 20:40 daily and boot | puts blog posts that are due on jobs.guaqai.me (docs/blogging.md) | `blog-tick.log` |
| `bin/notify.sh` | sourced by the above | email via Resend to `ADMIN_EMAIL` (ntfy best-effort) | `notify.log` |
| crontab lines | 03:05 + 20:30 IST / 03:30 / 09:30 | scrape + role alerts, subscription reconcile, digest emails | `employed-scraper.log`, `employed-role-alerts.log`, `employed-reconcile.log`, `employed-digest.log` |
| crontab lines | Sun 04:00 | Docker image and build-cache prune | `docker-prune.log` |
| crontab line | hourly :05 | guaqai.me blog build | `guaqai-blog-build.log` |

## Wi-Fi failover

`wifi/` switches to another saved network when the current one stays connected but has no internet. It runs on
NetworkManager's connectivity event and every 30 seconds. It tries saved profiles with an autoconnect priority above 0,
highest first, so priorities are set with `nmcli connection modify <name> connection.autoconnect-priority <n>`, and each
needs its password saved. Log: `journalctl -t wifi-failover`.

## Changing anything here

1. Edit `ops/edge-node/` in the repo (scripts in `bin/`, schedule in `crontab`).
2. Install: `scp -r ops/edge-node buddywhitman@192.168.1.200:/tmp/ && ssh buddywhitman@192.168.1.200 bash /tmp/edge-node/install.sh`.
   It refuses to install a crontab that names a missing script, and saves the old one to `~/ops/state/`.
3. Commit. A change made only on the box is lost on the next install.

Secrets never live here: scripts read them from `~/guaq-ai/employed/scraper/.env`.

`ssot-ops-stats` (systemd): `ExecStart=/home/buddywhitman/ops/bin/ops_stats_on_demand.sh`, `User=buddywhitman`, `Restart=always`. It follows the dashboard log and samples when `/api/admin/ops/live` is requested.

Tempo: only jobs that bring a failing production back run often (the watchdog; autoheal and health checks in Docker). Everything else is daily.
