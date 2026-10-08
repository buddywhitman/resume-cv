"""New-role alerts for the companies a person is interested in (the "Interested in" card on the
Profile tab), narrowed to the fields they picked for each company, on every channel they have
on: the in-app Notifications tab, email and Telegram.

Runs after each scrape (the edge cron chains it after scraper.py, about every 8 hours), so a
check happens exactly when there can be something new, and nothing is sent when nothing
matched. Pro and Ultimate hear after every scrape; Free gets one batch a week. Each alert is
delivered once (company_alert_notifications.delivered_at); a failed send is retried next run.

    python role_alerts.py            # deliver
    python role_alerts.py --dry-run  # say what would be sent, send nothing
"""
import asyncio
import html
import logging
import os
import sys
from datetime import datetime, timedelta, timezone

import psycopg2

log = logging.getLogger("job_scraper.role_alerts")
PUBLIC_BASE_URL = os.getenv("PUBLIC_BASE_URL", "https://jobs.guaqai.me").rstrip("/")
# Free accounts get one batch a week; paid accounts after every scrape.
CADENCE = {"free": timedelta(days=7)}
MAX_ROLES = 25
# An alert older than this is never sent: it is news only while the role is new.
FRESH_FOR = timedelta(days=14)

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS role_alert_state (
    clerk_id    TEXT PRIMARY KEY,
    last_job_id BIGINT NOT NULL DEFAULT 0,
    sent_at     TIMESTAMPTZ
);
ALTER TABLE role_alert_state ALTER COLUMN last_job_id SET DEFAULT 0;
"""


def accounts(cur) -> list:
    cur.execute("""
        SELECT DISTINCT t.clerk_id, COALESCE(u.plan_tier, 'free'), u.email,
               p.telegram_chat_id, COALESCE(p.telegram_enabled, FALSE), p.telegram_bot_token
        FROM tracked_companies t
        JOIN users u ON u.clerk_id = t.clerk_id
        LEFT JOIN user_preferences p ON p.user_id = u.id
    """)
    return cur.fetchall()


def pending(cur, clerk_id: str, now: datetime) -> list:
    cur.execute("""
        SELECT n.id, n.company, n.role, j.url, j.location
        FROM company_alert_notifications n LEFT JOIN jobs j ON j.id = n.job_id
        WHERE n.clerk_id = %s AND n.delivered_at IS NULL AND n.created_at > %s
          AND COALESCE(j.is_active, TRUE)
        ORDER BY n.id
    """, (clerk_id, now - FRESH_FOR))
    return [{"id": r[0], "company": r[1], "role": r[2], "url": r[3] or f"{PUBLIC_BASE_URL}/feed",
             "location": r[4] or ""} for r in cur.fetchall()]


def subject(roles: list) -> str:
    companies = sorted({r["company"] for r in roles})
    who = companies[0] if len(companies) == 1 else f"{len(companies)} companies you follow"
    return f"{len(roles)} new role{'s' if len(roles) != 1 else ''} at {who}"


def telegram_text(roles: list) -> str:
    """Telegram HTML: grouped by company, each role a link with its place."""
    lines = [f"<b>{html.escape(subject(roles))}</b>"]
    by_company = {}
    for r in roles[:MAX_ROLES]:
        by_company.setdefault(r["company"], []).append(r)
    for company, rs in by_company.items():
        lines += ["", f"🏢 <b>{html.escape(company)}</b>"]
        for r in rs:
            where = f" · {html.escape(r['location'])}" if r["location"] else ""
            lines.append(f"• <a href=\"{html.escape(r['url'], quote=True)}\">{html.escape(r['role'])}</a>{where}")
    if len(roles) > MAX_ROLES:
        lines.append(f"\n…and {len(roles) - MAX_ROLES} more in your Notifications tab.")
    lines += ["", f"<a href=\"{PUBLIC_BASE_URL}/feed\">Open your feed</a> · /help for settings"]
    text = "\n".join(lines)
    return text if len(text) <= 4000 else text[:3990].rsplit("\n", 1)[0] + "\n…"


def email_parts(roles: list, to_email: str) -> tuple:
    """(plain text, styled html, headers) for the alert email, in the digest's letterhead."""
    import digest
    import email_unsubscribe
    st = digest.STYLE
    unsub = email_unsubscribe.unsubscribe_url(PUBLIC_BASE_URL, to_email, "role_alerts")
    text_lines, cards = [subject(roles), ""], []
    for r in roles[:MAX_ROLES]:
        text_lines.append(f"- {r['role']} — {r['company']}" + (f" ({r['location']})" if r["location"] else "")
                          + f"\n  {r['url']}")
        cards.append(
            f'<tr><td style="padding:12px 28px;border-bottom:1px dashed {st["ink"]}33">'
            f'<a href="{html.escape(r["url"], quote=True)}" style="font-family:{st["font_body"]};font-size:16px;'
            f'font-weight:700;color:{st["ink"]};text-decoration:none">{html.escape(r["role"])}</a>'
            f'<div style="font-family:{st["font_body"]};font-size:14px;color:{st["muted"]};margin-top:2px">'
            f'{html.escape(r["company"])}{" · " + html.escape(r["location"]) if r["location"] else ""}</div></td></tr>')
    text_lines += ["", f"Open your feed: {PUBLIC_BASE_URL}/feed", f"Turn off these emails: {unsub}"]
    body = (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="color-scheme" content="light">'
            f'<title>{html.escape(subject(roles))}</title></head><body style="margin:0;background:{st["cream"]}">'
            f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="padding:24px 12px">'
            f'<tr><td align="center"><table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
            f'style="max-width:600px;border:{st["border"]};box-shadow:{st["shadow"]}">{digest.header_html(st)}'
            f'<tr><td style="padding:22px 28px 8px"><h1 style="margin:0;font-family:{st["font_display"]};'
            f'font-size:22px;color:{st["ink"]}">{html.escape(subject(roles))}</h1></td></tr>{"".join(cards)}'
            f'<tr><td style="padding:16px 28px 26px"><a href="{PUBLIC_BASE_URL}/feed" style="font-family:{st["font_body"]};'
            f'font-weight:700;color:{st["ink"]};background:{st["lime"]};padding:10px 16px;border:{st["border"]};'
            f'text-decoration:none">Open your feed</a></td></tr><tr><td style="padding:12px 28px;background:{st["ink"]};'
            f'font-family:{st["font_body"]};font-size:12px;color:{st["cream"]}">You follow these companies on '
            f'Employed. <a href="{html.escape(unsub, quote=True)}" style="color:{st["cream"]}">Turn off these emails</a>'
            f'</td></tr></table></td></tr></table></body></html>')
    headers = email_unsubscribe.mail_headers(PUBLIC_BASE_URL, to_email, "role_alerts")
    return "\n".join(text_lines), body, headers


def run(conn, send_email, send_telegram, now: datetime | None = None, dry_run: bool = False) -> dict:
    """Deliver every account's pending alerts. Senders are injected (tests never send)."""
    import company_alerts
    import notification_prefs
    now = now or datetime.now(timezone.utc)
    report = {"accounts": 0, "sent": 0, "nothing_new": 0, "waiting_for_week": 0, "failed": 0}
    with conn.cursor() as cur:
        cur.execute(SCHEMA_SQL)
        cur.execute(company_alerts.SCHEMA_SQL)
        conn.commit()
        for clerk_id, plan, email, chat, tg_on, own_token in accounts(cur):
            report["accounts"] += 1
            # Catch the in-app log up to the index (new roles at the companies they follow,
            # narrowed to their fields): this is the in-app channel, and the queue below.
            company_alerts.sync_notifications(conn, clerk_id)
            roles = pending(cur, clerk_id, now)
            if not roles:
                report["nothing_new"] += 1
                continue
            cadence = None if (plan or "").lower() in ("pro", "ultimate") else CADENCE["free"]
            if cadence:
                cur.execute("SELECT sent_at FROM role_alert_state WHERE clerk_id = %s;", (clerk_id,))
                row = cur.fetchone()
                if row and row[0] and now - row[0] < cadence:
                    report["waiting_for_week"] += 1
                    continue
            to_email = email if (email and "@" in email and not email.endswith(".local")
                                 and notification_prefs.is_enabled(cur, clerk_id, "email", "role_alerts", email=email)) else None
            to_chat = chat if (chat and tg_on and notification_prefs.is_enabled(cur, clerk_id, "telegram", "role_alerts")) else None
            if dry_run:
                report["sent"] += 1
                print(f"would send {len(roles)} to {clerk_id} via "
                      f"{'email ' if to_email else ''}{'telegram ' if to_chat else ''}in-app")
                continue
            attempted = sent = 0
            if to_email:
                attempted += 1
                text, body, headers = email_parts(roles, to_email)
                try:
                    send_email(to_email, subject(roles), text, body, headers)
                    sent += 1
                except Exception as e:
                    log.warning("role alert email failed for %s: %s", clerk_id, e)
            if to_chat:
                attempted += 1
                try:
                    if send_telegram(own_token, to_chat, telegram_text(roles)):
                        sent += 1
                except Exception as e:
                    log.warning("role alert telegram failed for %s: %s", clerk_id, e)
            # Delivered when any channel took it, or when the Notifications tab is the only
            # channel they have on (it already shows them). All sends failed: retry next run.
            if sent or not attempted:
                cur.execute("UPDATE company_alert_notifications SET delivered_at = %s WHERE id = ANY(%s);",
                            (now, [r["id"] for r in roles]))
                cur.execute("INSERT INTO role_alert_state (clerk_id, sent_at) VALUES (%s, %s) "
                            "ON CONFLICT (clerk_id) DO UPDATE SET sent_at = EXCLUDED.sent_at;", (clerk_id, now))
                report["sent"] += 1
            else:
                report["failed"] += 1
            conn.commit()
    return report


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    import email_alerts
    from telegram_bot import send_telegram_message
    system_token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()

    def send_email(to, subj, text, body, headers):
        return email_alerts.send_campaign(to, subj, text, body, headers=headers)

    def send_telegram(own_token, chat, text):
        token = (own_token or "").strip() or system_token
        return bool(token) and asyncio.run(send_telegram_message(token, chat, text))

    conn = psycopg2.connect(os.getenv("DATABASE_URL", "postgresql://localhost/job_alerts"))
    try:
        report = run(conn, send_email, send_telegram, dry_run="--dry-run" in argv)
        log.info("role alerts: %s", report)
        print(report)
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    sys.exit(main())
