> Part of scraper/ architecture. Index: [CLAUDE.md](../../CLAUDE.md).

# Beta: the channel every change reaches first

Production is deployed rarely and on purpose. Everything else ships to **beta** first, a second copy of the
app on the same edge node, where it can be used and checked with no risk to real accounts.

```mermaid
flowchart LR
  F["feature branch"] -->|PR, unit tests| B["beta branch"]
  B -->|push: unit + integration + browser suites| BD["deploy-beta: container job-scraper-beta, :8051"]
  BD --> BU["https://jobs-beta.guaqai.me"]
  BU -->|"reviewed; weekly promote-beta.yml PR (beta -> main)"| M["main"]
  M -->|"same suites, then deploy"| P["production :8050"]
```

| | production | beta |
|---|---|---|
| branch | `main` | `beta` |
| container / port | `job-scraper-dashboard` / 8050 | `job-scraper-beta` / 8051 |
| code on disk | `~/guaq-ai/employed/scraper` | `~/guaq-ai/beta/scraper` (own copy; `scraper.prev` kept) |
| database | `job_alerts` | `job_alerts_beta` |
| URL | jobs.guaqai.me | jobs-beta.guaqai.me |
| indexed | yes | never: `X-Robots-Tag: noindex`, `robots.txt` disallow-all, a BETA badge on every page |
| keys | live | none passed in: no Dodo/Resend/Telegram/Clerk secret/R2. `DODO_ENVIRONMENT=test_mode` |
| scraper | cron, 8-hourly | none; it reads the clone |

## What is in beta's database

`scripts/beta/refresh_clone.sh` copies an **allowlist** of public tables (`jobs`, `job_descriptions`,
`job_liveness`, `target_health`, `target_repairs`, `source_windows`, `company_daily`, `company_entities`,
`panel_coverage`, `intel_news_cache`, `skill_candidates`, `schema_meta`) and creates every other table
from the schema **with no rows**. Accounts, resumes, preferences, applications, subscriptions, referrals,
API keys, email logs, support tickets and risk logs are never copied, and a table added later is private
by default. `tests/test_beta_channel.py` fails if a private table is added to the allowlist.

Beta has no scraper, so its index is the clone at the last refresh. Refresh it with the **Beta data**
workflow (weekly, or by hand) when a change needs fresher rows.

## Signing in on beta

Beta does not use production's Clerk secret. Two ways in:
- **Dev identity** (default): `?e2e_bypass=1`, the same door the Playwright suites use. Safe only because
  beta holds no personal data and no live keys. Never copy `ENABLE_DEV_BYPASS=true` to production.
- **Real sign-in**: create a Clerk *development* instance, put its `CLERK_PUBLISHABLE_KEY`,
  `CLERK_FRONTEND_API` and `CLERK_SECRET_KEY` in `~/guaq-ai/beta/env/overrides.env`, add
  `jobs-beta.guaqai.me` as an allowed origin, then re-run `scripts/beta/make_env.sh --force`.
  Test-mode Dodo keys go in the same file.

## Demo links

A demo link opens the B2B workspaces on beta without a sign-in (`scraper/demo_links.py`). It is read-only: nothing
can be saved, exported, shared or created, and the seat behind it is a viewer. It works only where
`APP_CHANNEL=beta`, expires (30 days by default, 90 at most), and only the token's hash is stored. A link opens
every workspace, or one of `university`, `government`, `private_markets`, `public_markets` with its own start view and settings:

```bash
docker exec job-scraper-beta python scripts/maintenance/demo_link.py --label "Example University" \
    --audience university --start "#intel/edu_home?f.region=country:my"
```

Links survive the nightly beta database rebuild (`scripts/beta/refresh_clone.sh` carries the table over). The
employers workspace needs a connected hiring system, so no link opens it; `/employers` has its own preview.

## One-time setup (needs the owner)

1. Cloudflare tunnel / DNS: route `jobs-beta.guaqai.me` to `http://localhost:8051` on the edge node.
   Put **Cloudflare Access** (email allow-list) in front of it: beta is a preview, not a product.
2. Create the branch once: `git push origin main:refs/heads/beta`. Set `beta` as a protected branch
   that requires the unit tests.
3. The first push to `beta` creates `~/guaq-ai/beta/`, the env file and the cloned database by itself.

## Working with it

- Open feature PRs **against `beta`**. A PR runs the unit tests (about 1 hosted minute); a merge runs the
  full suites and deploys beta (about 10 hosted minutes; the deploy itself runs free on the edge node).
- **Auto-merge.** The `Beta` ruleset requires one check, `ci-gate` (`.github/workflows/pr-gate.yml`). It runs on every
  PR: when the PR touches a path Scraper CI watches it waits for `unit-tests` (and the heavy suites when the
  `full-ci` label runs them) and fails if any failed; otherwise it passes at once. A required check is what lets
  GitHub arm auto-merge: with none, every PR counts as mergeable the moment it opens and GitHub refuses with
  "Pull request is in unstable status". Arm it with `gh api -X PUT repos/<owner>/<repo>/pulls/<n>/ccr/auto_merge
  -f merge_method=squash` (or the PR page's button). Do not require `unit-tests` directly: Scraper CI is
  path-filtered, so a docs-only PR would never get that check and would wait forever.
- Check the change on beta. Then merge the **Promote beta to main** PR (opened every Monday, or run the
  workflow by hand). That merge is the only thing that deploys production.
- An urgent production fix: branch from `main`, PR into `main`, then merge `main` back into `beta`.
- Roll beta back: `mv ~/guaq-ai/beta/scraper ~/guaq-ai/beta/scraper.bad && mv ~/guaq-ai/beta/scraper.prev
  ~/guaq-ai/beta/scraper && docker restart job-scraper-beta`.

## Actions minutes

Beta adds one full-suite run per merge to `beta`. Production's push after a promotion does not repeat it: the
release commit names the beta head that passed (`Tested-Beta-Sha:`), so main only deploys ([releasing.md](../releasing.md)).
Batch related work into one PR to `beta` and promote weekly. Titles of PRs into `beta` are Conventional Commits,
because they decide the next version and the release notes.
