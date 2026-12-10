# Releasing

Production changes only by promotion: feature PRs merge into `beta`, and `main` takes a **release**
(`release/next` -> `main`). Every release has a version, notes the app shows, and a GitHub Release.

```
feature PR -> beta (full CI, beta site) -> release/next PR -> main (deploy only) -> tag vX.Y.Z + GitHub Release
```

## Versioning (SemVer, decided by the PR titles)

Titles of PRs squash-merged into `beta` are Conventional Commits: `feat(map): ...`, `fix(feed): ...`,
`perf:`, `docs:`, `chore:`, `ci:`, `test:`, `refactor:`. The release bump is the highest of:

| In the release | Bump |
|---|---|
| `feat!:` / `fix!:` or `BREAKING CHANGE` in a title | major |
| any `feat` | minor |
| anything else | patch |

A title that is not conventional counts as an *Improvement*, never a feature or a bug fix by guess.

## What runs

- `promote-beta.yml` (Mondays, or by hand): builds `release/next` = beta + main + one release commit,
  drafts the body, opens or refreshes the release PR. Never merges.
- `release-notes.yml`: when the PR body is edited, folds it into `scraper/data/changelog.json` and
  `CHANGELOG.md` on `release/next`. A body that does not parse fails the check with the reason.
- `release.yml`: after the merge, tags `vX.Y.Z` and publishes the GitHub Release (the CHANGELOG section).
- `scraper-ci.yml` on the push to main: the release commit's `Tested-Beta-Sha:` trailer names the beta
  head that already passed unit, integration and browser suites and deployed to the beta site, so
  production only deploys (`scripts/ci_already_tested.sh`). Files main carried that beta did not
  (blog publisher, hotfixes) still run the unit tests. The release PR itself runs no CI.

## The PR body

Written to `.claude/skills/release-notes/SKILL.md`. Shape: `# Employed vX.Y.Z — headline`, a two-sentence
summary, `## Features` first, `## Bug fixes` second, optional `## Improvements`, then `## Under the hood`
(kept in CHANGELOG.md, not shown in the app). The automatic draft starts with `<!-- draft:auto -->`; edit
the body, delete that line, and your text is kept.

## What users see

The sparkle button next to the settings gear (and in the hamburger menu) opens the changelog: one scrollable
row per release, each opening its features and bug fixes. It reads `/api/changelog`, which serves
`scraper/data/changelog.json`. A dot shows until the newest version has been opened.

## Hotfix

Fix on a branch off `main`, PR into `main` (unit tests run), then merge `main` into `beta`. Give the PR a
`fix:` title and write its release notes in the PR body the same way.

## RELEASE_PAT

The default `GITHUB_TOKEN` cannot push a branch that changes `.github/workflows/*` (GitHub refuses it without the
`workflows` permission), so a release that carries a workflow change fails at the `release/next` push. Add a
repository secret `RELEASE_PAT`: a fine-grained token for this repository with Contents, Pull requests and
Workflows read/write. `promote-beta.yml` uses it when present and falls back to the default token otherwise.
