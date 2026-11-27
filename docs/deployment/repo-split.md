> Index: [CLAUDE.md](../../CLAUDE.md).

# Moving Employed to Guaq-AI/employed

Employed has outgrown a personal résumé repository. The plan:

* `Guaq-AI/employed`, branch **`legacy`**: resume-cv `main` as of the split, product paths only,
  full history. Frozen; for reference and rollback.
* `Guaq-AI/employed`, branch **`main`** (default): the EvidenceRank work onward, product paths only.
* `buddywhitman/resume-cv` keeps the personal vault (career-kb, personal, master, jobhunt) and the
  job-hunt skills. It is not rewritten.

`scripts/split_to_employed_repo.sh <target-url>` builds both branches with `git filter-repo`
and pushes them. It never force-pushes. Switches: `DRY_RUN=1`, `LEGACY_FULL=1` (legacy with the
personal vault; private target only), `INCLUDE_PRIVATE_DOCS=1` (docs/fundraising, docs/gtm).

## Steps

1. Create `Guaq-AI/employed`, **empty** (no README, no licence), and decide its visibility.
   Public makes GitHub-hosted Actions minutes free; see actions-offload.md.
2. Install the Claude GitHub App on it so a session can push.
3. Run the split script (`DRY_RUN=1` first and read the file counts).
4. In the new repository: default branch `main`; Actions variable `EDGE_RUNNER_ONLINE=true`;
   secret `NPM_TOKEN`; register the edge node's self-hosted runner for it (`~/actions-runner`
   is registered to resume-cv; add a second runner directory for the new repository rather
   than moving the first until the deploy job has moved too).
5. Point the edge node's `targets-sync` sparse clone and `maintenance.sh` push-back at the new
   repository; update `ops/edge-node/README.md`.
6. Move the deploy: switch `scraper-ci.yml`'s deploy job on in the new repository, then off in
   resume-cv. One deploy source at a time.
7. Rewrite the new repository's `CLAUDE.md` without the vault sections; leave resume-cv's
   pointing at the new home.
8. Mirror jobs that publish outward: `npm-publish-employed-mcp.yml`, the plugins mirror to
   `Guaq-AI/employed-plugins`, the blog publisher.
