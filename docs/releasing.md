---
type: note
title: "releasing"
---

# Releasing

Production changes only by promotion: feature PRs merge into `beta`, and `main` takes a **release**
(`release/next` -> `main`). Every release has a version, notes the app shows, and a GitHub Release.

```
feature PR -> beta (full CI, beta site) -> release/next PR -> main (deploy only) -> tag vX.Y.Z + GitHub Release
```

## Versioning (patch releases only)

Owner standing order, 2026-12-13: **every release is the next patch** (v1.8.0, v1.8.1, v1.8.2, ...). Work
accumulates on `beta` and ships in infrequent releases; we are a long way from v2 (v2 is "all
currently open issues closed"). A minor or a major is never automatic.

Titles of PRs squash-merged into `beta` are still Conventional Commits (`feat(map): ...`, `fix(feed): ...`,
`perf:`, `docs:`, `chore:`, `ci:`, `test:`, `refactor:`): they decide the notes' sections, not the number. A `!`
or `BREAKING CHANGE` is called out as a **Breaking** first bullet but does not bump anything. A minor or a major
needs the owner's approval: run `promote-beta.yml` by hand with `minor` or `major` ticked.

A title that is not conventional counts as an *Improvement*, never a feature or a bug fix by guess.

Cadence: `promote-beta.yml` checks every Monday and opens or refreshes the release PR only when the last
release is 14 days old or more. A manual run always opens it.

## What runs

- `promote-beta.yml` (Mondays, every 14 days or more, or by hand): builds `release/next` = beta + main + one release commit,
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
