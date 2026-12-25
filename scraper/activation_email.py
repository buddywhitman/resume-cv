"""A free account that stops coming back gets a reason to return by email, and not often.

Who: free plan, no visit and no tracker action for IDLE days, a profile to match against
(digest_feed_for returns nothing without one, so nothing is sent). One of three letters:
* "tracker": roles they saved or opened and never marked applied are still open (with a few new
  matches). At most one in TRACKER_GAP.
* "new": signed up in the last 30 days. Once after IDLE days of quiet, once more SECOND_AFTER
  days later, never a third.
* "dormant": older accounts quiet for DORMANT days. At most DORMANT_MAX, DORMANT_GAP apart.
Never within QUIET_AFTER_DIGEST days of a digest, which would be the same roles twice, and never
two letters within MIN_GAP.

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
TRACKER_AFTER = timedelta(days=2)       # a role saved this morning needs no reminder
TRACKER_GAP = timedelta(days=7)
DORMANT = timedelta(days=14)
DORMANT_GAP = timedelta(days=21)
DORMANT_MAX = 2
MIN_GAP = timedelta(days=4)
ROLES = 5
PAUSE_S = 0.6

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS activation_sends (
    clerk_id TEXT NOT NULL, sent_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), roles INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS idx_activation_sends_clerk ON activation_sends (clerk_id, sent_at);
ALTER TABLE activation_sends ADD COLUMN IF NOT EXISTS kind TEXT NOT NULL DEFAULT 'new';
"""

CANDIDATES_SQL = """
SELECT u.clerk_id, u.email,
       (SELECT COUNT(*) FROM activation_sends s WHERE s.clerk_id = u.clerk_id AND s.kind = 'new'),
       (SELECT MAX(sent_at) FROM activation_sends s WHERE s.clerk_id = u.clerk_id),
       (SELECT MAX(sent_at) FROM digest_sends g WHERE g.clerk_id = u.clerk_id),
       GREATEST(u.created_at,
                (SELECT MAX(d.last_seen_at) FROM device_profiles d WHERE d.clerk_id = u.clerk_id),
                (SELECT MAX(a.updated_at) FROM user_job_applications a WHERE a.user_id = u.id)),
       u.created_at,
       (SELECT COUNT(*) FROM activation_sends s WHERE s.clerk_id = u.clerk_id AND s.kind = 'dormant'),
       (SELECT MAX(sent_at) FROM activation_sends s WHERE s.clerk_id = u.clerk_id AND s.kind = 'tracker'),
       (SELECT MAX(sent_at) FROM activation_sends s WHERE s.clerk_id = u.clerk_id AND s.kind = 'dormant')
FROM users u
WHERE COALESCE(u.plan_tier, 'free') = 'free' AND u.created_at <= %s
  AND u.clerk_id NOT LIKE 'deleted-%%' AND COALESCE(u.is_suspended, FALSE) = FALSE
  AND u.merged_into IS NULL AND u.email LIKE '%%@%%' AND u.email NOT LIKE '%%.local'
ORDER BY u.created_at DESC;
"""

# Roles they kept (saved, or opened from Apply and never said they applied) that are still open.
TRACKED_SQL = """
SELECT j.id, j.title, j.company, j.url
FROM user_job_applications a JOIN users u ON u.id = a.user_id JOIN jobs j ON j.id = a.job_id AND j.is_active
WHERE u.clerk_id = %s AND a.status IN ('saved', 'visited') AND a.updated_at <= %s
ORDER BY a.updated_at DESC
LIMIT %s;
"""


def tracked_open(cur, clerk_id: str, now: datetime) -> list[dict]:
    cur.execute(TRACKED_SQL, (clerk_id, now - TRACKER_AFTER, ROLES))
    return [{"id": r[0], "title": r[1], "company": r[2], "url": r[3]} for r in cur.fetchmany(ROLES)]


def letter(now, last_active, created, new_sent, last_any, dormant_sent, last_tracker, last_dormant,
           last_digest, has_tracked: bool) -> str:
    """Which letter this person is due, or "" for none."""
    if now - last_active < IDLE or (last_digest and now - last_digest < QUIET_AFTER_DIGEST):
        return ""
    if last_any and now - last_any < MIN_GAP:
        return ""
    if has_tracked and (not last_tracker or now - last_tracker >= TRACKER_GAP):
        return "tracker"
    if now - created <= SIGNUP_WINDOW:
        return "new" if due(new_sent, last_any, last_digest, last_active, now) else ""
    if now - last_active >= DORMANT and dormant_sent < DORMANT_MAX and \
            (not last_dormant or now - last_dormant >= DORMANT_GAP):
        return "dormant"
    return ""


def due(nudges: int, last_nudge, last_digest, last_active, now: datetime) -> bool:
    if nudges >= MAX_NUDGES or now - last_active < IDLE:
        return False
    if nudges and now - last_nudge < SECOND_AFTER:
        return False
    return not last_digest or now - last_digest >= QUIET_AFTER_DIGEST


def budget(now: datetime, fetch=None) -> int:
    if email_alerts.BREVO_API_KEY:      # its own 300-a-day allowance, not Resend's
        return DAILY_CAP
    used = reminder_email.resend_sent_today(now, fetch)
    if used is None:
        return 0
    return max(0, min(DAILY_CAP, reminder_email.RESEND_DAILY_TOTAL - reminder_email.RESERVE - used))


def render(roles: list[dict], to_email: str, clerk_id: str, nudge: int, kind: str = "new",
           kept: int = 0) -> tuple[str, str, str]:
    e = lambda v: html.escape(str(v or ""), quote=True)  # noqa: E731
    st = digest.STYLE
    top = roles[0]
    subject = (f"{top.get('title')} at {top.get('company')}, and {len(roles) - 1} more for you"
               if len(roles) > 1 else f"{top.get('title')} at {top.get('company')} matches your profile")
    intro = ("These are open now and match the profile you set up."
             if nudge == 1 else "Still open, and still matching your profile.")
    if kind == "tracker":
        subject = (f"{top.get('title')} at {top.get('company')} is still open"
                   + (f", with {kept - 1} more you saved" if kept > 1 else ""))
        intro = "You kept these and they are still taking applications."
    elif kind == "dormant":
        intro = "New since you were last here, matched to your profile."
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
            f'font-family:{st["font_body"]}">You signed up for Employed; we write only when there is something to see. '
            f'<a href="{e(unsub)}" style="color:{st["cream"]}">Turn off role emails</a></td></tr></table></body></html>')
    text = (f"{intro}\n\n" + "\n".join(lines) + f"\n\nSee your matches: {feed}"
            f"\n\nWe write only when there is something to see. Turn off role emails: {unsub}")
    return subject, text, page


def run(conn, feed, now: datetime | None = None, dry_run: bool = False, fetch=None, send=None,
        sleep=time.sleep) -> dict:
    """feed(clerk_id, n) -> roles shaped as dashboard.digest_feed_for returns them."""
    now = now or datetime.now(timezone.utc)
    send = send or email_alerts.send_marketing
    report = {"candidates": 0, "sent": 0, "failed": 0, "deferred": 0, "no_matches": 0, "budget": 0}
    if send is email_alerts.send_marketing and not email_alerts.can_send_marketing() and not dry_run:
        log.warning("No email key set; nothing sent")
        return report
    left = report["budget"] = budget(now, fetch) if not dry_run else DAILY_CAP
    with conn.cursor() as cur:
        cur.execute(digest.SCHEMA_SQL)        # read below; absent until the digest has first run
        cur.execute(SCHEMA_SQL)
        conn.commit()
        cur.execute(CANDIDATES_SQL, (now - IDLE,))
        for (clerk, email, new_sent, last_any, last_digest, last_active, created, dormant_sent,
             last_tracker, last_dormant) in cur.fetchall():
            if now - last_active < IDLE:
                continue
            kept = tracked_open(cur, clerk, now)
            kind = letter(now, last_active, created, new_sent, last_any, dormant_sent, last_tracker,
                          last_dormant, last_digest, bool(kept))
            if not kind:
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
            if kind == "tracker":       # theirs first, then new matches up to the same length
                ids = {r["id"] for r in kept}
                roles = (kept + [r for r in roles if r.get("id") not in ids])[:ROLES]
            if not roles:
                report["no_matches"] += 1
                continue
            nudge = new_sent + 1 if kind == "new" else 1
            subject, text, body = render(roles, email, clerk, nudge, kind, len(kept))
            try:
                send(email, subject, text, body,
                     headers=email_unsubscribe.mail_headers(digest.PUBLIC_BASE_URL, email, "digest"))
            except Exception as ex:  # noqa: BLE001
                report["failed"] += 1
                log.error("activation email failed for %s: %s", clerk, ex)
                continue
            cur.execute("INSERT INTO activation_sends (clerk_id, sent_at, roles, kind) VALUES (%s,%s,%s,%s);",
                        (clerk, now, len(roles), kind))
            conn.commit()                       # a crash never repeats an email already sent
            analytics.capture("activation_email_sent", clerk, nudge=nudge, roles=len(roles), letter=kind)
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
