---
type: note
title: "009 billing webhook sync and responsive header fixes"
---

# 009 - Clerk Billing Webhook Sync, Default Match-Sort, Responsive Header Fixes

Date: 2026-08-21

## Context

A real paying customer upgraded to Pro in Clerk's checkout and the platform kept
showing them as free-tier - nothing had ever wired Clerk Billing events back to
Postgres. Alongside that, a batch of UI reports came in from real usage: tablet-width
header overflow, a filters-toggle button overflowing its right gutter, a redundant
org-switcher shown to every user regardless of org membership, account controls
excluded from the mobile hamburger menu, and a "Get Premium" button that opened
Clerk's generic account-settings modal instead of going straight to checkout.

## Decisions

**Billing sync via webhook, verified without the `svix` package.** Added
`POST /api/webhooks/clerk`, gated by `security_engine.verify_clerk_webhook()` - a
~30-line stdlib implementation of Svix's HMAC-SHA256 signature scheme (`hmac` +
`base64`, no new dependency). Handles `subscription.created/updated/active` (upsert
`users.is_pro`/`plan_tier` from `payer.user_id` + `items[0].plan.slug`) and
`subscriptionItem.canceled` (downgrade to free). Org (B2B) subscriptions are
intentionally not handled yet - no `organizations` table exists to hold them; add
when B2B billing actually ships rather than guessing the shape now.
`dashboard.py.parse_body_json()` now stashes the raw request bytes on
`self._raw_body`, since Svix signs the exact bytes Clerk sent, not a
`json.dumps(json.loads(...))` round-trip. Requires `CLERK_WEBHOOK_SIGNING_SECRET`
(from Clerk Dashboard → Webhooks) set in the deployment `.env` - the endpoint
verifies-or-fails-closed with a clear log line if it's unset, never silently trusts
an unsigned request.

**Default feed sort changed from "Freshest" to "Best match".** New profiled users
were landing on chronologically-freshest jobs first, often 14–33% match - confusing
when the whole pitch is résumé-matched relevance. `clearF` already preserved
whatever sort was active, so this was a one-line default change.

**Responsive header collapse moved from 700px to 900px.** `.tabs` has
`flex-wrap:wrap` but `.nav` kept a fixed `height:64px`, so at tablet widths
(700–900px) wrapped tab buttons spilled out below the header's bottom border. 900px
matches the `.shell`/`.filters` tablet breakpoint already used elsewhere in this
file - one consistent definition of "tablet," not two.

**Clerk account controls moved to be DOM children of `#tabs`.** They now collapse
into the hamburger menu for free via the existing `.tabs`/`.tabs.open` toggle,
instead of being stranded in the header row where the hamburger couldn't reach them.

**Org switcher only mounts for users with existing org memberships**
(`Clerk.user.organizationMemberships.length > 0`). Mounting it unconditionally gave
every individual user a second, redundant profile-picture button most never wanted.
Users without an org can still create one - Clerk's `UserProfile` component (opened
via the `UserButton` dropdown) includes an Organizations section automatically when
Organizations are enabled for the instance, so no separate entry point was needed.

**Filters-toggle button's overflowing right gutter** was `width:100%` (from
`.btn.wide`) plus `margin:16px 22px 0` - the classic CSS gotcha where `width:100%`
doesn't subtract nonzero margins, so the button ran exactly 22px past the viewport's
right edge while the left gutter looked fine. Fixed with
`width:calc(100% - 44px)`.

**"Get Premium" now mounts Clerk's own `PricingTable`** (`Clerk.mountPricingTable`)
inside the existing upgrade sheet, replacing a hardcoded "₹200/month" static card and
a button that opened `Clerk.openUserProfile({initialPage:'billing'})`. Picking a plan
in the table opens Clerk's in-app checkout drawer directly - one click from "Get
Premium" to checkout instead of three.

**Search input was already wired correctly** (`#q` → `state.q` → `renderList()` →
substring filter over `RAW_JOBS`) - confirmed by the E2E filter suite, which
searches `engineer` and gets a correct result. The "search button aint functional"
report was very likely the tablet header-overflow bug making the input visually
unreachable/covered, not a separate JS defect; no code change was needed beyond the
breakpoint fix above.

## Consequences

- `CLERK_WEBHOOK_SIGNING_SECRET` must be set in the edge node's `.env`, and a webhook
  endpoint registered in Clerk Dashboard → Webhooks pointing at
  `https://jobs.guaqai.me/api/webhooks/clerk`, subscribed to `subscription.created`,
  `subscription.updated`, `subscription.active`, `subscriptionItem.canceled`. Neither
  of those is something this session could do (no Clerk Dashboard access) - see
  `scraper/env.example` for the exact steps.
- Real Clerk plan slugs must exist and be readable by `PricingTable` for the upgrade
  sheet to render anything; if Billing plans aren't configured in the Clerk
  Dashboard, the sheet will render empty (a Clerk-side, not code-side, prerequisite).
- The old dev-only "fake purchase" fallback (`payGo`'s `else` branch, used only when
  `window.Clerk` wasn't available) was removed along with the button it belonged to.
  Real `is_pro`/`plan_tier` now only ever comes from the backend (webhook or profile
  fetch), never simulated client-side.
