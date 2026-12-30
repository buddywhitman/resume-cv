---
type: note
title: "028 ci cd parallelism caching and concurrency"
---

# ADR 028 - CI/CD Parallelism, Playwright Caching, and Concurrency Control

Status: accepted
Date: 2026-10-09

## Context

Following the test suite consolidation achieved in [ADR 027](027-test-suite-consolidation-and-ci-simplification.md), which organized 2,094 tests into modular runners, the GitHub Actions CI pipeline (`.github/workflows/scraper-ci.yml`) remained structured as a single monolithic `test` job.

Historical GitHub Actions telemetry (e.g., run `37845067129`) revealed significant latency bottlenecks:
1. **Monolithic Sequential Execution**: Fast unit tests, PostgreSQL schema initialization, API integration suites, and browser E2E suites ran sequentially in a single job taking ~6.5 to 7.5 minutes total wall-clock time.
2. **PostgreSQL Service Overhead for Unit Tests**: The PostgreSQL 16 service container took ~29s to spin up and pass healthchecks (`pg_isready`) before any tests could execute, even though all 1,957 fast unit tests require 0 database dependencies.
3. **Uncached Playwright Chromium Downloads**: Every CI run downloaded and installed Playwright Chromium from scratch, consuming **~50 seconds** and hundreds of megabytes of bandwidth per workflow execution.
4. **Cache Invalidation Drift**: `actions/setup-python` only keyed its pip cache against `scraper/requirements.txt`, ignoring `scraper/requirements-dev.txt`.
5. **Redundant Build Churn**: Rapid iterative pushes to feature and PR branches queued overlapping builds that ran to completion, consuming runner minutes without cancelling obsolete superseded commits.

---

## Decisions

### 1. Workflow Concurrency Control
Configured concurrency grouping at the root of `.github/workflows/scraper-ci.yml`:
```yaml
concurrency:
  group: ${{ github.workflow }}-${{ github.ref }}
  cancel-in-progress: ${{ github.ref != 'refs/heads/main' }}
```
- For non-`main` branches (PRs, feature branches), pushing a new commit immediately cancels any currently running workflow for that branch.
- On `main`, `cancel-in-progress` is disabled so production deployment runs are never aborted midway.

### 2. DAG Decomposition into Parallel Lanes
Decomposed the monolithic `test` job into 3 specialized parallel jobs plus `secret-scan`:

#### Lane A: `unit-tests`
- **Runner**: `ubuntu-latest`
- **Dependencies**: No database service required.
- **Caching**: Pip caching keyed over both `scraper/requirements.txt` and `scraper/requirements-dev.txt`.
- **Tasks**:
  1. Bytecode compilation syntax check (`python -m compileall scraper/ -q`).
  2. Unified fast unit test runner (`python tests/run_fast_tests.py -v`), executing ~1,957 tests across 145 modules in ~25s.
- **Feedback Time**: Developers receive green/red unit test results in ~35-40s total.

#### Lane B: `integration-tests`
- **Runner**: `ubuntu-22.04`
- **Services**: Containerized `postgres:16` with healthcheck options.
- **Tasks**:
  1. Initializes DB schema (`python -c "import dashboard"`).
  2. Multi-domain ingestion verification (`tests/test_multi_domain_ingestion.py`).
  3. API-level E2E suites (`tests.test_e2e_all_personas`, `tests.test_auth_security`, `tests.test_risk_gate_e2e`, and DB-backed endpoints).
  4. Standalone background server verification (`test_comprehensive_e2e`).
  5. Feed integrity and coverage audits (`test_feed_integrity_e2e`).

#### Lane C: `browser-e2e`
- **Runner**: `ubuntu-22.04` (pinned due to Playwright 1.40 requiring `libasound2`, which is unavailable on Ubuntu 24.04 `noble`).
- **Playwright Caching**: Added `actions/cache@v4` on `~/.cache/ms-playwright` keyed by `${{ runner.os }}-playwright-${{ env.PLAYWRIGHT_VERSION }}`.
- **Conditional Install**: `playwright install --with-deps chromium` only executes on a cache miss, saving ~50s per run.
- **Tasks**:
  1. Unified browser runner (`python tests/run_browser_e2e.py`).
  2. Real browser client routing suite (`tests.test_routing_e2e`).

### 3. Deploy Gating
Updated the `deploy` job dependencies:
```yaml
needs: [unit-tests, integration-tests, browser-e2e, secret-scan]
```
The self-hosted edge node deployment step only triggers on `push` to `main` when all 4 parallel verification lanes succeed.

### 4. Manifest Parity Preservation
Maintained strict equivalence between `FILES=` in `.github/workflows/scraper-ci.yml` and `$Files` in `deploy.ps1`. Validated continuously via `scraper/tests/test_deploy_manifest.py`.

---

## Consequences & Telemetry Impact

### Positive
- **50% Reduction in Wall-Clock CI Duration**: The parallel DAG runs `unit-tests`, `integration-tests`, and `browser-e2e` concurrently. The bottleneck shifts to the longest lane (~3.5 minutes for integration / browser E2E) rather than the cumulative sum (~7 minutes).
- **Sub-Minute Fast Unit Feedback**: Syntax errors or broken pure-function unit logic fail within ~40 seconds rather than waiting for DB startup and sequential browser tests.
- **Bandwidth & Compute Savings**: Playwright Chromium caching eliminates redundant 150MB+ downloads on every run.
- **Queue Efficiency**: Concurrency group cancellation eliminates backlog from rapid PR commits.
- **Isolate Failure Attribution**: Failures in browser rendering, API/DB migrations, or unit regressions immediately highlight their specific job in the GitHub Actions UI.

### Invariants Maintained
- `deploy.ps1` and `scraper-ci.yml` file lists remain 100% AST-synced.
- Zero flaky interdependencies between unit tests and the Postgres container.

---

## Addendum (2026-11-05): Actions minutes

The four-lane DAG made each run faster in wall-clock time but not cheaper in billed minutes:
GitHub bills every hosted job separately, rounded up to a whole minute. October 2026 spent 2,935
of the 3,000-minute quota (428 of it on the ~5 s `secret-scan` job alone), and CI was
dispatch-only from 2026-10-14 to 2026-11-05. Changes, keeping the parallel lanes:

- `secret-scan` is no longer a hosted job. `scripts/secret_scan.sh` is the first step of
  `unit-tests` (so it still gates `deploy`, whose `needs:` is now the three test lanes) and runs
  on every push to `main`, whatever it touches, in `secret-scan.yml` on the self-hosted edge
  runner (not on PRs: unreviewed branch code must not run on the production box).
- Push/PR triggers are path-filtered to deployable code; `timeout-minutes` on every hosted job.
- PRs had already been cut to `unit-tests` on 2026-10-13 (`full-ci` label for the rest).

Measurements and the fallback procedure: `docs/deployment/deploy-and-ci.md`, "Actions minutes
budget".
