---
type: note
title: "plugins"
---

# Agent plugin bundle (`plugins/`)

`plugins/` is the single source tree for every agent marketplace listing of Employed by Guaq AI (Claude Code and the Anthropic directory, OpenAI ChatGPT and Codex, Copilot CLI, Cursor, Kiro, Antigravity, Microsoft 365 Copilot Cowork, MiniMax, Devin, ZCode, Hermes, OpenClaw, Qoder, Qwen, DeepSeek Harness, OpenHands, Cline, Mistral Vibe, the official MCP Registry). It is mirrored to the public repo **https://github.com/Guaq-AI/employed-plugins**; the mirror never contains server code, `scripts/`, `dist/`, `dsh/` or `docs/SUBMISSIONS.md`. The DeepSeek Harness bundle (`plugins/dsh/`) is mirrored on its own to **https://github.com/Guaq-AI/employed-dsh**: dsh has no OAuth, so it reads an API key, and in the main repo that held the Claude directory submission (lint `MCP_FORWARDS_CREDENTIAL_ENV`). `build.py check` now fails if any public file names an API-key variable outside `smithery.yaml` and `mcp-registry/server.json` (both declare a value the user types in), so keep key-based setup on https://jobs.guaqai.me/docs, not in the plugin.

- **Hand-written**: `skills/`, `agents/`, `commands/`, READMEs, `assets/`, `docs/`, `evals/`, `dsh/` (README and `.dsh-plugin/`; its `package.json` is generated).
- **Generated** (never edit): every manifest, `.mcp.json`, `mcp.json`, `com.github.copilot/agents/`, `smithery.yaml`, `mcp-registry/server.json`, and the legacy copies of the `employed-jobs` skill in `skills/`, `scraper/skills/`, `.codex/skills/`, `.agents/plugins/employed/skills/`. Change `plugins/scripts/build.py` (versions, URLs, copy), then `python plugins/scripts/build.py write`.
- **Check**: `python plugins/scripts/validate_all.py --cli` (schemas, `claude plugin validate --strict`, `mcp-publisher validate`, zip integrity).
- **Submission artifacts**: `python plugins/scripts/build.py zip` writes `plugins/dist/` (OpenAI, Microsoft 365, MiniMax ZIPs, strict Antigravity and ZCode folders).
- **Publish**: `python plugins/scripts/sync_public_repo.py --push` after the PR merges (both repos; `--repo plugins|dsh` for one). A push to employed-plugins reaches the Claude directory through its push webhook. Routes, field values and PR drafts for every marketplace: `plugins/docs/SUBMISSIONS.md`; research and sources: `plugins/docs/MARKETPLACES.md`.
- **Releases**: bump `VERSION` in `build.py`, rewrite, validate, sync, tag the public repo. The stdio `npx employed-mcp@<pin>` launcher is pinned (`NPM_PIN`); bump it only to a version that exists on npm.
- The root `.claude-plugin/marketplace.json` (`/plugin marketplace add buddywhitman/resume-cv`) points at `./plugins`, so the old install path keeps working.


## Resume tailoring and auto-apply skills

`skills/resume-tailor` and `skills/auto-apply` (listed in `SKILLS` in `plugins/scripts/build.py`) chain with `job-search-from-resume` and `application-tracker`: discover via the connector, tailor from a user-approved fact base, fill the employer's own form in the user's signed-in browser, pause for approval before every submit, stop at CAPTCHAs and logins, respect a daily cap, and record the result with `track_job`. The connector itself stays read/track only. The `/connectors` page section `#apply-pipeline` explains it to users.
