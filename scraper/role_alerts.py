"""Telegram new-role alerts: the newest exact matches since the last alert. Run hourly (cron).

For every account with Telegram connected and "New-role alerts" on: the roles that arrived
since its last alert, ranked by the same feed builder the site uses, exact matches only (the
field picked, within its parent, in a place named), at most MAX_ROLES. A first run only
records where to start, so nobody is sent a backlog. Telegram down: the marker does not
move, and the next run tries again.

    python role_alerts.py            # send
    python role_alerts.py --dry-run  # say what would be sent, send nothing
"""
import asyncio
import html
import json
import logging
import os
import sys

import psycopg2

log = logging.getLogger("job_scraper.role_alerts")
MAX_ROLES = 5
PUBLIC_BASE_URL = os.getenv("PUBLIC_BASE_URL", "https://jobs.guaqai.me")

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS role_alert_state (
    clerk_id    TEXT PRIMARY KEY,
    last_job_id BIGINT NOT NULL,
    sent_at     TIMESTAMPTZ
);
"""


def accounts(cur) -> list:
    cur.execute("""
        SELECT u.id, u.clerk_id, p.telegram_chat_id, p.telegram_bot_token
        FROM users u JOIN user_preferences p ON p.user_id = u.id
        WHERE COALESCE(p.telegram_enabled, FALSE) AND p.telegram_chat_id IS NOT NULL
          AND p.telegram_chat_id <> '' AND COALESCE(p.onboarding_completed, FALSE)
          AND u.clerk_id IS NOT NULL
    """)
    return cur.fetchall()


def matches(cur, dashboard, user_id: int, after_id: int) -> list:
    """The exact matches newer than after_id, best first."""
    loaded = dashboard.load_profile_preferences(cur, user_id)
    if not loaded:
        return []
    cur.execute("SELECT resume_text FROM users WHERE id = %s;", (user_id,))
    resume = (cur.fetchone() or [""])[0] or ""
    rows = dashboard.build_scored_jobs(cur, "", resume, json.dumps(loaded["preferences"]),
                                       page_size=MAX_ROLES * 4, min_id=after_id)
    # exact is None when the person picked no field or place: then the best-ranked are it.
    return [j for j in rows if j.get("exact") is not False][:MAX_ROLES]


def message(roles: list) -> str:
    head = f"<b>{len(roles)} new role{'s' if len(roles) != 1 else ''} matching you</b>"
    lines = []
    for j in roles:
        where = f" · {html.escape(j.get('city') or j.get('location') or '')}" if (j.get("city") or j.get("location")) else ""
        lines.append(f"• <a href=\"{html.escape(j.get('url') or '', quote=True)}\">{html.escape(j.get('role') or '')}</a>"
                     f" — {html.escape(j.get('co') or '')}{where}")
    return head + "\n\n" + "\n".join(lines) + f"\n\nYour feed: {PUBLIC_BASE_URL}/feed"


def run(conn, dashboard, send, dry_run: bool = False) -> dict:
    import notification_prefs
    report = {"accounts": 0, "started": 0, "sent": 0, "nothing_new": 0, "failed": 0, "off": 0}
    with conn.cursor() as cur:
        cur.execute(SCHEMA_SQL)
        cur.execute("SELECT COALESCE(MAX(id), 0) FROM jobs;")
        newest = cur.fetchone()[0]
        for user_id, clerk_id, chat, token in accounts(cur):
            report["accounts"] += 1
            if not notification_prefs.is_enabled(cur, clerk_id, "telegram", "role_alerts"):
                report["off"] += 1
                continue
            cur.execute("SELECT last_job_id FROM role_alert_state WHERE clerk_id = %s;", (clerk_id,))
            row = cur.fetchone()
            if row is None:
                if not dry_run:
                    cur.execute("INSERT INTO role_alert_state (clerk_id, last_job_id) VALUES (%s, %s);",
                                (clerk_id, newest))
                report["started"] += 1
                continue
            roles = matches(cur, dashboard, user_id, row[0])
            if not roles:
                report["nothing_new"] += 1
                if not dry_run:
                    cur.execute("UPDATE role_alert_state SET last_job_id = %s WHERE clerk_id = %s;",
                                (newest, clerk_id))
                continue
            if dry_run:
                report["sent"] += 1
                print(f"would send {len(roles)} to {clerk_id}")
                continue
            if send(token, chat, message(roles)):
                report["sent"] += 1
                cur.execute("UPDATE role_alert_state SET last_job_id = %s, sent_at = NOW() WHERE clerk_id = %s;",
                            (newest, clerk_id))
            else:
                report["failed"] += 1
    if not dry_run:
        conn.commit()
    return report


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    import dashboard  # noqa: E402  (the feed builder and schema live there)
    from telegram_bot import send_telegram_message
    system_token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()

    def send(own_token, chat, text):
        token = (own_token or "").strip() or system_token
        return bool(token) and asyncio.run(send_telegram_message(token, chat, text))

    conn = psycopg2.connect(os.getenv("DATABASE_URL", "postgresql://localhost/job_alerts"))
    try:
        report = run(conn, dashboard, send, dry_run="--dry-run" in argv)
        log.info("role alerts: %s", report)
        print(report)
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    sys.exit(main())
