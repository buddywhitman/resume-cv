"""Dodo Payments: checkout, purchasing-power-parity pricing, and the subscription webhook.

Why the price band is advisory and Dodo decides the real one
------------------------------------------------------------
The requirement is two price bands - ₹199/₹799 for India and other lower-income markets,
$19/$79 for the US, EU and other higher-income ones - and for that split to survive people
trying to evade it. There is no way to make client-side or IP-based detection foolproof: a
$3 VPN defeats IP geolocation, and a timezone or locale header is whatever the browser
says it is. Anything decided from the browser is a suggestion.

So the split is enforced where it cannot be spoofed: Dodo's own **localized pricing** with
`pricing_mode = by_country`, which resolves the charged amount from the billing country of
the payment method at checkout time. Changing that means actually holding a card issued in
another country.

What this module does on our side:
  * Derives a *display* band server-side, from the request IP, never from anything the
    client sends - and treats a hosting/VPN network as the high band, because a datacentre
    IP is not evidence of living anywhere. risk_engine already resolves that by reverse
    DNS on every request, so it costs nothing here.
  * Never lets the client choose its own price. The checkout session is created
    server-side, from a tier name; the browser never names an amount or a product id.
  * Treats the webhook as the only thing that may change `users.plan_tier`. A client
    saying it paid is not payment.

Configuration (all via environment, nothing committed):
    DODO_API_KEY            secret key from the Dodo dashboard
    DODO_ENVIRONMENT        live_mode (default) | test_mode (local development only)
    DODO_WEBHOOK_KEY        webhook signing secret
    DODO_PRODUCT_PRO        product id for the Pro plan
    DODO_PRODUCT_ULTIMATE   product id for the Ultimate plan
    DODO_PRODUCT_PRO_ANNUAL, DODO_PRODUCT_ULTIMATE_ANNUAL
                            optional yearly plans. A recurring interval is a property of
                            the Dodo product, so each is its own product and there is no
                            way to derive one from the monthly id. Unset, the interval
                            simply never appears on the pricing page. Their PRICES are set
                            in Dodo and read from it (live_amount), not computed here.
    DODO_PRODUCT_PRO_5Y, DODO_PRODUCT_ULTIMATE_5Y
                            legacy: only so an existing 5-year subscription's webhooks
                            still map to a tier. Never sold or priced.

UPI, GST and the RBI mandate floor (India) - measured 2026-09-23 in test mode
----------------------------------------------------------------------------
INR **is** enabled as a billing currency: checkout renders "Pay in INR" and shows
₹199.00 natively, and the account has settled payments with `payment_method: upi`,
`payment_method_type: upi_intent`. The older note in pricing_table() claiming otherwise
was written before that and is gone.

Three things that are true and easy to get wrong:

  * **UPI must be asked for.** It only appears when the session names it in
    `allowed_payment_method_types` AND billing country is IN AND currency is INR. Omit
    the list and the customer gets cards only, which for an Indian customer is the
    worse instrument.
  * **Tax is included in the price.** The products are `tax_inclusive: true`, so the
    list price is the charge: ₹199 bills as ₹199 at checkout. The page says "Prices include applicable tax". Do not add GST on top here.
  * **The RBI e-mandate floor is ₹15,000.** Below it Dodo registers an on-demand mandate
    capped at the floor; at or above it the mandate must be for the exact amount, so a
    plan priced at or over ₹15,000 needs `mandate_min_amount_inr_paise` raised or the
    mandate registers under the charge and the very first debit fails. See
    mandate_ceiling_paise().

"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

log = logging.getLogger("job_scraper.dodo")

API_KEY = os.getenv("DODO_API_KEY", "")
ENVIRONMENT = (os.getenv("DODO_ENVIRONMENT", "live_mode") or "live_mode").strip().lower()
WEBHOOK_KEY = os.getenv("DODO_WEBHOOK_KEY", "")
# Only the exact string selects live. Anything else ("live", "production", a typo) used to
# fall through to the TEST host silently, so a live key 401'd on every checkout and the
# only symptom was a generic "Could not start checkout". Named loudly instead.
if ENVIRONMENT not in ("test_mode", "live_mode"):
    log.error("DODO_ENVIRONMENT=%r is not test_mode or live_mode - using live_mode. "
              "Checkouts with a test key will fail.", ENVIRONMENT)
    ENVIRONMENT = "live_mode"
API_BASE = ("https://live.dodopayments.com" if ENVIRONMENT == "live_mode"
            else "https://test.dodopayments.com")

PRODUCT_IDS = {
    "pro": os.getenv("DODO_PRODUCT_PRO", ""),
    "ultimate": os.getenv("DODO_PRODUCT_ULTIMATE", ""),
    # Longer commitments are separate Dodo products with their own recurring interval -
    # there is no "multiply the monthly one by 12" in the API, and inventing an ID here
    # would produce a checkout that 404s at the till. Empty until someone creates them in
    # the Dodo dashboard and sets these vars; `available_intervals()` below is what keeps
    # an unconfigured interval off the pricing page entirely rather than showing a price
    # nobody can actually buy.
    "pro_annual": os.getenv("DODO_PRODUCT_PRO_ANNUAL", ""),
    "ultimate_annual": os.getenv("DODO_PRODUCT_ULTIMATE_ANNUAL", ""),
}
# Products no longer sold whose existing subscriptions must still map to a tier, so a
# renewal or cancellation webhook for one keeps or ends access correctly. The 5-year plans
# were removed from sale and from pricing on 2026-12-22; these are read only by
# tier_for_product, never by checkout, pricing or sync.
LEGACY_PRODUCT_IDS = {
    "pro_5y": os.getenv("DODO_PRODUCT_PRO_5Y", ""),
    "ultimate_5y": os.getenv("DODO_PRODUCT_ULTIMATE_5Y", ""),
}

# Months billed up front, and what that buys. Discounts are applied to the band price
# rather than stored as separate amounts, so a change to PRICE_BANDS cannot leave the
# annual price quietly describing the old monthly one.
INTERVALS = {
    "monthly": {"months": 1, "discount": 0.00, "label": "Monthly"},
    "annual": {"months": 12, "discount": 0.20, "label": "Annual"},
}


# RBI's e-mandate floor. Below it Dodo registers an on-demand mandate capped at the
# floor; at or above it the mandate is for the exact amount, and a mandate registered
# BELOW the amount fails on the first debit rather than at checkout - which is the worst
# place for it to fail, because by then the customer believes they have subscribed.
MANDATE_FLOOR_PAISE = 15_00_000          # ₹15,000
# Headroom over the gross amount. A mandate exactly equal to the charge leaves nothing
# for a later price change or an FX re-quote, and re-authorising is a second checkout.
MANDATE_HEADROOM = 1.15

# Without this UPI never renders and an Indian customer is offered cards only. Order is
# the order shown. Requires billing country IN and currency INR to take effect.
#
# `upi_intent`, NOT `upi_collect`: Dodo's docs (features/payment-methods/india) say
# checkout offers UPI only as upi_intent, and a list naming upi_collect without it shows
# no UPI at all. Every successful UPI test payment on this account was upi_intent, and
# every session created with the old upi_collect list stalled at requires_payment_method.
INDIA_PAYMENT_METHODS = ["upi_intent", "credit", "debit"]

# Subscription statuses that still carry paid access. past_due is Dodo's grace period
# after a failed renewal ("the customer keeps access until the deadline").
ENTITLED_STATUSES = {"active", "past_due"}


def gross_paise(tier: str, interval: str = "monthly") -> int:
    """The INR the customer is charged. Products are tax_inclusive, so this is the list price."""
    return interval_amount("in", tier, interval)


def mandate_ceiling_paise(tier: str, interval: str = "monthly"):
    """The e-mandate ceiling to register: the plan's own price, never Dodo's ₹15,000 default.

    Dodo registers max(floor, charge), so omitting this made every card customer on a
    ₹235 plan authorise "up to ₹15,000". Passing the gross price as the floor makes the
    authorisation equal what they actually subscribed to. At or above the RBI floor the
    mandate must cover the charge, so that case keeps its headroom against a later re-quote.
    Trade-off: a Pro -> Ultimate change charges more than the Pro mandate allows and may
    need re-authorisation; change_plan surfaces that failure.
    """
    gross = gross_paise(tier, interval)
    if not gross:
        return None
    if gross <= MANDATE_FLOOR_PAISE:
        return gross
    return int(round(gross * MANDATE_HEADROOM))


def product_id(tier: str, interval: str = "monthly") -> str:
    return PRODUCT_IDS.get(tier if interval == "monthly" else f"{tier}_{interval}", "")


def available_intervals() -> list:
    """Intervals with a real product behind BOTH paid tiers, cheapest commitment first.

    An interval offered for pro but not ultimate would render a pricing table with a hole
    in it, so the gate is all-or-nothing per interval."""
    return [k for k in OFFERED_INTERVALS
            if all(product_id(t, k) for t in ("pro", "ultimate"))]


# BL-09 / D7 (#449): monthly and yearly, side by side, and nothing longer. The 5-year plans
# were removed outright on 2026-12-22 (from sale, pricing and the Dodo catalogue).
OFFERED_INTERVALS = ("monthly", "annual")

# What each plan gets. Kept here beside the prices so a tier can't be sold with a benefit
# list that no gate enforces - dashboard.tier_allows() is the enforcement side.
#
# Every line here must be something a gate actually delivers today. "Instant Telegram
# alerts" was sold under Pro while nothing ever sent one (telegram_bot's dispatcher had no
# caller), and Free said "Every filter" while Pro sold "Full eligibility filtering", so a
# student could not tell what paying changed.
PLAN_FEATURES = {
    "free": ["Your top 15 matches, 10 applications a day", "Eligibility and field filters",
             "Save and track applications"],
    "pro": ["Every role you're eligible for, not just the top 15",
            "Alerts for any company, not just your list - notified the moment they post",
            "API access (500 calls a day)", "Everything in Free"],
    "ultimate": ["Everything in Pro", "Referral contacts at the company, for any role",
                 "Outreach messages drafted for you", "API access (2,000 calls a day)"],
}

# Amounts are in the smallest currency unit: paise for INR, cents for USD, yen for JPY.
#
# One band per country. localized_prices.json (built by scripts/maintenance/
# build_localized_prices.py) gives every country Dodo sells to its own currency and a
# PPP-adjusted price: INR 199/799 equivalent for low-income markets, USD 19/79 equivalent for
# high-income ones, and the middle tiers in between. "high" is the USD base price, which
# the products carry and which any country without an entry falls back to.
_PRICES_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "localized_prices.json")
with open(_PRICES_FILE, encoding="utf-8") as _f:
    _PRICE_TABLE = json.load(_f)["countries"]

# Display prefixes. Any currency not listed shows its ISO code, which is always correct.
_SYMBOLS = {"USD": "$", "INR": "₹", "EUR": "€", "GBP": "£", "CAD": "C$", "AUD": "A$",
            "JPY": "¥", "CNY": "CN¥", "KRW": "₩", "BRL": "R$", "NGN": "₦", "PHP": "₱",
            "TRY": "₺", "VND": "₫", "ILS": "₪", "THB": "฿", "RUB": "₽", "UAH": "₴",
            "PLN": "zł", "HKD": "HK$", "NZD": "NZ$", "MXN": "MX$", "TWD": "NT$"}

PRICE_BANDS = {
    "high": {"currency": "USD", "symbol": "$", "precision": 2, "tier": "high",
             "pro": 1900, "ultimate": 7900},
}
for _cc, _row in _PRICE_TABLE.items():
    PRICE_BANDS[_cc.lower()] = {
        "currency": _row["currency"],
        "symbol": _SYMBOLS.get(_row["currency"], _row["currency"] + " "),
        "precision": _row["precision"], "tier": _row["tier"],
        "pro": _row["pro"], "ultimate": _row["ultimate"],
    }
del _cc, _row

# Bands stored before per-country pricing (users.price_band). They keep their price by
# pointing at the country that band meant, so existing rows still resolve.
LEGACY_BANDS = {"low": "in", "eur": "de", "gbp": "gb", "cad": "ca", "aud": "au"}
for _old, _new in LEGACY_BANDS.items():
    PRICE_BANDS[_old] = PRICE_BANDS[_new]
del _old, _new

# Country -> band. Every country in the table has its own band; the rest use "high".
BAND_FOR_COUNTRY = {cc: cc.lower() for cc in _PRICE_TABLE}

# Every country-level rule the sync writes. "high" is the base price, so it needs no rule.
LOCALIZED_BANDS = tuple(cc.lower() for cc in _PRICE_TABLE)


def is_configured() -> bool:
    return bool(API_KEY and PRODUCT_IDS["pro"] and PRODUCT_IDS["ultimate"])


# Dodo's API sits behind Cloudflare, which rejects urllib's default agent outright:
# "Error 1010: Access denied - the site owner has blocked access based on your browser's
# signature". Not rate limiting and not auth - the request never reaches Dodo. Same class
# of trap as the Darwinbox WAF, which fingerprints the client rather than the headers.
_UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
       "Chrome/126.0.0.0 Safari/537.36")


def _api_paced(method: str, path: str, body: dict | None = None, tries: int = 6) -> dict:
    """_api with pacing for bulk writes. Dodo answers 429 after a run of localized-price
    writes; back off and retry rather than leaving the sync half done."""
    for n in range(tries):
        try:
            out = _api(method, path, body)
            time.sleep(0.25)
            return out
        except urllib.error.HTTPError as e:
            if e.code != 429 or n == tries - 1:
                raise
            time.sleep(2 ** n)
    return {}


def _api(method: str, path: str, body: dict | None = None, timeout: int = 20) -> dict:
    """One thin call. urllib rather than a new dependency, same as the Svix verifier."""
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        f"{API_BASE}{path}", data=data, method=method,
        headers={"Authorization": f"Bearer {API_KEY}",
                 "Content-Type": "application/json",
                 "Accept": "application/json",
                 "User-Agent": _UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read().decode("utf-8", "replace")
    return json.loads(raw) if raw else {}


# ---------------------------------------------------------------------------
# PRICE BAND
# ---------------------------------------------------------------------------
def resolve_price_band(country_code: str | None, is_datacenter: bool = False) -> str:
    """A country's band code, or "high" for USD. Never pass a client-supplied country.

    A hosting/VPN network resolves to "high": a datacentre IP tells us where a server is,
    not where a person lives, and treating it as evidence of residence is precisely the
    hole a VPN is bought to exploit. The customer is not blocked - if they genuinely live
    in a low-band country, the billing country of their card gives them the low price at
    Dodo regardless of what this display band said.
    """
    if is_datacenter:
        return "high"
    cc = (country_code or "").strip().upper()
    return BAND_FOR_COUNTRY.get(cc, "high")


def _major(minor_units: float, precision: int = 2):
    """Minor units -> a display number that never understates the charge.

    Integer division used to floor ₹1,910.40 to "₹1,910" and $182.40 to "$182" - a page
    that shows less than the till asks for. Whole amounts stay whole; anything else keeps
    its two decimals. `precision` is the currency's minor-unit digits (0 for JPY)."""
    v = round(minor_units) / (10 ** precision)
    return int(v) if v == int(v) else round(v, 2)


def _interval_row(band: str, k: str) -> dict:
    """One interval's prices as charged (interval_amount), with the saving worked out from
    them rather than assumed, so a price changed in Dodo shows its real discount."""
    b, p, months = PRICE_BANDS[band], PRICE_BANDS[band]["precision"], INTERVALS[k]["months"]
    prices, saves = {}, []
    for t in ("pro", "ultimate"):
        total = interval_amount(band, t, k)
        prices[t] = {"total": _major(total, p), "per_month": _major(total / months, p)}
        if b[t] and months > 1:
            saves.append(1 - total / (b[t] * months))
    return {"key": k, "label": INTERVALS[k]["label"], "months": months,
            "discount_pct": max(0, int(round(min(saves) * 100))) if saves else 0,
            "prices": prices}


def pricing_table(band: str) -> dict:
    """What the pricing UI should show. Display only - Dodo charges by billing country."""
    warm_live_prices()
    band = band if band in PRICE_BANDS else "high"
    b = PRICE_BANDS[band]
    p = b["precision"]
    return {
        "band": band,
        "currency": b["currency"],
        "symbol": b["symbol"],
        "configured": is_configured(),
        "plans": [
            {"tier": "free", "amount": 0, "display": "Free",
             "features": PLAN_FEATURES["free"]},
            {"tier": "pro", "amount": _major(b["pro"], p),
             "display": f"{b['symbol']}{_major(b['pro'], p)}",
             "features": PLAN_FEATURES["pro"]},
            {"tier": "ultimate", "amount": _major(b["ultimate"], p),
             "display": f"{b['symbol']}{_major(b['ultimate'], p)}",
             "features": PLAN_FEATURES["ultimate"]},
        ],
        # Only intervals that can actually be bought - see available_intervals(). The
        # per-month figure is what the page compares on, because "$182/yr" against
        # "$19/mo" is not a comparison anyone can do in their head.
        "intervals": [_interval_row(band, k) for k in available_intervals()],
        # Said out loud in the UI rather than hidden, because it is the honest answer to
        # "why does this say ₹199 when I'm on a VPN in Berlin".
        #
        # Products are tax_inclusive: the displayed price is the charged price. GST, VAT or
        # sales tax is already inside it, so nothing is added at checkout.
        "note": "Your final price is set by the billing country of your payment method. Prices include applicable tax.",
    }


# ---------------------------------------------------------------------------
# CHECKOUT
# ---------------------------------------------------------------------------
# Guards a double-click on Upgrade, or two tabs, from creating two live Dodo checkout
# sessions for the same person and plan. A completed checkout creates a real
# subscription - Dodo checkout links are single-use and non-reusable - so two sessions
# that BOTH get completed (two tabs, someone paying twice by accident) would otherwise
# mean two live subscriptions and two charges. Keyed on (clerk_id, tier, interval): a
# rapid repeat of the *same* request within the window gets back the *same* checkout_url
# instead of a fresh Dodo API call, so at most one session - and therefore at most one
# subscription - can result from a burst of identical requests.
#
# ponytail: single-process in-memory dict, not a distributed lock. Correct for the
# current single dashboard.py process; a multi-worker deployment needs a shared store
# (Redis, or a DB row) instead - add that if/when this ever runs behind more than one
# worker.
_RECENT_CHECKOUTS: dict = {}
_CHECKOUT_DEDUP_WINDOW_S = 20.0


def _dedup_key(clerk_id: str, tier: str, interval: str) -> tuple:
    return (clerk_id, tier, interval)


def create_discount_code(code: str, bp: int, product: str, name: str = "Referral coins") -> bool:
    """A single-use percentage code (basis points) valid for the first payment of one product.

    False when Dodo refuses: the caller then checks out at full price rather than failing."""
    try:
        _api("POST", "/discounts", {
            "code": code, "type": "percentage", "amount": int(bp), "name": name,
            "usage_limit": 1, "subscription_cycles": 1, "restricted_to": [product]})
        return True
    except Exception as e:
        log.warning("Dodo discount %s not created: %s", code, e)
        return False


def create_checkout(tier: str, clerk_id: str, email: str = "", name: str = "",
                    return_url: str = "", cancel_url: str = "",
                    interval: str = "monthly", country: str = "",
                    coin_discount: dict | None = None) -> dict:
    """Create a hosted checkout session for one plan. Returns {"checkout_url": ...}.

    The caller passes a *tier name* and an *interval name*, never a product id or an
    amount. That is the whole point: if the browser could name either, it could name a
    cheaper one. An interval with no product configured is refused here rather than
    silently billed monthly - being charged for a different commitment than the one you
    picked is the worst failure this file has.
    """
    tier = (tier or "").strip().lower()
    interval = (interval or "monthly").strip().lower()
    if tier not in ("pro", "ultimate"):
        return {"error": "Unknown plan."}
    if interval not in INTERVALS:
        return {"error": "Unknown billing period."}
    if not is_configured():
        return {"error": "Payments are not configured on this deployment."}
    pid = product_id(tier, interval)
    if not pid or interval not in OFFERED_INTERVALS:
        return {"error": "That billing period is not available yet."}

    key = _dedup_key(clerk_id, tier, interval)
    hit = _RECENT_CHECKOUTS.get(key) if not coin_discount else None
    if hit and time.time() - hit[0] < _CHECKOUT_DEDUP_WINDOW_S:
        return {"checkout_url": hit[1], "session_id": hit[2], "deduped": True}

    payload = {
        "product_cart": [{"product_id": pid, "quantity": 1}],
        # metadata is how the webhook knows which account paid. The email alone is not
        # enough - a Clerk account can change its primary address.
        "metadata": {"clerk_id": clerk_id, "tier": tier, "interval": interval},
        "return_url": return_url or "",
        "feature_flags": {"allow_discount_code": True},
    }
    # Referral coins: the caller made the code and reserved the coins; the webhook reads
    # these two keys to spend them once the payment succeeds.
    if coin_discount and coin_discount.get("code"):
        payload["discount_codes"] = [coin_discount["code"]]
        payload["metadata"]["coin_redemption"] = coin_discount["code"]
    # India-only extras. Advisory, and deliberately unable to affect the amount: the
    # price still comes from Dodo's billing-country resolution, which a VPN cannot touch.
    # All this can do is offer UPI (which never renders unless the session asks for it)
    # and raise the e-mandate ceiling so a large first debit is actually authorised.
    if (country or "").upper() == "IN":
        payload["allowed_payment_method_types"] = list(INDIA_PAYMENT_METHODS)
        ceiling = mandate_ceiling_paise(tier, interval)
        if ceiling:
            payload["mandate_min_amount_inr_paise"] = ceiling
    if cancel_url:
        payload["cancel_url"] = cancel_url
    if email:
        payload["customer"] = {"email": email, "name": name or email.split("@")[0]}
    # Deliberately NOT sending billing_currency. Doing so would let our IP guess override
    # the billing-country resolution, which is the one part of this that a VPN can't
    # touch - see the module docstring.
    try:
        resp = _api("POST", "/checkouts", payload)
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", "replace")[:400]
        log.warning(f"Dodo checkout failed ({e.code}): {detail}")
        return {"error": "Could not start checkout. Please try again."}
    except Exception as e:
        log.warning(f"Dodo checkout failed: {e}")
        return {"error": "Could not start checkout. Please try again."}
    url = resp.get("checkout_url")
    if not url:
        return {"error": "Checkout session did not return a URL."}
    session_id = resp.get("session_id", "")
    _RECENT_CHECKOUTS[key] = (time.time(), url, session_id)
    return {"checkout_url": url, "session_id": session_id}


# ---------------------------------------------------------------------------
# WEBHOOK
# ---------------------------------------------------------------------------
# Which events mean "this account now has / no longer has" a paid plan. Dodo emits the
# subscription lifecycle under these types.
ACTIVATING_EVENTS = {"subscription.active", "subscription.renewed", "subscription.plan_changed",
                     "subscription.unpaused", "subscription.updated"}
DEACTIVATING_EVENTS = {"subscription.cancelled", "subscription.canceled",
                       "subscription.expired", "subscription.failed",
                       "subscription.on_hold", "subscription.paused"}
# Money went back to the customer: access must go with it. A refunded long-term plan used
# to keep its tier, because these events matched neither set above.
REVOKING_EVENTS = {"refund.succeeded", "dispute.lost", "dispute.accepted"}
# Everything the webhook reconciles on. Anything else is acknowledged and ignored.
RELEVANT_EVENTS = ACTIVATING_EVENTS | DEACTIVATING_EVENTS | REVOKING_EVENTS


def tier_for_product(product_id_: str) -> str:
    """The tier a Dodo product id sells, from OUR config - or "" if it isn't ours."""
    for key, pid in list(PRODUCT_IDS.items()) + list(LEGACY_PRODUCT_IDS.items()):
        if pid and pid == product_id_:
            return key.split("_")[0]
    return ""


def list_subscriptions(customer_id: str) -> list:
    """Every subscription Dodo holds for one customer (all statuses). Raises on failure:
    the caller must not mistake "Dodo was unreachable" for "no subscriptions"."""
    out, page = [], 0
    while page < 10:
        resp = _api("GET", f"/subscriptions?customer_id={urllib.parse.quote(customer_id)}"
                           f"&page_size=100&page_number={page}")
        items = resp.get("items") or []
        out.extend(items)
        if len(items) < 100:
            break
        page += 1
    return out


def entitlement_from_subscriptions(subs: list) -> tuple[str, str]:
    """(tier, subscription_id) the account is entitled to right now.

    Reconciled from Dodo's CURRENT state rather than from whichever event arrived last.
    Trusting events one at a time had three failure modes, all seen in test data:
      * two live subscriptions (Pro, then Ultimate bought on top): each renewal or cancel
        of the older one overwrote the plan of the one being paid for;
      * events arriving out of order (an `active` retried after a `cancelled`) left a
        cancelled customer paid for ever;
      * a refund/chargeback left the plan in place.
    The highest tier among subscriptions that still carry access wins.
    """
    rank = {"pro": 1, "ultimate": 2}
    best, best_sub = "free", ""
    for s in subs or []:
        if str(s.get("status", "")).lower() not in ENTITLED_STATUSES:
            continue
        tier = tier_for_product(s.get("product_id", "")) or \
            str((s.get("metadata") or {}).get("tier", "")).lower()
        if rank.get(tier, 0) > rank.get(best, 0):
            best, best_sub = tier, s.get("subscription_id", "")
    return best, best_sub


def paused_tier(subs: list) -> str:
    """The plan waiting on a payment method ("pro", "ultimate"), or "" when access is on or nothing is on hold.

    In India this is nearly always UPI AutoPay switched off in the customer's own UPI app. Dodo does not
    charge a subscription on hold again; the customer restarts it in the billing portal."""
    if entitlement_from_subscriptions(subs)[0] != "free":
        return ""
    return entitlement_from_subscriptions([{**s, "status": "active"} for s in subs or []
                                           if str(s.get("status", "")).lower() == "on_hold"])[0].replace("free", "")


def save_paused(cur, customer_id: str, tier: str) -> bool:
    """Remember it on the account; the date is when it began. True when that changed something."""
    cur.execute("UPDATE users SET paused_tier = NULLIF(%s, ''), paused_at = CASE WHEN %s = '' THEN NULL ELSE NOW() END "
                "WHERE dodo_customer_id = %s AND COALESCE(paused_tier, '') <> %s;", (tier, tier, customer_id, tier))
    return cur.rowcount > 0


def get_payment(payment_id: str) -> dict:
    return _api("GET", f"/payments/{urllib.parse.quote(payment_id)}")


def cancel_subscription(subscription_id: str, reason: str = "") -> dict:
    body = {"status": "cancelled"}
    if reason:
        body["cancellation_comment"] = reason[:200]
    return _api("PATCH", f"/subscriptions/{urllib.parse.quote(subscription_id)}", body)


def customer_portal_link(customer_id: str, return_url: str = "") -> str:
    """A 24h link to Dodo's hosted portal: cancel, change card, invoices."""
    qs = f"?return_url={urllib.parse.quote(return_url, safe='')}" if return_url else ""
    resp = _api("POST", f"/customers/{urllib.parse.quote(customer_id)}/customer-portal/session{qs}")
    return resp.get("link", "")


def change_plan(subscription_id: str, tier: str, interval: str = "monthly",
                return_url: str = "") -> dict:
    """Move an existing subscription to another plan instead of selling a second one.
    Prorated immediately, and refused (not applied) if the extra charge fails."""
    pid = product_id(tier, interval)
    if not pid:
        return {"error": "That plan is not available."}
    path = f"/subscriptions/{urllib.parse.quote(subscription_id)}/change-plan"
    body = {"product_id": pid, "quantity": 1,
            "proration_billing_mode": "prorated_immediately",
            "on_payment_failure": "prevent_change",
            "metadata": {"tier": tier, "interval": interval}}
    # Why a hosted payment link first: the saved mandate is registered at the OLD plan's
    # price (mandate_ceiling_paise), so charging the prorated Ultimate difference to it
    # fails instantly with LIMIT_EXCEEDED ("order created, immediately failed" - seen on
    # every UPI Pro -> Ultimate attempt, 2026-11-13/14). A checkout link lets the customer
    # authorise the new amount. Needs the Dodo business capability
    # allow_plan_change_via_payment_link; a 422 means it is off, so fall back to the
    # saved-method charge (still right for cards with a high mandate).
    attempts = (("link", {**body, "collect_via_payment_link": True,
                          "cancel_older_payment_link": True,
                          **({"return_url": return_url} if return_url else {})}),
                ("saved_method", body))
    resp, last = {}, ""
    for mode, payload in attempts:
        try:
            resp = _api("POST", path, payload)
            log.info("dodo change-plan ok sub=%s tier=%s interval=%s mode=%s payment_id=%s "
                     "has_link=%s", subscription_id, tier, interval, mode,
                     resp.get("payment_id"), bool(resp.get("payment_link")))
            break
        except urllib.error.HTTPError as e:
            last = e.read().decode("utf-8", "replace")[:300]
            log.warning("dodo change-plan failed sub=%s tier=%s mode=%s status=%s body=%s",
                        subscription_id, tier, mode, e.code, last)
            if mode == "link" and e.code == 422:
                continue  # capability off / option rejected: try the saved method
            if "PENDING_PLAN_CHANGE_EXISTS" in last or "PLAN_CHANGE_PAYMENT_IN_PROGRESS" in last:
                return {"error": "An upgrade payment is still processing. Approve it in your "
                                 "UPI/bank app, or wait about 10 minutes and try again.",
                        "code": "plan_change_in_progress"}
            return {"error": "Could not change your plan. Please try again."}
        except Exception as e:
            log.warning("dodo change-plan error sub=%s mode=%s: %s", subscription_id, mode, e)
            return {"error": "Could not change your plan. Please try again."}
    else:
        return {"error": "Could not change your plan. Please try again."}
    return {"changed": True, "payment_link": resp.get("payment_link") or ""}


def event_identity(event: dict) -> dict:
    """What an event says about who it concerns: clerk_id, customer_id, subscription_id,
    payment_id. Subscription and payment payloads both carry `customer` and `metadata`;
    refunds and disputes carry only `payment_id`, resolved by the caller."""
    data = (event or {}).get("data") or {}
    if not isinstance(data, dict):
        data = {}
    meta = data.get("metadata") or {}
    cust = data.get("customer") or {}
    return {
        "type": str(event.get("type") or event.get("event_type") or "").lower(),
        "clerk_id": str(meta.get("clerk_id") or "").strip(),
        "customer_id": str((cust.get("customer_id") if isinstance(cust, dict) else "")
                           or data.get("customer_id") or "").strip(),
        "subscription_id": str(data.get("subscription_id") or "").strip(),
        "payment_id": str(data.get("payment_id") or "").strip(),
        "is_partial": bool(data.get("is_partial", False)),
        "tier": str(meta.get("tier") or "").strip().lower(),
        "coin_redemption": str(meta.get("coin_redemption") or "").strip(),
    }


def tier_from_event_only(ident: dict, current: str) -> str:
    """Last-resort tier when Dodo's API can't be asked: what this one event implies."""
    if ident["type"] in REVOKING_EVENTS or ident["type"] in DEACTIVATING_EVENTS:
        return "free"
    if ident["type"] in ACTIVATING_EVENTS:
        return ident["tier"] if ident["tier"] in ("pro", "ultimate") else (current or "pro")
    return current


def startup_check() -> None:
    """One read-only call at boot so a mis-set key/environment is a loud log line at
    deploy time, not a stream of generic checkout failures after launch."""
    if not API_KEY or not PRODUCT_IDS.get("pro"):
        return
    try:
        _api("GET", f"/products/{urllib.parse.quote(PRODUCT_IDS['pro'])}", timeout=8)
        log.info("Dodo: %s key OK, product %s reachable", ENVIRONMENT, PRODUCT_IDS["pro"])
        warm_live_prices(block=True)             # the annual prices the page shows
    except urllib.error.HTTPError as e:
        log.error("Dodo startup check FAILED (%s) - DODO_API_KEY / DODO_ENVIRONMENT=%s / "
                  "DODO_PRODUCT_PRO do not match. Every checkout will fail.", e.code, ENVIRONMENT)
    except Exception as e:
        log.warning("Dodo startup check could not reach %s: %s", API_BASE, e)


def plan_change_from_event(event: dict) -> tuple[str, str] | None:
    """(clerk_id, new_tier) for a subscription event, or None if it isn't one.

    Downgrades resolve to "free". The tier comes from our own metadata rather than from
    the product name, so renaming a product in the Dodo dashboard cannot silently change
    who gets what.
    """
    if not isinstance(event, dict):
        return None
    etype = str(event.get("type") or event.get("event_type") or "").lower()
    data = event.get("data") or {}
    if not isinstance(data, dict):
        return None
    meta = data.get("metadata") or {}
    clerk_id = str(meta.get("clerk_id") or "").strip()
    if not clerk_id:
        return None
    if etype in ACTIVATING_EVENTS:
        tier = str(meta.get("tier") or "pro").strip().lower()
        return clerk_id, (tier if tier in ("pro", "ultimate") else "pro")
    if etype in DEACTIVATING_EVENTS:
        return clerk_id, "free"
    return None


# ---------------------------------------------------------------------------
# ONE-TIME SETUP
# ---------------------------------------------------------------------------
# How often each interval's product charges. The subscription PERIOD is always 20 years:
# Dodo treats period == frequency as a single cycle that then goes `expired` (which cannot
# be reactivated) instead of renewing - its own integration guide recommends 20 years.
PAYMENT_FREQUENCY = {"monthly": (1, "Month"), "annual": (1, "Year")}
SUBSCRIPTION_PERIOD = (20, "Year")


def formula_amount(band: str, tier: str, interval: str) -> int:
    """The amount this file's arithmetic gives: the band's monthly price x months x (1 -
    discount). Monthly prices are set here (sync_products pushes them to Dodo)."""
    iv = INTERVALS[interval]
    return int(round(PRICE_BANDS[band][tier] * iv["months"] * (1 - iv["discount"])))


# Prices set in the Dodo dashboard rather than in this file. The owner re-priced the annual
# products in Dodo on 2026-12-22, so for those the page must show Dodo's amounts, or the page
# and the charge disagree. Read from the products themselves (base price plus each country's
# localized price), cached LIVE_TTL_S, refreshed in the background so no page waits on Dodo.
DODO_PRICED_INTERVALS = ("annual",)
LIVE_TTL_S = 6 * 3600
_LIVE: dict = {"at": 0.0, "prices": {}}
_LIVE_LOCK = threading.Lock()


def read_live_prices() -> dict:
    """{(tier, interval): {"base": (currency, amount), "cc": {"IN": (currency, amount), ...}}}
    for every configured Dodo-priced product. Raises on an API failure."""
    out = {}
    for tier in ("pro", "ultimate"):
        for interval in DODO_PRICED_INTERVALS:
            pid = product_id(tier, interval)
            if not pid:
                continue
            prod = _api("GET", f"/products/{urllib.parse.quote(pid)}", timeout=10)
            price = prod.get("price") or {}
            rules = _api("GET", f"/products/{urllib.parse.quote(pid)}/localized-prices",
                         timeout=10).get("items", [])
            # A rule is either for one country (mode by_country, country_code set) or for
            # every buyer paying in a currency (mode by_currency). Amounts are in the
            # currency's lowest unit, as the product's own price is.
            out[(tier, interval)] = {
                "base": (price.get("currency"), int(price.get("price") or 0)),
                "cc": {str(r["country_code"]).upper(): (r.get("currency"), int(r["amount"]))
                       for r in rules if r.get("country_code") and r.get("amount") is not None},
                "cur": {str(r.get("currency") or "").upper(): int(r["amount"])
                        for r in rules if not r.get("country_code") and r.get("currency")
                        and r.get("amount") is not None},
            }
    return out


def _refresh_live():
    try:
        prices = read_live_prices()
        with _LIVE_LOCK:
            _LIVE.update(at=time.time(), prices=prices)
    except Exception as e:                       # keep the last good read (or the formula)
        with _LIVE_LOCK:
            _LIVE["at"] = time.time() - LIVE_TTL_S + 300      # retry in five minutes
        log.warning("Dodo live prices not read: %s", e)


def warm_live_prices(block: bool = False):
    """Start a refresh when the cache is stale. Never blocks a page unless asked to."""
    if not is_configured() or time.time() - _LIVE["at"] < LIVE_TTL_S:
        return
    with _LIVE_LOCK:
        if time.time() - _LIVE["at"] < LIVE_TTL_S:
            return
        _LIVE["at"] = time.time()                 # one refresh at a time
    if block:
        _refresh_live()
    else:
        threading.Thread(target=_refresh_live, daemon=True).start()


def live_amount(band: str, tier: str, interval: str):
    """Dodo's own amount for this band's country, in this file's minor units, or None.
    The base (USD) price stands for the "high" band. A rule in another currency than the
    band's is not used: the page would show one currency and the till charge another."""
    if interval not in DODO_PRICED_INTERVALS:
        return None
    rec = _LIVE["prices"].get((tier, interval))
    if not rec:
        return None
    want = PRICE_BANDS[band]["currency"]
    if band == "high":
        cur, amount = rec["base"]
    else:
        country = LEGACY_BANDS.get(band, band).upper()
        cur, amount = rec["cc"].get(country, (None, None))
        if amount is None and want in rec.get("cur", {}):     # a currency-wide rule
            cur, amount = want, rec["cur"][want]
    if not amount or cur != want:
        return None
    return amount


def interval_amount(band: str, tier: str, interval: str) -> int:
    """Amount in minor units for one charge, tax included: Dodo's own price for intervals
    priced in Dodo (when read), else this file's arithmetic. pricing_table() and the
    mandate use this, so the page and the charge cannot disagree."""
    live = live_amount(band, tier, interval)
    return live if live is not None else formula_amount(band, tier, interval)


def _env_name(tier: str, interval: str) -> str:
    return "DODO_PRODUCT_" + (tier if interval == "monthly" else f"{tier}_{interval}").upper()


def create_products(dry_run: bool = True) -> int:
    """Create the six subscription products (2 tiers x 3 intervals), once, and print ids.

    Separate from sync_products() on purpose: creating a product is not
    idempotent, so running it twice leaves duplicates that both look valid in the
    dashboard. Products whose env var is already set are skipped, so a re-run only fills
    gaps. Prints the DODO_PRODUCT_* lines for the deployment .env.
    """
    if not API_KEY:
        print("DODO_API_KEY not set.")
        return 1
    made = {}
    for tier, interval in [(t, i) for t in ("pro", "ultimate") for i in INTERVALS]:
        if product_id(tier, interval):
            print(f"{_env_name(tier, interval)} already set - skipping")
            continue
        freq_count, freq_unit = PAYMENT_FREQUENCY[interval]
        name = f"Guaq AI {tier.title()} ({INTERVALS[interval]['label']})"
        body = {
            "name": name,
            "description": " · ".join(PLAN_FEATURES[tier]),
            "tax_category": "saas",
            # Base price is the high band. Localized prices for the banded countries are
            # added by sync_products(); `by_country` resolves between them from the billing
            # country of the payment method.
            "price": {
                "type": "recurring_price",
                "price": formula_amount("high", tier, interval),
                "currency": "USD",
                "discount": 0,
                # Dodo's own PPP is a business-wide percentage-off-base-price table
                # (Settings -> Business -> Purchasing Power Parity) that also requires
                # "Adaptive Currency" turned on for the whole account - turning PPP on
                # for these products would opt them into whatever percentages are set
                # there, for every country Dodo has a percentage for, not just the ones
                # we've verified. We want exact advertised prices (₹199, €19, ...), so
                # the split is done entirely with localized prices instead (one fixed
                # rule per country, kept in step by sync_products()) and this stays
                # off. Confirmed against Dodo's docs 2026-09-28: Localized Pricing and
                # PPP/Adaptive Currency are independent, so this choice doesn't block
                # ever turning PPP on for some other product later.
                "purchasing_power_parity": False,
                "payment_frequency_count": freq_count,
                "payment_frequency_interval": freq_unit,
                "subscription_period_count": SUBSCRIPTION_PERIOD[0],
                "subscription_period_interval": SUBSCRIPTION_PERIOD[1],
                "trial_period_days": 0,
                "tax_inclusive": True,
            },
            "pricing_mode": "by_country",
        }
        if dry_run:
            print(f"would create {name}: {json.dumps(body['price'])}")
            continue
        try:
            resp = _api("POST", "/products", body)
        except urllib.error.HTTPError as e:
            print(f"{name}: {e.code} {e.read().decode('utf-8', 'replace')[:500]}")
            break      # still print what WAS made, or it is orphaned in the dashboard
        made[_env_name(tier, interval)] = resp.get("product_id", "")
        print(f"created {name} -> {made[_env_name(tier, interval)]}")
    if made:
        print("\nAdd to the deployment .env:")
        for env, pid in made.items():
            print(f"  {env}={pid}")
    elif dry_run:
        print("\ndry run - pass --apply to create")
    return 0


def sync_products(dry_run: bool = True) -> int:
    """Make each live product match this file, and fix the rules under it.

    Per product: USD base price, purchasing_power_parity off (Dodo's own percentage table
    would override our prices), tax_inclusive on, a 20-year subscription period (a period
    equal to the billing frequency ends the subscription after one cycle), and
    pricing_mode = by_country. Then one localized price per banded country: amounts are
    updated in place, a rule whose currency changed is archived and recreated (Dodo does
    not allow currency or country to change on a rule), and rules for countries that left
    their band are archived.

    Countries with no rule fall back to the USD base price, which is the "high" band.
    Idempotent: a re-run changes nothing that already matches. Dry run reads only.
    """
    if not is_configured():
        print("DODO_API_KEY / DODO_PRODUCT_PRO / DODO_PRODUCT_ULTIMATE not set.")
        return 1
    errors = 0
    for tier, interval in [(t, i) for t in ("pro", "ultimate") for i in INTERVALS]:
        pid = product_id(tier, interval)
        if not pid:
            print(f"\n{_env_name(tier, interval)} not set - skipping")
            continue
        print(f"\n{tier} {interval}  ({pid})")
        if interval in DODO_PRICED_INTERVALS:
            # Priced in the Dodo dashboard by the owner; this file reads those prices
            # (read_live_prices) and must never write over them.
            print("  priced in Dodo - left as set (see DODO_PRICED_INTERVALS)")
            continue
        freq_count, freq_unit = PAYMENT_FREQUENCY[interval]
        price = {
            "type": "recurring_price", "price": formula_amount("high", tier, interval),
            "currency": PRICE_BANDS["high"]["currency"], "discount": 0,
            "purchasing_power_parity": False, "tax_inclusive": True,
            "payment_frequency_count": freq_count, "payment_frequency_interval": freq_unit,
            "subscription_period_count": SUBSCRIPTION_PERIOD[0],
            "subscription_period_interval": SUBSCRIPTION_PERIOD[1],
            "trial_period_days": 0,
        }
        if dry_run:
            print(f"  would PATCH price {json.dumps(price)} and pricing_mode=by_country")
        else:
            try:
                _api_paced("PATCH", f"/products/{pid}", {"price": price, "pricing_mode": "by_country"})
                print("  price, PPP off, tax inclusive, 20y period, pricing_mode=by_country")
            except urllib.error.HTTPError as e:
                errors += 1
                print(f"  PATCH product: {e.code} {e.read().decode('utf-8', 'replace')[:160]}")
                continue

        listed = _api_paced("GET", f"/products/{pid}/localized-prices?page_size=100").get("items", [])
        rules = {r.get("country_code"): r for r in listed}
        wanted = {}
        for band in LOCALIZED_BANDS:
            wanted[band.upper()] = (PRICE_BANDS[band]["currency"], formula_amount(band, tier, interval))
        counts = {"ok": 0, "patched": 0, "recreated": 0, "created": 0, "archived": 0}
        for cc, (currency, amount) in sorted(wanted.items()):
            have = rules.get(cc)
            same_currency = bool(have) and have.get("currency") == currency
            if same_currency and int(have.get("amount", -1)) == amount:
                counts["ok"] += 1
                continue
            if dry_run:
                counts["patched" if same_currency else ("recreated" if have else "created")] += 1
                continue
            try:
                if same_currency:
                    _api_paced("PATCH", f"/products/{pid}/localized-prices/{have['id']}", {"amount": amount})
                    counts["patched"] += 1
                    continue
                if have:
                    _api_paced("DELETE", f"/products/{pid}/localized-prices/{have['id']}")
                _api_paced("POST", f"/products/{pid}/localized-prices",
                     {"currency": currency, "country_code": cc, "amount": amount})
                counts["recreated" if have else "created"] += 1
            except urllib.error.HTTPError as e:
                errors += 1
                print(f"  {cc}: {e.code} {e.read().decode('utf-8', 'replace')[:160]}")
        for cc, have in rules.items():
            if cc in wanted:
                continue
            counts["archived"] += 1
            if not dry_run:
                try:
                    _api_paced("DELETE", f"/products/{pid}/localized-prices/{have['id']}")
                except urllib.error.HTTPError as e:
                    errors += 1
                    print(f"  archive {cc}: {e.code}")
        print(f"  {len(wanted)} banded countries: {counts}" + ("  (dry run)" if dry_run else ""))
    if dry_run:
        print("\ndry run - pass --apply to write")
    return 1 if errors else 0


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--create-products", action="store_true",
                    help="create the six subscription products (run once; skips ones already set)")
    ap.add_argument("--setup", action="store_true", help="sync products and localized prices to this file")
    ap.add_argument("--apply", action="store_true", help="actually write (default: dry run)")
    args = ap.parse_args()
    if args.create_products:
        raise SystemExit(create_products(dry_run=not args.apply))
    if args.setup:
        raise SystemExit(sync_products(dry_run=not args.apply))
    print(json.dumps(pricing_table(resolve_price_band("IN")), indent=2, ensure_ascii=False))
    print(json.dumps(pricing_table(resolve_price_band("US")), indent=2, ensure_ascii=False))
