param (
    [switch]$SkipTests = $false,
    [string]$EdgeHost = "192.168.1.200"
)

$ErrorActionPreference = "Stop"

# Everything dashboard.py and scraper.py import, plus what they read at runtime.
#
# This list is now enforced by scraper/tests/test_deploy_manifest.py, which walks both
# entrypoints' imports (including the ones inside functions) and fails if any repo module
# is missing here or from the same list in .github/workflows/scraper-ci.yml. Hand-syncing
# it has drifted three times: db_schema.py once crashed a deploy on import, and
# target_resolver.py — imported at scraper.py's top level — was absent for far longer,
# so the container kept running a stale copy that re-fabricated targets every scrape.
$Files = @(
    "dashboard.py",
    "dashboard_template.html",
    "hierarchical_tagger.py",
    "taxonomy.py",
    "inference.py",
    "suitability_scorer.py",
    "sector_adapters.py",
    "security_engine.py",
    "risk_engine.py",
    "dodo_payments.py",
    "telemetry.py",
    "scraper.py",
    "db_schema.py",
    "target_resolver.py",
    "skill_syncer.py",
    "referral_finder.py",
    "telegram_bot.py",
    # targets.json is the source of truth for *what gets scraped* — every repair, prune
    # and discovery run rewrites it. It was never deployed, so all of that work stayed on
    # the developer's laptop while production kept scraping the old, largely fabricated
    # list.
    "targets.json",
    # Maintenance scripts — not imported by dashboard.py/scraper.py, but they have to be
    # on the box to be runnable there (docker exec ... python purge_junk_listings.py).
    "purge_junk_listings.py",
    "retag_jobs.py",
    "target_health_report.py",
    "repair_targets.py",
    "prune_dead_targets.py",
    "discover_targets.py",
    "dedupe_by_url.py",
    "backfill_descriptions.py",
    "discover_campus_boards.py",
    "probe_employer_boards.py",
    "verify_targets.py",
    "merge_accounts.py"
)

# Files the compose file bind-mounts into the container (scraper/deployment/docker-compose.yml).
# They are updated by the scp above; docker cp on a mount is both redundant and fatal.
$BindMounted = @("targets.json", "page_hashes.json", "dynamic_skills.json")

if (-not $SkipTests) {
    Write-Host "Running local test suite..." -ForegroundColor Cyan
    python -m unittest scraper.tests.test_e2e_flow scraper.tests.test_suitability_scorer scraper.tests.test_job_posting_title_sanitization scraper.tests.test_hierarchical_tagger scraper.tests.test_risk_engine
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
# Bind-mounted files must NOT be docker cp'd. The container already sees the host file
# through the mount, so the scp above is the whole update — and `docker cp` onto a mount
# fails with "device or resource busy", which aborted the chained command *before*
# `docker restart` and left the container running the previous code.
$copyCmd = ($Files | Where-Object { $_ -notin $BindMounted } |
    ForEach-Object { "docker cp ~/job-alerts/scraper/$_ job-scraper-dashboard:/app/$_" }) -join " && "
ssh "buddywhitman@$EdgeHost" "$copyCmd && docker restart job-scraper-dashboard"

Write-Host "Deployment to Edge Node complete! Service is restarting." -ForegroundColor Green
