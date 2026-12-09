# Distributing the `employed-jobs` and `hiring-intelligence` skills

This is a [Claude Agent Skill](https://docs.claude.com/en/docs/agents/skills) - a
`SKILL.md` plus (optionally) bundled scripts/references. Unlike the npm package next
door (`scraper/npm/employed-mcp/`), a skill isn't published to a package registry; the
common tools that install skills (`npx skills`, `npx agent-skills-cli`) pull the
`SKILL.md` directly out of a public GitHub repo path. Since this repo is already public,
**the skill is installable the moment this directory is on `main` - there is no separate
publish step**, unlike the npm package.

## Installing it (what a user runs)

```bash
# Claude Code / Claude.ai (via npx skills)
npx skills add buddywhitman/resume-cv --skill employed-jobs
npx skills add buddywhitman/resume-cv --skill hiring-intelligence   # B2B, organisation accounts

# Codex
npx agent-skills-cli add buddywhitman/resume-cv --agent codex --skill employed-jobs

# Claude Code (via native Plugin Marketplace)
/plugin marketplace add buddywhitman/resume-cv
/plugin install employed@employed-marketplace

# Antigravity (AGY)
# Automatically discovered in .agents/plugins/employed/
```

Both `npx skills` commands fetch `skills/employed-jobs/SKILL.md` directly from the repository
root into the local agent's skills directory (`.claude/skills/employed-jobs/` for Claude Code).
No npm registry account, no version bump, no CI - editing `SKILL.md` on `main` is the
entire update mechanism; the next `npx skills add` picks up the new copy.

## Claude Code Plugin & Marketplace

This repo defines both:
- `plugins/.claude-plugin/plugin.json`: Claude Code plugin manifest (remote MCP server, six skills, agents, commands). `plugins/` is the single source for all marketplaces, see `docs/plugins.md`.
- `.claude-plugin/marketplace.json`: Plugin marketplace catalog.

Users can add this repo as a marketplace in Claude Code:
```
/plugin marketplace add buddywhitman/resume-cv
/plugin install employed@employed-marketplace
```
Or test locally with:
```
claude --plugin-dir ./plugins
```

## Where each copy comes from

`plugins/skills/<name>/` is the source; `python plugins/scripts/build.py write` mirrors
`employed-jobs` and `hiring-intelligence` into `skills/`, `scraper/skills/`, `.codex/skills/` and
`.agents/plugins/employed/skills/` (never edit those copies; `references/cli.md` of
`employed-jobs` is the one hand-kept file there) and repacks `employed-jobs.skill`.

## Keeping it in sync with the CLI

`SKILL.md`'s command reference is a hand-written cheat-sheet, not generated from the
CLI's own `--help` output - if `scraper/guaq_cli.py`'s flags change, update this file's
tables by hand (and re-run `npx -y employed-mcp <subcommand> --help` yourself to confirm
before editing, rather than trusting memory). There is deliberately no automated sync
here: unlike `scraper/npm/employed-mcp/`'s `py/` (a byte-for-byte copy of the real
client, safe to regenerate blindly), this file's prose has to stay accurate to what the
API can actually do, which a script can't verify for you.
