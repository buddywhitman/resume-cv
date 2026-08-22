param (
    [switch]$SkipTests = $false,
    [string]$EdgeHost = "192.168.1.200"
)

$ErrorActionPreference = "Stop"

# Files dashboard.py actually imports/serves — keep this in sync with dashboard.py's own
# `from X import ...` lines, or a deploy silently ships a stale copy of one of them.
$Files = @(
    "dashboard.py",
    "dashboard_template.html",
    "hierarchical_tagger.py",
    "suitability_scorer.py",
    "sector_adapters.py",
    "security_engine.py",
    "scraper.py",
    "db_schema.py",
    # Maintenance scripts — not imported by dashboard.py/scraper.py, but they have to be
    # on the box to be runnable there (docker exec ... python purge_junk_listings.py).
    "purge_junk_listings.py",
    "retag_jobs.py",
    "target_health_report.py"
)

if (-not $SkipTests) {
    Write-Host "Running local test suite..." -ForegroundColor Cyan
    python -m unittest scraper.tests.test_e2e_flow scraper.tests.test_suitability_scorer scraper.tests.test_job_posting_title_sanitization scraper.tests.test_hierarchical_tagger
    if ($LASTEXITCODE -ne 0) {
        Write-Host "Tests failed. Deployment aborted." -ForegroundColor Red
        exit 1
    }
}

Write-Host "Syncing files to Edge Node ($EdgeHost)..." -ForegroundColor Cyan
ssh "buddywhitman@$EdgeHost" "mkdir -p ~/job-alerts/scraper"

foreach ($f in $Files) {
    scp "scraper/$f" "buddywhitman@${EdgeHost}:~/job-alerts/scraper/$f"
    if ($LASTEXITCODE -ne 0) {
        Write-Host "scp failed for $f. Deployment aborted." -ForegroundColor Red
        exit 1
    }
}

Write-Host "Hot-swapping files into Docker container on Edge Node..." -ForegroundColor Cyan
$copyCmd = ($Files | ForEach-Object { "docker cp ~/job-alerts/scraper/$_ job-scraper-dashboard:/app/$_" }) -join " && "
ssh "buddywhitman@$EdgeHost" "$copyCmd && docker restart job-scraper-dashboard"

Write-Host "Deployment to Edge Node complete! Service is restarting." -ForegroundColor Green
