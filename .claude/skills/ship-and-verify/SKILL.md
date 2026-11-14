---
name: ship-and-verify
description: Use before pushing to main, after a CI failure, or when a test passes locally but fails in CI. Covers the CI-equivalent test run, state isolation between E2E tests, the local dev_admin profile trap, and verifying production after deploy. CI runs on push/PR (path-filtered, Actions-minutes budget); a push to main touching scraper/ deploys once green.
---

# Ship and verify

A push to `main` that touches deployable paths (`scraper/` except Markdown, `deploy.ps1`,
`scripts/deploy_manual.sh`, `scripts/secret_scan.sh`, the workflow) runs every suite and deploys
once green. Pull requests run only the unit tests (the secret scan is their first step).
Docs/ops-only changes start no hosted CI; `secret-scan.yml` scans them on the edge runner. CI was
dispatch-only from 2026-10-14 to 2026-11-05 after the Actions quota ran out (see
docs/deployment/deploy-and-ci.md, "Actions minutes budget"). To test a branch with every suite,
label its PR `full-ci` or dispatch it on the branch (the deploy job only runs for `main`):

```bash
gh workflow run scraper-ci.yml --ref <branch>
```

To deploy, merge: the push to `main` deploys. If the quota is exhausted again, dispatch fails
too: run the suites locally and `scripts/deploy_manual.sh` with HEAD at `origin/main`. `gh` is authenticated on the edge node
(`ssh buddywhitman@192.168.1.200 gh ...`), not necessarily on the laptop. Read this before you
ship.

## 1. Run what CI runs, not what the docs list

`CLAUDE.md`'s command block is a summary. The source of truth is
`.github/workflows/scraper-ci.yml`. Run its exact steps, in order:

```bash
cd scraper
python -m unittest <every module in the "fast" line of the workflow>
python tests/test_<each standalone Playwright file in the UI step, in order>
```

Order matters. Some E2E files change shared state (see step 2).

Pull requests no longer run the integration or browser suites in CI (GitHub Actions minutes,
2026-10-13): only the unit tests, whose first step is the secret scan. Both suites still run on the push to
`main` and gate the deploy, so a failure there blocks production but leaves `main` red. Run
them locally before merging anything that touches the server or the UI
(`python tests/run_integration_tests.py`, `python tests/run_browser_e2e.py`), or label the PR
`full-ci` to run them in CI. Batch related work into one PR: every PR and every push to `main`
costs a CI run.

## 2. Respect E2E state isolation

All dev-bypass tests act as the same `dev_admin` user, in the same database.

- `test_resume_reimport_confirmation_e2e.py` walks onboarding and saves preferences,
  which empties the feed for any test after it. Keep feed-dependent tests (for example
  `test_routing_e2e`) ahead of it in the step.
- A new E2E that writes user state must go after the feed-dependent tests, or reset the
  user's preferences when it finishes.

## 3. A local failure that CI does not share is usually your local data

If feed-dependent tests fail locally with "0 cards", check the dev_admin profile before
you touch code:

```sql
SELECT categories, cities, eligibility_routes, exp_min, exp_max
FROM user_preferences up JOIN users u ON u.id = up.user_id
WHERE u.clerk_id = 'dev_admin';
```

A narrow profile (for example one category and one city) explains 0 results. To test,
widen it temporarily (`eligibility_routes = ['authorized']`, empty `cities` and
`categories`, null experience). Put the original values back afterwards and say so in the
commit or report.

Also check that Postgres is running: `Get-Service postgresql-x64-18`.

## 4. Watch the run, don't push over it

A push cancels the run in progress. Wait for the current run's conclusion before you push
again. Track with:

```bash
gh run list --limit 1 --json status,conclusion,displayTitle
gh run view <id> --log-failed | grep -iE "error|FAIL|Traceback"
```

## 5. Verify production after deploy

Headers and config, read-only (Windows needs `--ssl-no-revoke`):

```bash
curl --ssl-no-revoke -sI https://jobs.guaqai.me/feed | grep -iE "strict-transport|content-security|permissions-policy|x-frame"
curl --ssl-no-revoke -s https://jobs.guaqai.me/api/pricing | python -c "import json,sys;print(json.load(sys.stdin)['configured'])"
```

Then the Lighthouse check, and compare with the scores in `docs/handoff.md`.

## 6. Publishing the npm package

Publishing happens from a GitHub Release tagged `employed-mcp-v<version>`, not from a push.
Bump `scraper/npm/employed-mcp/package.json`, tag, release, then watch the
`npm-publish-employed-mcp` run. If it fails with `EOTP`, the `NPM_TOKEN` secret is the
wrong token type: it must be an Automation token. Set it through stdin, never as an
argument:

```bash
printf '%s' "$TOKEN" | gh secret set NPM_TOKEN
```

Verify the release with `npm view employed-mcp version --registry https://registry.npmjs.org/`.
