"""Dunning email: tell a customer their renewal failed while they can still fix it.

Dodo retries a failed renewal itself. It sends `subscription.past_due` when the first charge
fails (access stays on until `past_due_ends_at`) and `subscription.on_hold` when the grace window
ends (access is revoked). On 2026-12-03, 8 of 25 subscriptions were on hold and 1 was past due,
and nothing told those customers. This sends one plain message per event.

notify() never raises: a failed email must not turn a verified webhook into a 500 that Dodo
retries. The caller sends only for an event it has just recorded, so a redelivery of the same
webhook-id is not mailed twice.
"""
import logging
from datetime import datetime

log = logging.getLogger("job_scraper.dunning")

EVENTS = ("subscription.past_due", "subscription.on_hold")
SETTINGS_HINT = "your Plan settings in the app at jobs.guaqai.me"


def _day(value) -> str:
    """'2026-12-20T10:00:00Z' -> '20 Dec 2026'; '' when it cannot be read."""
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).strftime("%d %b %Y").lstrip("0")
    except (TypeError, ValueError):
        return ""


def message(event_type: str, data: dict, portal_url: str = "") -> tuple[str, str] | None:
    """(title, body) for an event that needs one, else None."""
    way = (f"Update your card here (the link works for 24 hours): {portal_url}"
           if portal_url else f"Update your card in {SETTINGS_HINT}.")
    if event_type == "subscription.past_due":
        until = _day((data or {}).get("past_due_ends_at"))
        keep = (f"You keep your paid access until {until}." if until
                else "You keep your paid access for now.")
        return ("Your Employed renewal payment did not go through",
                f"We could not charge your card for this renewal. {keep} We will try again; "
                f"if the card is the problem, fixing it now avoids an interruption.\n\n{way}")
    if event_type == "subscription.on_hold":
        return ("Your Employed subscription is on hold",
                "The renewal payment still has not gone through, so your paid features are "
                "paused. Your account and saved roles are untouched. Update your payment "
                f"method and access returns once the charge succeeds.\n\n{way}")
    return None


def notify(ident: dict, evt: dict, portal=None, send=None) -> str:
    """Email the customer about a past_due or on_hold event. Returns 'sent', 'failed' or
    'skipped: <why>'. `portal(customer_id)` and `send(to, subject, text, html)` are injectable."""
    try:
        if ident.get("type") not in EVENTS:
            return "skipped: not a dunning event"
        data = (evt or {}).get("data") or {}
        cust = data.get("customer") or {}
        email = str(cust.get("email") or "").strip() if isinstance(cust, dict) else ""
        if not email:
            return "skipped: no customer email on the event"
        url = ""
        if ident.get("customer_id"):
            try:
                if portal is None:
                    import dodo_payments
                    portal = dodo_payments.customer_portal_link
                url = portal(ident["customer_id"]) or ""
            except Exception as e:  # the email is still worth sending without the link
                log.warning("dunning: no portal link for %s: %s", ident.get("customer_id"), e)
        msg = message(ident["type"], data, url)
        import user_notify
        out = user_notify.deliver(email, None, msg[0], msg[1], send_email=send)
        log.info("dunning %s sub=%s email=%s", ident["type"], ident.get("subscription_id"), out["email"])
        return "sent" if out["email"] == "sent" else "failed"
    except Exception as e:
        log.warning("dunning failed: %s", e)
        return "failed"
