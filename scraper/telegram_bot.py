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
    except httpx.TransportError as e:
        # Timeouts and dropped connections to api.telegram.org: transient, retried by the next
        # alert run, so a warning. str() of these is often empty (Sentry PYTHON-2G read
        # "Error sending Telegram notification: " with nothing after it), hence the type name.
        log.warning(f"Telegram unreachable ({type(e).__name__}) sending to chat {chat_id}: {e!r}")
        return False
    except Exception as e:
        log.error(f"Error sending Telegram notification ({type(e).__name__}): {e!r}")
        return False


async def send_user_test_notification(chat_id: str, custom_bot_token: Optional[str] = None):
    """Send the "alerts are connected" message. True sent, False failed, **None** means
    this server has no bot token and nothing was sent.

    None is not the same as False and both matter. Without a token this used to fall back
    to a `MOCK_TOKEN` branch that logged the message and **returned True**, so the UI told
    the user their test had been sent and then nothing ever arrived - the exact failure the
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
            "Telegram test requested but TELEGRAM_BOT_TOKEN is not set - nothing was "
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


# ── Bot commands ─────────────────────────────────────────────────────────────────────────
# Telegram posts every message sent to the bot to /api/webhooks/telegram (set_webhook below),
# authenticated by the secret token Telegram echoes in X-Telegram-Bot-Api-Secret-Token.
PUBLIC_BASE_URL = os.getenv("PUBLIC_BASE_URL", "https://jobs.guaqai.me").rstrip("/")
WEBHOOK_SECRET = os.getenv("TELEGRAM_WEBHOOK_SECRET", "")
COMMANDS = [
    ("start", "Connect this chat to your Employed account"),
    ("status", "What this chat receives"),
    ("alerts", "New-role alerts on or off: /alerts on, /alerts off"),
    ("digest", "Job digest on or off: /digest on, /digest off"),
    ("feed", "Open your feed"),
    ("unsubscribe", "Stop every message here"),
    ("help", "All commands"),
]
DIGEST_CADENCE = {"free": "quarterly", "pro": "monthly", "ultimate": "weekly"}
BOT_ABOUT = "Job alerts from Employed by Guaq AI: new roles at companies you follow, and your job digest."
BOT_DESCRIPTION = ("Employed by Guaq AI finds every role you are eligible for, from employers' own career "
                   "sites. Connect this chat to your account to get new roles at the companies you follow "
                   "and your job digest here.\n\nPress Start for your chat ID, then paste it into "
                   "Profile → Telegram alerts on jobs.guaqai.me.")


def _account(cur, chat_id: str):
    """(clerk_id, plan_tier, telegram_enabled) for the account this chat is connected to."""
    cur.execute("SELECT u.clerk_id, COALESCE(u.plan_tier, 'free'), COALESCE(p.telegram_enabled, FALSE) "
                "FROM user_preferences p JOIN users u ON u.id = p.user_id "
                "WHERE p.telegram_chat_id = %s ORDER BY p.telegram_enabled DESC LIMIT 1;", (str(chat_id),))
    return cur.fetchone()


def _help() -> str:
    return "<b>Employed bot commands</b>\n\n" + "\n".join(f"/{c} - {d}" for c, d in COMMANDS)


def handle_command(cur, chat_id, text: str) -> str:
    """The reply (Telegram HTML) to one message. Writes settings through `cur`."""
    import notification_prefs
    parts = (text or "").strip().split()
    cmd = parts[0].split("@")[0].lstrip("/").lower() if parts and parts[0].startswith("/") else ""
    arg = parts[1].lower() if len(parts) > 1 else ""
    acct = _account(cur, chat_id)
    connect = (f"Your chat ID is <code>{chat_id}</code>.\n\nPaste it into <b>Profile → Telegram alerts</b> "
               f"on <a href=\"{PUBLIC_BASE_URL}/profile\">Employed</a> and press <b>Turn on alerts</b>.")
    if cmd in ("", "help"):
        return _help() if acct else _help() + "\n\n" + connect
    if cmd == "start":
        if acct and acct[2]:
            return "You're connected. New-role alerts and your job digest arrive here.\n\n" + _help()
        return "<b>Welcome to Employed</b>\n\n" + connect
    if cmd == "feed":
        return f"<a href=\"{PUBLIC_BASE_URL}/feed\">Open your feed</a>"
    if not acct:
        return "This chat isn't connected to an account yet.\n\n" + connect
    clerk_id, plan, enabled = acct
    if cmd in ("unsubscribe", "stop"):
        cur.execute("UPDATE user_preferences SET telegram_enabled = FALSE WHERE telegram_chat_id = %s;",
                    (str(chat_id),))
        return ("Done. Nothing more will be sent here.\n\nTo get messages again, open "
                f"<a href=\"{PUBLIC_BASE_URL}/profile\">Profile → Telegram alerts</a> and press "
                "<b>Turn on alerts</b>.")
    if not enabled:
        return ("Messages to this chat are off. Turn them back on from "
                f"<a href=\"{PUBLIC_BASE_URL}/profile\">Profile → Telegram alerts</a>.")
    if cmd in ("alerts", "digest"):
        category = "role_alerts" if cmd == "alerts" else "digest"
        if arg not in ("on", "off"):
            on = notification_prefs.is_enabled(cur, clerk_id, "telegram", category)
            return f"{cmd.capitalize()} here are <b>{'on' if on else 'off'}</b>. Send /{cmd} on or /{cmd} off."
        notification_prefs.set_enabled(cur, clerk_id, "telegram", category, arg == "on")
        what = "New-role alerts" if cmd == "alerts" else "Your job digest"
        return f"{what} on Telegram: <b>{arg}</b>."
    if cmd == "status":
        alerts = notification_prefs.is_enabled(cur, clerk_id, "telegram", "role_alerts")
        dig = notification_prefs.is_enabled(cur, clerk_id, "telegram", "digest")
        return ("<b>This chat receives</b>\n\n"
                f"New-role alerts: <b>{'on' if alerts else 'off'}</b> (companies you follow, after each scan)\n"
                f"Job digest: <b>{'on' if dig else 'off'}</b> ({DIGEST_CADENCE.get(plan, 'quarterly')} on your plan)\n\n"
                "Change: /alerts off, /digest off, /unsubscribe")
    return "I don't know that one.\n\n" + _help()


async def set_webhook(token: str, url: str, secret: str) -> dict:
    """Point the bot at our webhook and publish its command menu."""
    async with httpx.AsyncClient(timeout=15) as client:
        r = await client.post(f"https://api.telegram.org/bot{token}/setWebhook",
                              json={"url": url, "secret_token": secret, "allowed_updates": ["message"]})
        await client.post(f"https://api.telegram.org/bot{token}/setMyCommands",
                          json={"commands": [{"command": c, "description": d} for c, d in COMMANDS]})
        # What people see before pressing Start, and on the bot's profile.
        await client.post(f"https://api.telegram.org/bot{token}/setMyDescription",
                          json={"description": BOT_DESCRIPTION})
        await client.post(f"https://api.telegram.org/bot{token}/setMyShortDescription",
                          json={"short_description": BOT_ABOUT})
        return r.json()


if __name__ == "__main__":
    import asyncio
    import sys
    if "--set-webhook" in sys.argv:
        if not (SYSTEM_TELEGRAM_BOT_TOKEN and WEBHOOK_SECRET):
            sys.exit("TELEGRAM_BOT_TOKEN and TELEGRAM_WEBHOOK_SECRET must both be set")
        out = asyncio.run(set_webhook(SYSTEM_TELEGRAM_BOT_TOKEN, f"{PUBLIC_BASE_URL}/api/webhooks/telegram",
                                      WEBHOOK_SECRET))
        print({"ok": out.get("ok"), "description": out.get("description")})
