# Edge node storage & maintenance

> **Paths below are as of the audit.** Since 2026-11-05 every cron script, log and state
> file lives under `~/ops/` and the crontab is versioned in `ops/edge-node/` (see its
> README). The scraper log is now `~/ops/logs/employed-scraper.log`, rotated by
> `housekeeping.sh` instead of its own crontab line.

Audited 2026-08-21. The disk was at **91% (377GB / 437GB)**. That was almost entirely one
thing - not the scraper, not Postgres, not logs:

```
docker system df
TYPE            TOTAL     SIZE      RECLAIMABLE
Images          247       297GB     256.5GB (86%)
Build Cache     146       44.78GB   39.33GB
Local Volumes   109       6.29GB    3.64GB (57%)
```

**~296GB of dangling Docker images and build cache**, accumulated across every project on
this shared box (Home Assistant alone had ~10 stale 3.3GB rebuilds sitting around) because
nothing ever pruned them. For scale: the actual `job_alerts` Postgres database is **95MB**
total. The scraper's own data was never the problem.

## What actually needs cleaning, and how often

| What | Size found | Rotated automatically today? | Fix |
|---|---|---|---|
| Docker images/build cache | ~296GB reclaimable | **No** - no prune cron existed | Weekly age-filtered prune (below) |
| `~/job-alerts/scraper_cron.log` | 56MB, growing every 8h forever | **No** - no logrotate entry for it | Weekly rotate cron (below), no root needed |
| Docker container logs (`json-file` driver) | small today, uncapped | **No** - no `max-size` set anywhere | Needs `/etc/docker/daemon.json` (root + `docker` daemon restart - see below, not automated) |
| OS logs (`/var/log/*`) | - | Yes, `logrotate.timer` (daily) | Already fine, no action |
| systemd journal | 118MB | Yes, self-capped | Already fine, no action |
| Postgres (`job_alerts` DB) | 95MB | N/A - not a size concern | No action needed |

## Automated (added, no root required)

Both added to `buddywhitman`'s crontab - `docker` commands work without sudo since the
user's in the `docker` group; log rotation is done with a plain `mv`+`gzip`, not
`logrotate`, so it doesn't need a `/etc/logrotate.d/` entry either.

```cron
# Weekly Docker image/build-cache prune - only removes what's been unused for 7+ days,
# so it won't evict cache for something you're actively rebuilding this week.
0 4 * * 0 docker image prune -af --filter "until=168h" >> /home/buddywhitman/docker_prune.log 2>&1
5 4 * * 0 docker builder prune -af --filter "until=168h" >> /home/buddywhitman/docker_prune.log 2>&1

# Weekly rotation of the scraper's cron log, keep last 4 (~1 month), gzip old ones.
0 3 * * 0 LOG=/home/buddywhitman/job-alerts/scraper_cron.log; if [ -s "$LOG" ]; then mv "$LOG" "$LOG.$(date +\%Y\%m\%d)" && gzip "$LOG.$(date +\%Y\%m\%d)" && touch "$LOG"; fi; ls -t /home/buddywhitman/job-alerts/scraper_cron.log.*.gz 2>/dev/null | tail -n +5 | xargs -r rm
```

Prune log itself (`~/docker_prune.log`) is small and append-only forever too - worth an eye
every few months, or fold it into the same rotation pattern if it grows.

## Not automated - needs root, do deliberately

**Docker daemon-wide log size cap.** No `/etc/docker/daemon.json` exists, so every
container's `json-file` logs grow completely unbounded - not urgent today (checked several,
all under a few MB) but there's no ceiling. Fixing it requires root and restarts the Docker
daemon, which **restarts every container on the box** - do this in a maintenance window, not
casually:

```bash
sudo tee /etc/docker/daemon.json <<'EOF'
{
  "log-driver": "json-file",
  "log-opts": { "max-size": "10m", "max-file": "3" }
}
EOF
sudo systemctl restart docker
```

This sets the *default* for new containers; already-running containers keep their current
(uncapped) logging config until they're recreated (not just restarted) - e.g. next time
`docker compose up -d` or an image update recreates them.

## Compute

Live `docker stats` snapshot was unremarkable (`guaq-ai-postgres-1` briefly ~9% CPU,
`marketos-worker` the biggest memory user at ~770MB/2GB). That snapshot misses
`job-scraper-dashboard`'s real peak, though: every 8h (`crontab -l`: `0 */8 * * *`),
`scraper.py` runs inside the container via `docker exec` and launches headless Chromium
(Playwright) for every `playwright_html`-fallback target - that's the actual compute
burst for this app. The container's resource limit (`scraper/deployment/docker-compose.yml`)
is 1.0 CPU / 1.5GB - watch for scrape timeouts/OOM if that's not enough once traffic grows;
raise it there (checked against the host's real free capacity - see ADR 008 / that file's
comments before bumping further, this is a shared box).

## Repeated LAN connectivity drops (both ends, diagnosed 2026-08-21)

SSH/HTTP to `192.168.1.200` was timing out intermittently all session (self-recovering after
seconds to ~1 minute each time), while `jobs.guaqai.me` - routed through a different path -
kept working throughout. Root cause was on **both ends**, same class of issue:

**Client (the machine driving these deploys, `192.168.1.201`)**: Windows Wi-Fi adapter
(Killer AX1650i) had "allow the computer to turn off this device to save power" enabled, and
was reassociating with the AP roughly every 5–15 minutes (10 reassociation cycles logged in
under an hour - `Microsoft-Windows-WLAN-AutoConfig/Operational`, event IDs 11004/11005/11010).
Each cycle briefly drops the link. **Fixed**: disabled that power-management setting
(`MSPower_DeviceEnable` for the adapter, `Enable = False`) and set the power plan's Wireless
Adapter Settings → Power Saving Mode to Maximum Performance on both AC and battery (AC was
already correct; DC/battery was set to Maximum Power Saving, the most aggressive option).

**Server (`192.168.1.200`) - the bigger surprise**: it's connected via **Wi-Fi
(`wlp2s0`), not the wired Ethernet port**. `enp0s31f6` exists, is administratively `UP`, and
has a driver - it's just `NO-CARRIER` because no cable is plugged in. On top of that, Linux
Wi-Fi power-save is **on** (`iw dev wlp2s0 get power_save` → `on`), and the signal is
borderline-weak for a stationary always-on box: **-71 dBm**, with an oddly low RX bitrate
(12 Mbit/s vs 57.8 Mbit/s TX) suggesting the AP struggles to hear it cleanly.

**The real fix, not yet done - plug the server into Ethernet.** `enp0s31f6` is already up
and ready; DHCP should just work the moment a cable is connected. That removes the server's
whole side of this problem in one step (power-save, signal strength, reassociation - all
irrelevant on a wired link) and is a better fit for a box running a database and a dozen-plus
containers than Wi-Fi ever was. Until that's physically done, the software mitigation
(needs root - I don't have passwordless sudo on this box):

```bash
sudo iw dev wlp2s0 set power_save off
```

That alone won't fix the weak signal, only the power-save contribution - the cable is the
actual fix.

---

# Self-improvement loop (`~/ops/bin/maintenance.sh`, added 2026-09-07)

Every tool it runs already existed and **none of them ever ran**. `discover_targets.py`
is documented in CLAUDE.md as "the highest-yield coverage lever, by a distance" (585
verified boards on its first run) and was a script somebody had to remember to type. So
were `repair_targets.py`, `verify_targets.py`, `purge_junk_listings.py`, `retag_jobs.py`
and `dedupe_by_url.py`. A capability nobody invokes is the same as one that doesn't exist.

```
maintenance.sh {daily|weekly|monthly}
```

| Profile | Cron | Does |
|---|---|---|
| `daily` | 06:30 | `retag_jobs --only-untagged` (fills tagging gaps for rows whose description arrived later via the backfill), `purge_junk_listings --apply` (retro-applies the quality gate; converges at ~0 and writes an undo file) |
| `weekly` | Sun 06:45 | `discover_targets --apply` (**the self-improving part** - reads ATS URLs out of already-ingested postings, so more scraping yields more employers), `repair_targets --apply` (re-detects a target's ATS and rewrites `scrape_method`, i.e. assigns an API where one exists and falls back to Playwright where none does), `repair_targets --update-outcomes` (scores last week's repairs improved/no_change/reverted from real job counts), `dedupe_by_url --apply` |
| `monthly` | 1st 07:15 | `verify_targets --apply` (repairs human-facing URLs into CXS endpoints, reclassifies mismethod targets; only `gone` AND never-produced is ever removable), `prune_dead_targets --apply`, `discover_campus_boards --apply` |

## The five rules it enforces

1. **Everything runs inside the container.** The host shell's `.env` resolves
   `DATABASE_URL` to a *dev* database with a fraction of the rows. Tools that decide
   removals on "has this target ever produced a job" then answer *no* for nearly
   everything - one such run marked 122 live employers removable.
2. **Never overlap the scrape.** Both want the same home uplink, and running too much at
   once has taken SSH and the public site down. It checks for a running `scraper.py` and
   skips the tick (verified: the first live run did exactly this). Scrapes now start at
   00:00, 08:00 and 16:00 IST and run 8-10h, so one is always running: the check yields
   only to a scrape younger than 6h, and the cron times above sit past that mark. At the
   old 03:15 the daily tick met a 3h-old scrape and skipped every day from 2026-10-12, so
   retags, the junk purge, the panel backstop and the entity refresh all stopped.
   Crontab: `30 6 * * *` daily, `45 6 * * 0` weekly, `15 7 1 * *` monthly.
3. **`targets.json` is committed back to the repo.** It is in the deploy manifest, so the
   next CI deploy overwrites the host copy - without this, every discovered board would
   be silently reverted. The node is `gh`-authenticated and pushes to `main` from a
   dedicated clone (`~/targets-sync`), checked out with `-f` so one failed commit cannot
   wedge every later run (it did from 2026-10-11 to 10-15, issue #195).
4. **Destructive work is rare and guarded.** Removal only runs monthly, and both tools
   refuse to act against a database with fewer than 500 proven targets (their own gate).
5. **Failures push, they don't just log.** ntfy, same as the watchdog.

Each job has its own timeout so one wedged tool can't hold the lock all day, and the
whole run logs to `~/ops/logs/employed-maintenance.log`.

Each step is also an Axiom event in `employed-server` (from `python axiom_sink.py <event> key=value`, run in the worker):
`maintenance_step` has `profile`, `step`, `rc` and `seconds`; `maintenance_run` closes the run with `outcome`
(`ok`, `failed` with the steps in `failed`, or `skipped` because a scrape was young). No `maintenance_run` in a day means
the script did not run or was cut off.

## Backup retention

`pg_backup.sh` keeps 3 daily + 1 weekly dumps and prunes **by count, not age** - an age
filter deletes everything if backups stop running for a fortnight, which is exactly when
the old ones matter most. At ~44MB compressed that is roughly 1GB steady-state, against a
437GB disk that sat at 91% from Docker images alone.
