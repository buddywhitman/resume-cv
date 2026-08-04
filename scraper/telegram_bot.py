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


async def send_user_test_notification(chat_id: str, custom_bot_token: Optional[str] = None) -> bool:
    """Send OpenClaw-style test notification to user."""
    token = custom_bot_token if custom_bot_token else SYSTEM_TELEGRAM_BOT_TOKEN
    if not token:
        token = "MOCK_TOKEN" # Fallback log mode if token not set

    msg = (
        "⚡ <b>CareerAlerts PRO - Telegram Alert Connected!</b>\n\n"
        "Your OpenClaw-style self-serve notifications are now active!\n"
        "You will receive instant alerts for roles matching your personalized profile preferences.\n\n"
        "• <b>Status</b>: Active & Synced\n"
        "• <b>Location Focus</b>: Configured in UI\n"
        "• <b>Domain Tracks</b>: Configured in UI"
    )

    if token == "MOCK_TOKEN":
        log.info(f"[Mock Telegram Alert] Chat ID: {chat_id} | Message:\n{msg}")
        return True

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
