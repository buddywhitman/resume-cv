"""Inbound webhooks from Resend and PostHog, and the shared dedupe every provider goes through.

Clerk and Dodo keep their own handlers in dashboard.py, because their events change users
and plans. Resend and PostHog events feed reporting and suppression, so they are handled
here and kept out of the request handler.

Every verified event is recorded once in webhook_events. Providers retry a delivery that
was not acknowledged, so the primary key on (provider, event id) turns a redelivery into a
no-op rather than a second suppression or a second status change.
"""
import hmac
import json
import logging
import os

import email_alerts

log = logging.getLogger("job_scraper.webhooks")

POSTHOG_WEBHOOK_SECRET = os.getenv("POSTHOG_WEBHOOK_SECRET", "")
# PostHog's destination sends this header; the value is the shared secret. PostHog does not
# sign payloads, so this is the only thing that proves a request came from PostHog.
POSTHOG_SECRET_HEADER = "X-PostHog-Secret"

# Resend event types grouped by what we do with them.
RESEND_SUPPRESS = {"email.bounced", "email.complained", "email.suppressed"}
RESEND_STATUS = {"email.sent", "email.scheduled", "email.delivered", "email.delivery_delayed",
                 "email.bounced", "email.complained", "email.failed", "email.suppressed",
                 "email.opened", "email.clicked"}


def record_event(conn, provider: str, event_id: str, event_type: str) -> bool:
    """True if this event is new. False if it was already recorded (a redelivery)."""
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO webhook_events (provider, event_id, event_type) VALUES (%s, %s, %s) "
            "ON CONFLICT (provider, event_id) DO NOTHING;",
            (provider, event_id, event_type))
        new = cur.rowcount == 1
    conn.commit()
    return new


def _resend_address(data: dict) -> str:
    """The recipient address of a Resend event, whichever field carries it."""
    if data.get("email"):
        return data["email"]
    to = data.get("to") or []
    if isinstance(to, str):
        return to
    return to[0] if to else ""


def _suppress(conn, email: str, reason: str) -> None:
    if not email:
        return
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO email_suppressions (address_hash, reason) VALUES (%s, %s) "
            "ON CONFLICT (address_hash) DO UPDATE SET reason = EXCLUDED.reason, removed_at = NULL;",
            (email_alerts.address_hash(email), reason))
    conn.commit()


def _unsuppress(conn, email: str) -> None:
    if not email:
        return
    with conn.cursor() as cur:
        cur.execute("UPDATE email_suppressions SET removed_at = NOW() WHERE address_hash = %s;",
                    (email_alerts.address_hash(email),))
    conn.commit()


def forget_event(conn, provider: str, event_id: str) -> None:
    """Undo record_event for a delivery that failed, so the provider's retry is not skipped as a
    duplicate."""
    conn.rollback()
    with conn.cursor() as cur:
        cur.execute("DELETE FROM webhook_events WHERE provider = %s AND event_id = %s;", (provider, event_id))
    conn.commit()


# How long a webhook may wait for a row someone else is writing. It holds one of the site's request
# slots while it waits; past this it fails, and the provider delivers it again later.
WEBHOOK_LOCK_TIMEOUT = "2s"


def handle_resend(conn, event_id: str, evt: dict) -> dict:
    """Applies one verified Resend event. Returns a short summary for the log. On an error the event is
    forgotten before the error is raised, so the retry is processed."""
    etype = evt.get("type", "")
    if not record_event(conn, "resend", event_id, etype):
        return {"type": etype, "duplicate": True}
    try:
        with conn.cursor() as cur:
            cur.execute("SET lock_timeout = %s;", (WEBHOOK_LOCK_TIMEOUT,))
        conn.commit()
        return _apply_resend(conn, event_id, etype, evt.get("data") or {})
    except Exception:
        forget_event(conn, "resend", event_id)
        raise
    finally:
        conn.rollback()                 # the connection goes back to the pool without the short timeout
        with conn.cursor() as cur:
            cur.execute("RESET lock_timeout;")
        conn.commit()


def _apply_resend(conn, event_id: str, etype: str, data: dict) -> dict:
    if etype in RESEND_STATUS and data.get("email_id"):
        kind = "alert" if any(t.get("value") == "alert" for t in data.get("tags") or []
                              if isinstance(t, dict)) else "other"
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO email_deliveries (email_id, kind, status) VALUES (%s, %s, %s) "
                "ON CONFLICT (email_id) DO UPDATE SET status = EXCLUDED.status, "
                "updated_at = NOW();",
                (data["email_id"], kind, etype.split(".", 1)[1]))
        conn.commit()
        if etype in ("email.opened", "email.clicked"):
            import notify_events
            notify_events.resend_engagement(conn, event_id, etype, data)

    if etype in RESEND_SUPPRESS:
        _suppress(conn, _resend_address(data), etype)
    elif etype == "suppression.added":
        _suppress(conn, _resend_address(data), "suppression.added")
    elif etype == "suppression.removed":
        _unsuppress(conn, _resend_address(data))
    # contact.*, domain.*, topic.*, email.received: recorded above, nothing else to do yet.
    return {"type": etype, "duplicate": False}


def verify_posthog(headers) -> bool:
    """Constant-time check of the shared-secret header. Unset secret means reject everything."""
    if not POSTHOG_WEBHOOK_SECRET:
        return False
    supplied = headers.get(POSTHOG_SECRET_HEADER, "") or ""
    return hmac.compare_digest(supplied.encode("utf-8"), POSTHOG_WEBHOOK_SECRET.encode("utf-8"))


def handle_posthog(conn, raw_body: bytes) -> dict:
    """Records one PostHog delivery. The body is the templated event we configure in PostHog."""
    try:
        evt = json.loads(raw_body.decode("utf-8") or "{}")
    except (UnicodeDecodeError, json.JSONDecodeError):
        return {"error": "invalid json"}
    event_name = str(evt.get("event", "unknown"))[:200]
    # PostHog event uuids are unique per event, so they dedupe redeliveries. Without one, fall
    # back to a hash of the body, which is equally stable for the same delivery.
    import hashlib
    event_id = str(evt.get("uuid") or hashlib.sha256(raw_body).hexdigest())
    new = record_event(conn, "posthog", event_id, event_name)
    return {"event": event_name, "duplicate": not new}


def record_past_due(conn, subscription_id: str, customer_id: str, past_due_ends_at: str) -> None:
    """A renewal failed inside Dodo's grace window. The customer keeps access; store the deadline
    so the app can say when the window closes. Dodo revokes access by moving to on_hold."""
    from datetime import datetime
    deadline = None
    if past_due_ends_at:
        try:
            deadline = datetime.fromisoformat(str(past_due_ends_at).replace("Z", "+00:00"))
        except ValueError:
            log.warning("unparseable past_due_ends_at %r for %s", past_due_ends_at, subscription_id)
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO dodo_subscription_status (subscription_id, customer_id, status, past_due_ends_at) "
            "VALUES (%s, %s, 'past_due', %s) ON CONFLICT (subscription_id) DO UPDATE SET "
            "status = 'past_due', customer_id = EXCLUDED.customer_id, "
            "past_due_ends_at = EXCLUDED.past_due_ends_at, updated_at = NOW();",
            (subscription_id, customer_id, deadline))
    conn.commit()
