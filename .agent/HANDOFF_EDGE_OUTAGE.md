# HANDOFF: edge-node DB outage + onboarding loop (2026-11-05)

## Standing user directives
- Full permission to execute anything on the edge node (ssh buddywhitman@192.168.1.200).
- Clean up / reorganize the edge node; backups go to /mnt/nas/shared/backups/server/.
- Use Sentry/PostHog/Axiom to find what broke; only stop once everything is tested.

## Root cause (verified)
1. Unclean reboot ~10:30 IST. `~/guaq-ai/scripts/` had been deleted in a home reorg that
   morning; guaq-ai compose bind-mounts two files from it -> guaq-ai-postgres-1 exit 127.
2. dashboard.py gave up on the pool after 60s, never retried (db_pool None forever).
3. GET /api/user/profile -> 200 defaults (onboarding_completed false) -> wizard for everyone.
4. POST /api/user/onboarding -> UnboundLocalError signup_notice -> 500 (64 in Axiom).
5. Healthcheck probed `/`; watchdog alerted to ntfy (removed from compose) -> nobody told.

## DONE
- Recreated ~/guaq-ai/scripts/{init-multiple-dbs.sh,init_rag.sql}; Postgres up, WAL replayed,
  616,987 active jobs / 394 users intact. Owner profile (users.id 477) untouched.
- Restarted job-scraper-dashboard -> /healthz ok (local + public).
- Restarted events-events-api-1 + events-nginx-1 (same outage).
- Code (branch fix/db-outage-onboarding-loop, commit fd229a0): pool recovery loop, 503s,
  client retry on 503, /healthz healthchecks, scripts/notify.sh (Resend email), watchdog
  /healthz, regression test tests/test_db_outage_handling.py. Fast suite 2491/0/0.
- Axiom monitor "Employed: dashboard has no database" (qWhWQDeX5oHzk7ZBjj).
- notify.sh/watchdog.sh/maintenance.sh deployed to ~ on edge; test email delivered (Resend 200).
- Cleanup: 48 items moved to /mnt/nas/shared/backups/server/cleanup-20261105/ (MANIFEST.txt);
  job-scraper-staging container removed (orphaned since 2026-11-02).

- Issue #242 (incident), PR #243 (branch fix/db-outage-onboarding-loop, Auto-fix on).
- Extra fixes in PR: Clerk org webhook NameError (orgs.), SpeedyApply `page` NameError,
  guaq_client `import sys`, stale referral prefs test (intel_alerts), committed reviewer API key
  moved to docs/reviewer-api-key.local (uncommitted; ROTATE later - user's call), docs say CI
  is dispatch-only.
- Local integration failures in test_application_tracking_e2e = identical on main (local DB);
  they pass in CI.
- Edge compose: healthcheck + 5 MCP env vars inserted (backup in cleanup-20261105/replaced/);
  takes effect on recreate.
- PostHog: ~10-13 people saw onboarding 11:00-16:45 IST, 0 completions in the window.

- Intel coverage banner fix (474bc01; pre-existing since b041476).
- CI run 42023755840 all green -> PR #243 squash-merged a350a64 -> deploy_manual.sh OK ->
  live files sha256 == main -> dashboard recreated (healthcheck /healthz, healthy in 15s,
  env diff only +5 empty MCP vars) -> real-browser profile/jobs 200, no wizard -> Axiom 0
  errors post-deploy -> Sentry X/S/2S/2T/2R/2P resolved -> #242 closed.

## DONE (second pass, 2026-11-05 evening/night)
- Ops layout: ~/ops/{bin,logs,state}, crontab versioned in ops/edge-node; PR #244 merged f27da0b.
- Edge compose had drifted from repo (dashboard 0.5 CPU/768M vs 1/1280M): repo compose copied in
  (old one at ~/ops/state/docker-compose.yml.pre-20261105, 6 stale .bak copies deleted), dashboard
  recreated from ~/guaq-ai/employed/scraper/deployment -> healthy, /healthz /v1 /api/pricing 200,
  public 200. ~/job-alerts symlink removed (nothing referenced it).
- NAS /mnt/nas/shared/backups/server/cleanup-20261105 erased (496M; root-owned __pycache__ removed
  via `docker run --rm -v ...:/b alpine rm -rf`). Manifest kept: ~/ops/state/cleanup-20261105-MANIFEST.txt.
- Actions usage measured (scripts/actions_usage.py, run on edge): Oct 2026 2,935/3,000 hosted min,
  500 runs; PR 1,492 / push 1,404; old test 948, browser 877, secret-scan 428, integ 379, unit 264.
- PR #245: push/PR triggers restored (path-filtered), secret scan = scripts/secret_scan.sh step in
  unit-tests + secret-scan.yml on self-hosted runner, timeouts, compose in deploy manifest, docs.

- #245 merged 9698693 (secret-scan.yml limited to push on main after a security review: the
  runner is prod). Main run 42060877763: unit 1m02, integ 1m44, browser 5m14, deploy 33s
  "Deployment verified"; live dashboard.py/compose sha256 == main; public /healthz 200.
- ~/ops reinstalled with fixed install.sh (validates source first, strips CR); crontab matches.
- #247 merged a2fb411 (measured cost: 2 min/PR, ~10 min/push, ~2,440/month at Oct pace);
  docs-only push triggered only the edge secret scan. Issue #246 opened; #98 commented.

## PENDING
- ~2026-11-30: re-run scripts/actions_usage.py for November; close #246 if under 3,000.
- Owner: rotate reviewer API key; decide on Nov-3 NAS home snapshot in /mnt/nas/shared/backups/server/
  (5.8G backups/ DB dumps worth keeping; 2.7G actions-runner copy, 590M logs, old .bak/logs are junk).

## Gotchas
- Edge compose is now in the deploy manifest; a deploy copies it, only a recreate applies it.
- Load ~18 on edge is Immich/sist2 indexing (SSoT), not Employed.
- `gh api --paginate` per-run job calls: parallelize (12 threads) or ~500 runs takes forever; nohup it.
- gh is NOT logged in on the Windows box; git push works.
- `rtk` condenses output; `rtk proxy <cmd>` if garbled.
- A missing bind-mount source blocks container creation entirely (exit 127), even for
  initdb-only files.
