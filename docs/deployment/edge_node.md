# Edge Node Architecture & Deployment (100.109.10.43 / Tailscale)

## Overview
The CareerAlerts PRO platform runs its primary ingestion engine and real-time dashboard on a dedicated local edge node at `100.109.10.43` (Tailscale) / `192.168.1.200`. This architecture supports massive multithreading and local PostgreSQL ingestion without bloating the cloud deployment resources, making it perfect for rapid iterations.

## Directory Structure
The host structure at `100.109.10.43` revolves around the `~/job-alerts` directory:

```bash
~/job-alerts/
├── docker-compose.yml         # Main orchestrator for the dashboard container
├── scraper/                   # Python scripts (dashboard.py, tagger, scraper)
│   ├── dashboard.py           # Multi-threaded HTTP Server for the UI
│   ├── hierarchical_tagger.py # Progressive regex metadata parameterizer
│   ├── suitability_scorer.py  # Match scoring logic based on user persona
│   └── scraper.py             # Main ATS job board aggregator
├── targets.json               # Seed files for target companies
└── page_hashes.json           # Crawl state tracking
```

## Docker Configuration (`docker-compose.yml`)
The engine operates inside the `job-scraper-dashboard` Docker container, which is configured to:
- Bind directly to the host network (`network_mode: "host"`). This allows it to connect easily to `postgresql://admin:admin@localhost/job_alerts`.
- Expose the UI dashboard on port `8050`.
- Mount `targets.json` and `page_hashes.json` so crawler states persist across container restarts.

## Rapid Iteration Deployment (Hot-Swapping)
To minimize downtime and avoid full image rebuilds during iterative development, we use a Hot-Swap methodology.
The local `deploy.ps1` automates this process:

1. **SCP Transfer:** Pushes updated Python scripts to `~/job-alerts/scraper/` on the edge node.
2. **Docker CP:** Copies the scripts directly into the running `/app` directory of the `job-scraper-dashboard` container.
3. **Restart:** Restarts the container (`docker restart job-scraper-dashboard`), which takes less than 2 seconds, immediately applying the new application logic to the live UI at `jobs.guaqai.me`.

## When Hot-Swap Isn't Enough (dependency/env changes)

Hot-swap only copies `.py`/`.html` files into the running container's writable
layer — it does **not** install new Python packages and does **not** pick up new
environment variables (those are baked in at container creation, not read again on
a plain `docker restart`). Discovered 2026-08-21: the image hadn't been rebuilt since
`rapidfuzz` and `PyJWT[crypto]` were added to `requirements.txt`, so real Clerk
session-token verification was silently falling back to the anonymous `dev_admin`
identity for every request in production, and `skill_syncer.py` couldn't run either.
The Dockerfile also used to hardcode its own separate package list instead of
installing from `requirements.txt` — the two had already drifted. Fixed by having
the Dockerfile `pip install -r requirements.txt` directly (one list, not two).

Whenever `requirements.txt` changes, or a new env var needs to reach the container,
hot-swap isn't sufficient — do a real rebuild + recreate from
`~/job-alerts/scraper/deployment/`:

```bash
docker stop job-scraper-dashboard && docker rm job-scraper-dashboard
docker compose build
docker compose --env-file ../.env up -d
```

**`--env-file ../.env` is required, not optional.** Docker Compose auto-loads a
`.env` only from the same directory as the compose file itself
(`scraper/deployment/.env`), not from `scraper/.env` where the real secrets live —
running plain `docker compose up -d` from `deployment/` silently falls back to every
`${VAR:-default}` in `docker-compose.yml`, which for `CLERK_WEBHOOK_SIGNING_SECRET`
is an empty string. It'll look like it started fine (container healthy, site up) with
webhook verification quietly rejecting everything. Always confirm after a rebuild:

```bash
docker exec job-scraper-dashboard python -c "import jwt, rapidfuzz"   # deps present
docker inspect job-scraper-dashboard --format '{{range .Config.Env}}{{println .}}{{end}}'  # real values, not blank
```

Once the container exists with the right env baked in, `deploy.ps1`'s hot-swap +
`docker restart` keeps working fine for pure code changes — no need to repeat this
until requirements.txt or an env var changes again.

## CI/CD Pipeline
- Before any deployment to the edge node, `deploy.ps1` enforces an E2E testing suite (`test_e2e_flow.py` / `test_ui_filters_e2e.py`) to guarantee functional stability.
- After passing tests, it synchronizes changes with the GitHub Remote and then initiates the hot-swap process to `192.168.1.200`.

## Testing the Deployed GUI
Since user preferences (such as Clearance, Education Level, and Visa requirements) heavily modify the frontend presentation via client-side calculations and AJAX polling, any core engine updates are validated against Playwright E2E browser automation scripts targeting `http://192.168.1.200:8050/`.
