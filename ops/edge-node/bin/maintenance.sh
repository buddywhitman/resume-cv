#!/usr/bin/env bash
# Self-improvement + cleanup orchestrator for the Employed by GuaqAI edge node.
#
# Every tool invoked here already existed and none of them ran: discover_targets.py
# ("the highest-yield coverage lever, by a distance" - 585 verified boards on its first
# run), repair_targets.py, verify_targets.py, purge_junk_listings.py, retag_jobs.py and
# dedupe_by_url.py were all manual scripts somebody had to remember. A capability nobody
# invokes is the same as one that doesn't exist.
#
# Usage: maintenance.sh {daily|weekly|monthly}
#
# Five rules, each learned the hard way (see CLAUDE.md):
#
#  1. EVERYTHING RUNS INSIDE THE CONTAINER. The host shell's .env resolves
#     DATABASE_URL to a *dev* database with a fraction of the rows; tools that decide
#     deletions on "has this target ever produced a job" then answer no for nearly
#     everything. One such run marked 122 live employers removable.
#  2. NEVER OVERLAP THE SCRAPE. Both want the same home uplink; running too much at once
#     has taken SSH and the public site down. flock + an explicit scrape check.
#  3. targets.json IS COMMITTED BACK. It is in the deploy manifest, so the next CI deploy
#     overwrites the host copy from the repo - every discovered board would be silently
#     reverted. Discoveries are pushed to main so the repo stays the source of truth.
#  4. DESTRUCTIVE WORK IS RARE AND GUARDED. prune/verify only monthly, and both refuse to
#     act against a database with < 500 proven targets (their own built-in gate).
#  5. FAILURES ARE PUSHED, NOT LOGGED. A WARNING nobody reads is not observability.
set -uo pipefail

PROFILE="${1:-}"
C=job-scraper-dashboard
SYNC_REPO=/home/buddywhitman/guaq-ai/employed/targets-sync
HOST_TARGETS=/home/buddywhitman/guaq-ai/employed/scraper/targets.json
LOG=/home/buddywhitman/ops/logs/employed-maintenance.log
source /home/buddywhitman/ops/bin/notify.sh   # email via Resend; ntfy best-effort
FAILED=()

log() { echo "$(date -Iseconds) [$PROFILE] $*" >> "$LOG"; }
# The same facts as an Axiom event, sent from the worker, which has the token. No event for a day
# means this script did not run. Never fails the run.
report() {
  timeout 30 docker exec job-scraper-worker python axiom_sink.py "$1" "profile=$PROFILE" "${@:2}" >/dev/null 2>&1 \
    || log "event $1 not sent"
}

case "$PROFILE" in daily|weekly|monthly) ;; *)
  echo "usage: $0 {daily|weekly|monthly}" >&2; exit 2 ;;
esac

docker ps --format '{{.Names}}' | grep -qx "$C" || { log "container down, skipping"; exit 0; }

# Rule 2: yield to the scrape rather than compete with it for the uplink.
# The scrape runs in the worker container, not the dashboard one. Yield only to a scrape
# younger than YIELD_H hours: scrapes have run 7.5-10h+, and yielding to those forever
# would mean maintenance never runs at all.
W=job-scraper-worker
# Scrapes start every 8h and run 8-10h, so one is ALWAYS in progress: the cron times
# (docs/deployment/edge_node_maintenance.md) sit more than YIELD_H after a start. At
# 03:15 every daily tick from 10-12 on met a 3h-old scrape and skipped.
YIELD_H=6
SCRAPE_AGE=$(docker exec "$W" sh -c 'ps -eo etimes,args | awk "/[s]craper.py/ {print \$1; exit}"' 2>/dev/null)
if [ -n "$SCRAPE_AGE" ] && [ "$SCRAPE_AGE" -lt $((YIELD_H * 3600)) ]; then
  log "scrape in progress (${SCRAPE_AGE}s old) - skipping this tick"
  report maintenance_run outcome=skipped "scrape_age_s=$SCRAPE_AGE"; exit 0
fi

# CPU budget (docs/deployment/edge_node.md, "CPU budget"). These jobs run inside the
# dashboard container (rule 1), so they share its one core with live requests: nice them so
# the web server always goes first, and wait for host headroom before each step starts.
source /home/buddywhitman/ops/bin/cpu_budget.sh

# Where the jobs run. Since 2026-12-10 that is the worker container: its own memory limit and CPU
# weight, so a retag or an export can no longer push the web server's container into an OOM kill.
# It has the same /app mount and the same DATABASE_URL (rule 1), plus the few extra keys these jobs
# read (docker-compose.yml, `scraper:` environment). Falls back to the dashboard container when the
# worker was not recreated with those keys yet (no RESEND_API_KEY), so a half-applied deploy still works.
RUN_C="$W"
if ! docker exec "$W" sh -c 'test -n "$RESEND_API_KEY"' 2>/dev/null; then
  RUN_C="$C"; log "worker has no maintenance keys yet, running in $C"
fi

# Rule 1 + a per-job timeout so one wedged tool can't hold the lock all day.
run() {
  local name="$1"; shift
  local mins="$1"; shift
  wait_for_headroom 75 600
  log "START $name (host busy $(host_busy_pct)%)"
  local began=$SECONDS rc=0
  # The limit is set inside the container: stopping `docker exec` leaves the program running there
  # (1 Jan 2027: verify_targets 8 h and discover_campus_boards 5 h into limits of 3 h and 1 h).
  # The outer one is for a docker daemon that does not answer.
  if timeout "$((mins + 5))m" docker exec "$RUN_C" timeout -k 30 "${mins}m" nice -n 15 python "$@" >> "$LOG" 2>&1; then
    log "OK    $name"
  else
    rc=$?
    log "FAIL  $name (rc=$rc)"
    FAILED+=("$name(rc=$rc)")
  fi
  report maintenance_step "step=$name" "rc=$rc" "seconds=$((SECONDS - began))"
}

case "$PROFILE" in
  daily)
    # Tagging gaps: rows that arrived before an enrichment rule existed, or whose
    # description showed up later via the backfill. Fills gaps only - never overwrites
    # ingest-time values, which are strictly better informed (retag has title+location
    # only). A blind --force run once reclassified 29,722 rows to the `mid` fallback.
    run retag_untagged      30 retag_jobs.py --only-untagged --apply
    # Retro-applies the data-quality gate to rows already in Postgres. Converges at 0,
    # and every run writes a purge_undo_*.json that --restore reverses.
    run purge_junk          20 purge_junk_listings.py --apply
    # Invariant: internship/new_grad always carry 0 years (the tagger never emits otherwise).
    # A level move that kept the old placeholder floor put 2,362 apprenticeships at 1 year
    # (#181); this restores 0, logs the count, and is a no-op once converged.
    run entry_years_rejoin  15 retag_jobs.py --rejoin-levels --apply
    # Greenhouse text stored as HTML before 2 January 2027, tagged wrong in three cases of ten: read again from our own
    # copy, newest first, no requests. Remove this line once it reports "read 0".
    run reread_markup       30 refresh_postings.py --stored-markup --limit 20000 --minutes 25 --apply
    # Panel backstop. The scrape writes company_daily itself, but the panel is the one
    # artefact that CANNOT be backfilled - a day with no row is a permanent hole in every
    # series built on it. If all three of today's scrapes failed, this still records the
    # day (honestly, with whatever coverage was achieved) rather than leaving a gap that
    # later looks like a market event. Idempotent: re-running ORs `observed`, never
    # downgrades it.
    run panel_snapshot      15 -c "import psycopg2,os;from market_panel import write_daily_snapshot;c=psycopg2.connect(os.getenv('DATABASE_URL'));c.autocommit=True;print(write_daily_snapshot(c,notes='maintenance backstop'))"
    # Roles that say only "Remote": read the country their page names, 500 a day, each once.
    run remote_countries    15 refresh_postings.py --bare-remote --limit 500 --concurrency 3 --minutes 10 --apply
    # Roles whose text names no country: read it from the feed's own prefix or the posting's link, else
    # deduce it from an employer with 90% of its placed roles in one country (place_resolver.py).
    run infer_locations     15 retag_jobs.py --infer-locations --apply
    # Overnight halvings and doublings are held back until somebody looks: ask 40 of the pages
    # behind each fall whether they are gone, and put the confirmed ones back (market_panel.py).
    run panel_steps         10 market_panel.py --adjudicate
    # Entity resolution: raw company strings -> canonical issuers and tickers. Cheap,
    # and it is what makes the panel joinable to a portfolio at all. Curated corrections
    # (reviewed_by set) are never overwritten by this pass.
    run entity_refresh      15 -c "import psycopg2,os,entities as E;c=psycopg2.connect(os.getenv('DATABASE_URL'));c.autocommit=True;print(E.refresh(c))"
    # Dated hiring events per employer for the private-markets "This week" page and the weekly email.
    # Streams the panel once and prints its row count and time. Before intel_alerts, which reads the table.
    run company_events      20 company_events.py
    # Per-ticker hiring features for market-os (family employed_hiring). Writes unless
    # MARKETOS_EXPORT=0 is set in the container's .env. See scraper/market_export.py.
    # Coverage requests from organisation seats: read each requested employer's own careers page for a
    # verified ATS board and add it to targets.json (text edit; pushed back below). See scraper/coverage_worker.py.
    run coverage_worker     30 coverage_worker.py --apply --limit 40
    run market_export       20 market_export.py
    # Names for PostHog's People and Groups tabs (recent accounts; `--all` backfills once).
    run posthog_people      10 sync_posthog_people.py
    # Retention for raw IPs / device ids / audit UA strings (privacy policy s.6). See scraper/retention.py.
    run retention_purge     5  retention.py
    # Watchlist surge emails (organisation seats). Sends only to users with saved watchlists
    # who have not unsubscribed from intel_alerts, at most one email a day each.
    run intel_alerts        10 intel_alerts.py --send
    # Bulk daily Parquet panels for /v1/datasets (and the R2 mirror when R2_* is set).
    # Finishes any of the last 14 panel days; read-only against both databases. See docs/datasets.md.
    run datasets            90 datasets.py
    # Posting descriptions (and the nameless résumé copies) as compact parquet; R2 when
    # R2_PRIVATE_BUCKET is set. docs/corpus.md.
    run corpus              60 corpus_archive.py
    # Texts and page checks of roles closed two months ago, once the text is safe in the bucket. docs/database.md, "What leaves".
    run closed_roles        15 retention.py --closed-roles --apply
    # A second copy on the external disk, when it is mounted. The disk is extra: a failure
    # here is logged, not paged.
    if mountpoint -q /mnt/nas-ntfs 2>/dev/null || ls /mnt/nas-ntfs >/dev/null 2>&1; then
      mkdir -p /mnt/nas-ntfs/employed-corpus \
        && rsync -rt "$(dirname "$HOST_TARGETS")/corpus_store/" /mnt/nas-ntfs/employed-corpus/ >> "$LOG" 2>&1 \
        || log "corpus copy to the external disk failed"
    fi
    ;;
  weekly)
    # THE self-improvement loop: aggregator postings link straight at employers' own
    # ATS boards, so every scrape yields candidate boards we weren't scraping. Each is
    # verified to answer its API *and* return roles before being written - that check is
    # the whole difference between this and the generators that fabricated targets.json.
    run discover_targets    90 discover_targets.py --apply --limit 400
    # Re-detects the ATS for degraded/empty/error targets and rewrites scrape_method -
    # this is the "assign an ATS API, else fall back to Playwright" step. Every applied
    # repair writes a target_repairs row first.
    run repair_targets      90 repair_targets.py --apply --limit 250
    # Scores the previous week's repairs improved/no_change/reverted from real job counts.
    run repair_outcomes     15 repair_targets.py --update-outcomes
    # Collapses duplicate rows that share an apply URL.
    run dedupe_urls         20 dedupe_by_url.py --apply
    # One role, one row: re-posts and second copies of a live role (role_identity.py).
    run dedupe_roles        20 dedupe_roles.py --apply
    # A rule fixed in the tagger reaches new postings only: the scrape never re-reads one it holds. These
    # six store what a fresh read of the title (or the stored text) would, each with an undo file.
    run retag_categories    20 retag_jobs.py --categories --recategorize --apply
    run retag_domains       20 retag_jobs.py --domains --apply
    run retag_clearance     40 retag_jobs.py --clearance --apply
    run retag_shortage      15 retag_jobs.py --shortage --apply
    run retag_levels        20 retag_jobs.py --levels --apply
    run retag_facts         30 retag_jobs.py --facts --apply
    run retag_degrees       20 retag_jobs.py --degrees --apply
    run retag_years         30 retag_jobs.py --years --apply
    run retag_shifts        30 retag_jobs.py --shifts --apply
    run retag_places        20 retag_jobs.py --locations --misread-only --apply
    run false_skills        30 retag_jobs.py --false-skills --apply
    run employer_skills     30 retag_jobs.py --employer-skills --apply
    # Vacancy figures from statistical offices, shown beside ours. The offices publish monthly or quarterly.
    run official_stats      10 official_stats.py --apply
    ;;
  monthly)
    # Destructive, and both refuse to run against a database with < 500 proven targets.
    # verify_targets also *repairs* (human-URL -> CXS endpoint, mismethod reclassify);
    # only `gone` AND never-produced is ever removable.
    run verify_targets     180 verify_targets.py --apply --minutes 120
    run prune_dead_targets 120 prune_dead_targets.py --apply
    # Employers run separate early-careers boards whose roles are frequently absent from
    # the main board. No amount of parsing recovers a posting never fetched.
    run campus_boards       60 discover_campus_boards.py --apply --minutes 50
    ;;
esac

# Rule 3: push discoveries back so the next deploy doesn't revert them.
#
# Uses a DEDICATED clone, never the self-hosted runner's workspace: committing there
# races with whatever CI job is mid-flight, and actions/checkout resets that tree on
# every run so the commit is discarded anyway. It also failed for the obvious reason -
# the runner's checkout is pinned to whatever SHA CI last built, so the push came back
# "rejected ... the remote contains work that you do not have locally".
#
# Re-pointing at origin/beta before writing makes this idempotent and race-tolerant: we
# only ever contribute this one file, on top of whatever beta currently is.
# Compared against the REPO, not against a before/after hash of this run. A run that
# changes nothing can still have a backlog to push: the first weekly run added 116
# boards and its push was rejected (stale checkout), and a within-run check would then
# never retry - targets.json only changes when discovery finds something, so those 116
# would sit unpushed until the next lucky discovery, and the next CI deploy would have
# reverted them. Diffing against origin/beta makes every run self-healing.
if true; then
  if [ -d "$SYNC_REPO/.git" ]; then
    pushed=0
    for attempt in 1 2; do
      # main and beta are protected (main only takes releases from beta), so the file goes to
      # the bot branch data/targets-sync, rebuilt from beta every run; data-sync-pr.yml opens
      # or refreshes its PR into beta. Deploys keep live-only boards meanwhile
      # (scripts/merge_targets.py), so a release cut before the PR merges reverts nothing.
      git -C "$SYNC_REPO" fetch -q --depth 1 origin beta 2>>"$LOG" || break
      # -f: the clone only ever carries this one file, and it is re-copied from the host
      # on the next line. Without it, one failed commit left scraper/targets.json
      # modified, every later checkout aborted ("Your local changes would be
      # overwritten"), and from 2026-10-11 each weekly discovery was reverted by the
      # next deploy - 108 boards, see issue #195.
      git -C "$SYNC_REPO" checkout -q -f -B targets-sync FETCH_HEAD 2>>"$LOG" || break
      cp "$HOST_TARGETS" "$SYNC_REPO/scraper/targets.json"
      if git -C "$SYNC_REPO" diff --quiet -- scraper/targets.json; then
        log "targets.json already matches origin/beta"; pushed=1; break
      fi
      N=$(docker exec "$C" python -c "import json;print(len(json.load(open('/app/targets.json'))))" 2>/dev/null)
      git -C "$SYNC_REPO" add scraper/targets.json
      git -C "$SYNC_REPO" commit -q -F - <<COMMITMSG 2>>"$LOG"
chore(targets): automated $PROFILE maintenance ($N targets)

Written by maintenance.sh on the edge node: discover_targets adds newly-verified
employer boards, repair_targets rewrites scrape_method for targets whose ATS moved.

Sent to beta as a pull request (data/targets-sync) so the next release carries it;
deploys keep these boards meanwhile (scripts/merge_targets.py).
COMMITMSG
      # --force: a bot-only branch, recreated from beta each run; nobody commits to it by hand.
      if git -C "$SYNC_REPO" push -q --force origin HEAD:refs/heads/data/targets-sync 2>>"$LOG"; then
        log "pushed targets.json ($N targets, attempt $attempt)"; pushed=1; break
      fi
      log "push attempt $attempt rejected - refetching and retrying"
    done
    [ "$pushed" = "1" ] || { log "FAIL push targets.json"; FAILED+=("targets_push"); }
  else
    log "no sync clone at $SYNC_REPO - targets.json NOT persisted upstream"
    FAILED+=("targets_no_repo")
  fi
fi

# Rule 5.
if [ ${#FAILED[@]} -gt 0 ]; then
  report maintenance_run outcome=failed "failed=${FAILED[*]}"
  notify "Employed $PROFILE maintenance failed" "$(printf '%s\n' "${FAILED[@]}")"
  exit 1
fi
log "profile complete"
report maintenance_run outcome=ok
exit 0
