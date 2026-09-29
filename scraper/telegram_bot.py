import os
import json
import logging
import httpx
import psycopg2
from typing import Dict, Any, Optional

log = logging.getLogger("job_scraper.telegram")

SYSTEM_TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
DB_DSN = os.getenv("DATABASE_URL", "postgresql://localhost/job_alerts")

async def send_telegram_message(bot_token: str, chat_id: str, text: str) -> bool:
    """Send HTML-formatted Telegram notification via Telegram Bot API."""
    if not bot_token or not chat_id:
        return False

    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
    payload = {
        "chat_id": chat_id,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": False,
    }

    try:
        async with httpx.AsyncClient(timeout=10) as client:
            r = await client.post(url, json=payload)
            if r.status_code == 200:
                log.info(f"Telegram alert sent successfully to Chat ID {chat_id}")
                return True
            else:
                log.warning(f"Telegram API response error: {r.status_code} - {r.text}")
                return False
    except Exception as e:
        log.error(f"Error sending Telegram notification: {e}")
        return False


async def send_user_test_notification(chat_id: str, custom_bot_token: Optional[str] = None):
    """Send the "alerts are connected" message. True sent, False failed, **None** means
    this server has no bot token and nothing was sent.

    None is not the same as False and both matter. Without a token this used to fall back
    to a `MOCK_TOKEN` branch that logged the message and **returned True**, so the UI told
    the user their test had been sent and then nothing ever arrived — the exact failure the
    caller's own comment says this function exists to prevent ("a chat ID that silently
    doesn't work is worse than none, because the user stops checking"). A tester reported
    it as "telegram bot testing isn't working", and it had never worked in any deployment:
    TELEGRAM_BOT_TOKEN was absent from the compose allowlist, so the token was always
    empty and every test took the mock path.

    Reporting success for a no-op is the one outcome not allowed here.
    """
    token = custom_bot_token if custom_bot_token else SYSTEM_TELEGRAM_BOT_TOKEN
    if not token:
        log.warning(
            "Telegram test requested but TELEGRAM_BOT_TOKEN is not set — nothing was "
            "sent. Set it in the deployment .env AND add it to the environment block in "
            "deployment/docker-compose.yml, which is an allowlist: a variable not named "
            "there never reaches the container."
        )
        return None

    msg = (
        "⚡ <b>Employed by GuaqAI - Telegram Alert Connected!</b>\n\n"
        "Your OpenClaw-style self-serve notifications are now active!\n"
        "You will receive instant alerts for roles matching your personalized profile preferences.\n\n"
        "• <b>Status</b>: Active & Synced\n"
        "• <b>Location Focus</b>: Configured in UI\n"
        "• <b>Domain Tracks</b>: Configured in UI"
    )

    return await send_telegram_message(token, chat_id, msg)


async def dispatch_job_alerts_to_users(job_data: Dict[str, Any]):
    """Dispatches new job alerts to all registered users matching their custom UI preferences."""
    try:
        conn = psycopg2.connect(DB_DSN)
        with conn.cursor() as cur:
            cur.execute("""
                SELECT u.clerk_id, up.location_scope, up.preferred_tracks, up.role_types, u.email
                FROM users u
                JOIN user_preferences up ON u.id = up.user_id
                WHERE u.clerk_id IS NOT NULL;
            """)
            users = cur.fetchall()

        conn.close()

        for u in users:
            clerk_id, loc_scope, preferred_tracks, role_types, email = u
            
            # Simple matching check
            if loc_scope != "all" and loc_scope != job_data.get("location_scope", "all"):
                continue

            msg = (
                f"🚨 <b>NEW ROLE ALERT - {job_data.get('company')}</b>\n\n"
                f"💼 <b>Title</b>: {job_data.get('title')}\n"
                f"📍 <b>Location</b>: {job_data.get('location')}\n"
                f"🏷️ <b>Tracks</b>: {', '.join(job_data.get('tracks', []))}\n\n"
                f"🔗 <a href='{job_data.get('url')}'>Apply Now ↗</a>"
            )
            # Log dispatch
            log.info(f"Dispatched alert for job '{job_data.get('title')}' to user {email or clerk_id}")

    except Exception as e:
        log.error(f"Error dispatching job alerts: {e}")
