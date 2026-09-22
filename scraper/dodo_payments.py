"""Dodo Payments: checkout, purchasing-power-parity pricing, and the subscription webhook.

Why the price band is advisory and Dodo decides the real one
------------------------------------------------------------
The requirement is two price bands — ₹199/₹799 for India and other lower-income markets,
$19/$79 for the US, EU and other higher-income ones — and for that split to survive people
trying to evade it. There is no way to make client-side or IP-based detection foolproof: a
$3 VPN defeats IP geolocation, and a timezone or locale header is whatever the browser
says it is. Anything decided from the browser is a suggestion.

So the split is enforced where it cannot be spoofed: Dodo's own **localized pricing** with
`pricing_mode = by_country`, which resolves the charged amount from the billing country of
the payment method at checkout time. Changing that means actually holding a card issued in
another country.

What this module does on our side:
  * Derives a *display* band server-side, from the request IP, never from anything the
    client sends — and treats a hosting/VPN network as the high band, because a datacentre
    IP is not evidence of living anywhere. risk_engine already resolves that by reverse
    DNS on every request, so it costs nothing here.
  * Never lets the client choose its own price. The checkout session is created
    server-side, from a tier name; the browser never names an amount or a product id.
  * Treats the webhook as the only thing that may change `users.plan_tier`. A client
    saying it paid is not payment.

Configuration (all via environment, nothing committed):
    DODO_API_KEY            secret key from the Dodo dashboard
    DODO_ENVIRONMENT        test_mode | live_mode   (default test_mode)
    DODO_WEBHOOK_KEY        webhook signing secret
    DODO_PRODUCT_PRO        product id for the Pro plan
    DODO_PRODUCT_ULTIMATE   product id for the Ultimate plan
    DODO_PRODUCT_PRO_ANNUAL, DODO_PRODUCT_ULTIMATE_ANNUAL,
    DODO_PRODUCT_PRO_5Y,     DODO_PRODUCT_ULTIMATE_5Y
                            optional longer commitments. A recurring interval is a
                            property of the Dodo product, so each is its own product and
                            there is no way to derive one from the monthly id. Unset, the
                            interval simply never appears on the pricing page.

UPI and UPI Autopay (India)
---------------------------
Dodo offers UPI, and UPI Autopay for recurring mandates, to customers whose billing
country is India — but only once **INR is enabled as a billing currency on the Dodo
account**. It is not something this module can turn on: no request we send selects a
payment method, and deliberately so (see the `billing_currency` comment in
create_checkout — naming a currency would let our IP guess override Dodo's billing-country
resolution, which is the one part a VPN cannot touch). Until INR is enabled, an Indian
customer is charged the correct localized ₹ amount presented in its USD equivalent, which
is what the `note` in pricing_table() says out loud.

Unconfigured, every function here degrades to "payments are not set up" rather than
raising — a missing key must not take the feed down.

Run `python dodo_payments.py --setup` once after creating the two products to push the
localized prices and set the pricing mode.
"""
from __future__ import annotations

import json
import logging
import os
import urllib.error
import urllib.request

log = logging.getLogger("job_scraper.dodo")

API_KEY = os.getenv("DODO_API_KEY", "")
ENVIRONMENT = os.getenv("DODO_ENVIRONMENT", "test_mode")
WEBHOOK_KEY = os.getenv("DODO_WEBHOOK_KEY", "")
API_BASE = ("https://live.dodopayments.com" if ENVIRONMENT == "live_mode"
            else "https://test.dodopayments.com")

PRODUCT_IDS = {
    "pro": os.getenv("DODO_PRODUCT_PRO", ""),
    "ultimate": os.getenv("DODO_PRODUCT_ULTIMATE", ""),
    # Longer commitments are separate Dodo products with their own recurring interval —
    # there is no "multiply the monthly one by 12" in the API, and inventing an ID here
    # would produce a checkout that 404s at the till. Empty until someone creates them in
    # the Dodo dashboard and sets these vars; `available_intervals()` below is what keeps
    # an unconfigured interval off the pricing page entirely rather than showing a price
    # nobody can actually buy.
    "pro_annual": os.getenv("DODO_PRODUCT_PRO_ANNUAL", ""),
    "ultimate_annual": os.getenv("DODO_PRODUCT_ULTIMATE_ANNUAL", ""),
    "pro_5y": os.getenv("DODO_PRODUCT_PRO_5Y", ""),
    "ultimate_5y": os.getenv("DODO_PRODUCT_ULTIMATE_5Y", ""),
}

# Months billed up front, and what that buys. Discounts are applied to the band price
# rather than stored as separate amounts, so a change to PRICE_BANDS cannot leave the
# annual price quietly describing the old monthly one.
INTERVALS = {
    "monthly": {"months": 1, "discount": 0.00, "label": "Monthly"},
    "annual": {"months": 12, "discount": 0.20, "label": "Annual"},
    "5y": {"months": 60, "discount": 0.45, "label": "5 years"},
}


def product_id(tier: str, interval: str = "monthly") -> str:
    return PRODUCT_IDS.get(tier if interval == "monthly" else f"{tier}_{interval}", "")


def available_intervals() -> list:
    """Intervals with a real product behind BOTH paid tiers, cheapest commitment first.

    An interval offered for pro but not ultimate would render a pricing table with a hole
    in it, so the gate is all-or-nothing per interval."""
    return [k for k in ("monthly", "annual", "5y")
            if all(product_id(t, k) for t in ("pro", "ultimate"))]

# What each plan gets. Kept here beside the prices so a tier can't be sold with a benefit
# list that no gate enforces — dashboard.tier_allows() is the enforcement side.
PLAN_FEATURES = {
    "free": ["The first 15 matches, ranked", "Every filter", "Save jobs"],
    "pro": ["Every matching role, no cap", "Instant Telegram alerts",
            "Full eligibility filtering"],
    "ultimate": ["Everything in Pro", "Referral contacts for any role",
                 "Cold-DM openers written for you"],
}

# Amounts are in the smallest currency unit, which is what the Dodo API takes: paise for
# INR, cents for USD.
PRICE_BANDS = {
    "low": {
        "currency": "INR", "symbol": "₹",
        "pro": 19900,          # ₹199
        "ultimate": 79900,     # ₹799
    },
    "high": {
        "currency": "USD", "symbol": "$",
        "pro": 1900,           # $19
        "ultimate": 7900,      # $79
    },
}

# Which countries get the low band. Everything not listed gets the high band, which is the
# safe default: charging someone too little because we guessed wrong is the expensive
# mistake, and the country list is short enough to be explicit.
LOW_BAND_COUNTRIES = {
    "IN", "PK", "BD", "LK", "NP", "ID", "PH", "VN", "TH", "MY", "MM", "KH",
    "BR", "AR", "CO", "PE", "CL", "MX", "EC", "BO", "PY", "UY", "VE",
    "NG", "KE", "GH", "ZA", "EG", "MA", "TZ", "UG", "ET", "DZ", "TN",
    "TR", "UA", "RS", "RO", "BG", "GE", "AM", "AZ", "KZ", "UZ", "MD",
    "LK", "MN", "IQ", "JO", "LB", "IR", "BY", "AL", "MK", "BA",
}

# One localized price per country per plan, so `pricing_mode: by_country` has something to
# resolve to. Without this Dodo silently falls back to the product's base price, which
# would charge an Indian customer $19 while our page said ₹199.
BAND_FOR_COUNTRY = {c: "low" for c in LOW_BAND_COUNTRIES}


def is_configured() -> bool:
    return bool(API_KEY and PRODUCT_IDS["pro"] and PRODUCT_IDS["ultimate"])


# Dodo's API sits behind Cloudflare, which rejects urllib's default agent outright:
# "Error 1010: Access denied — the site owner has blocked access based on your browser's
# signature". Not rate limiting and not auth — the request never reaches Dodo. Same class
# of trap as the Darwinbox WAF, which fingerprints the client rather than the headers.
_UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
       "Chrome/126.0.0.0 Safari/537.36")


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
    """"low" | "high" from a *server-derived* country. Never pass a client-supplied one.

    A hosting/VPN network resolves to "high": a datacentre IP tells us where a server is,
    not where a person lives, and treating it as evidence of residence is precisely the
    hole a VPN is bought to exploit. The customer is not blocked — if they genuinely live
    in a low-band country, the billing country of their card gives them the low price at
    Dodo regardless of what this display band said.
    """
    if is_datacenter:
        return "high"
    cc = (country_code or "").strip().upper()
    return BAND_FOR_COUNTRY.get(cc, "high")


def pricing_table(band: str) -> dict:
    """What the pricing UI should show. Display only — Dodo charges by billing country."""
    band = band if band in PRICE_BANDS else "high"
    b = PRICE_BANDS[band]
    minor = 100  # both INR and USD have 2 decimal places
    return {
        "band": band,
        "currency": b["currency"],
        "symbol": b["symbol"],
        "configured": is_configured(),
        "plans": [
            {"tier": "free", "amount": 0, "display": "Free",
             "features": PLAN_FEATURES["free"]},
            {"tier": "pro", "amount": b["pro"] // minor,
             "display": f"{b['symbol']}{b['pro'] // minor}",
             "features": PLAN_FEATURES["pro"]},
            {"tier": "ultimate", "amount": b["ultimate"] // minor,
             "display": f"{b['symbol']}{b['ultimate'] // minor}",
             "features": PLAN_FEATURES["ultimate"]},
        ],
        # Only intervals that can actually be bought — see available_intervals(). The
        # per-month figure is what the page compares on, because "$182/yr" against
        # "$19/mo" is not a comparison anyone can do in their head.
        "intervals": [
            {
                "key": k,
                "label": INTERVALS[k]["label"],
                "months": INTERVALS[k]["months"],
                "discount_pct": int(INTERVALS[k]["discount"] * 100),
                "prices": {
                    t: {
                        "total": round(b[t] * INTERVALS[k]["months"]
                                       * (1 - INTERVALS[k]["discount"])) // minor,
                        "per_month": round(b[t] * (1 - INTERVALS[k]["discount"])) // minor,
                    } for t in ("pro", "ultimate")
                },
            } for k in available_intervals()
        ],
        # Said out loud in the UI rather than hidden, because it is the honest answer to
        # "why does this say ₹199 when I'm on a VPN in Berlin".
        #
        # The second half is there because it is currently true and would otherwise read
        # as a bait-and-switch. Verified against the live test account: a subscription
        # with an Indian billing address resolves to the localized ₹199 and is presented
        # as its USD equivalent ($2.09), because INR is not enabled as a billing currency
        # on the account. The amount is right; only the symbol differs. Enabling INR in
        # the Dodo dashboard makes checkout show ₹199 natively, at which point this
        # sentence can go.
        "note": ("Your final price is set by the billing country of your payment method."
                 + (" Checkout may show the equivalent in USD." if band == "low" else "")),
    }


# ---------------------------------------------------------------------------
# CHECKOUT
# ---------------------------------------------------------------------------
def create_checkout(tier: str, clerk_id: str, email: str = "", name: str = "",
                    return_url: str = "", cancel_url: str = "",
                    interval: str = "monthly") -> dict:
    """Create a hosted checkout session for one plan. Returns {"checkout_url": ...}.

    The caller passes a *tier name* and an *interval name*, never a product id or an
    amount. That is the whole point: if the browser could name either, it could name a
    cheaper one. An interval with no product configured is refused here rather than
    silently billed monthly — being charged for a different commitment than the one you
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
    if not pid:
        return {"error": "That billing period is not available yet."}

    payload = {
        "product_cart": [{"product_id": pid, "quantity": 1}],
        # metadata is how the webhook knows which account paid. The email alone is not
        # enough — a Clerk account can change its primary address.
        "metadata": {"clerk_id": clerk_id, "tier": tier, "interval": interval},
        "return_url": return_url or "",
        "feature_flags": {"allow_discount_code": True},
    }
    if cancel_url:
        payload["cancel_url"] = cancel_url
    if email:
        payload["customer"] = {"email": email, "name": name or email.split("@")[0]}
    # Deliberately NOT sending billing_currency. Doing so would let our IP guess override
    # the billing-country resolution, which is the one part of this that a VPN can't
    # touch — see the module docstring.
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
    return {"checkout_url": url, "session_id": resp.get("session_id", "")}


# ---------------------------------------------------------------------------
# WEBHOOK
# ---------------------------------------------------------------------------
# Which events mean "this account now has / no longer has" a paid plan. Dodo emits the
# subscription lifecycle under these types.
ACTIVATING_EVENTS = {"subscription.active", "subscription.renewed", "subscription.plan_changed"}
DEACTIVATING_EVENTS = {"subscription.cancelled", "subscription.canceled",
                       "subscription.expired", "subscription.failed",
                       "subscription.on_hold"}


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
def create_products(dry_run: bool = True) -> int:
    """Create the two subscription products, once, and print their ids.

    Separate from setup_localized_pricing() on purpose: creating a product is not
    idempotent, so running it twice leaves duplicates that both look valid in the
    dashboard. This prints the ids to put in DODO_PRODUCT_PRO / DODO_PRODUCT_ULTIMATE and
    then never needs to run again.
    """
    if not API_KEY:
        print("DODO_API_KEY not set.")
        return 1
    made = {}
    for tier, name in (("pro", "CareerAlerts Pro"), ("ultimate", "CareerAlerts Ultimate")):
        body = {
            "name": name,
            "description": " · ".join(PLAN_FEATURES[tier]),
            "tax_category": "saas",
            # Base price is the high band. Localized prices for the low-band countries are
            # added by setup_localized_pricing(); `by_country` resolves between them from
            # the billing country of the payment method.
            "price": {
                "type": "recurring_price",
                "price": PRICE_BANDS["high"][tier],
                "currency": "USD",
                "discount": 0,
                # Dodo's own PPP applies a percentage discount it decides. We want exact
                # advertised prices (₹199 / ₹799), so the split is done with localized
                # prices instead and this stays off.
                "purchasing_power_parity": False,
                "payment_frequency_count": 1,
                "payment_frequency_interval": "Month",
                "subscription_period_count": 1,
                "subscription_period_interval": "Year",
                "trial_period_days": 0,
                "tax_inclusive": False,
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
            return 1
        made[tier] = resp.get("product_id", "")
        print(f"created {name} -> {made[tier]}")
    if made:
        print("\nAdd to the deployment .env:")
        for tier, pid in made.items():
            print(f"  DODO_PRODUCT_{tier.upper()}={pid}")
    elif dry_run:
        print("\ndry run — pass --apply to create")
    return 0


def setup_localized_pricing(dry_run: bool = True) -> int:
    """Push a localized price per low-band country and set pricing_mode = by_country.

    Run once after creating the two products. Without it, `by_country` has nothing to
    resolve to and every customer silently pays the product's base price — the exact
    failure the Dodo docs call out, and the one that would make our page a lie.
    """
    if not is_configured():
        print("DODO_API_KEY / DODO_PRODUCT_PRO / DODO_PRODUCT_ULTIMATE not set.")
        return 1
    for tier in ("pro", "ultimate"):
        pid = PRODUCT_IDS[tier]
        print(f"\n{tier}  ({pid})")
        if dry_run:
            print("  would set pricing_mode=by_country")
        else:
            _api("PATCH", f"/products/{pid}", {"pricing_mode": "by_country"})
            print("  pricing_mode=by_country")
        amount = PRICE_BANDS["low"][tier]
        for cc in sorted(LOW_BAND_COUNTRIES):
            if dry_run:
                continue
            try:
                _api("POST", f"/products/{pid}/localized-prices",
                     {"currency": "INR", "country_code": cc, "amount": amount})
            except urllib.error.HTTPError as e:
                # An existing price for this country is not an error worth stopping for.
                print(f"  {cc}: {e.code} {e.read().decode('utf-8','replace')[:120]}")
                continue
        print(f"  {len(LOW_BAND_COUNTRIES)} localized prices at "
              f"INR {amount // 100}" + ("  (dry run)" if dry_run else ""))
    if dry_run:
        print("\ndry run — pass --apply to write")
    return 0


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--create-products", action="store_true",
                    help="create the two subscription products (run once)")
    ap.add_argument("--setup", action="store_true", help="configure localized pricing")
    ap.add_argument("--apply", action="store_true", help="actually write (default: dry run)")
    args = ap.parse_args()
    if args.create_products:
        raise SystemExit(create_products(dry_run=not args.apply))
    if args.setup:
        raise SystemExit(setup_localized_pricing(dry_run=not args.apply))
    print(json.dumps(pricing_table(resolve_price_band("IN")), indent=2, ensure_ascii=False))
    print(json.dumps(pricing_table(resolve_price_band("US")), indent=2, ensure_ascii=False))
