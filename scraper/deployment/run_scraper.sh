#!/bin/bash
# Simple script to run the scraper from root directory

# Set working directory to project root
cd "$(dirname "$0")/.."

# Source environment variables if they exist
if [ -f scraper/.env ]; then
    export $(grep -v '^#' scraper/.env | xargs)
fi

# Override role type to both to search internships & new grads
export SCRAPE_ROLE_TYPE=both

# Run target resolver to auto-expand targets
python scraper/target_resolver.py

# Execute the scraper
python scraper/scraper.py
