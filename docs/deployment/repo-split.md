---
type: note
title: "repo split"
---

> Index: [CLAUDE.md](../../CLAUDE.md).

# Moving Employed to Guaq-AI/employed

* `Guaq-AI/employed` **`main`** (default): the EvidenceRank work onward, product paths only, full history,
  plus one commit that makes CLAUDE.md and AGENTS.md describe a standalone repository.
* `Guaq-AI/employed` **`legacy`**: resume-cv `main` as of the split, product paths only, full history, frozen.
* `buddywhitman/resume-cv` keeps the personal vault and is not changed.

**Never carried over (either branch, tree or history):** `career-kb/`, `personal/`, `master/`, `jobhunt/`,
`legacy/`, `.agents/handoff/`, the `jobhunt-*` skills, `scripts/make_career_vault.sh`,
`scripts/render_youtube_banners.py`. The script fails if any of them is found after filtering.
**Kept** (the repository is private): `docs/gtm/`, `docs/fundraising/`.

`scripts/split_to_employed_repo.sh <url>` builds both branches with `git filter-repo`, verifies them and pushes
`main` first (an empty repository takes its default branch from the first push), then `legacy`. It never
force-pushes. `DRY_RUN=1` builds and verifies only; `EXCLUDE_PRIVATE_DOCS=1` drops GTM and fundraising (for a
public target).

## Steps

1. Create `Guaq-AI/employed`, **empty** (no README, licence or .gitignore). Done 2026-12-01.
2. Give the Claude GitHub App access to it (https://github.com/apps/claude/installations/select_target, select
   the repository) and reconnect GitHub at https://claude.ai/connect-github. A session only sees repositories
   the app can reach; a new session with the repository selected may be needed.
3. `DRY_RUN=1 scripts/split_to_employed_repo.sh https://github.com/Guaq-AI/employed.git`, read the counts, then
   run it for real.
4. In the new repository: Actions variable `EDGE_RUNNER_ONLINE=false` until the edge node is back, then `true`;
   secret `NPM_TOKEN`; register the edge node's self-hosted runner for it (add a second runner directory;
   keep resume-cv's until the deploy has moved).
5. Point the edge node's `targets-sync` clone and `maintenance.sh` push-back at the new repository; update
   `ops/edge-node/README.md`.
6. Move the deploy: enable `scraper-ci.yml`'s deploy in the new repository, then disable it in resume-cv. One
   deploy source at a time.
7. Mirror jobs that publish outward: `npm-publish-employed-mcp.yml`, the plugins mirror to
   `Guaq-AI/employed-plugins`, the blog publisher.
8. Free plan: the new repository is a different account from resume-cv, so its 2,000 hosted minutes start at
   zero and are shared by everything in it (docs/deployment/actions-offload.md).
