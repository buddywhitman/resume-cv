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

# Copy requirements and install python packages
RUN pip install --no-cache-dir \
    playwright==1.40.0 \
    playwright-stealth \
    psycopg2-binary==2.9.9 \
    httpx==0.26.0 \
    python-dotenv==1.0.1 \
    beautifulsoup4==4.12.3 \
    lxml==5.1.0

# Copy application files
COPY . .

# Set default env vars
ENV SCRAPE_ROLE_TYPE=both
ENV REQUEST_TIMEOUT=30
ENV PYTHONUNBUFFERED=1

# Expose port 8050 for the dashboard
EXPOSE 8050

# Entrypoint using tini to reap zombie processes automatically
ENTRYPOINT ["tini", "--"]

# Default command runs the dashboard
CMD ["python", "dashboard.py"]
