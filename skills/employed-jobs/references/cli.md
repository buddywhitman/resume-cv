---
type: note
title: "cli"
---

# Command-line fallback

When the MCP server is not connected, the same index is reachable with the open `employed-mcp` package (Node.js 16+ and Python 3.8+ on PATH). The version is pinned on purpose.

```bash
export GUAQ_API_KEY=...   # create one at https://jobs.guaqai.me/profile
npx -y employed-mcp@1.3.0 jobs --role-type new_grad --location-scope india --limit 25
npx -y employed-mcp@1.3.0 count --employment-type internship --category engineering/ml
npx -y employed-mcp@1.3.0 company Stripe
npx -y employed-mcp@1.3.0 meta
npx -y employed-mcp@1.3.0 intel                                   # organisation keys: endpoints this key may call
npx -y employed-mcp@1.3.0 intel lm_flow --param city=bengaluru --param forecast=8
```

Subcommands: `jobs`, `count`, `job`, `companies`, `company <name>`, `export <file>`, `signals [name]`, `intel [name]` (organisation seats; extra query parameters as `--param key=value`), `meta`. Flags mirror the filters in `filters.md` with dashes (`--role-type`, `--location-scope`, `--work-mode`, `--yoe-min`). Run `npx -y employed-mcp@1.3.0 <subcommand> --help` for the authoritative list. The audience-specific hiring-intelligence endpoints added after 1.3.0 (programme, unit, resolve and portfolio views) need the release that follows it; until then use the MCP tool or `GET /v1/intel/<name>`. Vocabulary and workflows for `intel`: the `hiring-intelligence` skill.

Never print the API key, never commit it, and never ask the user to paste it into a chat message when an environment variable will do.
