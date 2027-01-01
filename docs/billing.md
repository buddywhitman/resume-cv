> Part of scraper/ architecture. Index: [CLAUDE.md](../CLAUDE.md) · pipeline overview: [docs/ARCHITECTURE.md](ARCHITECTURE.md).

# Billing (`dodo_payments.py`)

## Price bands and currency

Six bands, not two: `low` (INR 199/799, developing-economy countries), `eur` (€19/79,
eurozone + a handful of EU-pegged microstates), `gbp` (£19/79, UK), `cad` (C$19/79,
Canada), `aud` (A$19/79, Australia), and `high` (USD 19/79, the fallback for every other
country - Japan, Singapore, the rest of the world). eur/gbp/cad/aud keep the same
headline number as `high` on purpose (no FX-derived pricing without an actual pricing
decision behind it); they exist so a EU/UK/Canadian/Australian visitor sees their own
currency's symbol instead of a silent `$`, which used to be the default for "everyone not
in the hardcoded INR list" - most of the world.

**Client-side or IP-based band detection cannot be made foolproof** - a $3 VPN defeats
it - so the split is enforced by Dodo's localized pricing with `pricing_mode =
by_country`, which resolves from the *billing country of the payment method* at checkout,
not from anything the browser said. Our own band (`resolve_price_band`) is *display
only*, derived from Cloudflare's `CF-IPCountry` (added by our edge, so a client cannot set
it), with hosting/VPN networks resolving to `high` and an unknown country falling back to
`high`. The old `/api/pricing/ppp` took `country` straight off the query string - anyone
could ask for Indian pricing by typing `?country=IN`.

Each currency band is one `/products/{id}/localized-prices` rule per country, kept in step
with this file by `sync_products()` (`python dodo_payments.py --setup`, dry run unless
`--apply`), rather than turning on Dodo's own Purchasing Power Parity. The sync is
idempotent: it patches amounts in place, and archives rules for countries that leave their
band. Countries with no rule pay the USD base price (the "high" band). Products are
`tax_inclusive: true`, so the list price is the charge; nothing is added at checkout.
PPP is a business-wide percentage-off-base-price table (every country Dodo has a
percentage for, not just the ones we've verified) that also requires the account-level
"Adaptive Currency" toggle - we want an exact number we chose (€19, not "82% of $19"), so
`purchasing_power_parity` stays `False` on the products and localized prices carry the
whole split. This is independent of PPP, so nothing here blocks turning PPP on later for
a different product.

**How the table is built** (`scripts/maintenance/build_localized_prices.py`, output
`scraper/localized_prices.json`): the World Bank income group sets the tier (low = INR
199/799 at the live rate, lower middle USD 6/25, upper middle USD 12/50, high USD 19/79).
The product's low-tier list (India, Brazil, Nigeria, ...) puts developing economies in the
INR 199 tier, but never a country the World Bank calls high income. Until 2026-12-13 Chile,
Uruguay and Romania were in the cheapest tier for that reason. Dodo refuses some
currencies for localized prices (PKR, KES, GHS, ARS, COP, UGX, ... listed in
`DODO_REJECTED_LOCALIZED`). Those countries get a **USD** rule at their tier's amount
(Pakistan and Kenya pay USD 2.15/8.63). Before that date they had no rule and paid the
USD 19 base, about eight times India's price. A high-income country in that position
needs no rule. A rebuild keeps any row whose tier and currency did not change, so prices
do not drift with the exchange rate (`--refresh-fx` reprices everything).

**Keeping Dodo in step:** the production deploy job runs `dodo_payments.py --setup
--apply` inside the dashboard container whenever `localized_prices.json` or
`dodo_payments.py` changed since the last sync (a stamp file on the edge node records the
last synced hash). A sync error fails the deploy step loudly, because the page would then
show a price checkout does not charge.

- `create_checkout()` takes a **tier name**, never a product id or an amount: if the browser
  could name either, it could name a cheaper one.
- The **Dodo** webhook is the only thing that may change `plan_tier` (the Clerk
  `subscription.*` writers were removed - two sources of truth for one field raced). Dodo and
  Clerk both implement Standard Webhooks, so there is one HMAC routine
  (`security_engine.verify_standard_webhook`) rather than a second hand-copied control.
- `apply_dodo_event` never trusts the event's own status for the tier. It re-reads the
  customer's subscriptions (`list_subscriptions`) and takes the best one in
  `ENTITLED_STATUSES` (`active`, `past_due` - past_due is Dodo's grace period), so
  out-of-order webhooks and a second subscription cannot leave the wrong tier. The account
  is found by `metadata.clerk_id`, else by the stored `dodo_customer_id`, then canonicalised
  through merges. Refund (non-partial), `dispute.lost` and `dispute.accepted` cancel the
  subscription first. A write that touches no row raises, so Dodo retries it.
- Checkout for someone already paid does not create a second subscription: it becomes
  `change_plan` (prorated immediately) or a 409 `already_subscribed`. Self-serve
  cancel/card changes go through `POST /api/billing/portal` (Dodo customer portal).
- UPI only renders as `upi_intent` and only when the session names it
  (`INDIA_PAYMENT_METHODS`); the Ultimate 5-year plan crosses RBI's ₹15,000 e-mandate
  floor, so it sends `mandate_min_amount_inr_paise` (see tests/test_billing_intervals_and_mandates.py).
- Products: `python dodo_payments.py --create-products --apply` creates any of the six
  (pro/ultimate × monthly/annual/5y) whose `DODO_PRODUCT_*` var is unset, with a **20-year
  subscription period** - period == frequency makes Dodo expire the subscription after one
  cycle instead of renewing. Then `--setup --apply` brings every configured product in line
  with this file (price, PPP off, tax inclusive, 20-year period, `by_country`) and writes the
  localized prices, or `by_country` has nothing to resolve to and everyone silently pays the
  USD base price. Dodo rate-limits bulk writes (429); the sync backs off and retries.
- Set `DODO_API_KEY`, `DODO_WEBHOOK_KEY`, `DODO_ENVIRONMENT`, the six `DODO_PRODUCT_*`
  vars and `POSTHOG_KEY` in the deployment `.env`. Unset, payments and analytics both
  degrade to "not configured" rather than failing - PostHog in particular ships no script at
  all. An interval missing either tier's product is hidden from the pricing page.
- Plan feature entitlements configured in Dodo: Pro includes 500 API calls/day; Ultimate includes
  2,000 API calls/day (with bulk export). Free has no API allowance, except a temporary trial of 50
  calls in total per account until 2026-11-12 (`FREE_API_TRIAL_*`, see docs/mcp-connector.md). Org tiers are unmetered. Referral payouts offer ₹99 in
  India and $1 elsewhere.

## Checkout and payment-flow edge cases

- **Double-click Upgrade / two tabs, same instant.** `create_checkout()` keys an
  in-memory cache on `(clerk_id, tier, interval)`; an identical request within 20s gets
  back the *same* `checkout_url` instead of a second Dodo API call, so a burst of
  identical clicks can produce at most one live session. ponytail: single-process dict,
  not a distributed lock - needs a shared store (Redis/DB row) if this ever runs behind
  more than one dashboard.py worker. `/api/billing/checkout` also refuses outright if the
  account's server-resolved `plan_tier` already equals the requested tier (409).
- **Back button on Dodo's hosted checkout, then browser back again.** Lands the user back
  on our page with no query string at all (no `?upgraded=1`/`status=...`) - checkout
  links are single-use and expire in 24h, so an abandoned session never becomes a
  subscription. No special handling needed; verified by reading Dodo's checkout-session
  docs (links are non-reusable) rather than assumed.
- **Tab closed before the return redirect fires.** The webhook is the only thing that
  writes `plan_tier`, and it fires from Dodo's side independent of whether anyone's
  browser is still open to receive the redirect - so access is granted correctly the next
  time the app loads and reads `/api/user/profile`, with nothing owed to the browser
  round-trip.
- **Declined card / insufficient balance / invalid details.** Dodo's hosted checkout
  handles retry on its own page; if the customer gives up, the return redirect carries
  `status=failed` or `status=expired`. The client (`handleCheckoutReturn()` in
  `dashboard_template.html`) shows "Payment didn't go through - no charge was made" for
  those two statuses and does not poll - there's nothing to wait for. No local record is
  written before the webhook confirms payment, so there is no half-created state to clean
  up on the failure path.
- **Internet disconnects mid-checkout / mid-redirect / mid-poll.** Dodo's hosted page is
  Dodo's problem once the browser is on it. On our side, `handleCheckoutReturn()` treats a
  failed poll request as "try again on the same schedule", not as a failure - a dropped
  request during the up-to-60s poll for `/api/user/profile` just costs one interval, not
  the whole confirmation.
- **`status` on the return URL is a UI hint, not proof of payment** (Dodo's own docs say
  this explicitly, and the mobile SDKs treat `cancelled`/unrecognized the same as
  `pending`). `handleCheckoutReturn()` follows the same rule: only a hard
  `failed`/`expired` status skips the poll; everything else (`active`, `succeeded`,
  `processing`, `cancelled`, missing) polls `/api/user/profile` - the row the webhook
  writes - for up to ~60s before giving up with a "still confirming, refresh shortly"
  message. It never grants anything itself; it only reflects what the webhook already
  wrote.
- **Webhook arrives before vs. after the browser returns from checkout.** Both orders land
  correctly: the webhook write to `plan_tier` doesn't depend on the browser being present,
  and the browser's poll doesn't depend on having "caused" the write - it just keeps
  asking `/api/user/profile` until the row says what it says. The one theoretical gap this
  doesn't close: two webhook deliveries for the *same account* processed out of order by
  concurrent requests could leave `plan_tier` reflecting the earlier event rather than the
  later one (each webhook write is idempotent for a single event, but the module does not
  today re-derive the tier from a live `GET /subscriptions` list, so it trusts each
  verified event's own `type`+`metadata`). Accepted risk, not fixed here - flagged for
  whoever next has budget for it, since re-deriving from live subscriptions needs a
  `customer_id`/`subscription_id` round-trip per webhook this module doesn't currently do.


## Referral coins (2026-12)
A referral no longer pays cash. When a friend's first paid plan lands, `grant_referral_reward` credits the referrer
coins (99 for an India-band referrer, 1 elsewhere; one coin is one whole unit of the holder's billing currency).
At checkout `dashboard._reserve_coin_discount` turns free coins into a single-use Dodo percentage code
(`dodo_payments.create_discount_code`, basis points, `usage_limit` 1, `subscription_cycles` 1, restricted to the product),
capped at 25% of that payment by `referral_coins.plan`. The coins are only reserved (`coin_redemptions`, `pending`, 120 min);
the activating webhook flips the row to `redeemed` exactly once and subtracts them. If Dodo refuses the code, checkout runs
at full price. Cash payout details (`referral_payouts.py`) remain only for rewards earned before the change.

## When a renewal fails (#342; rewritten January 2027)

Nearly every failed renewal in India is a UPI AutoPay mandate the customer switched off in their UPI app, not a card.
Dodo does not charge a subscription on hold again. The customer restarts it in the billing portal: adding a payment
method takes the amount due and the subscription goes back to `active`.

- **The same day:** on `subscription.past_due` (access stays until `past_due_ends_at`) and `subscription.on_hold` (access
  is off), `dunning.py` emails the address on the Dodo event. The button is a portal link, which lasts 24 hours; the
  second link, `/?billing=1`, opens the portal after sign-in and does not expire. Sent only for a webhook-id the
  `webhook_events` table had not seen, and a failed send is logged, never a 500.
- **On the account:** `users.paused_tier` and `paused_at`, written by `apply_dodo_event` and, for anything a webhook
  missed, by the daily `reconcile_subscriptions.py`. The plans sheet and the profile say the plan is paused and offer
  the portal, so nobody buys a second subscription.
- **Later:** the "paused" letter in `activation_email.py`, three days on and once more two weeks after that, under the
  "offers and news" switch.

## Monthly and yearly, side by side (D7 #449, BL-09, 2026-12-16)

- The plans sheet shows each paid plan with two buttons, monthly and yearly, and each one starts its own
  checkout (`data-interval`). Yearly appears only when `available_intervals()` can sell it.
- **The 5-year plans are gone (2026-12-22):** not offered, not priced, not created or synced, and
  `create_checkout` refuses `5y`. `LEGACY_PRODUCT_IDS` (`DODO_PRODUCT_*_5Y`) is read only by
  `tier_for_product`, so a renewal or cancellation webhook for a subscription someone already holds
  still maps to its tier.
- **Yearly prices are set in Dodo, not here (2026-12-22).** The owner re-priced the annual products in
  the Dodo dashboard. `read_live_prices` reads each annual product's base (USD) price and its
  per-country localized prices; `interval_amount` uses them for the page (`pricing_table`, with the
  saving worked out from the real amounts) and for the India mandate ceiling, so the page and the
  charge agree. Cached 6 hours (`LIVE_TTL_S`), warmed at startup (`startup_check`) and refreshed in the
  background; until the first read, or if Dodo is unreachable, the old formula (12 months less 20%)
  stands in. A rule in a different currency from the band's is ignored. `sync_products` skips annual
  products entirely (`DODO_PRICED_INTERVALS`), so a sync never writes over the owner's prices; monthly
  prices are still set in this file and pushed by `sync --apply`.

## Price research: exit question, Van Westendorp, fake doors (BL-20, 2026-12-16)

`surveys.py`, stored first-party in `user_surveys` and `feature_waitlist` (the person typed the
answer in, so it does not wait on the analytics banner):

- **Exit question.** "Maybe later" on the plans sheet (`#payLater`, the only close that is a
  decision) asks once a month per browser, signed-in free accounts only: "What stopped you
  today?" with Price / I do not need it yet / I do not trust it will help / I could not pay /
  Other (typed, kept server-side only, 300 characters).
- **Van Westendorp.** Offered right after: four monthly prices (too cheap, bargain, getting
  expensive, too expensive), in the band's currency. The intro line is the India copy for
  INR bands and the visa-clock copy for US visitors. Out-of-order answers are kept and
  flagged `consistent: false`.
- **Fake doors.** On the tracker, after the first confirmed application: *Sponsor history*
  for US visitors at USD 19 / 29 / 39 a month, *Introductions* for working people in India at
  INR 399 / 499. The cell is a hash of the account id, so one person always sees one price.
  Runs `FAKE_DOOR_START` (default 2027-01-11) for `FAKE_DOOR_DAYS` (21); never for Ultimate;
  at most one tile a week. The click says the feature is not built, that nothing was charged
  and no card is needed, and puts the account's own email on the list (no new email asked).

Events: `survey_shown`, `survey_dismissed`, `survey_sent`, `fake_door_clicked` (browser) and
`survey_recorded`, `waitlist_joined` (server); see docs/observability.md. Read results with
`SELECT survey, answers FROM user_surveys` and `SELECT feature, price_shown, count(*) FROM
feature_waitlist GROUP BY 1, 2`.

## What a free account gets (2026-12-24)

* Every list is its own best `FREE_TIER_ROWS` matches (at least 15). No per-day ledger on the feed.
* `FREE_APPLY_LIMIT` (10) different roles a day can be applied to. The eleventh opens the plans
  sheet (`paywall_shown` with `trigger=apply_limit`). Opening a counted role again is free.
* The plans sheet never opens on an allowed Apply, or after one.
* The map still keeps a ledger of the roles it has shown (`free_reveals.py`).

**Debugging one person.** In Axiom: `['employed-server'] | where message contains '[free]' and
message contains 'u:<clerk id>'` shows each feed served (`shown`, `eligible`, `apply_left`) and each
apply claim (`allowed`, `left`). In PostHog: `feed_viewed` carries `shown`, `total`, `plan_tier`,
`apply_left`; `apply_blocked` marks the limit.

Why it changed: the old ten-a-day feed ledger left people with one or two roles. The onboarding
wizard loaded a feed behind itself with a blank profile, those ten filled the ledger, and the real
feed could show only the overlap.
