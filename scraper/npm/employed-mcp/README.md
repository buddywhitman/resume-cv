# employed-mcp

An MCP server and CLI for [Employed by Guaq AI](https://jobs.guaqai.me) — every role
we've verified live on a real employer ATS, queryable by an LLM (MCP) or from a shell
(CLI). Full API reference: <https://jobs.guaqai.me/docs>.

This package is a **thin Node launcher**, nothing more — full functionality, nothing
held back for not being written in JavaScript. The actual client
(`guaq_client.py`/`guaq_cli.py`/`guaq_mcp.py`) is the same code the API docs let you
`curl` directly; every filter, subcommand and MCP tool it exposes works identically
either way. `npx employed-mcp` / `npx employed` exist purely so you don't have to find
and download those files yourself — under the hood they still just run Python.
**A Python 3.8+ interpreter on `PATH` (`python3`, or `python`/`py` on Windows) is
required** — this package cannot supply one, and that's the only thing "one-click"
doesn't cover: if Python isn't already on the machine, that's a second install, not
zero.

## Get an API key

Sign in at <https://jobs.guaqai.me/profile> and generate a key (`guaq_sk_...`).

## MCP server

```bash
# Try it directly — this is the whole install step
GUAQ_API_KEY=guaq_sk_... npx -y employed-mcp

# Claude Code
claude mcp add employed --env GUAQ_API_KEY=guaq_sk_... -- npx -y employed-mcp
```

Claude Desktop (`claude_desktop_config.json` — macOS:
`~/Library/Application Support/Claude/claude_desktop_config.json`, Windows:
`%APPDATA%/Claude/claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "employed": {
      "command": "npx",
      "args": ["-y", "employed-mcp"],
      "env": { "GUAQ_API_KEY": "guaq_sk_..." }
    }
  }
}
```

Restart the host after editing its config.

## CLI

```bash
export GUAQ_API_KEY=guaq_sk_...
npx -y employed jobs --domain tech --location-scope india --limit 10
npx -y employed count --company "Jane Street" --role-type new_grad
npx -y employed export jobs.parquet --format parquet --domain finance
npx -y employed signals india
npx -y employed company "Optiver"
```

Install it once instead of re-fetching every time with `npm install -g employed-mcp`,
then just run `employed-mcp` / `employed` directly.

## What this package actually ships

```
bin/mcp.js   bin/cli.js   bin/_run.js   — the Node launcher (finds python3, execs it)
py/guaq_client.py   py/guaq_cli.py   py/guaq_mcp.py   — synced from the canonical
                                                          source at publish time
```

The `py/` files are regenerated from `scraper/guaq_*.py` in the
[resume-cv](https://github.com/buddywhitman/resume-cv) monorepo on every `npm pack`/
`npm publish` (see `scripts/sync-python.js`) — this package is never hand-edited to add
functionality; edit the source there instead. See
[PUBLISHING.md](PUBLISHING.md) for the release process.

## No Python found?

Install Python 3.8+ from <https://python.org> and make sure `python3` (or `python` on
Windows) resolves on `PATH`, then try again. This package intentionally does not bundle
or auto-install an interpreter.

## Support

Email <support@guaqai.me>, or raise a ticket from **Profile → Support** at
<https://jobs.guaqai.me> once signed in.
