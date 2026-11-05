# Use official Playwright Python image
FROM mcr.microsoft.com/playwright/python:v1.40.0-jammy

# Install system dependencies needed for psycopg2
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libpq-dev \
    curl \
    git \
    tini \
    && rm -rf /var/lib/apt/lists/*

# Install Google Chrome Stable
RUN curl -LO https://dl.google.com/linux/direct/google-chrome-stable_current_amd64.deb && \
    apt-get update && \
    apt-get install -y ./google-chrome-stable_current_amd64.deb && \
    rm google-chrome-stable_current_amd64.deb && \
    rm -rf /var/lib/apt/lists/*

# Set working directory
WORKDIR /app

# Install from requirements.txt directly instead of a hand-duplicated package list -
# the two had already drifted (this list was missing rapidfuzz and PyJWT[crypto],
# silently disabling real Clerk auth verification and skill_syncer in every deploy
# built from this Dockerfile, since the image was never rebuilt after those were
# added to requirements.txt and dashboard.py's hot-swap deploy path only copies .py
# files, not the image's installed packages).
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application files
COPY . .

# Set default env vars
ENV SCRAPE_ROLE_TYPE=all
ENV PYTHONUNBUFFERED=1

# Expose port 8050 for the dashboard
EXPOSE 8050

# Healthcheck directive to ensure automated restart on failure
# /healthz, not /: `/` is a static page and answered 200 for hours on 2026-11-05 while
# the app had no database, so autoheal saw a healthy container. /healthz needs a real
# SELECT 1. Generous start period and retries: boot waits up to a minute for Postgres,
# and one slow query under a heavy scrape should not get the dashboard restarted.
HEALTHCHECK --interval=30s --timeout=12s --start-period=120s --retries=5 \
  CMD curl -fsS --max-time 10 -o /dev/null http://localhost:8050/healthz || exit 1

# Entrypoint using tini to reap zombie processes automatically
ENTRYPOINT ["tini", "--"]

# Default command runs the dashboard
CMD ["python", "dashboard.py"]
