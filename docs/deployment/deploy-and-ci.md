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

> **Beta first (2026-12-06):** changes land on the `beta` branch and deploy to `job-scraper-beta` (:8051, own database, no live keys); `main` is promoted from it weekly and is the only thing that deploys production. See [beta.md](beta.md).

## CI/CD (`.github/workflows/scraper-ci.yml`)
Triggers: push to `main` and pull requests, **path-filtered** to deployable code (`scraper/**`
except `*.md`, `deploy.ps1`, `scripts/deploy_manual.sh`, `scripts/secret_scan.sh`, the workflow),
plus `workflow_dispatch`. Docs, `ops/` and the résumé vault never start a hosted run.
The jobs form a parallel DAG with concurrency cancellation on PRs (`cancel-in-progress: true` for
non-`main` refs; see [ADR 028](../adr/028-ci-cd-parallelism-caching-and-concurrency.md)):
- `unit-tests` (`ubuntu-latest`, 10 min timeout): first `scripts/secret_scan.sh` (refuses
  credential-shaped strings in the tracked tree), then `compileall` and
  `python tests/run_fast_tests.py -v` (~2,490 tests, no DB). About 1-2 billed minutes.
- `integration-tests` (`ubuntu-22.04` + `postgres:16` service, 20 min timeout): schema init,
  `tests/test_multi_domain_ingestion.py`, every DB-backed API E2E suite, the scratch-port
  dashboard E2E and the feed integrity audit. About 2 billed minutes.
- `browser-shard` (four `ubuntu-22.04` jobs side by side, each with its own database): Playwright
  Chromium cached on `~/.cache/ms-playwright`; `tests/run_browser_e2e.py --shard I/4` (suites
  balanced by the durations in `WEIGHT`) and, on shard 1, `tests.test_routing_e2e`. About 4
  minutes of wall clock (one job took about 12). `browser-e2e` is the single check that is green
  only when every shard is; deploys and `ci_already_tested.sh` read that name. It includes the site QA sweep (`tests/test_site_qa_e2e.py`,
  rules in `tests/qa_audit.py`): every fixed page, the DB pages and one sitemap URL per family, at
  390/768/1280/1920 px in light and dark, with the phone menu and filters drawer opened too. It
  fails on sideways scroll, cut-off elements, text below 4.5:1 (alpha-composited background), text
  under 11px, text running into other text, phone tap targets under 24px (WCAG 2.5.8 spacing
  exception honoured), more than four header links on a phone, and script or HTTP errors. About
  40 s plus server start; on failure the screenshots are uploaded as the `site-qa-screenshots`
  artifact. Run it locally with `QA_SHOTS=/tmp/qa python tests/test_site_qa_e2e.py`
  (`TEST_BASE_URL=` to audit beta or production). A finding that cannot be fixed yet goes into
  `tests/qa_known.json` with a reason; that file only shrinks.
  It also runs the first-visit performance budgets (`tests/test_perf_budget_e2e.py`, budgets in
  its `BUDGET` dict, which only tighten):
  - **Cache contract:** every 200 carries Cache-Control. Every HTML page has an ETag and answers
    its own ETag with a 304. Fingerprinted scripts are cached for a year and marked immutable.
    Text over 1.4 kB is gzipped. The landing page's API reads are cacheable, and per-visitor ones
    (pricing) are `private`.
  - **Weight:** at most 120 kB of HTML and 420 kB of JS per file, compressed. `app.js` is at about
    394 kB, so that limit is a ratchet to bring down.
  - **Load:** 24 concurrent first-time visitors × 3 rounds over every page and landing API. p95
    time to first byte must stay under 600 ms for HTML and 800 ms for APIs, a cold first render
    under 3 s, and there must be no errors.
  - **Core Web Vitals:** measured on a cold cache, with third-party scripts blocked, on a
    Lighthouse-mobile phone (390 px, 4x CPU, 1.6 Mbit/s, 150 ms RTT) and on a desktop. LCP must be
    at most 2.5 s, CLS at most 0.1, TBT at most 300 ms, and at most 700 kB may be transferred
    before `load`. The signed-in app must not download the landing's hero video.
  - **Output:** every number goes to the `perf-budget` artifact. Locally:
    `PERF_JSON=/tmp/perf.json python tests/test_perf_budget_e2e.py`, or with
    `TEST_BASE_URL=` set to measure beta.
- Both DB-backed jobs end with **query plans** (`tests/check_query_plans.py`): every statement a
  request ran during the job, captured by `db_timing.py` through `QUERY_CAPTURE`, is EXPLAINed with
  sequential scans off. The job fails when a growing table has no usable index, or when one
  request runs more than 25 statements. See docs/observability.md.
- Pull requests run only `unit-tests`; `integration-tests` and `browser-e2e` run on the push to
  `main` (gating `deploy`) or on a PR labelled `full-ci`. Run them locally before merging UI or DB
  work (ship-and-verify skill).
- `deploy` (`needs: [unit-tests, integration-tests, browser-e2e]`, push or dispatch on `main`,
  gated on repo variable `EDGE_RUNNER_ONLINE`): runs on a **self-hosted runner on the edge node**
  (labels `[self-hosted, edge-node]`), so a deploy is a local stage, rename and `docker restart`
  with a smoke test and automatic rollback; no SSH keys or LAN access in GitHub secrets. The
  runner was registered once by hand (`gh api repos/<owner>/<repo>/actions/runners/registration-token
  -X POST`); `ops/edge-node/bin/runner_watchdog.sh` restarts it if it dies or stops polling.
- `.github/workflows/secret-scan.yml`: the same `scripts/secret_scan.sh` on **every** push to
  `main`, whatever paths it touches, on the edge runner (no hosted minutes). Not on PRs: that
  runner is the production box, so only reviewed code on `main` runs there.
- The blog publisher (`blog-publish.yml`, hourly) runs on the edge runner and deploys with
  `EDGE_LOCAL=1 scripts/deploy_manual.sh`. It pushes nothing (see "Nothing pushes to main or beta").

## Nothing pushes to main or beta (2026-12-16)

`main` only takes a release from `beta`, and both are protected. Every automated writer goes
through a pull request into `beta`:

| Writer | How it lands |
|---|---|
| `ats-offices`, `campus-extract`, `overture-offices`, `techparks-fetch`, `issuer-size` | the shared composite action `.github/actions/data-pr` (branch from `beta`, commit, PR, auto-merge; uses `RELEASE_PAT` when it can write, because a PR opened with the built-in token starts no checks) |
| edge maintenance `targets.json` | force-pushes the bot branch `data/targets-sync` (rebuilt from `beta`); `data-sync-pr.yml` opens or keeps its PR |
| `blog-publish` | no commit at all: rebuilds `blog_data.py` in a throwaway checkout and deploys it; CI's deploy job rebuilds too, so a release never unpublishes a post |

`issuer-size` also deploys its file at once, like the blog. Deploys merge the live
`targets.json` into the shipped one (`scripts/merge_targets.py`) so boards found since the
release are kept. `tests/test_workflow_pushes.py` (fast suite) fails on any push to `main` or
`beta` in a workflow or edge script. Workflow edits take effect for scheduled runs only once
they reach `main` (GitHub runs schedules from the default branch).
  *(ADR 027: test runner consolidation; ADR 028: parallelism and caching, with the 2026-11-05
  minutes addendum.)*

## What blocks a merge, and the PR gate (2026-12-16)

Every PR into `beta` or `main` has one required check, `ci-gate` (`.github/workflows/pr-gate.yml`).
It waits for Scraper CI's jobs on the PR's head commit and fails if any of them failed. Auto-merge
waits for it, so **a failing drift guard blocks the merge**: nothing merges around it.

The drift guards are ordinary tests in the fast unit suite (`unit-tests`), so they run on every PR
that touches `scraper/`:

| Guard | Fails when |
|---|---|
| `test_surface_sync` | `docs/reference/` is stale (run `scripts/gen_reference.py`), or a tool, endpoint, quota, dataset, page or setting is missing from a surface that must list it |
| `test_event_catalogue` | an event in the code is missing from `docs/observability.md`, or a listed one no longer exists |
| `test_deploy_manifest` | a new root module is missing from `deploy.ps1` or the deploy job's `FILES` |
| `test_template_build` | `dashboard_template.html` was not rebuilt from `src/` |
| `test_legal_pages` | `legal/*.html` changed without regenerating `legal_pages.py`, or a slug is missing from the footer, sitemap or `llms.txt` |
| `test_upgrade_modal_plan_sync`, `test_tier_labels`, `test_copy_voice` | pricing and plan copy disagree with `dodo_payments.py`, or copy breaks the voice rules |

Why the inbox filled with red `ci-gate` runs, and what changed:

- Adding `full-ci` only counted from the next push, so UI PRs were re-pushed once. The old head's
  Scraper CI was cancelled, and the three gate runs on it (opened, labeled, ready_for_review) each
  saw `cancelled` and failed. Every PR sent three failure emails for a commit nobody was merging.
- Now Scraper CI also starts on `labeled` (only for `full-ci`; other labels skip every job), so no
  re-push is needed.
- A gate run exits green as soon as the PR's head is a newer commit, or a newer gate run exists on
  the same commit (GitHub reads the newest check of a name), and it reads only the latest run of
  each job, so a run cancelled in favour of a fuller one is not a failure.

## Scoped browser suites (2026-12-16)

Suites that guard one area (the intel workspace, the employer workspace, the hero video, the
language bar, the tier button) ran on every full-ci PR whatever it changed: about 4 of the 9
minutes. `SCOPED` in `scraper/tests/run_browser_e2e.py` now names each one's area as file paths
and words in the changed lines; on a pull request (`--changed-from HEAD^1`, the base of GitHub's
test merge) a scoped suite runs only when the change touches its area or the suite itself. A push
to `main` (the deploy gate) and a local run still run every suite, so a regression in an area a PR
did not seem to touch is still caught before production. A suite not in `SCOPED` is core and
always runs; add one there only together with the area it guards.

## CI runner

`unit-tests` runs on a hosted runner by default (2026-12-13): the repository is public, so hosted minutes are free, and a hosted runner is always there. A self-hosted runner is opt-in, for when you want CI off GitHub's machines. Never the edge node, which serves traffic on 8 GB of RAM:

1. On the laptop (or a cloud VM), open the repository's Settings, Actions, Runners, New self-hosted runner, and follow the steps there. Give it the extra label `ci` (`./config.sh --url ... --token ... --labels ci`), then run it as a service (`sudo ./svc.sh install && sudo ./svc.sh start`). It needs Python 3.11+ and `git`; Node and the virtualenv are fetched by the workflow.
2. `gh variable set CI_RUNNER --body '["self-hosted","ci"]'` and `gh variable set CI_SELF_HOSTED --body true`.

With `CI_SELF_HOSTED` unset or not `true`, jobs go hosted. While it is `true` and the `ci` runner is offline, jobs wait for it (on 2026-12-13 that held every merge for 40 minutes): unset the variable to go back to hosted. Dependabot always runs hosted. `deploy` and `deploy-beta` always run on the edge node: they deploy there.

## Actions minutes budget

> **2026-12-13:** the 2,000 hosted minutes ran out. Every hosted job then failed with zero steps ("recent account payments have failed or your spending limit needs to be increased"), while self-hosted jobs such as `secret-scan.yml` kept running. `unit-tests` now runs on the edge node's runner by default (its own checkout folder `ci-unit`, a virtualenv cached per hash of the requirement files, `nice -n 15`): the suite is pure functions and takes about 45 s. (Superseded the same day: the repository went public, hosted minutes are free, and hosted is the default again; see "CI runner".) Dependabot pull requests always run hosted. `integration-tests` and `browser-e2e` stay hosted (they need Postgres service containers and Chromium) and run only on pushes to `main`/`beta` or a `full-ci` label, so while the quota is out, production deploys go through a `workflow_dispatch` of Scraper CI with `deploy_only` (unit tests on the edge, then deploy) or `scripts/deploy_manual.sh`. Releases (`release.yml`, `promote-beta.yml`) are hosted too and wait for the reset.

> **2026-12-06:** December 1-6 billed 481 hosted minutes (Scraper CI: pushes 229, pull requests 214), a pace of about 2,400 a month against the Free plan's 2,000. Most of the excess was the same commit tested twice: a pull request labelled `full-ci` ran all three suites, then the squash merge ran them again on `main`. Now the first step of `unit-tests` on a push (`scripts/ci_already_tested.sh`) finds the merged pull request, checks that its head's Scraper CI run passed `unit-tests`, `integration-tests` and `browser-e2e`, and checks that the pushed tree differs from that head in no file this workflow watches. If all three hold, every other `unit-tests` step and both other suites are skipped and `deploy` runs (it already accepts skipped suites). Any doubt (no pull request, no green run, a lookup failure, a watched file changed by the merge) runs the suites as before. A push merged from a green `full-ci` pull request now bills 1 minute instead of about 9. `main` moves several times a day (blog publisher, other agents), so an exact match is rare: when the only difference is `main`'s own commits since the pull request's run, in watched files the pull request did not touch, `unit-tests` runs in full (about 1 minute) and only `integration-tests` and `browser-e2e` are skipped (about 7 minutes saved). The first live merge (#375, 2026-12-07) ran everything because the blog publisher had changed `scraper/blog_data.py` in between, which is what led to this rule. Use `full-ci` only on pull requests that need the integration or browser suites before merge, and do not push empty commits to re-trigger CI: every push re-runs `unit-tests`.

> **2026-12-01:** the new `Guaq-AI/employed` repository is on the Free plan (2,000 hosted minutes, not 3,000). Measured since the November trims: 635 min. Scheduled hosted work now runs under a governor and yields to CI; `browser-e2e` skips pushes that cannot change the UI. See [actions-offload.md](actions-offload.md). The October analysis below is kept for the history.

The repo is private: 3,000 hosted minutes a month (self-hosted minutes are free). Measured
2026-11-05 from every job's start and end time in October (hosted jobs bill per job, each
rounded **up** to a whole minute; re-measure with `scripts/actions_usage.py`):

| October 2026 | Billed min |
|---|---|
| Total, 500 runs (quota ran out 2026-10-14) | 2,935 |
| by event: pull requests / pushes to `main` | 1,492 / 1,404 |
| old monolithic `test` job (before the ADR 028 split) | 948 |
| `browser-e2e` | 877 |
| `secret-scan` (a ~5 s grep, 428 runs x 1 min) | 428 |
| `integration-tests` | 379 |
| `unit-tests` | 264 |
| blog publisher, npm publish, Copilot | 20 |

Since then: PRs run only `unit-tests` (2026-10-13); the secret scan became a step of
`unit-tests` plus a free self-hosted workflow, triggers are path-filtered, and every hosted job
has a timeout (2026-11-05). Measured on the first runs after that: a PR run bills 2 minutes
(`unit-tests` 1m03s); a deploying push bills about 10 (`unit-tests` 1m02s, `integration-tests`
1m44s, `browser-e2e` 5m14s; `deploy` and the secret scan run free on the edge runner). At
October's pace (~200 pushes, ~220 PR runs) that is about 2,440 minutes, inside the quota with
~18% headroom. Batching related work into one PR is still the biggest lever, and
`browser-e2e` is the job to look at first if the budget gets tight again.

If the quota runs out again, every run fails in ~2 s and nothing deploys. Then:
1. Remove the `push`/`pull_request` triggers from `scraper-ci.yml` (dispatch stays).
2. Run the CI test steps locally from a clean worktree of `origin/main` (ship-and-verify skill).
3. `scripts/deploy_manual.sh` (laptop: scp to the edge node) or `EDGE_LOCAL=1
   scripts/deploy_manual.sh` on the edge node. It reads the file list from the workflow's
   `FILES=` line, ships HEAD (not the working tree), swaps files by rename keeping `.prev`,
   restarts `job-scraper-dashboard`, smoke-tests `/healthz`, `/v1` and `/api/pricing`, and rolls
   back on failure. Never add `/v1/jobs/count` to the smoke test (401).

## Zero-downtime dashboard reloads (2026-12-10)

`docker restart job-scraper-dashboard` closed port 8050 for the whole cold start (60-90 s on the
edge node), so every deploy showed visitors a 502 / "Couldn't load jobs". The container's main
process is now a small supervisor (`scraper/handoff.py`, automatic inside a container, override
with `DASHBOARD_HANDOFF=0/1`) that owns the listening socket and runs `dashboard.py` as a worker.

- The deploy sends `docker kill -s USR2 job-scraper-dashboard`. The supervisor starts a second
  worker on the same socket; it loads the snapshot, warms and loads the feed index while the old
  worker keeps answering, and calls `accept()` only after it writes its ready file. Then the old
  worker gets SIGTERM, stops accepting and drains (8 s). Connections in between wait in the shared
  backlog; none is refused. `/healthz` reports `gen` (worker generation) and `supervised`; the deploy
  waits for `gen` to change, and `/tmp/handoff.status` in the container records `ok` / `failed`.
- A failed or stuck new worker (exit, or no ready file in 420 s) is killed and the old one keeps
  serving. A worker that dies on its own (OOM kill) is respawned on the same socket in about a second.
- A plain `docker restart` is still used when the supervisor itself changed (`handoff.py`), on the
  first deploy of this feature, or when the running container is not supervised.
- Two workers overlap for about a minute, so the container limit is 3 GB (the deploy applies it with
  `docker update --memory 3g --memory-swap 3584m`; `docker-compose.yml` carries the same value).
  Check the host has the headroom (`free -m`) if the deploy log shows OOM kills during a handoff.

## Running CI without Actions minutes (December 2026)

- **Any machine or cloud session that opens a PR:** `bash scripts/ci_local.sh`. Runs secret scan, unit, integration and browser suites against a throwaway Postgres (Docker, or your own `DATABASE_URL`) and posts the `local-ci` commit status. Deploy without Actions: `scripts/deploy_manual.sh`.
- **Laptop runner** (see "CI runner" above; `CI_RUNNER` also routes the integration and browser jobs): runner `laptop-wsl` in WSL Ubuntu, `~/actions-runner`, started by the Windows task "GitHub runner (WSL, resume-cv)". If the laptop is off, jobs wait; delete the variable to stop using it.
- **The repository is public.** `~/actions-runner/guard.sh` (job-started hook) refuses pull requests from forks on the laptop runner. The edge-node runner has no such guard.

## A release deploys itself (#826)

A push to `main` needs no hand step. The deploy job, in order:

1. `scripts/edge/ensure_image.sh` asks the image whether it has every pin in `requirements.txt` and compares the
   Dockerfile's hash. If either differs it builds (niced, cached layers), tags the old image `:rollback`, and new
   code never runs on an image that lacks what it imports. Beta keeps its own image, `employed-beta`.
2. Folders a container once created as root (`scraper/scripts`) are handed back to the runner's user.
3. Files are swapped. A code change is a zero-downtime worker handoff; a new image or a changed compose file gets
   the dashboard a new container, since a restart keeps old settings. A failed smoke test restores files and image.
4. `ops/edge-node/install.sh` runs when anything under `ops/edge-node` changed: cron, maintenance, watchdog.
5. The scrape worker is never recreated during a run. The deploy leaves `~/ops/state/worker-refresh`, and
   `worker_refresh.sh` acts on it when the worker is idle or just before the next scrape.

Edge cache: public pages revalidate within an hour, `robots.txt` too, and a page cached before a deploy still
finds a working map script. Decisions are covered by `tests/test_handsfree_deploy.py`.
