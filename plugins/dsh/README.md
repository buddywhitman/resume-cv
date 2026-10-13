# Employed by Guaq AI for DeepSeek Harness

Live job search for [DeepSeek Harness](https://dsh-plugin.org) (dsh): search roles verified on about 5,000 employer applicant-tracking boards, open an employer's hiring profile, and brief a hiring market, from inside a dsh session.

This bundle mounts two things:

- the Employed skills (`skills/`), as an isolated skill provider;
- the remote Employed MCP server, `https://jobs.guaqai.me/mcp`, over Streamable HTTP.

## Install

```bash
dsh plugin --profile web add github:Guaq-AI/employed-dsh
```

Then, inside a session, store your API key (create one at <https://jobs.guaqai.me/profile>):

```text
/employed-login <api-key>
```

dsh's MCP client has no OAuth flow, so this bundle signs in with an API key kept in dsh's credential store. The key is never written to this package or to the session log, and it is sent only to `https://jobs.guaqai.me/mcp`.

## Other agents

Claude Code, Codex, Copilot CLI, Cursor, Gemini CLI and the rest install from [Guaq-AI/employed-plugins](https://github.com/Guaq-AI/employed-plugins), which signs in with OAuth instead of an API key.

## About this repository

Generated from `plugins/` in the Employed source tree by `scripts/sync_public_repo.py`; edit there, not here. MIT licensed, see [LICENSE](LICENSE). Report security issues to support@guaqai.me.
