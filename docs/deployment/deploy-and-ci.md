> Part of scraper/ architecture. Index: [CLAUDE.md](../../CLAUDE.md).

# Deploy & CI/CD

**Config precedence gotcha, in the order it actually bites:** the edge node's `scraper/.env` feeds
`docker compose`, which bakes env into the container at *creation*; the cron line's `docker exec -e ...`
overrides that per-run. `SCRAPE_ROLE_TYPE` was pinned to `both` in *both* the host `.env` and the crontab,
silently re-imposing the early-career coverage ceiling that `all` was meant to remove — changing the repo's
compose file alone did nothing. Also: **`docker cp` hot-swaps do not survive `docker rm`/recreate** — a
recreated container runs whatever the last built *image* holds, so re-copy the files after any recreate.

Deployment (`deploy.ps1` from repo root) runs the fast unittest suites, then `scp`s the files
dashboard.py and scraper.py actually import — plus `targets.json` — to the edge node and
`docker cp`s them into the running `job-scraper-dashboard` container (hot-swap, no rebuild).
**Don't hand-edit that list: `scraper/tests/test_deploy_manifest.py` derives it** by walking both
entrypoints' imports through the AST (including imports inside functions, which a grep misses) and
fails if anything is missing from `deploy.ps1` or the `FILES=` line in `scraper-ci.yml`, or if the
two disagree. It exists because the list drifted three times: `db_schema.py` crashed a deploy on
import (the visible failure), while `target_resolver.py` and `targets.json` were absent for far
longer and failed *invisibly* — a hot-swap only replaces what it names, so an omitted file keeps
whatever the last built image holds. The edge node was running a stale resolver, and no target
repair or prune had ever reached production. Defaults
to `192.168.1.200` (LAN — the only one reachable from outside the home network right now; the
Tailscale IP in `docs/deployment/edge_node.md` requires the caller's own machine to be on the
tailnet). Docker/Compose files are in `scraper/deployment/`.

## CI/CD (`.github/workflows/scraper-ci.yml`)
- `test` job (GitHub-hosted `ubuntu-latest`, triggers on any push/PR touching `scraper/**`):
  installs `scraper/requirements.txt` + Playwright Chromium, spins up a Postgres service
  container, and runs the full local test suite above end to end.
- `deploy` job (`needs: test`, only on push to `main`): runs on a **self-hosted runner
  registered directly on the edge node** (labels `[self-hosted, edge-node]`) — so "deploy" is
  just `cp` + `docker cp` + `docker restart` on the same machine, no SSH keys or LAN access
  needed as GitHub secrets. The runner itself has to be registered once by hand (short-lived
  registration token from repo Settings → Actions → Runners, or `gh api
  repos/<owner>/<repo>/actions/runners/registration-token -X POST`) — that's a one-time,
  human-run setup step, not something to automate from CI itself.

