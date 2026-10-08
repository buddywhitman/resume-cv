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
        "Your notifications are now active.\n"
        "When new roles that exactly match your profile arrive, we send you up to five of them "
        "here within the hour (turn this off under Profile, Notifications), plus your job digest.\n\n"
        "• <b>Status</b>: Active & Synced\n"
        "• <b>Location Focus</b>: Configured in UI\n"
        "• <b>Domain Tracks</b>: Configured in UI"
    )

    return await send_telegram_message(token, chat_id, msg)
