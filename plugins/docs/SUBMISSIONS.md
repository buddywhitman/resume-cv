# Submissions runbook (internal, not mirrored to the public repo)

Public repo: https://github.com/Guaq-AI/employed-plugins (mirror of `plugins/`, via `scripts/sync_public_repo.py`). Plugin name `employed`, display name `Employed by Guaq AI`, version `1.1.0`, remote MCP `https://jobs.guaqai.me/mcp`.

Common values: website https://jobs.guaqai.me, docs https://jobs.guaqai.me/docs/mcp, support https://jobs.guaqai.me/support (support@guaqai.me), privacy https://jobs.guaqai.me/privacy, terms https://jobs.guaqai.me/terms, icon https://raw.githubusercontent.com/Guaq-AI/employed-plugins/main/assets/icon-512.png, license MIT, category Productivity (Business for MiniMax), one-liner "Search live jobs verified on real employer ATS boards, research employers, brief hiring markets."

Status key: **ready** (can be submitted now), **blocked** (needs the server work listed in MARKETPLACES.md), **PR draft** (do not open without user confirmation).

## Order of operations

1. Merge the server PR (OAuth discovery, 401 `WWW-Authenticate`, tool annotations, public pages, well-known files). 2. Publish `employed-mcp@1.0.4` (adds `mcpName`), then publish to the MCP Registry. 3. Capture screenshots. 4. Submit in the order below. After each tagged release run `python plugins/scripts/build.py zip` again.

## Portal and form submissions

| Marketplace | Route | Fields and values | Point it at | Status |
|---|---|---|---|---|
| Claude plugin directory | claude.ai/directory/manage, Submit new, Plugin bundle | Repository `https://github.com/Guaq-AI/employed-plugins`, branch `main`, plugin path empty (repo root). Run Validate, fix Blocking rows | repo root | ready (needs paid claude.ai plan; owner org holds the listing) |
| Claude connector directory | same portal, MCP connector | URL `https://jobs.guaqai.me/mcp`; then pair with the plugin | server URL | blocked on OAuth discovery and tool annotations |
| OpenAI plugin directory | platform.openai.com/plugins, Upload new or existing plugin | Developer identity (verified), ZIP `dist/employed-openai-plugin.zip`. In MCPs: connect URL, auth OAuth with DCR, domain verification token served at `/.well-known/openai-apps-challenge`. Review details: test account, demo video URL, 5 positive and 3 negative cases (already in the ZIP) | ZIP | blocked on server work, screenshots, demo video; confirm category title in the portal |
| Microsoft 365 Copilot Cowork | Upload `dist/employed-m365-cowork.zip` as custom app (Teams admin center or Agents Toolkit); public store via Partner Center | Replace app id if Partner Center assigns one; add OAuthPluginVault `referenceId` only if Copilot Chat support is wanted | ZIP | ready for tenant testing; store submission manual |
| Cursor | https://cursor.com/marketplace/publish | Repository link `https://github.com/Guaq-AI/employed-plugins` | repo | ready |
| Kiro powers | https://kiro.dev/powers/submit/ | First/last name, email, organization Guaq AI, use case "Live job search", repo URL (contains root `plugin.json`) | repo | ready |
| Cline | New issue on cline/mcp-marketplace (template "MCP Server Submission") | Repo `https://github.com/Guaq-AI/employed-plugins`, logo `assets/logo-400.png`, tick both boxes after testing `llms-install.md` with Cline | repo | PR/issue draft below; blocked on OAuth for the tested path |
| MiniMax | agent.minimax.io plugin submission form (Feishu) | Source GitHub repo root `https://github.com/Guaq-AI/employed-plugins` (or the ZIP), region CN and/or US, delivery Desktop and/or Cloud. Contact MiniMax first: the server needs per-user OAuth, so it is an App/Connector, not a plain MCP | repo or ZIP | blocked on MiniMax contact; fallback is skills-only (remove `mcpServers` from the manifest) |
| DeepSeek harness (dsh-plugin.org) | Add GitHub topic `dsh-plugin`; open the pre-filled issue | Title `[Plugin submission] Guaq-AI/employed-plugins - live job search for dsh`; category `Integrations & Connections`; install `dsh plugin --profile web add github:Guaq-AI/employed-plugins`; license MIT | repo | ready after topic is set; unverified against a live dsh |
| Mistral Vibe | Admin adds Custom MCP Connector in Work | Name `employed`, URL `https://jobs.guaqai.me/mcp` | URL | blocked on 401 `WWW-Authenticate` |
| Antigravity | No public submission route found; install by repo URL | `agy plugin install https://github.com/Guaq-AI/employed-plugins` | repo | n/a |
| Qwen Code | No submission; installs the Claude marketplace | `qwen extensions install https://github.com/Guaq-AI/employed-plugins:employed` | repo | ready |
| Official MCP Registry | `mcp-publisher login http --domain jobs.guaqai.me --private-key <hex>` then `mcp-publisher publish` in `plugins/mcp-registry` | name `me.guaqai.jobs/employed`; needs `/.well-known/mcp-registry-auth` served and `employed-mcp@1.0.4` on npm | `mcp-registry/server.json` | blocked on well-known route and npm publish |

## Pull requests on third-party repos (drafts, do not open without confirmation)

### Devin: CognitionAI/devin-marketplace

Edit `.devin-plugin/plugin.json`, append to `optionalPlugins` (sorted, after the last third-party entry), then run `python3 scripts/validate.py --fix` and `--fetch`:

```json
{ "source": "url", "url": "https://github.com/Guaq-AI/employed-plugins.git", "sha": "<40-hex sha of the release commit>" }
```

Title: `Add Employed by Guaq AI (live job search MCP plugin)`. Body: what it does (read-only job search over verified ATS boards via the hosted MCP server `https://jobs.guaqai.me/mcp`, OAuth), data sent (filters and ids only), license MIT, privacy https://jobs.guaqai.me/privacy, reviewed commit sha, tested with `devin plugins install --local`.

### ZCode: zai-org/zcode-plugins

Copy `plugins/dist/zcode/employed` to `plugins/employed/`; add to root `marketplace.json`:

```json
{ "name": "employed", "source": "./plugins/employed", "description": "Search live jobs verified on real employer ATS boards, research employers, and brief hiring markets.", "description_i18n": { "en": "Search live jobs verified on real employer ATS boards, research employers, and brief hiring markets.", "zh-CN": "搜索经雇主招聘系统验证的在招职位，调研雇主招聘情况，并生成招聘市场简报。" }, "version": "1.1.0", "author": { "name": "Guaq AI" }, "icon": "https://raw.githubusercontent.com/Guaq-AI/employed-plugins/main/assets/icon-512.png", "category": "productivity", "keywords": ["jobs", "hiring", "careers", "mcp"] }
```

Run `python3 scripts/validate.py`, `python3 scripts/build_dist.py`, `git diff --check`. Title `feat(employed): add live job search plugin`. Body per their checklist: user problem, tested behavior, version 1.1.0 registered, network access only to `https://jobs.guaqai.me/mcp` (filters and ids plus sign-in token), no hooks, no file writes, MIT.

### Hermes: NousResearch/hermes-agent

Add `plugin-catalog/employed.yaml`:

```yaml
name: employed
repo: https://github.com/Guaq-AI/employed-plugins
sha: <40-hex release sha>
description: Live job search over verified employer ATS boards via a hosted MCP server, plus job-search skills. Portable Agent Plugins v1 package (skills and mcp.json, no code).
maintainer: Guaq-AI
tier: community
category: tools
docs_url: https://github.com/Guaq-AI/employed-plugins/blob/main/docs/INSTALL.md
version: "1.1.0"
platforms: []
capabilities:
  provides_tools: []
  provides_hooks: []
  provides_middleware: []
  requires_env: []
```

PR body must disclose (rule 13): network calls to `https://jobs.guaqai.me/mcp` (filters, ids, OAuth token), no shell commands, no background processes, no stored credentials by the package, no telemetry. Run `hermes plugins validate` on a checkout at the pinned sha first. Submitter must be the repo owner (Guaq-AI).

### GrokBot: ZeroPointRepo/GrokBotDev

Add `content/plugins/employed.md` (filename equals slug). Front matter per CONTRIBUTING section 5: `type: plugin`, `slug: employed`, `name: Employed by Guaq AI`, `tagline` (90 chars max) "Live jobs from verified employer ATS boards, plus hiring profiles", `category`/`subcategory` a valid pair from section 6 (check the taxonomy there), `install_steps` (2 to 4 short steps: create an account, add MCP `https://jobs.guaqai.me/mcp`, ask for jobs), `prompt` (at least 120 chars: tells the bot to read https://jobs.guaqai.me/docs/mcp, integrate via MCP, never invent endpoints, never apply on the user's behalf), `project_url: https://jobs.guaqai.me`, `repo_url: https://github.com/Guaq-AI/employed-plugins`, `author`, `added_at`, `updated_at`, `status: proposed`. Body: `## What it does` and `## Use it in Grok Bot`, at least 400 characters. Do not set `verified_at`. Run `npm run validate`. Contributions are CC BY 4.0.

### OpenHands: OpenHands/extensions

Add `integrations/catalog/employed.json` (validates against `catalog.schema.json`):

```json
{
  "id": "employed",
  "name": "Employed by Guaq AI",
  "description": "Search live jobs verified on real employer ATS boards, with employer hiring profiles.",
  "categories": ["Jobs", "Research"],
  "appUrl": "https://jobs.guaqai.me",
  "docsUrl": "https://jobs.guaqai.me/docs/mcp",
  "notes": "Hosted MCP server. OAuth with dynamic client registration is handled by the server in the browser; read-only tools.",
  "connectionOptions": [
    { "id": "oauth", "provider": "mcp", "transport": { "kind": "shttp", "url": "https://jobs.guaqai.me/mcp" }, "auth": { "strategy": "oauth2", "oauth": { "clientAuthentication": "none" } } }
  ],
  "iconBg": "#CCFF33",
  "iconColor": "#14110F",
  "keywords": ["jobs", "hiring", "careers", "ats", "internships"],
  "installHint": "Sign in to Employed in the browser when prompted. A free account is enough."
}
```

Optionally also add `skills/employed-jobs/` (copy of `plugins/skills/employed-jobs`).

### Cline: issue on cline/mcp-marketplace

Title `[Server Submission]: Employed by Guaq AI`. Repo URL `https://github.com/Guaq-AI/employed-plugins`; logo `assets/logo-400.png` (400x400); additional info: remote Streamable HTTP server with OAuth, no local install, see `llms-install.md`.

## OpenClaw (ClawHub) commands, run by a human with a ClawHub login

```bash
clawhub login
for s in employed-jobs job-search-from-resume employer-research hiring-market-brief application-tracker; do
  clawhub skill publish ./plugins/skills/$s --slug $s --name "$s" --categories research,productivity --topics "jobs,hiring,careers"
done
```

Add `metadata.openclaw.requires` only if a skill starts needing environment variables (none do; the MCP server carries auth).

## User-side steps nobody else can do

Paid claude.ai plan for the Claude portal; verified OpenAI developer identity and a reviewer test account; Partner Center account for the Microsoft store; MiniMax contact; Feishu account for MiniMax status checks; screenshots and demo video; GitHub topic `dsh-plugin` on the public repo (set during repo creation); npm publish of `employed-mcp@1.0.4`; hosting the registry key at `/.well-known/mcp-registry-auth`.
