"""A new free account that stops coming back gets its matched roles by email, at most twice.

Who: free plan, signed up 3 to 30 days ago, no visit and no tracker action for IDLE days, a
profile to match against (digest_feed_for returns nothing without one, so nothing is sent).
When: once after IDLE days of quiet, once more SECOND_AFTER days later if still quiet, never
a third. Not within QUIET_AFTER_DIGEST days of a digest, which would be the same roles twice.

The Resend day total (100 on the free tier) is read from Resend first, as reminder_email does:
this sends at most min(ACTIVATION_DAILY_CAP, total - used - RESERVE), and nothing when Resend
cannot be read. Turning off "role digest" email turns these off too.

    docker exec job-scraper-dashboard python /app/activation_email.py [--dry-run]
"""
import html
import logging
import os
import sys
import time
from datetime import datetime, timedelta, timezone

import analytics
import digest
import email_alerts
import email_unsubscribe
import notification_prefs
import reminder_email

log = logging.getLogger("job_scraper.activation_email")
IDLE = timedelta(days=int(os.getenv("ACTIVATION_IDLE_DAYS", "3")))
SECOND_AFTER = timedelta(days=int(os.getenv("ACTIVATION_SECOND_DAYS", "10")))
SIGNUP_WINDOW = timedelta(days=int(os.getenv("ACTIVATION_WINDOW_DAYS", "30")))
QUIET_AFTER_DIGEST = timedelta(days=int(os.getenv("ACTIVATION_DIGEST_GAP_DAYS", "3")))
DAILY_CAP = int(os.getenv("ACTIVATION_DAILY_CAP", "15"))
MAX_NUDGES = 2
ROLES = 5
PAUSE_S = 0.6

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS activation_sends (
    clerk_id TEXT NOT NULL, sent_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), roles INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS idx_activation_sends_clerk ON activation_sends (clerk_id, sent_at);
"""

CANDIDATES_SQL = """
SELECT u.clerk_id, u.email,
       (SELECT COUNT(*) FROM activation_sends s WHERE s.clerk_id = u.clerk_id),
       (SELECT MAX(sent_at) FROM activation_sends s WHERE s.clerk_id = u.clerk_id),
       (SELECT MAX(sent_at) FROM digest_sends g WHERE g.clerk_id = u.clerk_id),
       GREATEST(u.created_at,
                (SELECT MAX(d.last_seen_at) FROM device_profiles d WHERE d.clerk_id = u.clerk_id),
                (SELECT MAX(a.updated_at) FROM user_job_applications a WHERE a.user_id = u.id))
FROM users u
WHERE COALESCE(u.plan_tier, 'free') = 'free' AND u.created_at >= %s AND u.created_at <= %s
  AND u.clerk_id NOT LIKE 'deleted-%%' AND COALESCE(u.is_suspended, FALSE) = FALSE
  AND u.merged_into IS NULL AND u.email LIKE '%%@%%' AND u.email NOT LIKE '%%.local'
ORDER BY u.created_at DESC;
"""


def due(nudges: int, last_nudge, last_digest, last_active, now: datetime) -> bool:
    if nudges >= MAX_NUDGES or now - last_active < IDLE:
        return False
    if nudges and now - last_nudge < SECOND_AFTER:
        return False
    return not last_digest or now - last_digest >= QUIET_AFTER_DIGEST


def budget(now: datetime, fetch=None) -> int:
    used = reminder_email.resend_sent_today(now, fetch)
    if used is None:
        return 0
    return max(0, min(DAILY_CAP, reminder_email.RESEND_DAILY_TOTAL - reminder_email.RESERVE - used))


def render(roles: list[dict], to_email: str, clerk_id: str, nudge: int) -> tuple[str, str, str]:
    e = lambda v: html.escape(str(v or ""), quote=True)  # noqa: E731
    st = digest.STYLE
    top = roles[0]
    subject = (f"{top.get('title')} at {top.get('company')}, and {len(roles) - 1} more for you"
               if len(roles) > 1 else f"{top.get('title')} at {top.get('company')} matches your profile")
    intro = ("These are open now and match the profile you set up."
             if nudge == 1 else "Still open, and still matching your profile.")
    unsub = email_unsubscribe.unsubscribe_url(digest.PUBLIC_BASE_URL, to_email, "digest") if to_email else "#"
    feed = f"{digest.PUBLIC_BASE_URL}/feed?utm_source=activation&utm_medium=email"
    lines, rows = [], []
    for rank, r in enumerate(roles, 1):
        url = digest.tracked_url(r, clerk_id, "activation_email", rank)
        lines.append(f"{rank}. {r.get('title')} - {r.get('company')}\n   {url}")
        rows.append(f'<tr><td style="padding:12px 28px;border-bottom:1px dashed {st["ink"]}33">'
                    f'<a href="{e(url)}" style="font-family:{st["font_body"]};font-size:16px;font-weight:700;'
                    f'color:{st["ink"]};text-decoration:none">{e(r.get("title"))}</a>'
                    f'<div style="font-family:{st["font_body"]};font-size:14px;color:{st["muted"]}">'
                    f'{e(r.get("company"))}</div></td></tr>')
    page = (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{e(subject)}</title></head>'
            f'<body style="margin:0;background:{st["cream"]}"><table role="presentation" width="100%" '
            f'style="max-width:600px;margin:24px auto;border:{st["border"]};background:{st["cream"]}">'
            f'{digest.header_html(st)}<tr><td style="padding:24px 28px 8px"><p style="margin:0;'
            f'font-family:{st["font_body"]};font-size:16px;color:{st["ink"]}">{e(intro)}</p></td></tr>'
            f'{"".join(rows)}<tr><td style="padding:18px 28px"><a href="{e(feed)}" style="display:inline-block;'
            f'font-family:{st["font_body"]};font-weight:700;color:{st["ink"]};background:{st["lime"]};'
            f'text-decoration:none;padding:11px 18px;border:{st["border"]}">See your matches</a></td></tr>'
            f'<tr><td style="padding:14px 28px;background:{st["ink"]};color:{st["cream"]};font-size:12px;'
            f'font-family:{st["font_body"]}">You signed up for Employed; we send this at most twice. '
            f'<a href="{e(unsub)}" style="color:{st["cream"]}">Turn off role emails</a></td></tr></table></body></html>')
    text = (f"{intro}\n\n" + "\n".join(lines) + f"\n\nSee your matches: {feed}"
            f"\n\nWe send this at most twice. Turn off role emails: {unsub}")
    return subject, text, page


def run(conn, feed, now: datetime | None = None, dry_run: bool = False, fetch=None, send=None,
        sleep=time.sleep) -> dict:
    """feed(clerk_id, n) -> roles shaped as dashboard.digest_feed_for returns them."""
    now = now or datetime.now(timezone.utc)
    send = send or email_alerts.send_campaign
    report = {"candidates": 0, "sent": 0, "failed": 0, "deferred": 0, "no_matches": 0, "budget": 0}
    if send is email_alerts.send_campaign and not email_alerts.RESEND_API_KEY and not dry_run:
        log.warning("RESEND_API_KEY not set; nothing sent")
        return report
    left = report["budget"] = budget(now, fetch) if not dry_run else DAILY_CAP
    with conn.cursor() as cur:
        cur.execute(digest.SCHEMA_SQL)        # read below; absent until the digest has first run
        cur.execute(SCHEMA_SQL)
        conn.commit()
        cur.execute(CANDIDATES_SQL, (now - SIGNUP_WINDOW, now - IDLE))
        for clerk, email, nudges, last_nudge, last_digest, last_active in cur.fetchall():
            if not due(nudges, last_nudge, last_digest, last_active, now):
                continue
            if not notification_prefs.is_enabled(cur, clerk, "email", "digest", email=email):
                continue
            report["candidates"] += 1
            if left <= 0:
                report["deferred"] += 1
                continue
            if dry_run:
                left -= 1
                continue
            roles = feed(clerk, ROLES)
            if not roles:
                report["no_matches"] += 1
                continue
            subject, text, body = render(roles, email, clerk, nudges + 1)
            try:
                send(email, subject, text, body,
                     headers=email_unsubscribe.mail_headers(digest.PUBLIC_BASE_URL, email, "digest"))
            except Exception as ex:  # noqa: BLE001
                report["failed"] += 1
                log.error("activation email failed for %s: %s", clerk, ex)
                continue
            cur.execute("INSERT INTO activation_sends (clerk_id, sent_at, roles) VALUES (%s,%s,%s);",
                        (clerk, now, len(roles)))
            conn.commit()                       # a crash never repeats an email already sent
            analytics.capture("activation_email_sent", clerk, nudge=nudges + 1, roles=len(roles))
            report["sent"] += 1
            left -= 1
            sleep(PAUSE_S)
    conn.commit()
    return report


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    import psycopg2
    import dashboard  # noqa: E402  (feed scorer lives here)
    conn = psycopg2.connect(os.environ["DATABASE_URL"])
    try:
        def feed(clerk_id, n):
            with conn.cursor() as cur:
                return dashboard.digest_feed_for(cur, clerk_id, n)
        print(run(conn, feed, dry_run="--dry-run" in argv))
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    sys.exit(main())
