# 0080: single `jobhunt-mirror` branch, branch cleanup, generalized career-kb docs (2026-12-15)

Previous: [0079](0079-scout-2026-12-15.md).

Owner request: delete deprecated jobhunt branches, use ONE `jobhunt-mirror` branch merged into `beta` (promoted to `main` by release), and design a pluggable, deterministic career-kb for all job seekers.

Done:
- New branch `jobhunt-mirror` off `beta`; `jobhunt/config.yaml vault.branch: jobhunt-mirror` (base `beta`); `vault_export.py --push` creates it from `beta` if missing.
- CLAUDE.md, handoff README and the scout/deep skills describe the one-branch workflow (PR `jobhunt-mirror` -> `beta`).
- New docs: `docs/career-kb/` (README + 01 import, 02 schema, 03 tailoring, 04 eligibility/gates, 05 people/outreach, 06 lessons, 07 build plan). No inference APIs anywhere in the design.

Name: `jobhunt` cannot be created while `jobhunt/*` branches exist (git ref directory conflict), so the branch is `jobhunt-mirror`; rename after the owner deletes them.

Blocked: remote branch deletion. The git proxy returns 403 for DELETE of refs (REST and `git push --delete`). 72 deprecated remote branches remain (`jobhunt-*`, `jobhunt/*`, `scout-log-*`, `claude/scout-*`, `claude/named-contacts-*`, `jobhunt-vault`). Owner can run:
`git push origin --delete $(git branch -r | sed 's#origin/##' | grep -E '^(jobhunt-(?!state)|jobhunt/|scout-log-|claude/scout-|claude/named-contacts)')` (use `grep -P` and exclude `jobhunt-state`), or delete in GitHub's branch UI. Kept: `main`, `beta`, `dev`, `jobhunt-state`, `jobhunt`. Not touched: `handoff-2026-11-19`, `kb-profile-pdf-2026-11-24` (ambiguous).
Local stale branches were deleted.

Next: scout 14:13 UTC (run `stale_sweep.py --apply`, funding lookups).
