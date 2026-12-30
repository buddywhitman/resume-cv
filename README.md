---
type: note
title: "README"
---

# Project Context: Employed by GuaqAI / Universal 24/7 Off-Campus Job Ingestion Engine

## Overview
This repository is the central hub for the **Employed by GuaqAI** platform (jobs.guaqai.me), an automated 24/7 universal off-campus job monitoring engine. It actively indexes live open positions across thousands of global target companies (via ATS APIs) and multi-source job feeds (Reddit, RSS boards). See `docs/mission.md` for current coverage numbers - the ones here were stale.

## Progressive Disclosure & Agent Handoff

### Architecture & Design Philosophy
1.  **Ingestion Layer (`scraper.py`, `job_board_aggregator.py`)**:
    *   Targets 17 major ATS platforms (Workday, Greenhouse, Lever, Ashby, etc.) via direct API polling to bypass HTML anti-bot defenses.
    *   Aggregates RSS feeds (WeWorkRemotely, RemoteOK) and Reddit JSON APIs.
    *   Uses aggressive regex classification to reject "candidate pitches" and "custom tool showcases" (e.g. `scripts/maintenance/clean_reddit_for_hire.py`).
2.  **Tagging & Classification (`hierarchical_tagger.py`)**:
    *   Non-AI progressive parameterizer. Extracts YOE, graduation batch year (2024–2028), Visa Sponsorship (`H1B`), Relocation Support, Work Arrangement (`remote`/`hybrid`/`on_site`), Tech Stack, and implicit Location scopes.
3.  **Frontend Dashboard (`dashboard.py`)**:
    *   A vanilla JS/HTML/CSS dashboard served via a lightweight `ThreadingHTTPServer`.
    *   **Aesthetic Principle**: Pure, minimal SaaS design (high contrast, monochrome, no bevels, no typical AI-generated gradients).
    *   **Session Management**: Uses `localStorage` to persist profile preferences (batch year, CGPA, work auth country) and strictly filters the global view based on these settings (e.g., hiding jobs outside auth-country unless remote/visa-sponsored).
    *   **Rate Limiting**: Sliding window in-memory rate limiter (120 req/min public, 15 req/min sensitive).

### Database Schema & Credentials
*   **Database Engine**: PostgreSQL (running locally via Docker or on the edge node).
*   **Connection URL Format**: `postgresql://admin:admin@localhost/job_alerts` (Note: adjust host/credentials based on local vs edge-node deployment).
*   **Core Tables**:
    *   `jobs` (`id`, `title`, `company`, `location`, `url`, `is_active`, `suitability_score`, `applied`, `reviewed`, `created_at`).
    *   *(Future)* `users`, `tickets` for the dashboard settings and support portals.

### Deployment Details
*   **Edge-Node Architecture**: Hosted on a remote edge node, serving the dashboard on `:8050`.
*   **Sync Logic**: We use `docker cp` to hot-swap Python logic into the running containers without needing full image rebuilds during rapid iteration.
*   **Healthchecks**: Docker `HEALTHCHECK` relies on the `/` endpoint of `dashboard.py`.

### Current State & Known Issues
*   **Robust Features**: Rate limiting, ATS API ingestion, Reddit filtering, Dashboard UI (minimal SaaS overhaul completed), dynamic Admin Progress tracking.
*   **Future Implementations Needed**:
    *   Persistent User Sessions (currently client-side `localStorage`).
    *   Backend persistence for the Support Ticketing (`/api/support/ticket`) and Admin User Management.
    *   Scaling PostgreSQL connection pooling for concurrent scrapers.

## Usage

### Running Coverage & Ingestion Engine
```bash
python scraper/scripts/audits/verify_multi_domain_coverage.py
python scraper/job_board_aggregator.py
python scraper/dashboard.py --port 8050
```

### Testing & Verification
```bash
# Fast unit tests (no DB/server required, ~3,560 tests in ~50s):
python scraper/tests/run_fast_tests.py

# DB & API integration tests (requires PostgreSQL):
python scraper/tests/run_integration_tests.py

# Browser E2E suites (Playwright):
python scraper/tests/run_browser_e2e.py
```
*(Automated via GitHub Actions in a 3-lane parallel DAG with Chromium caching and PR concurrency cancellation; see [ADR 027](docs/adr/027-test-suite-consolidation-and-ci-simplification.md), [ADR 028](docs/adr/028-ci-cd-parallelism-caching-and-concurrency.md), and [ADR 029](docs/adr/029-automated-seo-geo-blog-infrastructure.md)).*

### Automated Blogging & GEO Engine
* Pre-compiled zero-pip Markdown engine: `python scraper/scripts/maintenance/build_blogs.py`
* Direct search engine notification: `python scraper/scripts/maintenance/ping_indexnow.py`
* Serves `/blogs`, `/blogs/<slug>`, `/blogs/<slug>.md`, `/blogs/feed.xml`, `/blogs/index.json`, `/llms.txt`, and `/llms-full.txt`.

## Agent Connectors & Marketplace Plugins

Employed provides bundled connectors (Skills + CLI + MCP) ensuring frictionless, zero-hallucination integration across all major AI agent platforms:

* **Claude Code Plugin Marketplace**:
  ```bash
  /plugin marketplace add Guaq-AI/employed-plugins
  /plugin install employed@employed-marketplace
  ```
* **Universal Agent Skills** (Claude Code, Codex, Cursor, Windsurf):
  ```bash
  npx skills add Guaq-AI/employed-plugins --skill employed-jobs
  ```
* **Google Antigravity (AGY)**:
  Auto-discovered in `.agents/plugins/employed/` (or copy to `~/.gemini/config/plugins/employed` for global user scope).
* **Cursor & Windsurf**:
  Auto-detected via `.cursor/rules/employed.mdc` and `.windsurfrules`.
* **ChatGPT Custom GPT Actions (OpenAPI 3.1)**:
  Import `https://jobs.guaqai.me/openapi.json` into ChatGPT Actions with Bearer auth.
* **Standalone CLI & Multi-Client Installer**:
  ```bash
  npx -y mcp-add employed-mcp      # Interactive installer
  npx -y employed-mcp jobs --limit 10  # Shell execution
  ```

### Resume Sources (Legacy)
*   **`software-resume.tex`**
*   **`hardware-resume.tex`**
```bash
pdflatex software-resume.tex
```
