#!/usr/bin/env bash
# Skips Scraper CI's suites on a push to main that a pull request already tested.
#
#   ci_already_tested.sh hash   prints "watched-files=<hash> base=<sha>": a hash of every file
#                               Scraper CI watches, as checked out (on a pull_request run that
#                               is GitHub's test merge of the PR into main, i.e. exactly what
#                               the suites ran against), and that merge's main parent
#   ci_already_tested.sh        (push) writes tested=true to $GITHUB_OUTPUT only when the pushed
#                               commit is a merged pull request whose head has a Scraper CI run
#                               in which unit-tests, integration-tests and browser-e2e all passed,
#                               and the watched-files hash that run's unit-tests job recorded
#                               equals the hash of the pushed commit. Any doubt writes false
#                               (run the suites). Needs GH_TOKEN, REPO, SHA.
#                               Also writes heavy=skip (skip integration-tests and browser-e2e,
#                               still run unit-tests) when the hashes differ only because main
#                               moved after the PR run, in watched files the PR did not touch:
#                               main's own pushes tested those, and main moves several times a
#                               day (blog publisher, other agents), so an exact match is rare.
#
# The hash travels as a ::notice:: annotation on the unit-tests job, read back through the
# check-runs API: no artifact, no extra fetch. Files outside the watched paths (career packets,
# docs, other agents' commits to main) may differ; anything the suites read may not.
set -uo pipefail

watched_hash() {
  git ls-tree -r "${1:-HEAD}" -- scraper deploy.ps1 ops/edge-node scripts/edge scripts/deploy_manual.sh scripts/secret_scan.sh \
      scripts/ci_already_tested.sh .github/workflows/scraper-ci.yml \
    | grep -v -E $'\tscraper/.*\.md$' | sha256sum | cut -c1-64
}

if [ "${1:-}" = "hash" ]; then
  echo "watched-files=$(watched_hash HEAD) base=$(git rev-parse HEAD^1 2>/dev/null || echo none)"
  exit 0
fi

WATCHED=(scraper deploy.ps1 ops/edge-node scripts/edge scripts/deploy_manual.sh scripts/secret_scan.sh scripts/ci_already_tested.sh .github/workflows/scraper-ci.yml)
out() {  # out <tested> <reason> [heavy]
  local heavy="${3:-}"; [ "$1" = "true" ] && heavy=skip
  { echo "tested=$1"; echo "heavy=${heavy:-run}"; } >> "${GITHUB_OUTPUT:-/dev/stdout}"
  echo "already tested: $1, heavy suites: ${heavy:-run} ($2)"; exit 0
}
# A promotion merge (docs/releasing.md): main takes `release/next`, whose commit message names the
# beta head it was built from (`Tested-Beta-Sha:`). That head already ran every suite on beta and
# was deployed to the beta site, so production does not run them again. Only files that differ
# from what beta tested decide: none beyond the changelog -> skip everything; other files that
# main carried (the blog publisher, hotfixes) -> skip the heavy suites, still run unit-tests.
parents=$(gh api "repos/$REPO/commits/$SHA" --jq '[.parents[].sha] | join(" ")' 2>/dev/null || true)
set -- $parents
if [ "$#" = "2" ]; then
  msg=$(gh api "repos/$REPO/commits/$2" --jq '.commit.message' 2>/dev/null || true)
  beta=$(printf '%s\n' "$msg" | sed -n 's/^Tested-Beta-Sha: *\([0-9a-f]\{40\}\).*/\1/p' | head -1)
  if [ -n "$beta" ]; then
    run=$(gh api "repos/$REPO/actions/workflows/scraper-ci.yml/runs?head_sha=$beta&event=push&per_page=10" \
          --jq '[.workflow_runs[] | select(.head_branch == "beta" and .conclusion == "success")][0].id // empty' 2>/dev/null || true)
    if [ -n "$run" ]; then
      ok=$(gh api "repos/$REPO/actions/runs/$run/jobs?per_page=50" \
           --jq '[.jobs[] | select(.conclusion == "success") | .name] | map(select(. == "unit-tests" or . == "integration-tests" or . == "deploy-beta")) | length' 2>/dev/null || echo 0)
      if [ "$ok" = "3" ]; then
        extra=$(gh api --paginate "repos/$REPO/compare/$beta...$SHA" --jq '.files[].filename' 2>/dev/null \
                | grep -E '^(scraper/|ops/edge-node/|scripts/edge/|deploy\.ps1$|scripts/(deploy_manual|secret_scan|ci_already_tested)\.sh$|\.github/workflows/scraper-ci\.yml$)' \
                | grep -v -E '^scraper/.*\.md$|^scraper/data/changelog\.json$' || true)
        if [ -z "$extra" ]; then out true "promotion of beta ${beta:0:8}, run $run; only the changelog differs"; fi
        out false "promotion of beta ${beta:0:8} (run $run); main also carries $(printf '%s' "$extra" | wc -l) other watched file(s)" skip
      fi
    fi
  fi
fi
pr=$(gh api "repos/$REPO/commits/$SHA/pulls" --jq '[.[] | select(.merged_at != null)][0] | "\(.number) \(.head.sha)"' 2>/dev/null) || out false "no PR lookup"
number=${pr%% *}; head=${pr#* }
[ -n "$number" ] && [ "$number" != "null" ] && [ -n "$head" ] || out false "not a merged pull request"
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
  note=$(gh api "repos/$REPO/check-runs/$unit/annotations" \
         --jq '.[] | .message | select(startswith("watched-files="))' 2>/dev/null | head -1)
  theirs=$(printf '%s' "$note" | sed -n 's/^watched-files=\([0-9a-f]*\).*/\1/p')
  [ -n "$theirs" ] || continue
  [ "$theirs" = "$mine" ] && out true "PR head ${head:0:8}, run $run tested the same watched files"
  # Hashes differ. Fine for the heavy suites only if main moved in files the PR did not touch.
  base=$(printf '%s' "$note" | sed -n 's/.* base=\([0-9a-f]\{40\}\).*/\1/p')
  [ -n "$base" ] || continue
  parent=$(git rev-parse "$SHA^1" 2>/dev/null) || { git fetch -q --depth=2 origin "$SHA" 2>/dev/null; parent=$(git rev-parse "$SHA^1" 2>/dev/null); } || continue
  git cat-file -e "$base^{commit}" 2>/dev/null || git fetch -q --depth=1 origin "$base" 2>/dev/null || continue
  drift=$(git diff --name-only "$base" "$parent" -- "${WATCHED[@]}" 2>/dev/null | grep -v -E '^scraper/.*\.md$') || drift=""
  [ -n "$drift" ] || continue  # no main drift yet hashes differ: the PR changed after its run
  files=$(gh api --paginate "repos/$REPO/pulls/$number/files?per_page=100" --jq '.[].filename' 2>/dev/null) || continue
  overlap=$(comm -12 <(printf '%s\n' "$drift" | sort -u) <(printf '%s\n' "$files" | sort -u))
  [ -z "$overlap" ] && out false "run $run tested the PR; main since changed only $(printf '%s' "$drift" | tr '\n' ' ')" skip
done
out false "no full run on ${head:0:8} tested these watched files, or main changed files the PR also changed"
