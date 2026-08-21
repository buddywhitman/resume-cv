# Edge node storage & maintenance

Audited 2026-08-21. The disk was at **91% (377GB / 437GB)**. That was almost entirely one
thing — not the scraper, not Postgres, not logs:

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
| Docker images/build cache | ~296GB reclaimable | **No** — no prune cron existed | Weekly age-filtered prune (below) |
| `~/job-alerts/scraper_cron.log` | 56MB, growing every 8h forever | **No** — no logrotate entry for it | Weekly rotate cron (below), no root needed |
| Docker container logs (`json-file` driver) | small today, uncapped | **No** — no `max-size` set anywhere | Needs `/etc/docker/daemon.json` (root + `docker` daemon restart — see below, not automated) |
| OS logs (`/var/log/*`) | — | Yes, `logrotate.timer` (daily) | Already fine, no action |
| systemd journal | 118MB | Yes, self-capped | Already fine, no action |
| Postgres (`job_alerts` DB) | 95MB | N/A — not a size concern | No action needed |

## Automated (added, no root required)

Both added to `buddywhitman`'s crontab — `docker` commands work without sudo since the
user's in the `docker` group; log rotation is done with a plain `mv`+`gzip`, not
`logrotate`, so it doesn't need a `/etc/logrotate.d/` entry either.

```cron
# Weekly Docker image/build-cache prune — only removes what's been unused for 7+ days,
# so it won't evict cache for something you're actively rebuilding this week.
0 4 * * 0 docker image prune -af --filter "until=168h" >> /home/buddywhitman/docker_prune.log 2>&1
5 4 * * 0 docker builder prune -af --filter "until=168h" >> /home/buddywhitman/docker_prune.log 2>&1

# Weekly rotation of the scraper's cron log, keep last 4 (~1 month), gzip old ones.
0 3 * * 0 LOG=/home/buddywhitman/job-alerts/scraper_cron.log; if [ -s "$LOG" ]; then mv "$LOG" "$LOG.$(date +\%Y\%m\%d)" && gzip "$LOG.$(date +\%Y\%m\%d)" && touch "$LOG"; fi; ls -t /home/buddywhitman/job-alerts/scraper_cron.log.*.gz 2>/dev/null | tail -n +5 | xargs -r rm
```

Prune log itself (`~/docker_prune.log`) is small and append-only forever too — worth an eye
every few months, or fold it into the same rotation pattern if it grows.

## Not automated — needs root, do deliberately

**Docker daemon-wide log size cap.** No `/etc/docker/daemon.json` exists, so every
container's `json-file` logs grow completely unbounded — not urgent today (checked several,
all under a few MB) but there's no ceiling. Fixing it requires root and restarts the Docker
daemon, which **restarts every container on the box** — do this in a maintenance window, not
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
(uncapped) logging config until they're recreated (not just restarted) — e.g. next time
`docker compose up -d` or an image update recreates them.

## Compute

Live `docker stats` snapshot was unremarkable (`guaq-ai-postgres-1` briefly ~9% CPU,
`marketos-worker` the biggest memory user at ~770MB/2GB). That snapshot misses
`job-scraper-dashboard`'s real peak, though: every 8h (`crontab -l`: `0 */8 * * *`),
`scraper.py` runs inside the container via `docker exec` and launches headless Chromium
(Playwright) for every `playwright_html`-fallback target — that's the actual compute
burst for this app. The container's resource limit (`scraper/deployment/docker-compose.yml`)
is 1.0 CPU / 1.5GB — watch for scrape timeouts/OOM if that's not enough once traffic grows;
raise it there (checked against the host's real free capacity — see ADR 008 / that file's
comments before bumping further, this is a shared box).
