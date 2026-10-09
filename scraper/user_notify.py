"""One place that tells a user something happened: the in-app notifications tab, then email
(Resend) and Telegram when they have those set up.

Writing the notice happens inside the caller's transaction, so it commits or rolls back with the
event it describes. Sending happens after the commit, through deliver(), and a failed send never
fails the request: the notice is already in the tab, which is the record of truth.
"""
import asyncio
import html
import logging
import os

log = logging.getLogger("job_scraper.notify")

SUPPORT = os.getenv("SUPPORT_EMAIL", "support@guaqai.me")


def deliver(email: str | None, telegram_chat: str | None, title: str, body: str,
            send_email=None, send_telegram=None, telegram_text: str | None = None) -> dict:
    """Send the same message by email and Telegram. Returns what was attempted and what worked.
    The senders are injectable so tests never call a real service. `telegram_text` is a
    message already formatted as Telegram HTML; without it the plain title and body are sent,
    escaped (Telegram rejects the whole message on a stray "&" or "<", as in "R&D Engineer")."""
    result: dict[str, str | None] = {"email": None, "telegram": None}
    if email:
        try:
            if send_email is None:
                import email_alerts
                send_email = email_alerts.send
            safe_body = html.escape(body)
            send_email(email, title, f"{title}\n\n{body}\n\n- Employed by Guaq AI",
                       f"<p><strong>{html.escape(title)}</strong></p><p>{safe_body}</p>"
                       f"<p style=\"color:#666\">Employed by Guaq AI</p>")
            result["email"] = "sent"
        except Exception as e:  # provider down, bad key, bounce: the notice still exists
            log.warning("notify email failed: %s", e)
            result["email"] = "failed"
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    if telegram_chat and token:
        try:
            if send_telegram is None:
                from telegram_bot import send_telegram_message
                send_telegram = lambda chat, text: asyncio.run(send_telegram_message(token, chat, text))
            text = telegram_text or f"<b>{html.escape(title)}</b>\n\n{html.escape(body)}"
            ok = send_telegram(telegram_chat, text)
            result["telegram"] = "sent" if ok else "failed"
        except Exception as e:
            log.warning("notify telegram failed: %s", e)
            result["telegram"] = "failed"
    return result


def contact_for(cur, user_id: int) -> tuple[str | None, str | None]:
    """(email, telegram chat id) for a user row, when each is known and Telegram is switched on."""
    cur.execute("SELECT u.email, p.telegram_chat_id, COALESCE(p.telegram_enabled, FALSE) "
                "FROM users u LEFT JOIN user_preferences p ON p.user_id = u.id WHERE u.id = %s;", (user_id,))
    row = cur.fetchone()
    if not row:
        return None, None
    email = row[0] if row[0] and "@" in row[0] and not row[0].endswith(".local") else None
    chat = row[1] if row[2] and row[1] else None
    return email, chat
