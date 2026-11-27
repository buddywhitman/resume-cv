#!/usr/bin/env bash
# Move Employed out of resume-cv into its own repository (Guaq-AI/employed), with history.
#
#   legacy  branch  = resume-cv's main as it is today, product paths only (full history)
#   main    branch  = the EvidenceRank work branch, product paths only (full history)
#
# resume-cv keeps the personal vault (career-kb, personal, master, jobhunt) and is not changed.
#
# Usage (from a machine with push access to both, or a Claude session with both attached):
#   scripts/split_to_employed_repo.sh https://github.com/Guaq-AI/employed.git [work-branch]
#
# Environment switches (all off by default):
#   LEGACY_FULL=1          legacy = resume-cv main with EVERYTHING, personal vault included.
#                          Only for a private target: it carries résumés and career-kb.
#   INCLUDE_PRIVATE_DOCS=1 also carry docs/fundraising and docs/gtm (company-confidential).
#   DRY_RUN=1              build both branches locally and stop before pushing.
#
# Needs git-filter-repo (pip install git-filter-repo). Never force-pushes an existing branch.
set -euo pipefail

TARGET="${1:?usage: $0 <target git url> [work-branch]}"
WORK_BRANCH="${2:-ccr-5089bde5-kd2jed}"
SOURCE="${SOURCE_URL:-https://github.com/buddywhitman/resume-cv.git}"
command -v git-filter-repo >/dev/null || pip install --quiet git-filter-repo

# Paths that ARE the product. Everything else in resume-cv stays there.
PRODUCT_PATHS=(
  scraper/ docs/ ops/ plugins/ skills/ scripts/deploy_manual.sh scripts/secret_scan.sh
  scripts/actions_usage.py scripts/generate_certification_notes_pdf.py
  .github/ .claude-plugin/ .agents/plugins/ .claude/skills/employed-jobs/
  .claude/skills/expand-sector-coverage/ .claude/skills/ship-and-verify/ .cloudflare/
  deploy.ps1 CLAUDE.md AGENTS.md GEMINI.md README.md LICENSE smithery.yaml codex.json .mcp.json
  .gitattributes .gitignore .windsurfrules microsoft-identity-association.json
)
PRIVATE_DOCS=(docs/fundraising/ docs/gtm/)

tmp="$(mktemp -d)"
trap 'echo "work dir kept for inspection: $tmp"' EXIT

build() {  # build <branch> <out-dir> <mode: product|full>
  local branch="$1" out="$2" mode="$3"
  git clone --quiet --single-branch --branch "$branch" "$SOURCE" "$out"
  ( cd "$out"
    git fetch --quiet --unshallow 2>/dev/null || true
    if [ "$mode" = product ]; then
      args=()
      for p in "${PRODUCT_PATHS[@]}"; do args+=(--path "$p"); done
      git filter-repo --force --quiet "${args[@]}"
      if [ "${INCLUDE_PRIVATE_DOCS:-0}" != 1 ]; then
        inv=()
        for p in "${PRIVATE_DOCS[@]}"; do inv+=(--path "$p"); done
        git filter-repo --force --quiet --invert-paths "${inv[@]}"
      fi
    fi
    echo "$branch -> $(git rev-list --count HEAD) commits, $(git ls-files | wc -l) files"
  )
}

mode=product
[ "${LEGACY_FULL:-0}" = 1 ] && mode=full
build main "$tmp/legacy" "$mode"
build "$WORK_BRANCH" "$tmp/main" product

if [ "${DRY_RUN:-0}" = 1 ]; then
  echo "DRY_RUN: branches built in $tmp/legacy and $tmp/main, nothing pushed."
  exit 0
fi

push() {  # push <dir> <remote branch>
  ( cd "$1"
    git remote add target "$TARGET"
    if git ls-remote --exit-code --heads target "$2" >/dev/null 2>&1; then
      echo "refusing: $2 already exists on $TARGET (never force-pushed). Delete it there first if intended."
      exit 3
    fi
    git push target "HEAD:refs/heads/$2"
  )
}
push "$tmp/legacy" legacy
push "$tmp/main" main
trap - EXIT
rm -rf "$tmp"
echo "Done. Set 'main' as the default branch in the repository settings, register the edge-node"
echo "self-hosted runner for the new repository, and copy the Actions secrets (see docs/deployment/repo-split.md)."
