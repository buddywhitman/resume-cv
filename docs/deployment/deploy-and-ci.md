> Part of scraper/ architecture. Index: [CLAUDE.md](../../CLAUDE.md).

# Deploy & CI/CD

**Config precedence gotcha, in the order it actually bites:** the edge node's `scraper/.env` feeds
`docker compose`, which bakes env into the container at *creation*; the cron line's `docker exec -e ...`
overrides that per-run. `SCRAPE_ROLE_TYPE` was pinned to `both` in *both* the host `.env` and the crontab,
silently re-imposing the early-career coverage ceiling that `all` was meant to remove - changing the repo's
compose file alone did nothing. Also: **`docker cp` hot-swaps do not survive `docker rm`/recreate** - a
recreated container runs whatever the last built *image* holds, so re-copy the files after any recreate.

Deployment (`deploy.ps1` from repo root) runs the fast unittest suites, then `scp`s the files
dashboard.py and scraper.py actually import - plus `targets.json` - to the edge node and
`docker cp`s them into the running `job-scraper-dashboard` container (hot-swap, no rebuild).
**Don't hand-edit that list: `scraper/tests/test_deploy_manifest.py` derives it** by walking both
entrypoints' imports through the AST (including imports inside functions, which a grep misses) and
fails if anything is missing from `deploy.ps1` or the `FILES=` line in `scraper-ci.yml`, or if the
two disagree. It exists because the list drifted three times: `db_schema.py` crashed a deploy on
import (the visible failure), while `target_resolver.py` and `targets.json` were absent for far
longer and failed *invisibly* - a hot-swap only replaces what it names, so an omitted file keeps
whatever the last built image holds. The edge node was running a stale resolver, and no target
repair or prune had ever reached production. Defaults
to `192.168.1.200` (LAN - the only one reachable from outside the home network right now; the
Tailscale IP in `docs/deployment/edge_node.md` requires the caller's own machine to be on the
tailnet). Docker/Compose files are in `scraper/deployment/`.

## CI/CD (`.github/workflows/scraper-ci.yml`)
The workflow operates as a parallel DAG with concurrency cancellation on PRs (`cancel-in-progress: true` for non-`main` branches; see [ADR 028](../adr/028-ci-cd-parallelism-caching-and-concurrency.md)):
- `unit-tests` (`ubuntu-latest`): Pip cached on both requirements files. Runs bytecode compilation (`compileall`) and `python tests/run_fast_tests.py -v` (1,957 tests across 145 modules in ~25s, `SKIP_DB_POOL=1`, 0 DB dependency). Delivers feedback in ~35s.
- `integration-tests` (`ubuntu-22.04` + `postgres:16` service): Initializes DB schema, runs `python tests/test_multi_domain_ingestion.py`, all DB-backed API E2E suites, scratch-port dashboard E2E tests, and feed integrity audits.
- `browser-e2e` (`ubuntu-22.04`): Playwright Chromium cached via `actions/cache@v4` on `~/.cache/ms-playwright` keyed by OS + Playwright version (~50s download saved). Runs `python tests/run_browser_e2e.py` and `python -m unittest tests.test_routing_e2e -v`.
- `secret-scan` (`ubuntu-latest`): Regex scanner refusing committed API credentials or secret tokens.
- **Minutes budget (2026-10-13)**: the repo is private and had used 80% of its monthly Actions
  minutes (188 CI runs in a week, 112 of them PRs, ~8 billed minutes each). Pull requests now run
  only `unit-tests` and `secret-scan`; `integration-tests` and `browser-e2e` run on the push to
  `main` (still gating `deploy`) or on a PR labelled `full-ci`. Run them locally before merging
  (ship-and-verify skill). The scheduled blog publisher runs on the edge runner and dispatches CI
  with `deploy_only=true`, which skips those two suites; `deploy` then needs only a green
  `unit-tests` and no failed job.
- `deploy` job (`needs: [unit-tests, integration-tests, browser-e2e, secret-scan]`, only on push to `main`): runs on a **self-hosted runner
  registered directly on the edge node** (labels `[self-hosted, edge-node]`) - so "deploy" is
  just `cp` + `docker cp` + `docker restart` on the same machine, no SSH keys or LAN access
  needed as GitHub secrets. The runner itself has to be registered once by hand (short-lived
  registration token from repo Settings → Actions → Runners, or `gh api
  repos/<owner>/<repo>/actions/runners/registration-token -X POST`) - that's a one-time,
  human-run setup step, not something to automate from CI itself.
  *(See ADR 027 for test runner consolidation and ADR 028 for CI parallelism & caching architecture).*

## Manual deploy while Actions minutes are exhausted (2026-10-14)

`scraper-ci.yml` is dispatch-only until the monthly quota resets: with no minutes every push and
PR run failed in 2 s and nothing deployed. Procedure:

1. Run the CI test steps locally from a clean worktree of `origin/main` (ship-and-verify skill):
   `python tests/run_fast_tests.py`, plus the integration/browser suites for UI or DB changes.
2. `scripts/deploy_manual.sh` (laptop: scp to the edge node) or `EDGE_LOCAL=1 scripts/deploy_manual.sh`
   on the edge node. It reads the file list from the workflow's `FILES=` line, swaps files by
   rename keeping `.prev`, restarts `job-scraper-dashboard`, smoke-tests `/healthz`, `/v1` and
   `/api/pricing`, and rolls back on failure. Never add `/v1/jobs/count` to the smoke test (401).
3. The scheduled blog publisher now deploys through the same script on the edge runner instead of
   dispatching CI.

To restore push/PR CI after the quota resets, put the `push`/`pull_request` triggers back (kept in
the comment at the top of the workflow).
