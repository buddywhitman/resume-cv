#!/usr/bin/env bash
# Skips Scraper CI's suites on a push to main that a pull request already tested.
#
#   ci_already_tested.sh hash   prints a hash of every file Scraper CI watches, as checked out
#                               (on a pull_request run that is GitHub's test merge of the PR
#                               into main, i.e. exactly what the suites ran against)
#   ci_already_tested.sh        (push) writes tested=true to $GITHUB_OUTPUT only when the pushed
#                               commit is a merged pull request whose head has a Scraper CI run
#                               in which unit-tests, integration-tests and browser-e2e all passed,
#                               and the watched-files hash that run's unit-tests job recorded
#                               equals the hash of the pushed commit. Any doubt writes false
#                               (run the suites). Needs GH_TOKEN, REPO, SHA.
#
# The hash travels as a ::notice:: annotation on the unit-tests job, read back through the
# check-runs API: no artifact, no extra fetch. Files outside the watched paths (career packets,
# docs, other agents' commits to main) may differ; anything the suites read may not.
set -uo pipefail

watched_hash() {
  git ls-tree -r "${1:-HEAD}" -- scraper deploy.ps1 scripts/deploy_manual.sh scripts/secret_scan.sh \
      scripts/ci_already_tested.sh .github/workflows/scraper-ci.yml \
    | grep -v -E $'\tscraper/.*\.md$' | sha256sum | cut -c1-64
}

if [ "${1:-}" = "hash" ]; then
  watched_hash HEAD
  exit 0
fi

out() { echo "tested=$1" >> "${GITHUB_OUTPUT:-/dev/stdout}"; echo "already tested: $1 ($2)"; exit 0; }
head=$(gh api "repos/$REPO/commits/$SHA/pulls" --jq '[.[] | select(.merged_at != null)][0].head.sha // empty' 2>/dev/null) || out false "no PR lookup"
[ -n "$head" ] || out false "not a merged pull request"
runs=$(gh api "repos/$REPO/actions/workflows/scraper-ci.yml/runs?head_sha=$head&event=pull_request&per_page=10" \
       --jq '.workflow_runs[] | select(.conclusion == "success") | .id' 2>/dev/null) || out false "no run lookup"
[ -n "$runs" ] || out false "no successful pull_request run on $head"
mine=$(watched_hash "$SHA") || out false "cannot hash $SHA"
for run in $runs; do
  jobs=$(gh api "repos/$REPO/actions/runs/$run/jobs?per_page=50" \
         --jq '.jobs[] | select(.conclusion == "success") | "\(.name) \(.id)"' 2>/dev/null) || continue
  ok=$(printf '%s\n' "$jobs" | grep -c -E '^(unit-tests|integration-tests|browser-e2e) ')
  [ "$ok" = "3" ] || continue
  unit=$(printf '%s\n' "$jobs" | awk '$1 == "unit-tests" {print $2}')
  theirs=$(gh api "repos/$REPO/check-runs/$unit/annotations" \
           --jq '.[] | .message | select(startswith("watched-files=")) | ltrimstr("watched-files=")' 2>/dev/null | head -1)
  [ -n "$theirs" ] || continue
  [ "$theirs" = "$mine" ] && out true "PR head ${head:0:8}, run $run tested the same watched files"
done
out false "no full run on ${head:0:8} tested these watched files (main moved, or no full-ci run)"
