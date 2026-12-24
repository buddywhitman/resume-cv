#!/usr/bin/env bash
# Full CI on the machine that made the change (laptop, WSL or a cloud session), no Actions minutes.
# Needs python 3.11+ and either Docker or DATABASE_URL pointing at a THROWAWAY Postgres.
# With gh signed in and HEAD pushed, the result is posted as the commit status "local-ci".
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
sha=$(git rev-parse HEAD)
status() { command -v gh >/dev/null && gh api "repos/{owner}/{repo}/statuses/$sha" -f state="$1" -f context=local-ci -f description="$2" >/dev/null 2>&1 || true; }
[ -z "$(git status --porcelain --untracked-files=no)" ] || { echo "commit first: the status must describe $sha"; exit 2; }

db=""
cleanup() { rc=$?; [ -n "$db" ] && docker rm -f "$db" >/dev/null; [ $rc = 0 ] && status success "unit, integration, browser passed" || status failure "local CI failed"; }
trap cleanup EXIT
status pending "running on $(hostname)"

venv="${CI_VENV:-$HOME/.cache/employed-ci-venv}"
[ -x "$venv/bin/python" ] || [ -x "$venv/Scripts/python.exe" ] || python3 -m venv "$venv"
. "$venv/bin/activate" 2>/dev/null || . "$venv/Scripts/activate"
pip install -q -r scraper/requirements.txt -r scraper/requirements-dev.txt
playwright install chromium

if [ -z "${DATABASE_URL:-}" ]; then
  pw=$(python -c 'import secrets; print(secrets.token_hex(16))')   # one run's throwaway container
  db=$(docker run -d -e POSTGRES_PASSWORD="$pw" -e POSTGRES_DB=job_alerts -p 127.0.0.1::5432 postgres:16)
  export DATABASE_URL="postgresql://postgres:$pw@127.0.0.1:$(docker port "$db" 5432 | head -1 | cut -d: -f2)/job_alerts"
  until docker exec "$db" pg_isready -h 127.0.0.1 -q; do sleep 2; done
fi
export ENABLE_DEV_BYPASS=true PYTHONUTF8=1

bash scripts/secret_scan.sh
cd scraper
python -m compileall . -q
python tests/run_fast_tests.py
python -c "import dashboard"
python tests/test_multi_domain_ingestion.py
python tests/run_integration_tests.py
python tests/run_browser_e2e.py
python -m unittest tests.test_routing_e2e
