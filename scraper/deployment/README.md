# Job Monitor Deployment & 24/7 Server Setup

This directory contains configuration files for running the scraper and the dashboard server continuously 24/7 on an Ubuntu server.

---

## Deployment Options Evaluation

We recommend two different strategies based on your preferences:

### Option A: Docker Compose (Highly Recommended for Portability)
Docker isolates Python, Playwright, Chromium, and PostgreSQL client dependencies inside a container, ensuring no "works on my machine" issues.

*   **Pros:** Easy deployment, auto-restarts on server reboot, no browser dependencies to install on host, identical dev/prod environments.
*   **Cons:** Small runtime footprint (~100MB RAM overhead for Docker).
*   **Setup:**
    1.  Copy `docker-compose.yml` and `Dockerfile` to your server.
    2.  Set `DB_DSN` in your environment (or let it read from host `.env`).
    3.  Build and run the container:
        ```bash
        docker compose -f scraper/deployment/docker-compose.yml up -d --build
        ```
    4.  To trigger a scraper run every 8 hours, add this cron job on your host server (`crontab -e`):
        ```text
        0 */8 * * * flock -n /tmp/job_scraper.lock docker exec -e SCRAPE_ROLE_TYPE=all -e SCRAPE_CONCURRENCY=12 job-scraper-worker python scraper.py >> /var/log/scraper_cron.log 2>&1
        # job-scraper-worker, NOT job-scraper-dashboard: the dashboard container gets
        # `docker restart` on every deploy, which would kill a multi-hour scrape mid-run.
        # See docs/deployment/edge_node.md "Two containers, not one".
        ```

### Option B: Native Systemd (Low Overhead)
Runs standard python script directly using a virtual environment managed by systemd.

*   **Pros:** Native to Ubuntu, absolute zero overhead.
*   **Cons:** You must manually install dependencies, Chromium browser packages, and PostgreSQL client packages on the host.
*   **Setup:**
    1.  Install dependencies on the host:
        ```bash
        sudo apt update
        sudo apt install -y python3-pip python3-venv libpq-dev build-essential
        python3 -m venv venv
        source venv/bin/activate
        pip install playwright psycopg2-binary httpx python-dotenv beautifulsoup4 lxml
        playwright install chromium
        playwright install-deps chromium
        ```
    2.  Copy systemd unit files to systemd directory:
        ```bash
        sudo cp scraper/deployment/job-*.service /etc/systemd/system/
        sudo cp scraper/deployment/job-*.timer /etc/systemd/system/
        ```
    3.  Reload systemd and start the dashboard server service:
        ```bash
        sudo systemctl daemon-reload
        sudo systemctl enable --now job-dashboard.service
        ```
    4.  Enable and start the 8-hour scraper timer:
        ```bash
        sudo systemctl enable --now job-scraper.timer
        ```
    5.  Check execution logs:
        ```bash
        # View dashboard logs
        journalctl -u job-dashboard.service -n 50 -f
        # View scraper logs
        journalctl -u job-scraper.service -n 50
        ```
