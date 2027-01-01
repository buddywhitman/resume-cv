"""Analytics for alerts and digests (BL-14): who turned an alert on, what was sent, what was
opened and clicked, and who came back.

Everything here is server-side, so it is not behind the analytics banner (the privacy policy
discloses product analytics), and it never sends an address: the person is their Clerk id.

    alert_created       a person turned an alert on (followed a company, switched on a channel)
    email_sent          an alert or digest email left through Resend
    telegram_sent       the same, by Telegram
    email_opened        Resend's email.opened webhook (needs open tracking on the domain)
    email_clicked       Resend's email.clicked webhook (needs click tracking on the domain)
    notification_clicked  a role link from an email or Telegram message went through /go/<id>

Each event carries an insert_id, so a rerun of a job or a webhook retry is one event in
PostHog, not two. A failure here never stops a send: analytics.capture is fire-and-forget.
"""
import logging
from datetime import datetime, timezone

import analytics

log = logging.getLogger("job_scraper.notify_events")

# Surfaces of /go links that come from a push channel (apply_tracking.SURFACES).
PUSH_SURFACES = {
    "digest_email": ("digest", "email"),
    "digest_telegram": ("digest", "telegram"),
    "role_alert_email": ("role_alerts", "email"),
    "role_alert_telegram": ("role_alerts", "telegram"),
    "activation_email": ("come_back", "email"),
    "reminder_email": ("reminders", "email"),
}

# Resend webhook types that become a person-level event.
RESEND_ENGAGEMENT = {"email.opened": "email_opened", "email.clicked": "email_clicked"}

# Who an email went to and what it was, so a later open or click from the Resend webhook can
# be credited to a person. Lives on email_deliveries (company_alerts.SCHEMA_SQL creates it).
SCHEMA_SQL = """
ALTER TABLE email_deliveries ADD COLUMN IF NOT EXISTS clerk_id TEXT;
ALTER TABLE email_deliveries ADD COLUMN IF NOT EXISTS topic TEXT;
"""


def alert_created(clerk_id: str, kind: str, channel: str = "", source: str = "web", **props) -> None:
    """A person turned an alert on. `kind`: company, digest, role_alerts, company_alerts, ...
    `channel`: email, telegram, in_app, or "" when the alert itself has no channel."""
    if not clerk_id or clerk_id == "dev_admin":
        return
    analytics.capture("alert_created", clerk_id, kind=kind, channel=channel or None,
                      source=source, **props)


def sent(cur, clerk_id: str, topic: str, channel: str, roles: int = 0,
         email_id: str = "", now: datetime | None = None) -> None:
    """One alert or digest went out. For email, remembers the Resend id against the person
    so the webhook can credit opens and clicks. `cur` may be None (no database at hand)."""
    if not clerk_id:
        return
    now = now or datetime.now(timezone.utc)
    if channel == "email" and email_id and cur is not None:
        try:
            cur.execute("SAVEPOINT notify_events_sent")
            cur.execute(
                "INSERT INTO email_deliveries (email_id, kind, status, clerk_id, topic) "
                "VALUES (%s, 'alert', 'queued', %s, %s) ON CONFLICT (email_id) DO UPDATE "
                "SET clerk_id = EXCLUDED.clerk_id, topic = EXCLUDED.topic;",
                (email_id, clerk_id, topic))
            cur.execute("RELEASE SAVEPOINT notify_events_sent")
        except Exception as e:
            try:
                cur.execute("ROLLBACK TO SAVEPOINT notify_events_sent")
            except Exception:
                pass
            log.warning("could not link email %s to its recipient: %s", email_id, e)
    event = "email_sent" if channel == "email" else f"{channel}_sent"
    ident = email_id or now.strftime("%Y%m%dT%H")
    analytics.capture(event, clerk_id, topic=topic, channel=channel, roles=int(roles or 0),
                      insert_id=f"{event}:{topic}:{clerk_id}:{ident}")


def resend_engagement(conn, event_id: str, etype: str, data: dict) -> str | None:
    """email.opened / email.clicked from the Resend webhook, credited to the person the email
    went to. Returns the event name captured, or None when this delivery is not one of ours."""
    event = RESEND_ENGAGEMENT.get(etype)
    email_id = (data or {}).get("email_id")
    if not event or not email_id:
        return None
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT clerk_id, topic, kind FROM email_deliveries WHERE email_id = %s;",
                        (email_id,))
            row = cur.fetchone()
    except Exception as e:
        log.warning("email engagement lookup failed: %s", e)
        try:
            conn.rollback()
        except Exception:
            pass
        return None
    if not row or not row[0]:
        return None
    props = {"topic": row[1] or row[2] or "other"}
    if event == "email_clicked":
        link = ((data or {}).get("click") or {}).get("link") or ""
        # Which of our pages, never the query string (it carries a signed per-person token).
        props["link_path"] = link.split("?", 1)[0].split("#", 1)[0][-120:] if link else None
    analytics.capture(event, row[0], insert_id=f"resend:{event_id}", **props)
    return event


def notification_clicked(clerk_id: str, surface: str, job_id, rank=None) -> None:
    """A role link from an email or Telegram message was followed (the /go redirect)."""
    topic_channel = PUSH_SURFACES.get(surface)
    if not topic_channel or not clerk_id:
        return
    topic, channel = topic_channel
    analytics.capture("notification_clicked", clerk_id, topic=topic, channel=channel,
                      surface=surface, job_id=job_id, rank=rank)
