"""Application reminders by email: one batched email per person, never more than weekly.

Two nudges, both from the application tracker (user_job_applications):
  * saved / opened-not-applied for REMIND_AFTER_DAYS and the role is still live: "still open".
  * applied for FOLLOWUP_AFTER_DAYS with no status change: "follow up".

Resend's free tier (100 a day) is shared with the digest, alerts, account mail and outreach, so
a run sends at most min(REMINDER_DAILY_CAP, what is left under the day's Resend total after
RESERVE). The day's total is read from Resend itself, so mail this code never sent counts too;
if Resend cannot be read, nothing is sent (fail closed). Accounts go in batches of BATCH with a
pause between sends (Resend allows 2 requests a second); anyone left over stays due tomorrow.

    docker exec job-scraper-dashboard python /app/reminder_email.py [--dry-run]
"""
import html
import json
import logging
import os
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone

import digest
import email_alerts
import email_unsubscribe
import notification_prefs

log = logging.getLogger("job_scraper.reminder_email")
REMIND_AFTER_DAYS = int(os.getenv("REMINDER_AFTER_DAYS", "7"))
FOLLOWUP_AFTER_DAYS = int(os.getenv("REMINDER_FOLLOWUP_DAYS", "10"))
MIN_GAP = timedelta(days=int(os.getenv("REMINDER_MIN_GAP_DAYS", "7")))
MAX_ITEMS = 8
DAILY_CAP = int(os.getenv("REMINDER_DAILY_CAP", "15"))
RESEND_DAILY_TOTAL = int(os.getenv("RESEND_DAILY_TOTAL", "100"))
RESERVE = int(os.getenv("REMINDER_RESERVE", "55"))   # digest 30 + outreach 10 + alerts/account mail
BATCH = int(os.getenv("REMINDER_BATCH", "10"))
PAUSE_S = 0.6

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS reminder_sends (
    clerk_id TEXT NOT NULL, sent_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), items INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS idx_reminder_sends_clerk ON reminder_sends (clerk_id, sent_at);
"""


def resend_sent_today(now: datetime, fetch=None) -> int | None:
    """Emails Resend has accepted since 00:00 UTC, or None if it cannot be read."""
    def default_fetch():
        req = urllib.request.Request("https://api.resend.com/emails?limit=100", headers={
            "Authorization": f"Bearer {email_alerts.RESEND_API_KEY}", "User-Agent": email_alerts.UA})
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read().decode("utf-8"))
    try:
        data = (fetch or default_fetch)()
        midnight = now.astimezone(timezone.utc).strftime("%Y-%m-%d")
        return sum(1 for m in data.get("data", []) if str(m.get("created_at", ""))[:10] >= midnight)
    except Exception as e:  # noqa: BLE001 - any failure must close the gate
        log.warning("cannot read Resend usage: %s", e)
        return None


def budget(now: datetime, fetch=None) -> int:
    used = resend_sent_today(now, fetch)
    if used is None:
        return 0
    return max(0, min(DAILY_CAP, RESEND_DAILY_TOTAL - RESERVE - used))


def due_items(cur, now: datetime) -> dict[int, list[dict]]:
    """{user_id: [item]}: stale saved roles still live, and applications with no news."""
    cur.execute("""
        SELECT a.user_id, a.status, a.updated_at, j.id, j.title, j.company, j.url, COALESCE(j.is_active, TRUE)
        FROM user_job_applications a JOIN jobs j ON j.id = a.job_id
        WHERE (a.status IN ('saved','visited') AND a.updated_at <= %s AND COALESCE(j.is_active, TRUE))
           OR (a.status = 'applied' AND a.updated_at <= %s)
        ORDER BY a.updated_at;""",
        (now - timedelta(days=REMIND_AFTER_DAYS), now - timedelta(days=FOLLOWUP_AFTER_DAYS)))
    out: dict[int, list[dict]] = {}
    for uid, status, upd, jid, title, company, url, _ in cur.fetchall():
        out.setdefault(uid, []).append({"id": jid, "title": title, "company": company, "url": url,
                                        "kind": "followup" if status == "applied" else "open",
                                        "days": max(0, (now - upd).days)})
    return out


def render(items: list[dict], to_email: str, clerk_id: str) -> tuple[str, str, str]:
    e = lambda v: html.escape(str(v or ""), quote=True)  # noqa: E731
    st = digest.STYLE
    n_open = sum(i["kind"] == "open" for i in items)
    n_fu = len(items) - n_open
    parts = ([f"{n_open} saved role{'s' * (n_open != 1)} still open"] if n_open else []) + \
            ([f"{n_fu} application{'s' * (n_fu != 1)} to follow up"] if n_fu else [])
    subject = "Reminder: " + " and ".join(parts)
    unsub = email_unsubscribe.unsubscribe_url(digest.PUBLIC_BASE_URL, to_email, "reminders") if to_email else "#"
    lines, rows = [], []
    for rank, it in enumerate(items, 1):
        url = digest.tracked_url(it, clerk_id, "reminder_email", rank)
        what = (f"saved {it['days']} days ago, still open" if it["kind"] == "open"
                else f"applied {it['days']} days ago, no update: a short follow-up is worth sending")
        lines.append(f"{rank}. {it['title']} - {it['company']} ({what})\n   {url}")
        rows.append(f'<tr><td style="padding:12px 28px;border-bottom:1px dashed {st["ink"]}33">'
                    f'<a href="{e(url)}" style="font-family:{st["font_body"]};font-size:16px;font-weight:700;'
                    f'color:{st["ink"]};text-decoration:none">{e(it["title"])}</a>'
                    f'<div style="font-family:{st["font_body"]};font-size:14px;color:{st["muted"]}">'
                    f'{e(it["company"])} - {e(what)}</div></td></tr>')
    page = (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{e(subject)}</title></head>'
            f'<body style="margin:0;background:{st["cream"]}"><table role="presentation" width="100%" '
            f'style="max-width:600px;margin:24px auto;border:{st["border"]};background:{st["cream"]}">'
            f'{digest.header_html(st)}<tr><td style="padding:24px 28px 8px"><h1 style="margin:0;'
            f'font-family:{st["font_display"]};font-size:22px;color:{st["ink"]}">{e(subject)}</h1></td></tr>'
            f'{"".join(rows)}<tr><td style="padding:18px 28px"><a href="{digest.PUBLIC_BASE_URL}/feed" '
            f'style="font-family:{st["font_body"]};font-weight:700;color:{st["ink"]}">Open your tracker</a></td></tr>'
            f'<tr><td style="padding:14px 28px;background:{st["ink"]};color:{st["cream"]};font-size:12px;'
            f'font-family:{st["font_body"]}">At most one reminder a week. '
            f'<a href="{e(unsub)}" style="color:{st["cream"]}">Turn off reminders</a></td></tr></table></body></html>')
    text = subject + "\n\n" + "\n".join(lines) + f"\n\nAt most one reminder a week. Turn off: {unsub}"
    return subject, text, page


def run(conn, now: datetime | None = None, dry_run: bool = False, fetch=None, send=None,
        sleep=time.sleep) -> dict:
    now = now or datetime.now(timezone.utc)
    send = send or email_alerts.send_campaign
    report = {"candidates": 0, "sent": 0, "failed": 0, "deferred": 0, "budget": 0}
    if send is email_alerts.send_campaign and not email_alerts.RESEND_API_KEY and not dry_run:
        log.warning("RESEND_API_KEY not set; no reminders sent")
        return report
    left = report["budget"] = budget(now, fetch) if not dry_run else DAILY_CAP
    with conn.cursor() as cur:
        cur.execute(SCHEMA_SQL)
        items = due_items(cur, now)
        if not items:
            return report
        cur.execute("""
            SELECT u.id, u.clerk_id, u.email, COALESCE(u.plan_tier,'free'),
                   (SELECT MAX(sent_at) FROM reminder_sends r WHERE r.clerk_id = u.clerk_id)
            FROM users u WHERE u.id = ANY(%s) AND u.clerk_id NOT LIKE 'deleted-%%'
              AND COALESCE(u.is_suspended, FALSE) = FALSE AND u.email LIKE '%%@%%'
              AND u.email NOT LIKE '%%.local';""", (list(items),))
        people = [p for p in cur.fetchall() if not p[4] or now - p[4] >= MIN_GAP]
        # paid first, then the biggest backlog
        people.sort(key=lambda p: (p[3] == "free", -len(items[p[0]])))
        sent_in_batch = 0
        for uid, clerk, email, _tier, _last in people:
            if not notification_prefs.is_enabled(cur, clerk, "email", "reminders", email=email):
                continue
            report["candidates"] += 1
            if left <= 0:
                report["deferred"] += 1
                continue
            if dry_run:
                left -= 1
                continue
            subject, text, body = render(items[uid][:MAX_ITEMS], email, clerk)
            try:
                send(email, subject, text, body,
                     headers=email_unsubscribe.mail_headers(digest.PUBLIC_BASE_URL, email, "reminders"))
            except Exception as ex:  # noqa: BLE001
                report["failed"] += 1
                log.error("reminder failed for %s: %s", clerk, ex)
                continue
            cur.execute("INSERT INTO reminder_sends (clerk_id, sent_at, items) VALUES (%s,%s,%s);",
                        (clerk, now, min(len(items[uid]), MAX_ITEMS)))
            conn.commit()                       # a crash never repeats an email already sent
            report["sent"] += 1
            left -= 1
            sent_in_batch += 1
            sleep(PAUSE_S)
            if sent_in_batch >= BATCH:
                sent_in_batch = 0
                sleep(5)
    return report


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    import psycopg2
    _conn = psycopg2.connect(os.environ["DATABASE_URL"])
    try:
        print(run(_conn, dry_run="--dry-run" in sys.argv[1:]))
    finally:
        _conn.close()
