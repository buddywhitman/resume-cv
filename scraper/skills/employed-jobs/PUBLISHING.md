# Distributing the `employed-jobs` skill

This is a [Claude Agent Skill](https://docs.claude.com/en/docs/agents/skills) — a
`SKILL.md` plus (optionally) bundled scripts/references. Unlike the npm package next
door (`scraper/npm/employed-mcp/`), a skill isn't published to a package registry; the
common tools that install skills (`npx skills`, `npx agent-skills-cli`) pull the
`SKILL.md` directly out of a public GitHub repo path. Since this repo is already public,
**the skill is installable the moment this directory is on `main` — there is no separate
publish step**, unlike the npm package.

## Installing it (what a user runs)

```bash
# Claude Code / Claude.ai
npx skills add buddywhitman/resume-cv --skill employed-jobs

# Codex
npx agent-skills-cli add buddywhitman/resume-cv --agent codex --skill employed-jobs
```

Both fetch `scraper/skills/employed-jobs/SKILL.md` from the default branch into the
local agent's skills directory (`.claude/skills/employed-jobs/` for Claude Code). No
npm registry account, no version bump, no CI — editing `SKILL.md` on `main` is the
entire update mechanism; the next `npx skills add` (or `npx skills update`, where
supported) picks up the new copy.

## The packaged `.skill` file

`employed-jobs.skill` (a zip, built with the Anthropic `skill-creator` tool's
`package_skill.py`) sits alongside `SKILL.md` in this directory, for anyone who wants a
single downloadable artifact instead of a `git`-based install — e.g. Claude.ai's UI,
which accepts a `.skill` upload directly. Rebuild it after editing `SKILL.md`:

```bash
python -m scripts.package_skill scraper/skills/employed-jobs scraper/skills
# (run from wherever your skill-creator tool is installed; see its own docs)
```

## Getting it into a curated marketplace

Claude Code and Codex both also support **plugin marketplaces** — a curated,
maintainer-reviewed listing installed with `/plugin marketplace add <marketplace>` then
`/plugin install <skill>@<marketplace>`, rather than a raw GitHub path. That's a
separate, manual submission process to each marketplace maintainer (there is no
automated CI step for it, and no single canonical registry as of this writing) — if you
want this skill listed there, look up the specific marketplace's own submission docs and
open a PR/request against it, pointing at this directory. Not done as part of this
change; the GitHub-path install above works today without needing anyone's approval.

## Keeping it in sync with the CLI

`SKILL.md`'s command reference is a hand-written cheat-sheet, not generated from the
CLI's own `--help` output — if `scraper/guaq_cli.py`'s flags change, update this file's
tables by hand (and re-run `npx -y employed-mcp <subcommand> --help` yourself to confirm
before editing, rather than trusting memory). There is deliberately no automated sync
here: unlike `scraper/npm/employed-mcp/`'s `py/` (a byte-for-byte copy of the real
client, safe to regenerate blindly), this file's prose has to stay accurate to what the
API can actually do, which a script can't verify for you.
