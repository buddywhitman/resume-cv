#!/usr/bin/env bash
# Move the career knowledge base, the job-hunt machine, its state and the personal/legacy files into their own private repository,
# so this repository holds only Employed. Run from a clone of resume-cv that has the jobhunt branch merged.
#
#   1. Create an EMPTY private repository on GitHub (suggested name: career-vault). No README.
#   2. bash scripts/make_career_vault.sh https://github.com/<you>/career-vault.git
#   3. Check the new repository, then delete the moved paths here:  bash scripts/make_career_vault.sh --remove-here
#
# History is not carried over (the vault starts clean; the old history stays in this repository's git log).
set -euo pipefail
PATHS="career-kb jobhunt legacy personal master .claude/skills/jobhunt-apply .claude/skills/jobhunt-deep .claude/skills/jobhunt-inbox .claude/skills/jobhunt-review .claude/skills/jobhunt-scout .claude/skills/jobhunt-scout-browser"
if [ "${1:-}" = "--remove-here" ]; then
  for p in $PATHS; do [ -e "$p" ] && git rm -r -q "$p"; done
  echo "Removed. Review with 'git status', then commit on a branch and open a PR."; exit 0
fi
REMOTE="${1:?usage: make_career_vault.sh <new-repo-git-url>}"
SRC="$(git rev-parse --show-toplevel)"; OUT="$(mktemp -d)/career-vault"; mkdir -p "$OUT/vendor"
cd "$SRC"
for p in $PATHS; do [ -e "$p" ] && { mkdir -p "$OUT/$(dirname "$p")"; cp -r "$p" "$OUT/$p"; }; done
cp scraper/guaq_client.py scraper/targets.json "$OUT/vendor/"        # the two files jobhunt/ reads from the Employed code
cp jobhunt/VAULT_README.md "$OUT/README.md"; cp jobhunt/VAULT_CLAUDE.md "$OUT/CLAUDE.md"
printf '.jobhunt-state/\n__pycache__/\n*.pyc\n' > "$OUT/.gitignore"
sed -i 's#^REPO = .*#REPO = "'"${REMOTE%.git}"'"#' "$OUT/jobhunt/queue_page.py"
cd "$OUT" && git init -q -b main && git add -A && git commit -q -m "Career vault: knowledge base, job-hunt machine, legacy files (moved from resume-cv)"
git remote add origin "$REMOTE" && git push -u origin main
cd "$SRC" && git fetch -q origin jobhunt-state && git push "$REMOTE" origin/jobhunt-state:refs/heads/jobhunt-state
echo "Done: $REMOTE (main + jobhunt-state). Start future job-hunt sessions on that repository only."
