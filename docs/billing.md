> Part of scraper/ architecture. Index: [CLAUDE.md](../CLAUDE.md) · pipeline overview: [docs/ARCHITECTURE.md](ARCHITECTURE.md).

# Billing (`dodo_payments.py`)
Two bands: INR 199/799 and USD 19/79. **Client-side or IP-based band detection cannot be
made foolproof** — a $3 VPN defeats it — so the split is enforced by Dodo's localized
pricing with `pricing_mode = by_country`, which resolves from the billing country of the
payment method. Our own band is *display only*, derived from Cloudflare's `CF-IPCountry`
(added by our edge, so a client cannot set it), with hosting/VPN networks resolving to the
high band and an unknown country falling back to the high band. The old `/api/pricing/ppp`
took `country` straight off the query string — anyone could ask for Indian pricing by
typing `?country=IN`.
- `create_checkout()` takes a **tier name**, never a product id or an amount: if the browser
  could name either, it could name a cheaper one.
- The **Dodo** webhook is the only thing that may change `plan_tier` (the Clerk
  `subscription.*` writers were removed — two sources of truth for one field raced). Dodo and
  Clerk both implement Standard Webhooks, so there is one HMAC routine
  (`security_engine.verify_standard_webhook`) rather than a second hand-copied control.
- `apply_dodo_event` never trusts the event's own status for the tier. It re-reads the
  customer's subscriptions (`list_subscriptions`) and takes the best one in
  `ENTITLED_STATUSES` (`active`, `past_due` — past_due is Dodo's grace period), so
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
  subscription period** — period == frequency makes Dodo expire the subscription after one
  cycle instead of renewing. Then `--setup --apply` adds the INR localized prices to every
  configured product, or `by_country` has nothing to resolve to and everyone silently pays
  the USD base price.
- Set `DODO_API_KEY`, `DODO_WEBHOOK_KEY`, `DODO_ENVIRONMENT`, the six `DODO_PRODUCT_*`
  vars and `POSTHOG_KEY` in the deployment `.env`. Unset, payments and analytics both
  degrade to "not configured" rather than failing — PostHog in particular ships no script at
  all. An interval missing either tier's product is hidden from the pricing page.

