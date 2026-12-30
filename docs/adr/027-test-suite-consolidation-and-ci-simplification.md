---
type: note
title: "027 test suite consolidation and ci simplification"
---

# ADR 027 - Test Suite Consolidation and CI/CD Simplification

Status: accepted
Date: 2026-10-09

## Context

Over months of rapid iterative development and autonomous agent PRs, the testing suite and CI pipeline accumulated substantial architectural bloat:

1. **Massive File and Test Sprawl**:
   - The test directory reached **2,094 tests across 179 test files** totaling **28,437 lines of test code** in a single flat directory (`scraper/tests/`).
   - Nearly every PR or UI tweak added a standalone `test_<pr_or_bug>.py` file rather than updating component suites.
   - **74 files (41.3%)** had fewer than 100 lines of code; **35 files (19.6%)** contained 3 or fewer tests.

2. **Eager DB Pool Initialization Bottleneck**:
   - In `scraper/dashboard.py`, `psycopg2.pool.ThreadedConnectionPool` was instantiated eagerly at module import time with 12 retries and 5-second backoff.
   - Any test importing `dashboard` in an environment without a running PostgreSQL database suffered a **60-second stall** before failing.
   - Because unit tests and DB-backed tests were co-located in `scraper/tests/`, standard automated test discovery (`python -m unittest discover`) was completely blocked.

3. **CI Command Line Monster**:
   - To bypass the DB hang during CI's "Fast unit tests" phase, maintainers manually enumerated **141 individual test modules** on a single **1,824-character bash line** in `.github/workflows/scraper-ci.yml`.
   - Any newly created test file was easily neglected (6 test files on disk were never wired into CI: `test_data_export`, `test_host_resolves_transient`, `test_sentry_regressions`, `test_smartrecruiters_country`, `test_report_roles_and_feedback`, `test_persona_feeds_e2e`).

4. **Redundant Subprocess Wrappers and Playwright Churn**:
   - 5 Python test files (`test_cascade_advance`, `test_city_scopes`, `test_fresh_stops`, `test_landing_nav_fit`, `test_logo_nav`) existed purely to run `subprocess.run(["node", ...])` on small JS files with 120s timeouts.
   - 15 separate Playwright browser test scripts in CI each launched their own `dashboard.py` server on random ports and spawned Chromium independently.

5. **Template Assertion Drift**:
   - As `dashboard_template.html` modernized from inline `onchange="..."` attributes to DOM `addEventListener("change", ...)` listeners for graduation year auto-advance, legacy template string regex assertions in `test_resume_shortcut_and_instrumentation.py` drifted and failed.

---

## Decisions

### 1. Lazy & Configurable DB Pool Initialization in `dashboard.py`
Refactored `dashboard.py`'s connection pool setup:
- Added `SKIP_DB_POOL` (skips connection pool entirely when set to `true`/`1`).
- Added `TESTING` flag support: limits retries to 1 when active instead of 12 (eliminating the 60s stall).
- Introduced `init_pool()` helper function for explicit runtime or test-driven pool allocation.
- In production, pool initialization retains the full 12-retry startup race protection unchanged.

### 2. Unified Node.js Runner (`test_client_scripts.py`)
Consolidated the 5 standalone Python subprocess wrappers into `tests/test_client_scripts.py`:
- Discovers and executes all client test files in `scraper/tests/js/*.test.js` under Node.js in ~0.5s.
- Existing legacy files (`test_cascade_advance.py`, `test_city_scopes.py`, `test_fresh_stops.py`, `test_landing_nav_fit.py`, `test_logo_nav.py`) delegate directly to `TestClientScripts` to preserve backward compatibility with existing scripts.

### 3. Unified Fast Unit Test Runner (`tests/run_fast_tests.py`)
Introduced `scraper/tests/run_fast_tests.py`:
- Sets `SKIP_DB_POOL=1` and `TESTING=1` to guarantee zero dependency on external PostgreSQL.
- Dynamically discovers all 145 pure-function, mock, and regex unit test modules without manual lists.
- Supports `-v`, `-f` (`--failfast`), `--list`, and substring filtering (`python tests/run_fast_tests.py <name>`).
- Executes all **1,957 unit tests in ~25 seconds** with zero errors or failures.

### 4. Unified Browser E2E Runner (`tests/run_browser_e2e.py`)
Introduced `scraper/tests/run_browser_e2e.py`:
- Aggregates and orchestrates the 14 Playwright browser E2E test scripts.
- Provides per-suite execution timing, centralized failure reporting, and `--failfast` execution.

### 5. Unified Integration Runner (`tests/run_integration_tests.py`)
Introduced `scraper/tests/run_integration_tests.py`:
- Aggregates the 18 DB-backed API, webhook, and server-spawning integration suites.

### 6. Modernized Template Assertions
Updated `scraper/tests/test_resume_shortcut_and_instrumentation.py` to assert the modern DOM event listener contract (`gyEl.addEventListener("change", ...)`) and `!state.ob.editOnly` auto-advance gating instead of stale inline HTML attributes.

### 7. CI Workflow Simplification
In `.github/workflows/scraper-ci.yml`:
- Replaced the 1,824-character line with:
  ```yaml
  - name: Fast unit tests (no server, no DB)
    working-directory: scraper
    run: python tests/run_fast_tests.py -v
  ```
- Replaced 14 sequential browser script executions with:
  ```yaml
  - name: Browser E2E suites (real Playwright clicks against the app shell)
    working-directory: scraper
    run: |
      python tests/run_browser_e2e.py
      python -m unittest tests.test_routing_e2e -v
  ```
- Wired previously omitted test suites (`test_data_export`, `test_host_resolves_transient`, `test_sentry_regressions`, `test_smartrecruiters_country`, `test_report_roles_and_feedback`) into active CI execution.

---

## Consequences

- **100% CI Maintainability**: Adding a new unit test no longer requires editing `.github/workflows/scraper-ci.yml`.
- **Zero Local DB Hangs**: Importing `dashboard` in local environments or tests executes in < 0.5s instead of hanging for 60s.
- **Fast Feedback Loop**: Full fast unit suite (1,957 tests) completes in 25.4s on 1 core.
- **Full Backward Compatibility**: Direct test invocations (e.g., `python -m unittest scraper.tests.test_e2e_flow` in `deploy.ps1`) continue to pass unmodified.
