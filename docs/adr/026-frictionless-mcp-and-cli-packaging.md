---
type: note
title: "026 frictionless mcp and cli packaging"
---

# ADR 026 - Frictionless MCP and CLI packaging

Status: accepted
Date: 2026-10-08

## Context

When users and autonomous coding agents attempt to install and configure `employed-mcp`
in Claude Code, Claude Desktop, and CLI workflows, several subtle friction points caused
the setup to fail or hang:

1. **npm binary collision**: Documentation in `SKILL.md`, `README.md`, and `DOCS_HTML`
   instructed users to run `npx -y employed <subcommand>`. However, npm package resolution
   looks up the package named `employed` in the public npm registry (an unrelated package),
   resulting in `npm error could not determine executable to run`. The published package is
   `employed-mcp`.

2. **Hanging CLI invocations**: When users ran `npx -y employed-mcp --help` or subcommands
   like `npx -y employed-mcp jobs`, `bin/mcp.js` unconditionally launched `guaq_mcp.py`.
   Because `guaq_mcp.py` read stdio JSON-RPC without evaluating CLI flags, the command hung
   indefinitely waiting for JSON-RPC input from stdin.

3. **Claude Code project approval roadblocks**: In Claude Code, hand-crafted `.mcp.json`
   files or running `claude mcp add` without `--scope user` creates project-scoped server
   definitions. Project-scoped servers require interactive prompt confirmation upon session
   launch within that specific directory. If Claude Code is started in a parent or different
   directory, or if interactive prompts are suppressed/missed, the server remains stuck in
   an unapproved pending state (`⏸ Pending approval`).

4. **Monorepo development fallback**: In development checkouts or worktrees prior to running
   `sync-python.js` or `npm pack`, `bin/_run.js` aborted if `py/` did not exist.

5. **JSON-RPC stdin hang on help requests**: Running `python scraper/guaq_mcp.py --help`
   blocked on stdin rather than outputting usage and exiting.

## Decisions

### 1. Unified Dispatch in `bin/mcp.js`
`bin/mcp.js` now inspects `process.argv.slice(2)`:
- If subcommands (`jobs`, `count`, `job`, `companies`, `company`, `export`, `signals`, `meta`),
  help flags (`--help`, `-h`), or CLI parameters are present, execution delegates to `guaq_cli.py`.
- If no arguments are provided or standard JSON-RPC invocation is used, execution delegates to
  `guaq_mcp.py`.
This enables both `npx -y employed-mcp` (MCP server) and `npx -y employed-mcp jobs ...` (CLI)
to work seamlessly out of the box.

### 2. Standardize Documentation on `employed-mcp`
All examples across `SKILL.md`, `employed-jobs.skill`, `README.md`, and `DOCS_HTML`
(in `scraper/dashboard.py`) now use `npx -y employed-mcp <subcommand>`.

### 3. Recommend `--scope user` for Claude Code MCP Installation
Documentation explicitly guides users and agents to install via:
```bash
claude mcp add --scope user employed --env GUAQ_API_KEY=guaq_sk_... -- npx -y employed-mcp
```
*(With explicit notes for Windows PowerShell to quote `"--"` so PowerShell does not swallow the argument separator).*
User-scoped configuration writes directly to `~/.claude.json`, making tools available in
all directories with zero interactive approval prompts. Troubleshooting notes were added
for handling existing unapproved project-level entries via `claude mcp reset-project-choices`.

### 4. Monorepo Fallback in `_run.js`
`bin/_run.js` checks for bundled scripts in `../py/` first, and if absent, falls back to
resolving them directly from the monorepo root `scraper/`.

### 5. Add `-h`/`--help` Exit to `guaq_mcp.py`
`guaq_mcp.py` checks for `-h`, `--help`, or `help` before invoking `serve()`, printing usage
and exiting with status 0.

## Consequences

- Direct `npx -y employed-mcp <cmd>` calls work immediately without package collisions.
- Claude Code users can install the server with a single command without approval prompt traps.
- Both MCP stdio protocol compatibility and CLI functionality are preserved with zero breaking changes.
