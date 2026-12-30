---
type: note
title: "GEMINI"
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
*   **Database Engine**: PostgreSQL (running locally via Docker or on edge-node `192.168.1.7`).
*   **Connection URL Format**: `postgresql://admin:admin@localhost/job_alerts` (Note: adjust host/credentials based on local vs edge-node deployment).
*   **Core Tables**:
    *   `jobs` (`id`, `fingerprint`, `target_id`, `company`, `title`, `url`, `location`, `job_id`, `posted_at`, `scraped_at`, `reviewed`, `applied`, `role_type`, `is_active`, `last_seen_at`, `industry_domain`, `yoe_min`, `grad_year`, `tech_stack`). *Note: `suitability_score` is NOT stored in the database. It is calculated dynamically per-request in `dashboard.py` (via `suitability_scorer.py`) by comparing the job metadata against the logged-in user's profile and preferences (ensuring true universal multitenancy without locking scores).*
    *   `users`, `user_preferences`, `active_sessions`, `subscriptions`, `referrals`, `admin_users` for auth, settings, and billing.

### Deployment Details
*   **Edge-Node Architecture**: Hosted on a remote server (`192.168.1.200` exposed on `:8050`).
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

### Resume Sources (Legacy)
*   **`software-resume.tex`**
*   **`hardware-resume.tex`**
```bash
pdflatex software-resume.tex
```
