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
BASE = "https://jobs.guaqai.me"
OPEN_BILLING = f"{BASE}/?billing=1"         # opens the billing portal once signed in; does not expire


def _day(value) -> str:
    """'2026-12-20T10:00:00Z' -> '20 Dec 2026'; '' when it cannot be read."""
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).strftime("%d %b %Y").lstrip("0")
    except (TypeError, ValueError):
        return ""


def message(event_type: str, data: dict) -> tuple[str, str, str] | None:
    """(subject, text, button) for an event that needs one, else None. In India nearly every failed
    renewal is a UPI AutoPay mandate the customer switched off, so "update your card" meant nothing."""
    data = data or {}
    india = str((data.get("billing") or {}).get("country") or "").upper() == "IN"
    cause = ("This usually means UPI AutoPay was switched off in your UPI app, or the bank declined it."
             if india else "The bank declined it, or the card has changed.")
    if event_type == "subscription.past_due":
        until = _day(data.get("past_due_ends_at"))
        keep = f"You keep your paid access until {until}." if until else "You keep your paid access for now."
        return ("Your Employed renewal payment did not go through",
                f"We could not take the payment for this renewal. {cause} {keep} Add a payment method to avoid an "
                "interruption.", "Update payment method")
    if event_type == "subscription.on_hold":
        return ("Your Employed plan is paused",
                f"The renewal payment did not go through, so your paid features are off. {cause} Your account, saved "
                "roles and tracker are untouched. Add a payment method and access returns as soon as the payment "
                "succeeds. If you meant to stop, there is nothing to do: a paused plan is not charged again.",
                "Turn it back on")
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
        subject, body, button = message(ident["type"], data)
        import digest
        import mail_budget
        more = ("Link expired? Open billing from your account", OPEN_BILLING) if url else None
        page = digest.letter_html(subject, body, [], (button, url or OPEN_BILLING), ("Help with billing", f"{BASE}/support"),
                                  more, "About your Employed subscription.", mail_budget.POSTAL)
        text = "\n\n".join(filter(None, [subject, body, f"{button}: {url or OPEN_BILLING}",
                                         f"{more[0]}: {more[1]}" if more else "", mail_budget.POSTAL]))
        if send is None:
            import email_alerts
            send = email_alerts.send
        try:
            send(email, subject, text, page)
            out = "sent"
        except Exception as e:  # provider down or the address bounces
            log.warning("dunning email failed: %s", e)
            out = "failed"
        log.info("dunning %s sub=%s email=%s", ident["type"], ident.get("subscription_id"), out)
        return out
    except Exception as e:
        log.warning("dunning failed: %s", e)
        return "failed"
