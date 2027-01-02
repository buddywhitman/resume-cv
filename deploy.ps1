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
# target_resolver.py - imported at scraper.py's top level - was absent for far longer,
# so the container kept running a stale copy that re-fabricated targets every scrape.
$Files = @(
    "dashboard.py",
    "freshness.py",
    "dashboard_template.html",
    "employer_pilot.py",
    "employer_queue.py",
    "evidence_share.py",
    "review_practice.py",
    "evidence_view.js",
    "evidence_page.js",
    "evidence_page.html",
    "employer_workspace.html",
    "employer_workspace.js",
    "hierarchical_tagger.py",
    "taxonomy.py",
    "subfields.py",
    "title_words.py",
    "public_numbers.py",
    "geo.py",
    "inference.py",
    "compensation.py",
    "compensation_eu.py",
    "manual_ingest.py",
    "suitability_scorer.py",
    "sector_adapters.py",
    "place_resolver.py",
    "security_engine.py",
    "risk_engine.py",
    "dodo_payments.py",
    "billing_events.py",
    "notify_events.py",
    "localized_prices.json",
    "skill_catalogue.json",
    "legal_pages.py",
    "ops_crm.py",
    "gmail_tracker.py",
    "work_evidence.py", "resume_corpus.py", "demo_links.py", "corpus_archive.py",
    "job_hubs.py",
    "map_hubs.py",
    "instant_feed.py",
    "hiring_index.py",
    "map_pins.py",
    "jobmap.js",
    "consent.js",
    "activation_email.py",
    "mail_budget.py",
    "hub_alerts.py",
    "campus_report.py",
    "blog_data.py",
    "email_alerts.py",
    "webhook_handlers.py",
    "reconcile_subscriptions.py",
    "clerk_orgs.py",
    "telemetry.py",
    "analytics.py",
    "scraper.py",
    "db_schema.py",
    "target_resolver.py",
    "skill_syncer.py",
    "referral_finder.py",
    "telegram_bot.py",
    # targets.json is the source of truth for *what gets scraped* - every repair, prune
    # and discovery run rewrites it. It was never deployed, so all of that work stayed on
    # the developer's laptop while production kept scraping the old, largely fabricated
    # list.
    "targets.json",
    # Maintenance scripts - not imported by dashboard.py/scraper.py, but they have to be
    # on the box to be runnable there (docker exec ... python purge_junk_listings.py).
    "purge_junk_listings.py",
    "retag_jobs.py",
    "target_health_report.py",
    "repair_targets.py",
    "prune_dead_targets.py",
    "discover_targets.py",
    "discover_ats_tenants.py",
    "dedupe_by_url.py",
    "backfill_descriptions.py",
    "discover_campus_boards.py",
    "probe_employer_boards.py",
    "verify_targets.py",
    "merge_accounts.py",
    "market_panel.py",
    "market_export.py",
    "hiring_signals.py",
    "datasets.py",
    "intel_alerts.py",
    "city_resolver.py",
    "state_regions.py",
    "signals.py", "intel.py", "labour_market.py", "labour_market_edu.py",
    "labour_market_gov.py", "programmes.py", "syllabus_parser.py",
    "lm_jd.py", "official_stats.py", "lm_roles.py", "edu_employers.py", "market_brief.py", "market_name.py", "market_evidence.py", "edu_shared.py", "lm_search.py", "lm_pf.py", "memos.py", "lm_company.py", "company_events.py", "coverage_requests.py", "campus.py", "briefs.py", "reel_pack.py", "adopters.py", "campus_seats.py", "links.py", "coverage_worker.py", "targets_edit.py", "discover_site_boards.py",
    "device_manager.py",
    "entities.py",
    "organizations.py",
    "api_keys.py",
    "apply_tracking.py",
    "surveys.py",
    "index_chart.py",
    "db_timing.py",
    "position_swap.py",
    "company_alerts.py",
    "clerk_oauth.py",
    "axiom_sink.py",
    "ops_integrations.py",
    "ops_progress.py",
    "feed_relax.py",
    "feed_search.py",
    "feed_index.py",
    "handoff.py",
    "refresh_postings.py",
    "role_alerts.py",
    "referral_payouts.py",
    "referral_coins.py",
    "sync_posthog_people.py",
    "live_query.py",
    "migrate.py",
    "read_pool.py",
    "blobs.py",
    "build_index.py",
    "role_identity.py",
    "work_history.py",
    "dedupe_roles.py",
    "free_reveals.py",
    "user_notify.py",
    "dunning.py",
    "account_deletion.py",
    "crawl_policy.py",
    "custom_site.py",
    "niche_ats.py",
    "description_store.py",
    "research_ledger.py",
    "liveness.py",
    "shift_tags.py",
    "evidence/__init__.py",
    "evidence/atoms.py",
    "evidence/boilerplate.py",
    "evidence/confidence.py",
    "evidence/calibration.py",
    "evidence/epistemic.py",
    "evidence/ledger.py",
    "evidence/cues.py",
    "evidence/reconcile.py",
    "evidence/variants.py",
    "evidence/zones.py",
    "personabench/__init__.py",
    "personabench/grid.py",
    "personabench/oracle.py",
    "personabench/metrics.py",
    "personabench/labels.py",
    "personabench/run.py",
    "personabench/sample.py",
    "personabench/RUBRIC.md",
    "secret_box.py",
    "retention.py",
    "data_export.py",
    "digest.py",
    "hunt_plan.py",
    "digest_runner.py",
    "channel_poster.py",
    "reminder_email.py",
    "campaign_email.py",
    "send_campaign.py",
    "email_unsubscribe.py",
    "notification_prefs.py",
    "email_campaigns/v1-0-release.json",
    "data/world_cities.json",
    "data/programmes.json",
    "data/employer_names.json",
    "data/reader_changes.json",
    "data/city_coords.json",
    "data/town_coords.txt.gz",
    "data/states.json",
    "data/land_mask.json",
    "data/localities.json",
    "data/offices_osm.json",
    "data/park_tenants.json",
    "data/districts_in.json.gz",
    "data/parks_in.json.gz",
    "data/offices_in.json.gz",
    "data/offices_ats.json.gz",
    "data/offices_sec.json.gz",
    "data/offices_ch.json.gz",
    "data/offices_gleif.json.gz",
    "data/offices_ov_in.json.gz",
    "data/offices_ov_us.json.gz",
    "data/offices_ov_gb.json.gz",
    "data/offices_ov_de.json.gz",
    "data/offices_ov_ca.json.gz",
    "data/offices_ov_nl.json.gz",
    "data/offices_ov_fr.json.gz",
    "data/offices_ov_sg.json.gz",
    "data/offices_ov_ie.json.gz",
    "data/offices_ov_ae.json.gz",
    "data/changelog.json",
    "data/listed_issuers.json",
    "data/issuer_sectors.json",
    "data/issuer_size.json",
    "data/startup_funding.json",
    "public_api.py",
    "guaq_client.py",
    "guaq_cli.py",
    "guaq_mcp.py",
    "mcp_transport.py",
    "oauth_flow.py",
    "mcp_widget.py",
    "connector_pages.py",
    "b2b_pages.py", "demo_videos.py", "audience_access.py", "help_content.py", "help_pages.py", "openapi.json",
    "vendors.py",
    "resume_parser.py",
    "resume_scan.py",
    # Real product media the landing page embeds (see dashboard.py's /assets/ route) -
    # not imports, but without them the hero slot 404s on every request for its video
    # and poster/fallback image.
    "assets/hero-product.jpg",
    "assets/hero-demo.mp4",
    "assets/hero-poster.jpg",
    "assets/workspace-universities.jpg",
    "assets/workspace-government.jpg",
    "assets/workspace-investors.jpg",
    "assets/workspace-markets.jpg",
    # The connector demo video linked from the OpenAI and Claude listings (build.DEMO_VIDEO_URL).
    "assets/connector-demo.mp4",
    "assets/connector-demo-poster.jpg",
    # Directory carousel screenshots (Claude requires images served from our own domain).
    "assets/connector-1-job-search.png",
    "assets/connector-2-employer-profile.png",
    "assets/connector-3-internships.png",
    "assets/connector-4-job-detail.png",
    # Served at /assets/brand/wordmark-light.png - the real email letterhead (digest.py's
    # header_html, shared by digest/campaign_email/data_export). Without it every email's
    # header is a broken image, not a fallback to the old recreated band.
    "assets/fonts/OFL.txt",
    "assets/fonts/bricolage-latin-ext.2c8e73ed.woff2",
    "assets/fonts/bricolage-latin.bfdc8b35.woff2",
    "assets/fonts/bricolage-vietnamese.44fe22dd.woff2",
    "assets/fonts/hanken-cyrillic-ext.4b175383.woff2",
    "assets/fonts/hanken-latin-ext.2cba32d0.woff2",
    "assets/fonts/jetbrains-latin.4f27206c.woff2",
    "assets/fonts/hanken-latin.38c3847f.woff2",
    "assets/fonts/hanken-vietnamese.560d9f41.woff2",
    "assets/brand/wordmark-light.png",
    "assets/brand/wordmark-dark.png",
    "assets/brand/apple-touch-icon-180.png",
    # Public brand marks for marketplace listings (ChatGPT, Claude, Cursor): served at /assets/brand/<name>.
    "assets/brand/icon.svg",
    "assets/brand/icon-512.png",
    "assets/brand/icon-192.png",
    "assets/brand/logo-square.svg",
    "assets/brand/logo-square-512.png",
    "assets/brand/logo-square-1024.png",
    # Copied, not applied: a recreate (docs/deployment/edge_node.md) is what applies it. Shipped
    # so the edge copy cannot drift from the repo (it ran 0.5 CPU / 768 MB until 2026-11-05).
    "deployment/docker-compose.yml",
    # Not imported by anything - shipped because the image is built FROM it on the edge
    # node. The host copy had drifted behind the repo, so a rebuild installed the old
    # dependency set: sentry-sdk was in the repo's requirements.txt for months and never
    # once got installed, leaving error reporting a silent no-op in production.
    "requirements.txt"
)

# NOTE: docker-compose.yml now mounts the ENTIRE scraper directory at /app, so every
# file below is bind-mounted and the scp *is* the deploy. There is no docker cp step
# any more (see the restart section at the bottom).

if (-not $SkipTests) {
    Write-Host "Running local test suite..." -ForegroundColor Cyan
    python -m unittest scraper.tests.test_e2e_flow scraper.tests.test_suitability_scorer scraper.tests.test_job_posting_title_sanitization scraper.tests.test_hierarchical_tagger scraper.tests.test_risk_engine
    if ($LASTEXITCODE -ne 0) {
        Write-Host "Tests failed. Deployment aborted." -ForegroundColor Red
        exit 1
    }
}

Write-Host "Syncing files to Edge Node ($EdgeHost)..." -ForegroundColor Cyan
ssh "buddywhitman@$EdgeHost" "mkdir -p ~/guaq-ai/employed/scraper"

# A file's own subdirectory (assets/, or any future one) has to exist on the host
# before scp can write into it - scp does not create parent directories itself. This
# broke a real deploy: the assets/ entries below landed after `mkdir -p .../assets`
# was added by hand for that one directory, but scraper-ci.yml's matching step had no
# such line at all and failed outright on `cp: ... No such file or directory`, silently
# leaving a crash-looping production container un-deployed for two pushes in a row.
# Deriving the mkdir from each file's own path, not a hardcoded directory name, is what
# makes that class of miss impossible for the next nested file.
foreach ($f in $Files) {
    $subdir = Split-Path $f -Parent
    if ($subdir) {
        ssh "buddywhitman@$EdgeHost" "mkdir -p ~/guaq-ai/employed/scraper/$($subdir -replace '\\','/')"
    }
    scp "scraper/$f" "buddywhitman@${EdgeHost}:~/guaq-ai/employed/scraper/$f"
    if ($LASTEXITCODE -ne 0) {
        Write-Host "scp failed for $f. Deployment aborted." -ForegroundColor Red
        exit 1
    }
}

Write-Host "Restarting container on Edge Node..." -ForegroundColor Cyan
# The scp above is the entire deploy: the compose file mounts the whole scraper
# directory at /app, so the container sees the new files immediately and only needs a
# restart to re-import them. `docker cp` is gone - onto a mount it fails with "device
# or resource busy", and writing into the container layer (what it used to do) was
# itself the bug: `docker rm` discards that layer, so any recreate silently rolled
# production back to the last built image.
ssh "buddywhitman@$EdgeHost" "docker restart job-scraper-dashboard"

# A restart re-imports the new code; it installs nothing. A new pin in requirements.txt
# is therefore on disk and missing from the interpreter, and because those imports are
# lazy on purpose the symptom is one dead feature, not a crash - resume PDF/DOCX upload
# was broken in production from launch this way. Say so instead of printing "complete".
Start-Sleep -Seconds 5
Get-Content "scraper/deployment/check_image_deps.py" |
    ssh "buddywhitman@$EdgeHost" "docker exec -i job-scraper-dashboard python -"
if ($LASTEXITCODE -ne 0) {
    Write-Host "Code deployed, but the image is stale. Rebuild before calling this done." -ForegroundColor Red
    exit 1
}

Write-Host "Deployment to Edge Node complete! Service is restarting." -ForegroundColor Green
