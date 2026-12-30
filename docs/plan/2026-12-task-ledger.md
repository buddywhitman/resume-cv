---
type: note
title: "2026 12 task ledger"
---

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
| Slice 6: CSS and JS out of the template | done | `src/shell.html`, `src/app.css`, `src/app.js`, `src/tokens.css`; template generated (#723) |
| Tokens: type scale, colour constants, ratchet | done | raw font px 0, raw hex 163 to 35, inline styles 321 to 127 (#724, #728); under 40 is blocked by `display` toggles the script reads |
| a11y: axe WCAG A/AA on six screens, light and dark, 1280 and 390 | done | one contrast fix, then clean (#731) |
| Swipe stamps, map pane loading state, report and share, pager | done | #716 |
| Translations | done for cards, map, swipe, static title/aria text and every toast | #717, #721, #722, #725, #732; public `/map` SEO pages stay English like the rest of the public pages |

## EvidenceRank

| Phase | Status |
|---|---|
| 0 descriptions stored, evidence trace, PersonaBench baseline | done |
| 1 zones, negation and modality, typo rescue, boilerplate (shadow) | done; boilerplate stays shadow until PersonaBench shows Leak@50 holds |
| 2 top-k and confidence per field | methods done: top-3 and margin (#718), epistemic type per field, isotonic calibration, active-learning sampler (#726); gold labels and a label model need people |
| 3 GA2M intent ranker on apply events | method done (#727); needs a randomised interleave to measure position bias, because impressions are not logged |
| 4 JobGraph and self-healing rule ledger | methods done (#730); nightly job waits on gold labels |

## Owner actions

- Cloudflare cache rule for `/api/map/pins` and `/api/map/land` (free plan, Caching, Cache Rules).
- `SECRETS_ENC_KEY` on the edge node and beta (`secret_box.py` refuses to store payout details without it).
- Run `ops/edge-node/install.sh` on the edge node so the email-alerts cron line (#673) takes effect.
