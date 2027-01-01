# Edge Node Architecture & Deployment (100.109.10.43 / Tailscale)

## Overview
The Employed by GuaqAI platform runs its primary ingestion engine and real-time dashboard on a dedicated local edge node at `100.109.10.43` (Tailscale) / `192.168.1.200`. This architecture supports massive multithreading and local PostgreSQL ingestion without bloating the cloud deployment resources, making it perfect for rapid iterations.

## Directory Structure
**The whole home-directory map lives in [`ops/edge-node/README.md`](../../ops/edge-node/README.md)**
(installed on the box as `~/ops/README.md`). The parts that concern this product:

```bash
~/guaq-ai/employed/
├── scraper/          # deployed code, bind-mounted at /app into both containers
│   ├── deployment/   # docker-compose.yml (shipped by every deploy since 2026-11-05) + Dockerfile
│   ├── .env          # every secret the app and the ops scripts read
│   └── targets.json  # the employer-board catalogue
├── scraper.new/      # deploy staging (scripts/deploy_manual.sh, CI deploy job)
├── scraper.prev/     # the files the last deploy replaced = the rollback source
└── targets-sync/     # sparse clone of this repo; maintenance.sh pushes targets.json to data/targets-sync
~/ops/                # everything cron runs (bin/), its logs (logs/) and state (state/)
```

## Root path: `~/guaq-ai/employed` (the `~/job-alerts` symlink is gone)
Moved from `~/job-alerts` on 2026-09-29 and kept reachable through a `~/job-alerts` symlink
until 2026-11-05, when every reference (both containers' bind mounts, the compose file,
the ops scripts, the crontab, the CI deploy job, `deploy.ps1`, `scripts/deploy_manual.sh`)
was moved to the real path and the symlink removed. Nothing should say `job-alerts` any
more except old ADRs and notes.

## Two containers, not one (since 2026-09-28)
The `python scraper.py` cron job (twice a day since 2026-12-30) runs inside its own container, `job-scraper-worker`
(also defined in `deployment/docker-compose.yml`, idle via `sleep infinity`, cron `docker exec`s
into it) - **not** inside `job-scraper-dashboard` anymore. It was, and every deploy's
`docker restart job-scraper-dashboard` killed whatever scrape was mid-flight: measured 8 deploys
in 24h on 2026-09-27/28, each truncating the run, which is what was actually behind a days-long
decline in fresh rows (nothing was wrong with the scraper's logic). `deploy.ps1` / CI's deploy step
only ever restart `job-scraper-dashboard`; `job-scraper-worker` is never touched by a deploy, so a
scrape now only stops at its own natural end. Both containers share the same bind-mounted `/app`
(see below), so a code change reaches the next cron tick without restarting the worker at all.

## Docker Configuration (`docker-compose.yml`)
The web server operates inside the `job-scraper-dashboard` Docker container, which is configured to:
- Bind directly to the host network (`network_mode: "host"`). This allows it to connect easily to `postgresql://admin:admin@localhost/job_alerts`.
- Expose the UI dashboard on port `8050`.
- Mount `targets.json` and `page_hashes.json` so crawler states persist across container restarts.

## CPU budget (since 2026-12-10)

The host has 4 cores and 7.6 GB. Live traffic (the dashboard) and batch work (the scrape, the
refresh pass, nightly maintenance, beta) share it. Batch work is built to go as fast as it is
allowed to, and Linux gives any idle core to whatever is runnable. So with no budget, batch work
fills the machine, and a traffic spike finds no free core. The goal is not low use at all times.
The goal is that live requests always get CPU first, and batch work never holds the host above
about 90%.

**Measured on 2026-12-10, before the budget:** load average 10-12 on 4 cores. CPU pressure
(`/proc/pressure/cpu`, "some avg10") was 82%: in 82% of the time, some runnable task was waiting
for a core. The CPU limits were dashboard 1, worker 3, beta 0.5 and Postgres unlimited, which
adds up to more than 4. One Postgres query could use 3 cores (2 parallel workers). The worker's
scrape ran at `nice 15`, but the Postgres queries it sent ran at full priority, and so did the
refresh pass and every maintenance job. Maintenance runs inside the dashboard container, so it
shared the web server's one core at equal priority.

The budget has three layers:

1. **cgroup weights** (`cpu_shares`, which is `cpu.weight` on cgroup v2). Weights decide who runs
   when cores are contended, and they take effect at once:

   | container | weight | cap |
   |---|---|---|
   | `job-scraper-dashboard` | 2048 | 1 core |
   | `guaq-ai-postgres-1` | 1024 | 3 cores |
   | `job-scraper-worker` | 128 | 1.5 cores (was 3); since 2026-12-25 it depends on the hour, see "Fast hours" |
   | `job-scraper-beta` | 128 | 0.5 core (0.4 since 2026-12-25) |

   The worker cap went from 3 to 1.5 cores. Two scrape shards used about 1 core between them,
   because the scrape mostly waits on the network. The caps add up to 5 cores, but that is a set
   of ceilings, not a reservation, and Postgres's load is mostly what the other containers ask it
   to do. Weights decide who goes first. A hard ceiling on the whole host would also cap the
   traffic it is meant to protect, so there is none.
2. **Postgres parallelism.** `max_parallel_workers_per_gather = 1` (was 2) and
   `max_parallel_workers = 2` (was 8), set with `ALTER SYSTEM` (kept in `postgresql.auto.conf` on
   the data volume). One query now uses at most 2 cores, and all parallel queries together get 2
   extra workers at most. The feed-index rebuild and facet counts at dashboard start-up were the
   largest parallel queries.
3. **Batch steps wait for headroom.** `ops/edge-node/bin/cpu_budget.sh` provides `host_busy_pct`
   and `wait_for_headroom`:
   - `maintenance.sh` waits for host CPU below 75% before each step, for up to 10 minutes, so
     work is delayed but never skipped. It then runs the step at `nice -n 15` inside the
     dashboard container.
   - The crontab runs `role_alerts`, `digest_runner`, `reminder_email` and
     `reconcile_subscriptions` at `nice -n 10`.
   - `backfill_tick.sh` starts the refresh pass (`rb3.sh`) at `nice -n 15 ionice -c3`.
   - `rb3.sh` drops to concurrency 2 with a 60-second pause when the host is at 85% or more.
   - Once fewer than 50 postings are left, `rb3.sh` sleeps 10 minutes between chunks. Before
     this, it ran a full "not yet re-read" count every 30 seconds to re-read 3 rows.

**Where the settings live.**
- The container weights and caps for the dashboard, worker and beta are in
  `scraper/deployment/docker-compose*.yml`.
- The Postgres cap is in `~/guaq-ai/docker-compose.yml` on the host, which is not in this repo.
- The weights and caps were applied to the running containers with `docker update`. That change
  survives restarts but not a recreate, and a recreate reads the compose files.

To check:

```bash
docker inspect -f '{{.Name}} cpus={{.HostConfig.NanoCpus}} shares={{.HostConfig.CpuShares}}' \
  job-scraper-dashboard guaq-ai-postgres-1 job-scraper-worker job-scraper-beta
cat /proc/pressure/cpu
docker exec guaq-ai-postgres-1 psql -U admin -Atc "show max_parallel_workers_per_gather"
```

To undo: `docker update --cpus 3 --cpu-shares 1024 job-scraper-worker` (and similar for the
others), and `ALTER SYSTEM RESET max_parallel_workers_per_gather; ALTER SYSTEM RESET
max_parallel_workers; SELECT pg_reload_conf();`.

**Schedule around visitors (2026-12-10).** PostHog, 28 days: 55-60% of each day's events
arrive 10:00-15:00 UTC (15:30-20:30 IST), and the trough is 02:00-09:00 UTC. The cron times
below are in IST, the host's time zone.
- The scrape runs twice a day, at 03:05 and 20:30 IST (21:35 and 15:00 UTC); see "Fast hours" below.
  Nothing scrapes between about 09:00 and 20:30 IST. Check `share_read_24h` in `/v1/meta` freshness.
- Daily/weekly/monthly maintenance runs at 12:45 / 13:00 / 13:15 IST (07:15-07:45 UTC), in that
  free window and before the peak.
- **Fast hours (since 2026-12-25).** A host timer, `ssot-traffic-mode.timer`, runs
  `~/ops/bin/traffic_mode.sh` at 03:00 and 08:00 IST (21:30 and 02:30 UTC; the edges come from PostHog's
  quietest hours and a weekly `refresh` can move them). It is the owner's, it is not in this repository, and
  a `docker update` by hand is undone at the next edge:

  | | 03:00-08:00 IST | all other hours |
  |---|---|---|
  | `job-scraper-worker` | 3 cores, 3 GB | 0.4 core, 1 GB |
  | host shell: cron, deploys, the CI runner (`user.slice`) | 3 cores | 0.4 core |
  | `job-scraper-beta` | 0.4 core, 384 MB | 0.4 core, 384 MB |

  `prod_limits.sh` sets these (the numbers in the compose files hold only until it next runs). So heavy
  work belongs in the fast hours. Until 1 Jan 2027 the scrape still started at 20:30 and 04:30 IST at full size. The evening run put 12
  boards and two browsers on 0.4 core and 1 GB: it swapped, was throttled 60% of the time, read about 1,400 boards in 7 h
  (the night run reads 7,000-10,000), timed out 240 good ones, and held the lock past the start of the fast hours.
  Now the full run starts at 03:05 IST, and the 20:30 run is sized for 0.4 core (one process, 3 boards, 1 browser).
  If the window moves, move the 03:05 line in `ops/edge-node/crontab` with it.
- The refresh pass (`rb3.sh`) sleeps through 10:00-15:00 UTC, and beside a scrape outside the fast hours.
- The full feed index is built after each scrape, in the worker (`build_index.py`); the web server loads the file, and takes up new and
  closed roles every 10 minutes (`FEED_INDEX_DELTA_S`). When it built the index itself, holding two at once, it was killed for memory twice
  on 29 Dec 2026.
- **Out of memory.** The kernel OOM-killed `python dashboard.py` 11 times that day at its
  1.25 GB cgroup limit (`dmesg -T | grep "Killed process"`, cgroup = the dashboard's container
  id). `restart: always` brought it back (`RestartCount` 8 by 15:00 IST). Each start then
  rebuilt the feed index and warmed intel, which pushed memory up again. There were 3 kills
  in the 26 hours before PR #492 and 9 in the 6 hours after it: #492 raised the one response
  cache cap from 256 to 1200 for intel, and feed pages (up to ~3.7 MB each) could then fill it.
  Fixed: separate caps (`RESPONSE_CACHE_MAX` 256 for feed and other answers,
  `RESPONSE_CACHE_INTEL_MAX` 1200 for intel), and the container limit went to 2 GB (worker to 3 GB).
- **Deploys.** Each push to `main` that passed CI restarted the dashboard, including commits
  that changed no file the server runs (docs, tests) or only `targets.json` (maintenance pushes
  it back, and agents commit new boards). The deploy now restarts only when a deployed file
  other than `targets.json` changed. The dashboard reads `targets.json` only at start, for ATS
  labels in admin stats, so those labels may lag until the next code deploy.

Postgres itself was never rebuilt. What restarts cost is the dashboard reading every active job
from Postgres (a COPY of ~770k rows) to rebuild its in-memory feed index, then running the intel
warm-up queries. Beta does the same against its own copy of the data on the same Postgres each
time a beta deploy recreates it.

**Maintenance runs in the worker container (2026-12-10).** `maintenance.sh` used to `docker exec`
into the dashboard container, so a retag or an export shared the web server's 2 GB limit and could
get it OOM-killed. It now runs in `job-scraper-worker` (3 GB, CPU weight 128). That container got
only the keys these jobs read, listed in `docker-compose.yml` under `scraper:` (Resend and the
unsubscribe-signing password for `intel_alerts`; the export directory and R2 settings for
`datasets`; the public URL). It has no Clerk, Dodo or Telegram keys, because it runs a headless
browser against third-party pages. If the worker has no `RESEND_API_KEY` (not recreated yet),
`maintenance.sh` falls back to the dashboard container and logs why. After a change to the worker's
environment, recreate it when no scrape runs: `cd ~/guaq-ai/employed/scraper/deployment &&
docker compose up -d --no-deps --force-recreate scraper`.
Tested in the worker on 2026-12-10: retag, purge, dedupe, entity refresh, retention, panel snapshot,
market export, coverage worker, intel alerts (no send), repair outcomes, and the weekly discovery,
repair, verify, prune and campus steps in their no-write modes.

**Slow public pages with an idle host (2026-12-10).** Three separate causes, found in this order:
- **DNS.** `/etc/systemd/resolved.conf.d/edge-dns.conf` named `192.168.1.1` first. That address no
  longer answers, so every uncached lookup waited 2-3 s (outbound fetches, Clerk, Resend, the tunnel's
  own refresh, "Failed to refresh DNS local resolver" in the cloudflared log). Now `1.1.1.1 8.8.8.8`;
  lookups take 0.04 s. Backup: `~/ops/state/edge-dns.conf.bak-20261210`.
  Containers did not get that fix until 2026-12-25: Docker's own list (`/etc/docker/daemon.json`) still had
  the dead address first, so every lookup in the scraper, the web server and beta took 3 s. The compose
  files now set `dns:` themselves (`tests/test_handsfree_deploy.py` keeps it there).
- **The edge node is on 2.4 GHz Wi-Fi.** The ethernet port has no carrier (`/sys/class/net/enp0s31f6/carrier`
  is 0), the default route is `wlp2s0` on channel 11, with 5 million tx retries and 2-10% loss to the
  internet. Raw speed is fine (about 40 Mbit/s up and down). A cable would remove this.
- **Cloudflare serves this zone from Paris.** From Bangalore, `CF-RAY` for `jobs.guaqai.me` and
  `jobs-beta.guaqai.me` ends in `CDG`, while `www.cloudflare.com` answers from `BLR`. The tunnel's four
  connections are in Mumbai, Bengaluru and Chennai, so each request goes India, Paris, India.
  Origin time is 2-6 ms (`server-timing`); the public time is 1-60 s. Switching the tunnel to http2
  made it worse and was reverted. Plan and routing settings are in the Cloudflare dashboard.

**Beta stop schedule: not added.** Across 60 days, every UTC hour had commits or CI runs (the quietest,
20:00 UTC, had 17), so no clock interval is idle. Beta idles at 0.01% CPU and 0.4-0.7 GB.

**Deploys cost CPU too.** Each deploy restarts the dashboard. The restart rebuilds the feed index
from a full `COPY` of active jobs, re-runs the facet counts and warms the intel cache. On
2026-12-10 the dashboard restarted about 15 times as branches merged. Each time, the feed had no
index for 400-650 s, and /api/jobs answered 503/409 ("Couldn't load jobs"). Since then, a restart
loads the last full build from disk (`scraper/.cache/feed_index.pkl`) and serves it at once; see
docs/dashboard.md, "Restarts and the snapshot".

## Rapid Iteration Deployment (Hot-Swapping)
To minimize downtime and avoid full image rebuilds during iterative development, we use a Hot-Swap methodology.
The local `deploy.ps1` automates this process:

1. **SCP Transfer:** Pushes updated Python scripts to `~/guaq-ai/employed/scraper/` on the edge node.
2. **Docker CP:** Copies the scripts directly into the running `/app` directory of the `job-scraper-dashboard` container.
3. **Restart:** Restarts the container (`docker restart job-scraper-dashboard`), which takes less than 2 seconds, immediately applying the new application logic to the live UI at `jobs.guaqai.me`.

## When Hot-Swap Isn't Enough (dependency/env changes)

Hot-swap only copies `.py`/`.html` files into the running container's writable
layer - it does **not** install new Python packages and does **not** pick up new
environment variables (those are baked in at container creation, not read again on
a plain `docker restart`). Discovered 2026-08-21: the image hadn't been rebuilt since
`rapidfuzz` and `PyJWT[crypto]` were added to `requirements.txt`, so real Clerk
session-token verification was silently falling back to the anonymous `dev_admin`
identity for every request in production, and `skill_syncer.py` couldn't run either.
The Dockerfile also used to hardcode its own separate package list instead of
installing from `requirements.txt` - the two had already drifted. Fixed by having
the Dockerfile `pip install -r requirements.txt` directly (one list, not two).

The compose file is in the deploy manifest (since 2026-11-05), so the copy on the box is
always the repo's, but a deploy only *copies* it: limits, healthchecks and new env vars take
effect on the next recreate. Before that the edge copy had drifted (dashboard at 0.5 CPU /
768 MB against the repo's 1 CPU / 1280 MB).

Whenever `requirements.txt` changes, or a new env var needs to reach the container,
hot-swap isn't sufficient - do a real rebuild + recreate from
`~/guaq-ai/employed/scraper/deployment/`:

```bash
docker stop job-scraper-dashboard && docker rm job-scraper-dashboard
docker compose build
docker compose --env-file ../.env up -d
```

**`--env-file ../.env` is required, not optional.** Docker Compose auto-loads a
`.env` only from the same directory as the compose file itself
(`scraper/deployment/.env`), not from `scraper/.env` where the real secrets live -
running plain `docker compose up -d` from `deployment/` silently falls back to every
`${VAR:-default}` in `docker-compose.yml`, which for `CLERK_WEBHOOK_SIGNING_SECRET`
is an empty string. It'll look like it started fine (container healthy, site up) with
webhook verification quietly rejecting everything. Always confirm after a rebuild:

```bash
docker exec -i job-scraper-dashboard python - < scraper/deployment/check_image_deps.py  # every pin present
docker inspect job-scraper-dashboard --format '{{range .Config.Env}}{{println .}}{{end}}'  # real values, not blank
```

`check_image_deps.py` compares the container's installed distributions against the
`requirements.txt` the mount already exposes at `/app`, and both deploy paths now run it
after the restart. It exists because **forgetting this rebuild fails silently.** Optional
dependencies are imported lazily on purpose (so one feature's missing package can't
crash-loop the app), so a stale image doesn't error on boot - it just leaves that one
feature permanently answering with its failure message. `pypdf`/`defusedxml` shipped
exactly this way and resume PDF and DOCX upload were dead in production from launch until
`tests/test_resume_import_formats_e2e.py` was pointed at the live host. A green deploy and
a responding `/` proved nothing.

Once the container exists with the right env baked in, `deploy.ps1`'s hot-swap +
`docker restart` keeps working fine for pure code changes - no need to repeat this
until requirements.txt or an env var changes again.

## CI/CD Pipeline
- Before any deployment to the edge node, `deploy.ps1` enforces an E2E testing suite (`test_e2e_flow.py` / `test_ui_filters_e2e.py`) to guarantee functional stability.
- After passing tests, it synchronizes changes with the GitHub Remote and then initiates the hot-swap process to `192.168.1.200`.

## Testing the Deployed GUI
Since user preferences (such as Clearance, Education Level, and Visa requirements) heavily modify the frontend presentation via client-side calculations and AJAX polling, any core engine updates are validated against Playwright E2E browser automation scripts targeting `http://192.168.1.200:8050/`.

## Data safety and self-healing (added after a near-miss)

### The recreate trap - now fixed structurally
Deploys used to `docker cp` individual `.py` files into the **running container's
writable layer**. `docker rm` discards that layer, so any recreate - an image rebuild,
an env change, a compose edit - silently reverted the app to whatever the last *built
image* held. This happened for real: a `docker compose up -d --force-recreate` to pick
up new env vars rolled production back to a `dashboard.py` predating `taxonomy.py`,
`risk_engine.py`, `inference.py`, `dodo_payments.py` and `telemetry.py`. The site kept
answering `200` throughout, because the old code simply never imported them.

`docker-compose.yml` now mounts the **whole scraper directory** at `/app`. The
container runs what is on host disk, so:

- a recreate is harmless; nothing to re-copy afterwards
- a deploy is `scp`/`cp` onto `~/guaq-ai/employed/scraper` + `docker restart`
- `scraper_state.json` and `scraper.log` persist instead of dying with the layer
- **never reintroduce `docker cp`** - onto a mount it fails with *device or resource
  busy*, and `tests/test_deploy_manifest.py` fails the build if it reappears

### requirements.txt is a deployed file
The edge node **builds its image from the host copy**. That copy had drifted behind
the repo, so every rebuild installed the old dependency set - `sentry-sdk` was pinned
in the repo for months and never once installed, leaving error reporting a silent
no-op. It is in both deploy manifests now, pinned by a test.

After any dependency change:
```bash
cd ~/guaq-ai/employed/scraper/deployment
docker compose --env-file ../.env build          # --env-file matters, see above
docker compose --env-file ../.env up -d --force-recreate
docker exec job-scraper-dashboard pip list | grep -i sentry   # confirm it landed
```

### Backups (`~/pg_backup.sh`, nightly 02:30)
There were none. 396k job rows plus every user account, preference set and referral
lived on one host with no copy anywhere.

- `pg_dump -Fc` **from inside `guaq-ai-postgres-1`** (the host has only the pg_wrapper
  stub, and dumping inside guarantees client/server major versions match)
- gzipped to `~/backups/postgres/{daily,weekly}`; 14 daily + 8 Sunday weeklies
- pruned **by count, not age** - an age filter deletes everything if backups stop for a
  fortnight, exactly when the old ones matter most
- fails loudly if a dump comes back under 1 MB (a failed dump that exited 0)

Restore one table, or everything:
```bash
gunzip -c ~/backups/postgres/daily/job_alerts-<stamp>.dump.gz | \
  docker exec -i guaq-ai-postgres-1 pg_restore -U admin -d job_alerts --clean --if-exists
# inspect first:  ... | docker exec -i guaq-ai-postgres-1 pg_restore --list
```

### Watchdog (`~/ops/bin/watchdog.sh`, every 30 min)
`autoheal` already restarts a container whose healthcheck fails. The watchdog covers
the *silent* failures, where the process serves 200s while the product rots:

| check | threshold |
|---|---|
| dashboard answers `/healthz` (a real `SELECT 1`), not just `/` | immediate |
| new jobs ingested | none in 26h (≈3 missed 8-hourly runs) |
| database backup exists | none newer than 48h |
| disk usage on `/` | ≥ 90% |

Alerts go through **`~/ops/bin/notify.sh`** (source: `ops/edge-node/bin/notify.sh`): an email
via Resend to `ADMIN_EMAIL`, with ntfy tried best-effort; every attempt is logged to
`~/ops/logs/notify.log`.
`maintenance.sh` uses the same sink. It only notifies on a *state change*, so a persistent
problem doesn't email every 30 minutes and train you to ignore it.

Every ops script and the crontab are installed together from `ops/edge-node/` with its
`install.sh` (see that directory's README).

## Incident 2026-11-05: Postgres could not start after a reboot (6h)

What happened, in order:

1. An unclean shutdown/reboot at about 10:30 IST. Postgres's WAL was fine.
2. `guaq-ai-postgres-1` failed to start with exit 127 (`OCI runtime create failed`):
   `~/guaq-ai/docker-compose.yml` bind-mounts `./scripts/init-multiple-dbs.sh` and
   `./scripts/init_rag.sql`, and a home-directory reorganisation that morning had deleted
   `~/guaq-ai/scripts/`. A bind mount whose source is missing stops the container from
   being created at all, even though those files only run on a brand-new data volume.
3. The dashboard booted, retried the pool for 60s, gave up, and never tried again.
4. `GET /api/user/profile` answered 200 with defaults (`onboarding_completed: false`), so
   every signed-in user was sent into onboarding. Finishing it crashed with
   `UnboundLocalError: signup_notice` (64 × HTTP 500, "Something went wrong on our side").
5. The container healthcheck probed `/` (static, 200) and the watchdog's alerts went to
   ntfy, which had been removed from compose. Nobody was told.

Fixed: `~/guaq-ai/scripts/` recreated (do not delete it; both files carry a header saying
so). The app now retries the pool every 15s in the background and applies the schema and
feed index when it arrives (`recover_db_pool`); profile and onboarding answer 503 with no
database, and the client retries instead of opening the wizard; the healthcheck probes
`/healthz`; alerts email. Axiom monitor **"Employed: dashboard has no database"** fires on
pool failures or "database unavailable" answers. Regression test:
`scraper/tests/test_db_outage_handling.py`.

The same outage stopped `events-events-api-1` (Prisma P1001, `restart: on-failure` gave up)
and with it `events-nginx-1`, which cannot resolve its upstream. After any Postgres outage,
check `docker ps -a` for exited containers that depend on it.

## Host cleanup 2026-11-05

Moved first to `/mnt/nas/shared/backups/server/cleanup-20261105/`, then erased once the new
layout had run cleanly (the same evening; nothing referenced the archive). The list of what
went is kept at `~/ops/state/cleanup-20261105-MANIFEST.txt` on the edge node: dated `.bak` copies of cron scripts and crontabs, one-off logs
and scripts from August-October (`backfill_driver.*`, `manual_scrape*.log`, `cov/`,
`load_test.py`, `lt_up.sh`, `post_scrape_host.sh`, `zp.py`, undo CSVs), the July-era loose
files at the root of `~/guaq-ai/employed/` (an old `dashboard.py`, `scraper.py`, compose
file and test scripts that nothing ran), and stale `~/guaq-ai` copies
(`docker-compose.yml.bak/.save`, `.env.bak`, `update_pass.sql`).

Removed: the `job-scraper-staging` container. Its code and compose file under
`~/guaq-ai/staging` were already gone (since 2026-11-02), so it failed on every boot; its
`docker inspect` is saved in the archive and the `job_alerts_staging` database is untouched.

Second pass, the same day: the cron scripts, their logs and state moved from the home
root into `~/ops/{bin,logs,state}`; the crontab became a versioned file
(`ops/edge-node/crontab`) with an installer; the `~/job-alerts` symlink was retired;
`market-os` and `hft-engine` moved under `~/projects/`; and a crontab job for
`~/lex-machina`, which no longer exists, was dropped. `~/guaq-ai/employed/scraper.new` /
`scraper.prev` stay: they are the deploy's staging and rollback directories.

The same pass found `~/targets-sync` deleted (around 2026-11-03), so weekly discovery had no
way to push `targets.json` back to git and the next deploy would have reverted it. It is
recreated as a 1 MB sparse clone at `~/guaq-ai/employed/targets-sync`.

Since 2026-12-16 `main` and `beta` are protected, so the sync no longer pushes to `main`: it
rebuilds the bot branch `data/targets-sync` from `beta` with the live file and force-pushes it
(nobody else commits there), and `.github/workflows/data-sync-pr.yml` opens or keeps its PR
into `beta` with auto-merge. Until that reaches a release, every deploy (CI's and
`scripts/deploy_manual.sh`) runs `scripts/merge_targets.py`, which keeps the live boards the
release lacks (main's entries win where both have the id). `tests/test_workflow_pushes.py`
fails if any workflow or edge script pushes to `main` or `beta` again.

### GitHub Actions runner watchdog (`~/ops/bin/runner_watchdog.sh`, every 10 min)
Source of truth: `ops/edge-node/bin/runner_watchdog.sh`, installed with the rest of
`ops/edge-node/`. It lived only on the box for a while, which meant a host rebuild would
have silently lost it.

The runner is **not** a systemd service (the deploy account has no root), so nothing else
restarts it. Two distinct failure modes, both observed in production:

| failure | symptom | detection |
|---|---|---|
| listener process dies | no `Runner.Listener` | `pgrep` |
| listener alive but stops accepting work | GitHub reports the runner **online and idle** while a queued job sits unclaimed | `_diag` log stops advancing |

The second one is the nastier of the two and is why `pgrep` alone was not enough. Observed
2026-09-08: the broker long-poll dropped with `BrokerServer System.Net.Sockets.
SocketException (125): Operation canceled … Back off N seconds`, the listener went quiet,
and a `deploy` job stayed queued for **40 minutes** with `gh api …/actions/runners`
cheerfully reporting `status=online busy=false`. Neither `pgrep` nor the GitHub API can see
this; the only local symptom is that the runner stops writing `_diag`. A restart cleared it
instantly and the queued job ran within four seconds.

Restarting an idle runner costs ~15s and is harmless, so a false positive is cheap - but a
restart *during* a job would kill the deploy the watchdog exists to protect, hence the
`Runner.Worker` guard. This connectivity fault appears to be chronic on this host: the same
backoff signature reappeared immediately after the next job completed.

## Observability (updated 2026-10-06)

- **Axiom** receives every root-logger record, every analytics event and every HTTP request
  from the dashboard and the scrape worker, as structured JSON in the `employed-server`
  dataset (`axiom_sink.py`). Enabled by `AXIOM_TOKEN` in the edge `.env`. Both containers
  need the token in their compose `environment:` block, or the variable is silently absent.
- **Monitors** (Axiom, email notifier "Employed ops email"): 5xx spike, dashboard ERROR logs,
  no dashboard traffic in 30 minutes, and (since 2026-11-05) "dashboard has no database":
  any pool failure or "database unavailable" answer in 10 minutes.
- **Dashboard:** "Employed: platform health" (six panels on `employed-server`).
- **Compose drift:** the edge `docker-compose.yml` is hand-maintained and the deploy does not
  rewrite it. A new env var must be added on the edge as well as in the repo.


## Cloudflare 1033 / 530 with SSH still working (2026-12-06)

Symptom: `jobs.guaqai.me` answers 530 (error 1033), `ssh edge-node` works. The tunnel is down, not the box.

Cause seen: after a reboot the node was on wifi (`wlp2s0`; ethernet `enp0s31f6` DOWN, no global IPv6).
`cloudflared` prefers IPv6 edge addresses, its startup precheck hard-failed, and `TimeoutStartSec=15`
killed it in a restart loop. Fix, on the node only (the unit holds the tunnel token, so it is not in the repo):

- `/etc/systemd/system/cloudflared.service`: `ExecStart=... tunnel --edge-ip-version 4 run --token ...`, `TimeoutStartSec=60`
- `sudo systemctl daemon-reload && sudo systemctl restart cloudflared`
- Check: `journalctl -u cloudflared -n 20` shows `Registered tunnel connection`; `curl https://jobs.guaqai.me/healthz`.
- Also check the ethernet cable (`ip -br a`).

The scraper no longer records `ERR_NAME_NOT_RESOLVED` as a target failure while the node's own resolver is down
(`scraper.local_dns_down`).

## Crawlers (30 Dec 2026)

Release 1.9.1 opened 27,000 map pages to crawlers. Within hours ClaudeBot, PerplexityBot and GPTBot fetched 15,000 an
hour, each with a preview image drawn on request (0.85 s). The health check timed out behind them and autoheal restarted
the site four times in 20 minutes. Since then:

- Crawlers that are not search engines share `CRAWLER_SLOTS` (4) of the 48 request slots, and get a 429 with
  `Retry-After` beyond them. Search engines, assistants fetching a page for a person, `/v1`, `/mcp` and anything that did
  not come through Cloudflare are never counted.
- `/healthz` needs no slot and has its own database connection: busy is not broken.
- A map page reads its place's rows from a list per location (`live_query.map_rows`), not every row. Preview images are
  one per country.
- The map's pin index is kept compressed per city (`map_pins._pack`).

## Memory of the web container (30 Dec 2026)

The web worker rests at 1.7 to 2.3 GB of its 3 GB and reaches 2.9 GB while it builds the job index, so anything else in that container
gets it killed. It was, nine times in 30 hours.

- **Mail jobs run in `job-scraper-worker`**, which has the keys they read. Only jobs that need a Dodo or Telegram key still run beside
  the server. `tests/test_quiet_logs_and_starts.py` holds the list.
- A job that imports `dashboard.py` for its scorer passes `DASHBOARD_SCHEMA_INIT=0`: the server applies the schema, never a job.
- **Two allocator pools** (`dashboard.cap_allocator_pools`). glibc keeps a pool per thread, and a thread per request grew them without end.
- Importing `dashboard.py` reads no table. The sitemap built at import used to scan `jobs` four times, 45 s before each start.
