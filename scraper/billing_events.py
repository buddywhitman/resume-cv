"""What a verified Dodo webhook means for product analytics (BL-02).

The browser sees a click on Upgrade and then loses the visitor to Dodo's checkout. Whether
money moved, was refused, was refunded or stopped recurring arrives later as a webhook on
another connection, keyed to the Clerk id we put in the checkout metadata. This module
turns one such event into the analytics event and person properties PostHog needs for
revenue analytics, conversion funnels and payer reconciliation (BL-01):

    payment.succeeded              -> payment_succeeded       revenue = +amount
    payment.failed, subscription.failed, subscription.on_hold
                                   -> payment_failed
    subscription.active            -> subscription_started
    subscription.renewed           -> subscription_renewed
    subscription.cancelled/expired -> subscription_cancelled  (reason = the Dodo type)
    refund.succeeded               -> refund_issued           revenue = -amount
    dispute.lost/accepted          -> dispute_lost            revenue = -amount

`revenue` is in major units of `currency` (PostHog revenue analytics reads those two
properties and converts currencies itself); `amount_minor` keeps Dodo's integer. Person
properties: plan / plan_tier / billing / billing_interval / paid_at, and first_paid_at
via $set_once. Pure functions, no I/O: the webhook calls `analytics_for` and sends.
"""
from __future__ import annotations

import datetime

_EVENT_NAMES = {
    "payment.succeeded": "payment_succeeded",
    "payment.failed": "payment_failed",
    "subscription.failed": "payment_failed",
    "subscription.on_hold": "payment_failed",
    "subscription.active": "subscription_started",
    "subscription.renewed": "subscription_renewed",
    "subscription.cancelled": "subscription_cancelled",
    "subscription.canceled": "subscription_cancelled",
    "subscription.expired": "subscription_cancelled",
    "refund.succeeded": "refund_issued",
    "dispute.lost": "dispute_lost",
    "dispute.accepted": "dispute_lost",
}

# Dodo amounts are integers in the currency's minor unit. These have no minor unit.
_ZERO_DECIMAL = {"JPY", "KRW", "VND", "CLP", "ISK", "UGX", "XAF", "XOF", "PYG", "RWF", "KMF",
                 "GNF", "DJF", "BIF", "VUV", "XPF", "MGA"}

_INTERVALS = {"month": "monthly", "monthly": "monthly", "year": "yearly", "yearly": "yearly",
              "annual": "yearly", "annually": "yearly"}


def event_name(dodo_type: str) -> str:
    return _EVENT_NAMES.get((dodo_type or "").lower(), "")


def major_units(amount_minor, currency: str):
    try:
        n = int(amount_minor)
    except (TypeError, ValueError):
        return None
    return float(n) if (currency or "").upper() in _ZERO_DECIMAL else round(n / 100.0, 2)


def _interval(data: dict, meta: dict) -> str:
    raw = str(meta.get("interval") or data.get("payment_frequency_interval")
              or data.get("subscription_period_interval") or "").strip().lower()
    return _INTERVALS.get(raw, raw[:16])


def event_time(evt: dict):
    """The provider's own time for the event, so a retried delivery dedupes in PostHog."""
    raw = (evt or {}).get("timestamp") or ""
    try:
        return datetime.datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except ValueError:
        return None


def analytics_for(evt: dict, ident: dict, clerk_id: str = "") -> dict | None:
    """{"event", "distinct_id", "properties", "set", "set_once"} for one Dodo event, or
    None when the event is not a billing fact worth recording."""
    name = event_name(ident.get("type", ""))
    if not name:
        return None
    data = (evt or {}).get("data") or {}
    if not isinstance(data, dict):
        data = {}
    meta = data.get("metadata") or {}
    if not isinstance(meta, dict):
        meta = {}
    currency = str(data.get("currency") or data.get("refund_currency") or "").upper()[:3]
    minor = data.get("total_amount")
    if minor is None:
        minor = data.get("amount")
    if minor is None:
        minor = data.get("recurring_pre_tax_amount")
    major = major_units(minor, currency)
    tier = (ident.get("tier") or str(meta.get("tier") or "")).lower()
    interval = _interval(data, meta)
    props = {
        "dodo_event": ident.get("type"),
        "plan_tier": tier or None,
        "billing_interval": interval or None,
        "currency": currency or None,
        "amount_minor": minor if isinstance(minor, int) else None,
        "payment_method": data.get("payment_method"),
        "subscription_id": ident.get("subscription_id") or None,
        "payment_id": ident.get("payment_id") or None,
        "coin_redemption": bool(ident.get("coin_redemption")),
        "coupon": data.get("discount_id") or meta.get("discount_code") or None,
        "source": "webhook",
    }
    if name == "payment_failed":
        props.update(error_code=data.get("error_code"), charge_type=data.get("charge_type"))
    if name == "subscription_cancelled":
        props["reason"] = ident.get("type")
    if name in ("refund_issued",):
        props["is_partial"] = bool(ident.get("is_partial"))
    if major is not None and name in ("payment_succeeded", "refund_issued", "dispute_lost"):
        # PostHog revenue analytics: `revenue` + `currency` on the event.
        props["revenue"] = major if name == "payment_succeeded" else -abs(major)
    props = {k: v for k, v in props.items() if v is not None}

    when = event_time(evt)
    day = (when or datetime.datetime.now(datetime.timezone.utc)).date().isoformat()
    set_, set_once = {"billing": "dodo"}, {}
    if name in ("payment_succeeded", "subscription_started", "subscription_renewed"):
        if tier:
            set_.update(plan=tier, plan_tier=tier)
        if interval:
            set_["billing_interval"] = interval
        if name == "payment_succeeded":
            set_["paid_at"] = day
            set_once["first_paid_at"] = day
            # BL-01: who pays with money and who was given the plan. A Dodo payment is
            # self-serve; one paid entirely with referral coins is not revenue.
            set_["plan_source"] = "coins" if ident.get("coin_redemption") else "self_serve"
    elif name in ("subscription_cancelled", "refund_issued", "dispute_lost"):
        set_["cancelled_at" if name == "subscription_cancelled" else "refunded_at"] = day
    elif name == "payment_failed":
        set_["last_payment_failed_at"] = day
    distinct = clerk_id or ident.get("clerk_id") or ident.get("customer_id") or "dodo"
    return {"event": name, "distinct_id": distinct, "properties": props,
            "set": set_, "set_once": set_once, "timestamp": when}
