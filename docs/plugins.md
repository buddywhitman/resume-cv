# Agent plugin bundle (`plugins/`)

`plugins/` is the single source tree for every agent marketplace listing of Employed by Guaq AI (Claude Code and the Anthropic directory, OpenAI ChatGPT and Codex, Copilot CLI, Cursor, Kiro, Antigravity, Microsoft 365 Copilot Cowork, MiniMax, Devin, ZCode, Hermes, OpenClaw, Qoder, Qwen, DeepSeek Harness, OpenHands, Cline, Mistral Vibe, the official MCP Registry). It is mirrored to the public repo **https://github.com/Guaq-AI/employed-plugins**; the mirror never contains server code, `scripts/`, `dist/` or `docs/SUBMISSIONS.md`.

- **Hand-written**: `skills/`, `agents/`, `commands/`, READMEs, `assets/`, `docs/`, `evals/`, `.dsh-plugin/`.
- **Generated** (never edit): every manifest, `.mcp.json`, `mcp.json`, `com.github.copilot/agents/`, `smithery.yaml`, `mcp-registry/server.json`, and the legacy copies of the `employed-jobs` skill in `skills/`, `scraper/skills/`, `.codex/skills/`, `.agents/plugins/employed/skills/`. Change `plugins/scripts/build.py` (versions, URLs, copy), then `python plugins/scripts/build.py write`.
- **Check**: `python plugins/scripts/validate_all.py --cli` (schemas, `claude plugin validate --strict`, `mcp-publisher validate`, zip integrity).
- **Submission artifacts**: `python plugins/scripts/build.py zip` writes `plugins/dist/` (OpenAI, Microsoft 365, MiniMax ZIPs, strict Antigravity and ZCode folders).
- **Publish**: `python plugins/scripts/sync_public_repo.py --push` after the PR merges. Routes, field values and PR drafts for every marketplace: `plugins/docs/SUBMISSIONS.md`; research and sources: `plugins/docs/MARKETPLACES.md`.
- **Releases**: bump `VERSION` in `build.py`, rewrite, validate, sync, tag the public repo. The stdio `npx employed-mcp@<pin>` launcher is pinned (`NPM_PIN`); bump it only to a version that exists on npm.
- The root `.claude-plugin/marketplace.json` (`/plugin marketplace add buddywhitman/resume-cv`) points at `./plugins`, so the old install path keeps working.
