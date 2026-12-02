#!/usr/bin/env bash
# Move Employed out of resume-cv into its own repository (Guaq-AI/employed), with history.
#
#   main    branch = the work branch (EvidenceRank onward), product paths only, full history,
#                    plus one commit that makes CLAUDE.md/AGENTS.md describe a standalone repo
#   legacy  branch = resume-cv's main as it is today, product paths only, full history, frozen
#
# resume-cv keeps the personal vault and is not changed. NEVER carried over, to either branch:
#   career-kb/  personal/  master/  jobhunt/  legacy/  .agents/handoff/  .claude/skills/jobhunt-*
#   scripts/make_career_vault.sh  scripts/render_youtube_banners.py
# Kept (the target repository is private): docs/gtm and docs/fundraising.
#
# Usage:
#   scripts/split_to_employed_repo.sh https://github.com/Guaq-AI/employed.git [work-branch]
#
# Environment (all optional):
#   DRY_RUN=1              build and verify both branches locally, push nothing
#   EXCLUDE_PRIVATE_DOCS=1 drop docs/gtm and docs/fundraising too (for a public target)
#   SOURCE_URL             where to clone from (default: the GitHub URL; a local path works)
#   SOURCE_MAIN_REF        the branch that is "main" in the source (default: main)
#
# Needs git-filter-repo (pip install git-filter-repo). Never force-pushes. `main` is pushed
# first so that it becomes the default branch of an empty repository.
set -euo pipefail

TARGET="${1:?usage: $0 <target git url> [work-branch]}"
WORK_BRANCH="${2:-ccr-5089bde5-kd2jed}"
SOURCE="${SOURCE_URL:-https://github.com/buddywhitman/resume-cv.git}"
MAIN_REF="${SOURCE_MAIN_REF:-main}"
command -v git-filter-repo >/dev/null || pip install --quiet git-filter-repo

PRODUCT_PATHS=(
  scraper/ docs/ ops/ plugins/ skills/ research/
  scripts/deploy_manual.sh scripts/secret_scan.sh scripts/actions_usage.py scripts/hosted_budget.py
  scripts/research/ scripts/generate_certification_notes_pdf.py
  .github/ .claude-plugin/ .agents/plugins/ .claude/skills/employed-jobs/
  .claude/skills/expand-sector-coverage/ .claude/skills/ship-and-verify/ .cloudflare/
  deploy.ps1 CLAUDE.md AGENTS.md GEMINI.md README.md LICENSE smithery.yaml codex.json .mcp.json
  .gitattributes .gitignore .windsurfrules microsoft-identity-association.json
)
PRIVATE_DOCS=(docs/fundraising/ docs/gtm/)
# Must not exist in either branch, tree or history. Checked after filtering.
PERSONAL=(career-kb personal master jobhunt legacy .agents/handoff scripts/make_career_vault.sh
          scripts/render_youtube_banners.py)

tmp="$(mktemp -d)"
trap 'echo "work dir kept for inspection: $tmp"' EXIT

build() {  # build <source-branch> <out-dir>
  local branch="$1" out="$2"
  git clone --quiet --single-branch --branch "$branch" "$SOURCE" "$out"
  ( cd "$out"
    git fetch --quiet --unshallow 2>/dev/null || true
    args=()
    for p in "${PRODUCT_PATHS[@]}"; do args+=(--path "$p"); done
    git filter-repo --force --quiet "${args[@]}"
    if [ "${EXCLUDE_PRIVATE_DOCS:-0}" = 1 ]; then
      inv=()
      for p in "${PRIVATE_DOCS[@]}"; do inv+=(--path "$p"); done
      git filter-repo --force --quiet --invert-paths "${inv[@]}"
    fi
    git branch -M "$(git rev-parse --abbrev-ref HEAD)" >/dev/null 2>&1 || true
  )
}

verify() {  # verify <dir> <label>: nothing personal in the tree or in any commit
  local dir="$1" label="$2" bad=0
  ( cd "$dir"
    for p in "${PERSONAL[@]}"; do
      if [ -n "$(git ls-files -- "$p")" ] || [ -n "$(git log --all --oneline -1 -- "$p")" ]; then
        echo "FAIL [$label]: personal path still present: $p"; bad=1
      fi
    done
    if git ls-files | grep -E '^\.claude/skills/jobhunt' >/dev/null; then echo "FAIL [$label]: jobhunt skills present"; bad=1; fi
    for p in docs/gtm docs/fundraising; do
      if [ "${EXCLUDE_PRIVATE_DOCS:-0}" != 1 ] && [ -z "$(git ls-files -- "$p")" ]; then
        echo "WARN [$label]: $p is not present (expected to be kept)"
      fi
    done
    echo "$label: $(git rev-list --count HEAD) commits, $(git ls-files | wc -l) files, $(du -sh .git | cut -f1) .git"
    exit $bad
  )
}

standalone_commit() {  # standalone_commit <dir>: CLAUDE.md/AGENTS.md for a repo that is only Employed
  ( cd "$1"
    python3 - <<'PY'
import re, pathlib
c = pathlib.Path("CLAUDE.md").read_text()
c = re.sub(r"\*\*Job hunt / career work:\*\*[^\n]*\n\n", "", c, count=1)
new_intro = """## What this repo is

**"Employed by Guaq AI"** (jobs.guaqai.me): a commercial multi-tenant SaaS built around a 24/7 job-ingestion
engine, with Clerk-authenticated accounts, referral payouts, a paid tier and a B2B hiring-intelligence portal.
The code is in `scraper/`. Also here: `docs/` (architecture, ADRs, compliance, deployment, GTM and fundraising),
`ops/` (edge node and laptop operations), `plugins/` and `skills/` (agent marketplace sources), `research/`
(the publication program: pre-registrations, studies, the experiment ledger) and `scripts/`.

This repository was split out of the personal `resume-cv` repository on 2026-12; its `legacy` branch is the
frozen pre-split history (product paths only). Key pointers:
- `docs/adr/` - architecture decision records; check these for *why* before changing ingestion, tagging, or dashboard auth/payment logic.
- `docs/ARCHITECTURE.md` - the whole pipeline end to end with mermaid diagrams. Start here before changing ingestion or the feed.
- `docs/deployment/edge_node.md` - the remote edge-node deployment target; `ops/laptop/` - the laptop that drains heavy queues when online.
- `docs/evidencerank.md`, `docs/personabench.md`, `docs/liveness.md`, `research/README.md` - the redesign, its benchmark, the taken-down-posting promise and the research program.

"""
c = re.sub(r"## What this repo is\n.*?(?=\n## Commands)", lambda m: new_intro.rstrip("\n") + "\n", c, count=1, flags=re.S)
pathlib.Path("CLAUDE.md").write_text(c)
a = pathlib.Path("AGENTS.md").read_text()
a = re.sub(r"\*\*Job hunt / career work:\*\*[^\n]*\n\n", "", a, count=1)
pathlib.Path("AGENTS.md").write_text(a)
PY
    git add CLAUDE.md AGENTS.md
    if ! git diff --cached --quiet; then
      git -c user.name="Employed split" -c user.email="noreply@guaqai.me" commit -q -m "chore: standalone repository

CLAUDE.md and AGENTS.md describe Employed only. The personal job-hunt vault stays in resume-cv;
pre-split history is on the legacy branch.

Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>
Claude-Session: https://claude.ai/code/session_01HrSrR7fZZ8cYxiewAzbkwm"
    fi
  )
}

build "$MAIN_REF" "$tmp/legacy"
build "$WORK_BRANCH" "$tmp/main"
standalone_commit "$tmp/main"
verify "$tmp/legacy" legacy
verify "$tmp/main" main

# The target may use a different object-format than the source (an empty repository reports it when
# cloned). A SHA-1 history cannot be pushed to a SHA-256 repository, so re-import it in the target's
# format and check that nothing was lost: same commit count, same tracked files, same file contents.
target_format() {
  git clone --quiet "$TARGET" "$tmp/probe" 2>/dev/null || true
  git -C "$tmp/probe" rev-parse --show-object-format 2>/dev/null || echo sha1
}
convert() {  # convert <dir> <format>
  local src="$1" fmt="$2" dst="$1.conv" branch before after
  branch="$(git -C "$src" rev-parse --abbrev-ref HEAD)"
  before="$(git -C "$src" rev-list --count HEAD) $(git -C "$src" ls-files | sort | sha1sum | cut -c1-16)"
  git init -q --object-format="$fmt" "$dst"
  git -C "$src" fast-export --all --signed-tags=strip --reencode=yes | git -C "$dst" fast-import --quiet
  git -C "$dst" symbolic-ref HEAD "refs/heads/$branch"
  git -C "$dst" reset -q --hard
  after="$(git -C "$dst" rev-list --count HEAD) $(git -C "$dst" ls-files | sort | sha1sum | cut -c1-16)"
  [ "$before" = "$after" ] || { echo "FAIL: conversion changed $src ($before -> $after)"; exit 4; }
  [ "$(git -C "$src" diff-tree -r --name-only --no-commit-id HEAD | wc -l)" = \
    "$(git -C "$dst" diff-tree -r --name-only --no-commit-id HEAD | wc -l)" ] || { echo "FAIL: last commit differs"; exit 4; }
  rm -rf "$src"; mv "$dst" "$src"
  echo "converted $(basename "$src") to $fmt: $after"
}
FMT="$(target_format)"
if [ "$FMT" != sha1 ]; then
  convert "$tmp/legacy" "$FMT"
  convert "$tmp/main" "$FMT"
fi

if [ "${DRY_RUN:-0}" = 1 ]; then
  echo "DRY_RUN: built and verified in $tmp/legacy and $tmp/main, nothing pushed."
  trap - EXIT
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
push "$tmp/main" main        # first: an empty repository takes its default branch from the first push
push "$tmp/legacy" legacy
trap - EXIT
rm -rf "$tmp"
echo "Done. Next: Actions variable EDGE_RUNNER_ONLINE (false until the edge node is back), the self-hosted"
echo "runner for this repository, and the steps in docs/deployment/repo-split.md."
