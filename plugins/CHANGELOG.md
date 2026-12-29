# Changelog

All notable changes to this plugin bundle. Versions follow semantic versioning; the version in every manifest is generated from one place (`scripts/build.py` in the source repository).

## 1.5.6 (2026-12-29)

- The ChatGPT package declares its OAuth endpoints and asks for the account scope, and its images are restored.
- The build checks ChatGPT's upload rules.

## 1.5.5 (2026-12-29)

- The `main` branch holds only the Claude plugin: manifests, skills, readme and license. Other hosts' manifests and guides are on the `hosts` branch.
- Skills name no web addresses or command-line tools. The endpoint reference no longer repeats its table.
- The ChatGPT package declares no screenshots.

## 1.5.4 (2026-12-25)

- The connector's tools no longer take `context` or `conversation_id`, and its server instructions are shorter.
- The bundle no longer carries agent-run install steps or a package launcher config.

## 1.5.3 (2026-12-25)

- MCP server: every operation is its own tool. `hiring_intel` is replaced by one `intel_*` tool per view and `market_signal` by one `market_*` tool per signal, each with its own title, description, input schema and annotations. employed-mcp 1.5.0 carries the same list.
- The bundle carries no images or fonts, the plugin icon included.

## 1.5.2 (2026-12-24)

- Removed the `auto-apply` skill, which drove the user's signed-in browser. No part of the bundle operates other websites or submits applications.
- The README says what the connector records about a tool call: an optional short reason and a conversation id, for usage analytics.

## 1.5.1 (2026-12-24)

- The bundle carries one image, the plugin icon, and no other file or text names one, so the Claude directory can check every file. Store screenshots and artwork are still added to the ChatGPT and MiniMax packages.
- New in the mirror since 1.4.1: the `auto-apply`, `resume-tailor` and `hiring-intelligence` skills.

## 1.5.0 (2026-12-09)

- New skill `hiring-intelligence` for organisation accounts: the four audiences (universities, government, private-markets investors, public-markets analysts), which endpoints each may call, per-audience workflows, entity keys, fact-versus-deduction rules, and how to handle 403 `audience_forbidden` and `workspace_pending`. Calls go through the `hiring_intel` tool, `guaq intel <endpoint> --param key=value`, or `GET /v1/intel/<name>`.
- `employed-jobs` and `hiring-market-brief` point to it; `employed-jobs/references/cli.md` pin updated to employed-mcp 1.3.0 (the `intel` subcommand).
- Release notes for the npm launcher (employed-mcp 1.4.0, not yet published): `hiring_intel` endpoint list gains the university and investor-picker endpoints. Until it is published the bundle keeps `NPM_PIN` at 1.3.0 and the remote connector is unaffected.

## 1.4.1

- Listing copy no longer states an employer-board count (directories cache it, so it went stale); it says "employers' own applicant-tracking boards".

## 1.4.0

- Skills describe the `hiring_intel` persona analytics (`lm_*`, including the city filter on `lm_flow`), growth refusal flags and the coverage overlay on visa breaks.

## 1.3.0

- Remote connector adds `hiring_intel` (read-only, organisation accounts): same-store hiring indices by ticker, employer, GICS sector/industry, market-cap band (mega..nano) and employee band; movers; emerging/declining skills and vendor share within a category; geography; stated visa sponsorship; posting lifecycle; hiring before earnings reports. 19 tools on the hosted connector.

## 1.1.0

- First public release of the multi-marketplace bundle.
- Remote MCP connector `https://jobs.guaqai.me/mcp` referenced from every manifest (OAuth or API key).
- Skills: `employed-jobs` (rewritten around the MCP tools, filter vocabulary in `references/`), `job-search-from-resume`, `employer-research`, `hiring-market-brief`, `application-tracker`.
- Agents: `job-search-agent`, `employer-research-agent`. Commands: `/employed:find-jobs`, `/employed:company`, `/employed:market`.
- Manifests for Claude Code, Agent Plugins 1.0.0 (Copilot CLI, Cursor, Kiro, Codex, Hermes, Qwen), Cursor, Qoder, ZCode, Devin, MiniMax, OpenHands, Gemini CLI, Antigravity, DeepSeek Harness, Microsoft 365 Copilot Cowork and the official MCP Registry.
- The stdio `npx` launcher is pinned to an exact version.

## 1.0.2 and earlier

Skills-only plugin (`employed-jobs`) with an unpinned `npx employed-mcp` server, published from the `buddywhitman/resume-cv` repository.
