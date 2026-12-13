---
name: release-notes
description: Write or revise the body of a production release PR (release/next -> main) and the title of feature PRs into beta. Features first, then bug fixes; user-facing tone; the body becomes the in-app changelog and the GitHub Release.
---

# Release notes

Use when a release PR (`release/next` -> `main`) exists, or when opening any PR into `beta`.
Process and automation: `docs/releasing.md`.

## PRs into beta: the title is the changelog line

`type(scope): what changed for a person` in the imperative, under 72 characters, no trailing period.
Types: `feat` (new capability), `fix` (something was wrong), `perf`, `docs`, `chore`, `ci`, `test`, `refactor`.
Add `!` for a breaking change (an API or contract users depend on); it is called out in the notes but never bumps the major or minor (releases are minors only, a major needs the owner's approval). One PR, one user-visible change.
Write what the user gets, not the file you edited: `fix(map): count same-named offices once`, not
`fix: map_pins keyed by point`.

## The release PR body

1. Read the draft (`<!-- draft:auto -->`) and the real diff of what ships (`git log origin/main..origin/beta`).
   Rewrite; never ship the machine draft as is.
2. Use exactly this shape, in this order, then delete the `<!-- draft:auto -->` line:

```
# Employed vX.Y.Z — <headline, under 70 characters, the one thing a user would tell a friend>

<Two sentences at most: what this release is about, in plain words.>

## Features
- **Short name** — what a person can now do, one or two sentences.

## Bug fixes
- **Short name** — what was wrong for them, now fixed.

## Improvements
- **Short name** — faster, clearer or easier; only if it is felt.

## Under the hood
- Internal changes (CI, refactors, tests). Not shown in the app.
```

3. Keep the version the draft computed. Releases are patches only (1.8.0 -> 1.8.1) and a minor or major needs the owner's approval, so
   never change the heading to a bigger bump.

## Tone and content rules

- Features before bug fixes, always. Omit an empty section.
- Plain, specific and calm: past the hype, no "supercharge", "seamless", exclamation marks or emoji.
- Say what changed for the user, with a number when there is one (27 cities, 10 free roles). Never claim
  more than shipped; a limitation that matters goes in the item.
- Active voice, present tense for features ("The map opens near you"), past for faults ("Counts were doubled").
- No internal file names, ticket numbers, model names or secrets in anything but Under the hood.
- One item per user-visible change; merge duplicates; at most 8 features and 8 fixes (the rest to Improvements).
- A breaking change gets its own first bullet under Features: **Breaking** — what changes and what to do.
