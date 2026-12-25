#!/usr/bin/env bash
# Recreate the scrape worker on the current image and compose file, when a deploy asked for it.
#
# A deploy never does this itself while a scrape runs: recreating the container kills the run (it
# did on 25 Dec 2026, 3 h into a scrape). The deploy leaves ~/ops/state/worker-refresh; this runs
# right after a deploy when the worker is idle, and otherwise before the next scrape starts.
set -uo pipefail
FLAG="$HOME/ops/state/worker-refresh"
DIR="$HOME/guaq-ai/employed/scraper/deployment"
[ -f "$FLAG" ] || exit 0
if docker exec job-scraper-worker sh -c 'ps -eo args | grep -q "[s]craper.py"' 2>/dev/null; then
  echo "a scrape is running: the worker is refreshed before the next one"; exit 0
fi
cd "$DIR" && docker compose --env-file ../.env up -d scraper && rm -f "$FLAG" && echo "worker refreshed"
