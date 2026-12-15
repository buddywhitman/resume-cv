# Task ledger, 14 Dec 2026

What the design brief and the EvidenceRank blueprint asked for, and where each item stands. Checked against
the code on `beta`, not against memory. Merged PRs are named; an open item says what blocks it.

## Design brief

| Item | Status | Where |
|---|---|---|
| T1 to T8 trust fixes | done | #705 to #712 |
| P1 one public header, seeker and organisation entry points | done | #713 |
| P2 landing on paper, real posting as the product shot | done | #714 |
| P2 Docs on the shared header | done | #715 |
| F6 sort control, Tracker naming, inline sponsorship nudge | done (already in code) | feed, filters |
| O1 to O5 onboarding and profile grid | done | onboarding, profile |
| A1 referrals restyle, A2 empty-state buttons, A3 feedback voting | done | referrals, saved, notifications, feedback |
| I1 to I4 intel workspace | done | intel |
| Landing third-party scripts after first paint | decided against | PostHog already idles in after paint, hero video loads lazily; Clerk is the sign-in path and One Tap, so delaying it risks sign-in for a small request-count win |
| Copy and voice rules | done | `docs/voice.md`, `tests/test_copy_voice.py` (#719) |
| Tokens (`src/tokens.css`, stylelint, hex 100 to 24, inline styles 320 to under 40) | open | blocked on `docs/restructure.md` slice 6 (CSS and JS out of the template); a codemod over the single-file template now would be reviewed twice |
| Swipe stamps, map pane loading state, report and share, pager | done | #716 |
| Translations for card, map and swipe text | done, partial site coverage | #717 |

## EvidenceRank

| Phase | Status |
|---|---|
| 0 descriptions stored, evidence trace, PersonaBench baseline | done |
| 1 zones, negation and modality, typo rescue, boilerplate (shadow) | done; boilerplate stays shadow until PersonaBench shows Leak@50 holds |
| 2 top-k and confidence per field | started: category top-3, margin and basis in the trace (#718); gold sets, label model, calibration, epistemic type per field open |
| 3 GA2M intent ranker on apply events | not started |
| 4 JobGraph and self-healing rule ledger | not started |

## Owner actions

- Cloudflare cache rule for `/api/map/pins` and `/api/map/land` (free plan, Caching, Cache Rules).
- `SECRETS_ENC_KEY` on the edge node and beta (`secret_box.py` refuses to store payout details without it).
- Run `ops/edge-node/install.sh` on the edge node so the email-alerts cron line (#673) takes effect.
