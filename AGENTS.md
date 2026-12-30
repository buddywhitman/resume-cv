---
type: note
title: "AGENTS"
---

# AGENTS.md

**Job hunt / career work:** start at `.agents/handoff/README.md` (state, handoff chain, where every packet lives).

This repo's canonical agent instructions live in **[CLAUDE.md](CLAUDE.md)** - read it in full before
touching anything here, then open the specific `docs/*.md` it links to for the area you're changing.
This file exists only so tools that look for `AGENTS.md` (Codex, opencode, Antigravity, etc.) land
somewhere; don't duplicate CLAUDE.md's content here - it will drift. If CLAUDE.md changes, nothing
here needs to change too.

Same rule applies to `docs/adr/` (why past decisions were made) and `docs/mission.md` (what "better
coverage" actually means for this project) - CLAUDE.md links to both; don't skip them.

<!-- agit:begin -->
## Session version control (agit)

Use these rules when the user requests an AgentGit operation or `AGIT_SESSION` or
`AGIT_MERGE_TX` identifies the current managed session. Otherwise continue the
user's task without agit checks, transcript discovery, or session adoption.
The working directory and this file alone do not activate AgentGit.

- Inspect `agit status --json` when the requested operation needs session or workspace state. An adopted session still needs an explicit `<owner/repo>@<branch>` or `AGIT_SESSION`; directory bindings and native runtime IDs do not select it.
- Settle completed phases with `agit commit <owner/repo>@<branch> --milestone "<summary>"` (add `--code` when relevant). Importing a session does not set `AGIT_SESSION` in the calling process.
- If resumed as a merge agent, follow the `AGIT_MERGE_TX` protocol in the agit skill.
- Never rebase or force-push AgentGit history; remove context with `agit revert <owner/repo>@<branch>#n.k`. `@` requires `AGIT_SESSION`.
<!-- agit:end -->
