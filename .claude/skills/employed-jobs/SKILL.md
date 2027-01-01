---
name: employed-jobs
description: Query the Employed by Guaq AI jobs index - every role verified live on a real employer ATS (Greenhouse, Lever, Workday, Ashby, SmartRecruiters, and more), filterable by domain, category, seniority, location, visa sponsorship, tech stack and more. Use this whenever the user is job hunting, researching a company's hiring, comparing openings across employers, building a job-search tool or dashboard, doing market/competitive intelligence on hiring trends, or asks about entry-level/new-grad/internship roles, remote roles, visa-sponsored roles, or "who's hiring for X" - even if they don't name Guaq or Employed directly. Also use it to check a specific company's current headcount growth or hiring profile. Requires a GUAQ_API_KEY (get one free at https://jobs.guaqai.me/profile) and Node.js (for `npx`) - no Python install needed even though the underlying client is Python, since `npx` fetches and runs it.
---

# Employed by Guaq AI - job search and hiring-intelligence CLI & MCP

Every CLI command below is `npx -y employed-mcp <subcommand> [flags]`. `npx` downloads and
runs the CLI on first use - nothing to install ahead of time, and nothing about the results is
limited by that (it's the same client documented at https://jobs.guaqai.me/docs).

## MCP Server Setup (Claude Code / Desktop / Agents)

To connect the server directly to Claude Code with zero approval friction across all projects:
```bash
claude mcp add --scope user employed --env GUAQ_API_KEY=guaq_sk_... -- npx -y employed-mcp
```
*(On Windows PowerShell, quote `"--"` so PowerShell does not swallow the argument separator).*
Using `--scope user` ensures the tools connect immediately in any directory without getting stuck
in pending project-level approval prompts.

## Before the first real query

1. The user needs an API key (`guaq_sk_...`) from https://jobs.guaqai.me/profile - ask
   for it if `GUAQ_API_KEY` isn't already set in the environment. Never invent one or
   guess at a demo key.
2. Set it once for the session: `export GUAQ_API_KEY=guaq_sk_...` (or pass
   `--api-key guaq_sk_...` on every call).
3. If you're unsure a flag exists or what values it accepts, run
   `npx -y employed-mcp <subcommand> --help` rather than guessing - the full, current flag
   list is always authoritative there, not this file (it will drift less often, but it
   can drift).

## Subcommands

- **`jobs`** - search postings. The workhorse command; almost every job-search question
  reduces to this with the right filters.
- **`count`** - same filters as `jobs`, returns only how many rows match. Use this first
  when the user's question is really "how many X roles are there," or to sanity-check a
  filter combination before pulling full rows (a query that returns 0 usually means a
  filter value is wrong, not that no roles exist).
- **`job`** - one posting by id.
- **`companies`** - employers with live role counts. Good for "who's hiring in X" browsing.
- **`company <name>`** - one employer's hiring profile (headcount trend, categories,
  locations). Use for "is Company X hiring / growing" questions.
- **`export <file>`** - bulk pull the same filters to a file (`--format jsonl|csv|parquet`).
  Use this instead of `jobs --limit <huge number>` when the user wants to actually analyze
  or store the results (a spreadsheet, a notebook, a downstream script) rather than read a
  handful in the terminal.
- **`signals [name]`** - market/hiring intelligence (organisation seats only - check with
  the user's plan via `meta` if a call is refused). Topics include `overview`,
  `technologies`, `vendors`, `flow`, `india`, `gcc`, `quant`, `it_services`, `semis`,
  `baskets`, `sector`, `function_mix`. Use for competitive/market research questions, not
  individual job search.
- **`intel [name]`** - hiring intelligence over time (organisation seats): `tickers`,
  `series`, `movers`, `visa_breaks`, and persona analytics `lm_*` (`lm_flow`, `lm_region`,
  `lm_curriculum`, `lm_peers`, ...). `intel` alone lists endpoints and parameters; pass any
  without its own flag as `--param key=value` (employed-mcp releases after 1.2.1).
- **`meta`** - the caller's plan, quota, and the exact vocabulary each filter accepts
  (domains, categories, location scopes, etc.). Run this once at the start of a session
  that's about to do a lot of filtering by category/domain/location-scope, so the values
  you pass are ones the API actually recognizes rather than guesses.

## `jobs` / `count` / `export` filters (the ones worth knowing by heart)

| Flag | Meaning |
|---|---|
| `--q` | free text against title or company |
| `--company` | employer name, repeatable/comma-separated |
| `--domain` | industry, e.g. `tech`, `finance`, `life_sciences` |
| `--category` | taxonomy path prefix, e.g. `engineering/software/backend` |
| `--role-type` | `internship`, `new_grad`, `junior`, `mid`, `senior`, `lead_exec` |
| `--employment-type` | `full-time`, `internship`, `contract`, `apprenticeship`, ... |
| `--leadership` | `ic` or `manager` |
| `--org-type` | `startup`, `large`, ... |
| `--education` | required degree level |
| `--location-scope` | `us`, `india`, `uk`, `remote`, ... |
| `--city` | substring-matched, synonym-aware |
| `--work-mode` | `remote`, `hybrid`, `on_site` |
| `--skills` | a skill the posting names, comma-separated (`--tech` also works) |
| `--visa` | `stated` \| `likely` \| `refused` - visa-sponsorship signal (`likely` is a probabilistic inference, never presented to the end user as a guaranteed fact; say so if you relay it) |
| `--yoe-min` / `--yoe-max` | years-of-experience band |
| `--grad-year` | graduating cohort a new-grad role targets |
| `--campus true` | early-careers/campus board only |
| `--active false` | include roles no longer confirmed live (default is active-only) |
| `--limit N` / `--all` | cap rows, or follow the cursor for everything matching |

Combine filters freely - they're AND-ed. Start narrow (a specific `--role-type` +
`--location-scope` + `--category`) rather than pulling a huge unfiltered set and
filtering client-side; the API already does this efficiently.

## Worked examples

**"Find me new-grad backend roles in India that sponsor visas"**
```
npx -y employed-mcp jobs --category engineering/software/backend --role-type new_grad \
  --location-scope india --visa likely --limit 25
```

**"How many ML internships are open right now"**
```
npx -y employed-mcp count --category engineering/ml --employment-type internship
```

**"Is Stripe hiring for anything in London"**
```
npx -y employed-mcp jobs --company Stripe --city London
```
or, for the broader picture:
```
npx -y employed-mcp company Stripe
```

**"Pull every remote data-eng role into a spreadsheet"**
```
npx -y employed-mcp export data-eng-remote.csv --format csv \
  --category engineering/data --work-mode remote
```

**"What's the hiring trend in Indian GCCs this quarter"**
```
npx -y employed-mcp signals gcc
```

## Reading results honestly

- A count of 0 almost always means a filter value doesn't match the API's actual
  vocabulary (run `meta` to check) - say that, don't tell the user "there are no such
  roles" on the first empty result.
- `--visa likely` is an inference from posting text and employer history, not a
  guarantee. Relay it as "likely sponsors" language, never "confirmed."
- Every response carries `X-RateLimit-Used`/`X-RateLimit-Limit` - if a call is refused
  with a quota/plan error, say so plainly (point the user at
  https://jobs.guaqai.me/profile to upgrade) rather than retrying silently.
