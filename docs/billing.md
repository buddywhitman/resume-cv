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
- The webhook is the only thing that may change `plan_tier`. Dodo and Clerk both implement
  Standard Webhooks, so there is one HMAC routine (`security_engine.verify_standard_webhook`)
  rather than a second hand-copied security control that can drift.
- Run `python dodo_payments.py --setup --apply` once after creating the products, or
  `by_country` has nothing to resolve to and everyone silently pays the base price.
- Set `DODO_API_KEY`, `DODO_WEBHOOK_KEY`, `DODO_PRODUCT_PRO`, `DODO_PRODUCT_ULTIMATE`,
  and `POSTHOG_KEY` in the deployment `.env`. Unset, payments and analytics both degrade to
  "not configured" rather than failing — PostHog in particular ships no script at all.

