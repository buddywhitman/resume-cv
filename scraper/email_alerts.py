"""Company-alert email digests, sent through Resend.

A user who tracks companies on the profile page and turns on "email me" gets the roles that
were posted at those companies since their last email. Cadence is set by plan:

    Pro       at most one digest a month
    Ultimate  at most one digest a week
    Free      never (company alerts are a paid feature; see dashboard.tier_allows)

Each notification is emailed once: a sent row gets emailed_at, so a retry or a second run
never repeats an alert. If the send fails, the rows stay unsent and the next run retries.

Run hourly from cron on the edge node; the cadence check makes most hours a no-op:

    docker exec job-scraper-dashboard python /app/email_alerts.py

Needs RESEND_API_KEY. Unset means nothing is sent and the run says so; it never fails.
"""
import hashlib
import html
import json
import logging
import os
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from email.utils import parseaddr

log = logging.getLogger("job_scraper.email_alerts")

RESEND_API_KEY = os.getenv("RESEND_API_KEY", "")
FROM_ADDRESS = os.getenv("ALERTS_FROM", "Employed by Guaq AI <alerts@guaqai.me>")
BREVO_API_KEY = os.getenv("BREVO_API_KEY", "")
PUBLIC_BASE_URL = os.getenv("PUBLIC_BASE_URL", "https://jobs.guaqai.me").rstrip("/")
UA = "EmployedAlerts/1.0 (+https://jobs.guaqai.me)"

# Days between digests, per plan. A plan missing from this map gets no email.
CADENCE_DAYS = {"pro": 30, "ultimate": 7}
MAX_ROWS_PER_EMAIL = 40


def address_hash(email: str) -> str:
    return hashlib.sha256((email or "").strip().lower().encode("utf-8")).hexdigest()


def get_state(conn, clerk_id: str) -> dict:
    with conn.cursor() as cur:
        cur.execute("SELECT enabled, last_sent_at FROM email_alert_state WHERE clerk_id = %s;",
                    (clerk_id,))
        row = cur.fetchone()
    if not row:
        return {"enabled": False, "last_sent_at": None}
    return {"enabled": bool(row[0]), "last_sent_at": row[1]}


def set_enabled(conn, clerk_id: str, enabled: bool) -> None:
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO email_alert_state (clerk_id, enabled) VALUES (%s, %s) "
            "ON CONFLICT (clerk_id) DO UPDATE SET enabled = EXCLUDED.enabled;",
            (clerk_id, bool(enabled)))
    conn.commit()


def pending_rows(conn, clerk_id: str) -> list[dict]:
    """Unsent notifications for this user, newest first, with the role's apply URL."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT n.id, n.company, n.role, j.url FROM company_alert_notifications n "
            "LEFT JOIN jobs j ON j.id = n.job_id "
            "WHERE n.clerk_id = %s AND n.emailed_at IS NULL "
            "ORDER BY n.created_at DESC, n.id DESC LIMIT %s;",
            (clerk_id, MAX_ROWS_PER_EMAIL))
        return [{"id": r[0], "company": r[1], "role": r[2], "url": r[3]} for r in cur.fetchall()]


def pending_count(conn, clerk_id: str) -> int:
    with conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM company_alert_notifications "
                    "WHERE clerk_id = %s AND emailed_at IS NULL;", (clerk_id,))
        return cur.fetchone()[0]


def is_suppressed(conn, email: str) -> bool:
    with conn.cursor() as cur:
        cur.execute("SELECT 1 FROM email_suppressions WHERE address_hash = %s "
                    "AND removed_at IS NULL;", (address_hash(email),))
        return cur.fetchone() is not None


def is_due(plan_tier: str, last_sent_at, now: datetime) -> bool:
    days = CADENCE_DAYS.get(plan_tier)
    if days is None:
        return False
    if last_sent_at is None:
        return True
    return now - last_sent_at >= timedelta(days=days)


def render(rows: list[dict]) -> tuple[str, str, str]:
    """(subject, plain text, html). Every value from the database is escaped."""
    n = len(rows)
    companies = sorted({r["company"] for r in rows})
    subject = (f"{n} new role{'s' if n != 1 else ''} at "
               f"{', '.join(companies[:2])}{' and more' if len(companies) > 2 else ''}")
    manage = f"{PUBLIC_BASE_URL}/profile"
    text_lines = [f"{n} new role{'s' if n != 1 else ''} at companies you track.", ""]
    html_items = []
    for r in rows:
        url = r["url"] or manage
        text_lines.append(f"- {r['role']} - {r['company']}\n  {url}")
        html_items.append(
            f'<li style="margin:0 0 12px"><strong>{html.escape(r["role"])}</strong> - '
            f'{html.escape(r["company"])}<br>'
            f'<a href="{html.escape(url, quote=True)}">View the role</a></li>')
    text_lines += ["", f"Change how often you hear from us: {manage}"]
    body = (
        '<!doctype html><html><body style="font-family:Arial,sans-serif;color:#14110F;'
        'background:#FFF9EC;padding:24px">'
        f'<p>{n} new role{"s" if n != 1 else ""} at companies you track.</p>'
        f'<ul style="padding-left:18px">{"".join(html_items)}</ul>'
        f'<p style="font-size:13px;color:#544F47">Change how often you hear from us, or stop, '
        f'on your <a href="{html.escape(manage, quote=True)}">profile</a>.</p>'
        "</body></html>")
    return subject, "\n".join(text_lines), body


def send(to: str, subject: str, text: str, html_body: str) -> str:
    """Sends one email through Resend and returns its id. Raises on any failure."""
    payload = json.dumps({"from": FROM_ADDRESS, "to": [to], "subject": subject,
                          "text": text, "html": html_body,
                          "tags": [{"name": "kind", "value": "alert"}]}).encode("utf-8")
    req = urllib.request.Request(
        "https://api.resend.com/emails", data=payload, method="POST",
        headers={"Authorization": f"Bearer {RESEND_API_KEY}",
                 "Content-Type": "application/json", "User-Agent": UA})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8")).get("id", "")


def send_campaign(to: str, subject: str, text: str, html_body: str,
                  from_address: str | None = None, reply_to: str | None = None,
                  headers: dict | None = None, attachments: list[dict] | None = None) -> str:
    """One campaign or digest email through Resend. `headers` carries List-Unsubscribe when the
    caller is a bulk/marketing send; Resend passes custom headers straight to the message.
    `attachments` is Resend's own shape: [{"filename": ..., "content": <base64 str>}]."""
    body = {"from": from_address or FROM_ADDRESS, "to": [to], "subject": subject,
            "text": text, "html": html_body, "tags": [{"name": "kind", "value": "campaign"}]}
    if reply_to:
        body["reply_to"] = reply_to
    if headers:
        body["headers"] = headers
    if attachments:
        body["attachments"] = attachments
    req = urllib.request.Request(
        "https://api.resend.com/emails", data=json.dumps(body).encode("utf-8"), method="POST",
        headers={"Authorization": f"Bearer {RESEND_API_KEY}",
                 "Content-Type": "application/json", "User-Agent": UA})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8")).get("id", "")


def send_marketing(to: str, subject: str, text: str, html_body: str,
                   from_address: str | None = None, reply_to: str | None = None,
                   headers: dict | None = None) -> str:
    """Marketing and re-engagement mail: Brevo when BREVO_API_KEY is set (300 a day free, so
    bulk sends do not eat the Resend allowance that account mail and alerts need), else Resend.
    Same signature and contract as send_campaign."""
    if not BREVO_API_KEY:
        return send_campaign(to, subject, text, html_body, from_address, reply_to, headers)
    name, address = parseaddr(from_address or FROM_ADDRESS)
    body = {"sender": {"name": name or "Employed by Guaq AI", "email": address},
            "to": [{"email": to}], "subject": subject, "textContent": text,
            "htmlContent": html_body, "tags": ["campaign"]}
    if reply_to:
        body["replyTo"] = {"email": parseaddr(reply_to)[1]}
    if headers:
        body["headers"] = headers
    req = urllib.request.Request(
        "https://api.brevo.com/v3/smtp/email", data=json.dumps(body).encode("utf-8"), method="POST",
        headers={"api-key": BREVO_API_KEY, "Content-Type": "application/json", "User-Agent": UA})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8")).get("messageId", "")


def can_send_marketing() -> bool:
    return bool(BREVO_API_KEY or RESEND_API_KEY)


def run_due(conn, now: datetime | None = None, sender=None) -> dict:
    """Sends every digest that is due. Returns counts. `sender` is injectable for tests."""
    now = now or datetime.now(timezone.utc)
    sender = sender or send
    counts = {"users_checked": 0, "sent": 0, "skipped_not_due": 0, "skipped_suppressed": 0,
              "skipped_no_email": 0, "failed": 0, "notifications_marked": 0}
    if sender is send and not RESEND_API_KEY:
        log.warning("RESEND_API_KEY not set; no alert emails sent")
        return counts

    with conn.cursor() as cur:
        cur.execute(
            "SELECT s.clerk_id, s.last_sent_at, u.email, COALESCE(u.plan_tier, 'free') "
            "FROM email_alert_state s JOIN users u ON u.clerk_id = s.clerk_id "
            "WHERE s.enabled;")
        users = cur.fetchall()

    for clerk_id, last_sent_at, email, tier in users:
        counts["users_checked"] += 1
        if not is_due(tier, last_sent_at, now):
            counts["skipped_not_due"] += 1
            continue
        if not email:
            counts["skipped_no_email"] += 1
            continue
        if is_suppressed(conn, email):
            counts["skipped_suppressed"] += 1
            continue
        rows = pending_rows(conn, clerk_id)
        if not rows:
            continue
        subject, text, body = render(rows)
        try:
            email_id = sender(email, subject, text, body)
        except (urllib.error.URLError, OSError, ValueError) as e:
            counts["failed"] += 1
            log.error("alert email failed for %s: %s", clerk_id, e)
            continue
        with conn.cursor() as cur:
            cur.execute("UPDATE company_alert_notifications SET emailed_at = %s WHERE id = ANY(%s);",
                        (now, [r["id"] for r in rows]))
            cur.execute("UPDATE email_alert_state SET last_sent_at = %s WHERE clerk_id = %s;",
                        (now, clerk_id))
            import notify_events
            notify_events.sent(cur, clerk_id, "company_alerts", "email", len(rows),
                               email_id=email_id if isinstance(email_id, str) else "", now=now)
        conn.commit()
        counts["sent"] += 1
        counts["notifications_marked"] += len(rows)
    return counts


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    import psycopg2
    dsn = os.environ.get("DATABASE_URL")
    if not dsn:
        sys.exit("DATABASE_URL is not set")
    _conn = psycopg2.connect(dsn)
    try:
        print(json.dumps(run_due(_conn)))
    finally:
        _conn.close()
